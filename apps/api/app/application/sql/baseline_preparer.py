from __future__ import annotations

from typing import Any

from app.application.sql.generator_service import SQLGeneratorService
from app.application.sql.step_patch_service import SQLDraftStepPatchService
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.domain.sql.runtime_step_prune_policy import SQLRuntimeStepPrunePolicy
from app.domain.sql.schema_repair_policy import SQLSchemaRepairPolicy
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairBaselinePreparer:
    """Prepare a stable repair baseline shared by preflight and runtime repair."""

    def __init__(
        self,
        *,
        sql_generator: SQLGeneratorService,
        repair_artifact_service: SQLRepairArtifactService,
        schema_repair_policy: SQLSchemaRepairPolicy,
        role_scope_repair_policy: SQLRoleScopeRepairPolicy,
        step_patch_service: SQLDraftStepPatchService,
        runtime_step_prune_policy: SQLRuntimeStepPrunePolicy,
    ) -> None:
        self.sql_generator = sql_generator
        self.repair_artifact_service = repair_artifact_service
        self.schema_repair_policy = schema_repair_policy
        self.role_scope_repair_policy = role_scope_repair_policy
        self.step_patch_service = step_patch_service
        self.runtime_step_prune_policy = runtime_step_prune_policy

    def clone_semantic_for_repair(self, semantic: SemanticConfig) -> SemanticConfig:
        """Return an isolated semantic copy for repair attempts."""

        return semantic.model_copy(
            update={
                "metrics": [metric.model_copy(deep=True) for metric in semantic.metrics],
                "dimensions": [
                    dimension.model_copy(deep=True) for dimension in semantic.dimensions
                ],
            }
        )

    def prepare(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> tuple[StructuredQueryRequest, QueryPlan, SemanticConfig, SqlDraft, list[str], bool, bool]:
        original_draft_signature = self.repair_artifact_service.draft_signature(current_draft)
        original_plan_step_ids = [step.step_id for step in plan.steps]
        candidate_tables = [
            table.get("name")
            for table in grounded_context.get("candidate_tables", [])
            if table.get("name")
        ]
        table_columns = {
            table.get("name"): {
                column.get("name") for column in table.get("columns", []) if column.get("name")
            }
            for table in grounded_context.get("candidate_tables", [])
            if table.get("name")
        }
        repaired_request = request.model_copy(deep=True)
        repaired_plan = plan.model_copy(deep=True)
        repaired_semantic = self.clone_semantic_for_repair(semantic)
        strategies: list[str] = []

        if self.schema_repair_policy.has_missing_table_reference(
            repaired_request, repaired_semantic, candidate_tables
        ):
            strategies.extend(
                self.schema_repair_policy.repair_missing_table(
                    repaired_request,
                    repaired_semantic,
                    candidate_tables,
                    table_columns,
                )
            )

        for missing_identifier in self.schema_repair_policy.collect_missing_columns(
            repaired_request, repaired_semantic, table_columns
        ):
            strategies.extend(
                self.schema_repair_policy.repair_missing_column(
                    repaired_request,
                    repaired_semantic,
                    table_columns,
                    f"no such column: {missing_identifier}",
                )
            )

        if self.schema_repair_policy.has_unresolved_join_path(current_draft):
            strategies.extend(
                self.schema_repair_policy.repair_join_paths(
                    repaired_request,
                    repaired_semantic,
                    grounded_context,
                    table_columns,
                )
            )

        strategies.extend(
            self.role_scope_repair_policy.repair_role_scope_target_drift(
                repaired_request,
                repaired_semantic,
                grounded_context,
                current_draft,
            )
        )

        binding_repaired_plan, binding_repaired_draft, binding_strategies = (
            self.runtime_step_prune_policy.prune_unstable_runtime_steps(
                repaired_plan,
                current_draft,
            )
        )
        if binding_strategies:
            repaired_plan = binding_repaired_plan
            current_draft = binding_repaired_draft
            strategies.extend(binding_strategies)

        normalized_strategies = list(dict.fromkeys(strategy for strategy in strategies if strategy))
        if not normalized_strategies:
            return request, repaired_plan, repaired_semantic, current_draft, [], False, False

        repaired_draft = None
        if self.step_patch_service.should_attempt_role_scope_patch(
            normalized_strategies, repaired_plan
        ):
            repaired_draft = self.step_patch_service.attempt_role_scope_patch(
                repaired_request,
                repaired_semantic,
                repaired_plan,
                grounded_context,
                current_draft,
                row_limit=row_limit,
            )
            if repaired_draft is not None:
                step_patch_note = (
                    "角色范围漂移仅重编译受影响的 SQL/派生步骤，减少对未受影响步骤的扰动"
                )
                if step_patch_note not in normalized_strategies:
                    normalized_strategies.append(step_patch_note)

        if repaired_draft is None:
            repaired_draft = self.sql_generator.generate(
                repaired_request,
                repaired_plan,
                grounded_context,
                repaired_semantic,
                row_limit,
            )
        repaired_plan, repaired_draft, post_generate_binding_strategies = (
            self.runtime_step_prune_policy.prune_unstable_runtime_steps(
                repaired_plan,
                repaired_draft,
            )
        )
        if post_generate_binding_strategies:
            normalized_strategies.extend(
                strategy
                for strategy in post_generate_binding_strategies
                if strategy not in normalized_strategies
            )
        final_draft_changed = (
            self.repair_artifact_service.draft_signature(repaired_draft)
            != original_draft_signature
        )
        final_plan_changed = [
            step.step_id for step in repaired_plan.steps
        ] != original_plan_step_ids
        return (
            repaired_request,
            repaired_plan,
            repaired_semantic,
            repaired_draft,
            normalized_strategies,
            final_draft_changed,
            final_plan_changed,
        )
