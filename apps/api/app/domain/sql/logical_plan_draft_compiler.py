from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.derived_step_builder import SQLDerivedStepBuilder
from app.domain.sql.logical_plan_step_resolver import SQLLogicalPlanStepResolver
from app.domain.sql.logical_plan_support import SQLLogicalPlanSupportPolicy
from app.domain.sql.logical_step_compiler import SQLLogicalStepCompiler
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLLogicalPlanDraftCompiler:
    """Compile a query logical plan into a SQL draft."""

    def __init__(self) -> None:
        self.compiler_contract_service = SQLCompilerContractService()
        self.derived_step_builder = SQLDerivedStepBuilder(self.compiler_contract_service)
        self.support_policy = SQLLogicalPlanSupportPolicy()
        self.step_resolver = SQLLogicalPlanStepResolver()
        self.step_compiler = SQLLogicalStepCompiler()

    def compile_draft(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft | None:
        logical_plan = plan.logical_plan
        if logical_plan is None:
            return None
        if not logical_plan.nodes:
            self.mark_compiler_status(
                plan,
                supported=False,
                fallback_reason="logical_plan_empty",
            )
            return None
        if logical_plan.validation_errors:
            self.mark_compiler_status(
                plan,
                supported=False,
                fallback_reason="logical_plan_validation_failed",
            )
            return None
        unsupported_nodes = self.support_policy.unsupported_nodes(logical_plan)
        if unsupported_nodes:
            self.mark_compiler_status(
                plan,
                supported=False,
                fallback_reason="unsupported_node_types",
                downgraded_nodes=unsupported_nodes,
            )
            return None
        if not self.support_policy.is_compatible_with_grounding(
            request,
            grounded_context,
            semantic,
        ):
            self.mark_compiler_status(
                plan,
                supported=False,
                fallback_reason="grounding_incompatible",
            )
            return None

        draft_steps: list[SqlDraftStep] = []
        compiled_steps_by_id: dict[str, SqlDraftStep] = {}
        for step in plan.steps:
            if step.step_type in {"aggregate", "comparison_rollup"}:
                requested_metrics = [metric_name for metric_name in request.metrics if metric_name]
                primary_metric_name = requested_metrics[0] if requested_metrics else "record_count"
                compiled_step = self.derived_step_builder.build(
                    step,
                    request,
                    primary_metric_name,
                    compiled_steps_by_id=compiled_steps_by_id,
                )
                draft_steps.append(compiled_step)
                compiled_steps_by_id[compiled_step.step_id] = compiled_step
                continue

            logical_node = self.step_resolver.node_for_step(logical_plan, step.step_id)
            if logical_node is None:
                self.mark_compiler_status(
                    plan,
                    supported=False,
                    fallback_reason="step_node_missing",
                    downgraded_nodes=[
                        {
                            "step_id": step.step_id,
                            "reason": "step_node_missing",
                        }
                    ],
                )
                return None
            compiled_logical_step = self.step_compiler.compile(
                request,
                step,
                logical_node,
                grounded_context,
                semantic,
                row_limit,
                compiled_steps_by_id=compiled_steps_by_id,
            )
            if compiled_logical_step is None:
                self.mark_compiler_status(
                    plan,
                    supported=False,
                    fallback_reason="logical_node_compile_failed",
                    downgraded_nodes=[
                        {
                            "node_id": logical_node.node_id,
                            "node_type": logical_node.node_type,
                            "reason": "compile_failed",
                            "step_id": step.step_id,
                        }
                    ],
                )
                return None
            draft_steps.append(compiled_logical_step)
            compiled_steps_by_id[compiled_logical_step.step_id] = compiled_logical_step

        self.mark_compiler_status(plan, supported=True)
        return SqlDraft(approval_required=True, steps=draft_steps)

    def mark_compiler_status(
        self,
        plan: QueryPlan,
        *,
        supported: bool,
        fallback_reason: str | None = None,
        downgraded_nodes: list[dict[str, Any]] | None = None,
    ) -> None:
        self.step_resolver.mark_compiler_status(
            plan,
            supported=supported,
            fallback_reason=fallback_reason,
            downgraded_nodes=downgraded_nodes,
        )
