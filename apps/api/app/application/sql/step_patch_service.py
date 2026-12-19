from __future__ import annotations

from typing import Any

from app.domain.planning.scope_contract_policy import PlanScopeContractPolicy
from app.domain.sql.derived_step_builder import SQLDerivedStepBuilder
from app.domain.sql.logical_plan_step_resolver import SQLLogicalPlanStepResolver
from app.domain.sql.logical_step_compiler import SQLLogicalStepCompiler
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLDraftStepPatchService:
    """Patch only affected SQL draft steps during repair when dependencies allow it."""

    def __init__(
        self,
        *,
        scope_contract_policy: PlanScopeContractPolicy | None = None,
        repair_artifact_service: SQLRepairArtifactService | None = None,
        logical_step_resolver: SQLLogicalPlanStepResolver | None = None,
        logical_step_compiler: SQLLogicalStepCompiler | None = None,
        derived_step_builder: SQLDerivedStepBuilder | None = None,
    ) -> None:
        self.scope_contract_policy = scope_contract_policy or PlanScopeContractPolicy()
        self.repair_artifact_service = repair_artifact_service or SQLRepairArtifactService()
        self.logical_step_resolver = logical_step_resolver or SQLLogicalPlanStepResolver()
        self.logical_step_compiler = logical_step_compiler or SQLLogicalStepCompiler()
        self.derived_step_builder = derived_step_builder or SQLDerivedStepBuilder()

    def should_attempt_role_scope_patch(
        self,
        strategies: list[str],
        plan: QueryPlan,
    ) -> bool:
        if not strategies or plan.logical_plan is None or not plan.steps:
            return False
        category_set: set[str] = set()
        for strategy in strategies:
            category_set.update(self.repair_artifact_service.classify_strategy_categories(strategy))
        return bool(category_set) and category_set <= {"role_scope_alignment"}

    def should_attempt_dependency_drift_patch(
        self,
        strategy: str,
        failure: ExecutionResult,
        plan: QueryPlan,
    ) -> bool:
        if (
            failure.error_type != ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
            or plan.logical_plan is None
            or not plan.steps
            or not str(failure.failed_step_id or "").strip()
        ):
            return False
        category_set = set(self.repair_artifact_service.classify_strategy_categories(strategy))
        return bool(category_set & {"runtime_binding", "operator_chain"})

    def attempt_dependency_drift_patch(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        failure: ExecutionResult,
        row_limit: int,
    ) -> SqlDraft | None:
        logical_plan = plan.logical_plan
        failed_step_id = str(failure.failed_step_id or "").strip()
        if logical_plan is None or not failed_step_id or not current_draft.steps:
            return None

        plan_step_map = self._plan_step_map(plan)
        if failed_step_id not in plan_step_map:
            return None

        primary_metric_name = self._primary_metric_name(request)
        direct_patch_step_ids: set[str] = {failed_step_id}
        failed_draft_step = next(
            (
                step
                for step in current_draft.steps
                if str(step.step_id or "").strip() == failed_step_id
            ),
            None,
        )
        if (
            failed_draft_step is not None
            and str(failed_draft_step.execution_mode or "").strip().lower() == "derived"
        ):
            direct_patch_step_ids.update(
                source_step_id
                for source_step_id in self.scope_contract_policy.derived_source_step_ids(
                    failed_draft_step
                )
                if source_step_id in plan_step_map
            )

        patched_steps: list[SqlDraftStep] = []
        compiled_steps_by_id: dict[str, SqlDraftStep] = {}
        patched_source_step_ids: set[str] = set()
        any_step_changed = False

        for draft_step in current_draft.steps:
            step_id = str(draft_step.step_id or "").strip()
            execution_mode = str(draft_step.execution_mode or "").strip().lower()
            should_patch_direct = step_id in direct_patch_step_ids
            should_patch_dependent_derived = (
                not should_patch_direct
                and execution_mode == "derived"
                and any(
                    source_step_id in patched_source_step_ids
                    for source_step_id in self.scope_contract_policy.derived_source_step_ids(
                        draft_step
                    )
                )
            )

            if should_patch_direct or should_patch_dependent_derived:
                plan_step = plan_step_map.get(step_id)
                if plan_step is None:
                    return None
                rebuilt_step = self._rebuild_step(
                    request=request,
                    semantic=semantic,
                    plan=plan,
                    plan_step=plan_step,
                    step_id=step_id,
                    execution_mode=execution_mode,
                    grounded_context=grounded_context,
                    row_limit=row_limit,
                    primary_metric_name=primary_metric_name,
                    compiled_steps_by_id=compiled_steps_by_id,
                )
                if rebuilt_step is None:
                    return None
                patched_steps.append(rebuilt_step)
                if step_id:
                    compiled_steps_by_id[step_id] = rebuilt_step
                    patched_source_step_ids.add(step_id)
                any_step_changed = any_step_changed or self._step_changed(
                    rebuilt_step, draft_step
                )
                continue

            preserved_step = draft_step.model_copy(deep=True)
            patched_steps.append(preserved_step)
            if step_id:
                compiled_steps_by_id[step_id] = preserved_step

        if not any_step_changed:
            return None
        return current_draft.model_copy(update={"steps": patched_steps}, deep=True)

    def attempt_role_scope_patch(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> SqlDraft | None:
        logical_plan = plan.logical_plan
        if logical_plan is None or not current_draft.steps:
            return None

        join_path_candidates = grounded_context.get("join_path_candidates", [])
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        primary_drift = self.scope_contract_policy.scope_primary_sql_target_table_drift(
            request,
            semantic,
            current_draft,
            join_path_candidates,
            dimension_map,
        )
        step_drifts = self.scope_contract_policy.scope_step_target_table_drifts(
            request,
            semantic,
            current_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )
        derived_drifts = self.scope_contract_policy.scope_derived_source_step_drifts(
            request,
            semantic,
            current_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )

        if not primary_drift and not step_drifts and not derived_drifts:
            return None

        sql_step_ids_to_patch: set[str] = {
            str(item.get("step_id") or "").strip()
            for item in step_drifts
            if str(item.get("step_id") or "").strip()
        }
        if primary_drift:
            sql_step_ids_to_patch.add("main")

        derived_step_ids_to_patch: set[str] = {
            str(item.get("step_id") or "").strip()
            for item in derived_drifts
            if str(item.get("step_id") or "").strip()
        }
        for step in current_draft.steps:
            if str(step.execution_mode or "").strip().lower() != "derived":
                continue
            source_step_ids = self.scope_contract_policy.derived_source_step_ids(step)
            if any(source_step_id in sql_step_ids_to_patch for source_step_id in source_step_ids):
                derived_step_ids_to_patch.add(str(step.step_id or "").strip())

        if not sql_step_ids_to_patch and not derived_step_ids_to_patch:
            return None

        plan_step_map = self._plan_step_map(plan)
        primary_metric_name = self._primary_metric_name(request)
        patched_steps: list[SqlDraftStep] = []
        any_step_changed = False

        for step in current_draft.steps:
            step_id = str(step.step_id or "").strip()
            if step_id in sql_step_ids_to_patch:
                plan_step = plan_step_map.get(step_id)
                if plan_step is None:
                    return None
                compiled_step = self._rebuild_sql_step(
                    request=request,
                    semantic=semantic,
                    plan=plan,
                    plan_step=plan_step,
                    step_id=step_id,
                    grounded_context=grounded_context,
                    row_limit=row_limit,
                    compiled_steps_by_id=self._compiled_steps_by_id(patched_steps),
                )
                if compiled_step is None:
                    return None
                patched_steps.append(compiled_step)
                any_step_changed = any_step_changed or self._step_changed(compiled_step, step)
                continue

            if (
                step_id in derived_step_ids_to_patch
                and str(step.execution_mode or "").strip().lower() == "derived"
            ):
                plan_step = plan_step_map.get(step_id)
                if plan_step is None:
                    return None
                rebuilt_step = self.derived_step_builder.build(
                    plan_step,
                    request,
                    primary_metric_name,
                    compiled_steps_by_id=self._compiled_steps_by_id(patched_steps),
                )
                patched_steps.append(rebuilt_step)
                any_step_changed = any_step_changed or self._step_changed(rebuilt_step, step)
                continue

            patched_steps.append(step.model_copy(deep=True))

        if not any_step_changed:
            return None
        return current_draft.model_copy(update={"steps": patched_steps}, deep=True)

    def _rebuild_step(
        self,
        *,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        plan_step: Any,
        step_id: str,
        execution_mode: str,
        grounded_context: dict[str, Any],
        row_limit: int,
        primary_metric_name: str,
        compiled_steps_by_id: dict[str, SqlDraftStep],
    ) -> SqlDraftStep | None:
        if execution_mode == "derived":
            return self.derived_step_builder.build(
                plan_step,
                request,
                primary_metric_name,
                compiled_steps_by_id=compiled_steps_by_id,
            )
        return self._rebuild_sql_step(
            request=request,
            semantic=semantic,
            plan=plan,
            plan_step=plan_step,
            step_id=step_id,
            grounded_context=grounded_context,
            row_limit=row_limit,
            compiled_steps_by_id=compiled_steps_by_id,
        )

    def _rebuild_sql_step(
        self,
        *,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        plan_step: Any,
        step_id: str,
        grounded_context: dict[str, Any],
        row_limit: int,
        compiled_steps_by_id: dict[str, SqlDraftStep],
    ) -> SqlDraftStep | None:
        if plan.logical_plan is None:
            return None
        logical_node = self.logical_step_resolver.node_for_step(plan.logical_plan, step_id)
        if logical_node is None:
            return None
        return self.logical_step_compiler.compile(
            request,
            plan_step,
            logical_node,
            grounded_context,
            semantic,
            row_limit,
            compiled_steps_by_id=compiled_steps_by_id,
        )

    @staticmethod
    def _plan_step_map(plan: QueryPlan) -> dict[str, Any]:
        return {
            str(step.step_id or "").strip(): step
            for step in plan.steps
            if str(step.step_id or "").strip()
        }

    @staticmethod
    def _primary_metric_name(request: StructuredQueryRequest) -> str:
        requested_metrics = [metric_name for metric_name in request.metrics if metric_name]
        return requested_metrics[0] if requested_metrics else "record_count"

    @staticmethod
    def _compiled_steps_by_id(steps: list[SqlDraftStep]) -> dict[str, SqlDraftStep]:
        return {
            str(item.step_id or "").strip(): item
            for item in steps
            if str(item.step_id or "").strip()
        }

    def _step_changed(self, rebuilt_step: SqlDraftStep, original_step: SqlDraftStep) -> bool:
        return self.repair_artifact_service.draft_signature(
            SqlDraft(steps=[rebuilt_step])
        ) != self.repair_artifact_service.draft_signature(SqlDraft(steps=[original_step]))
