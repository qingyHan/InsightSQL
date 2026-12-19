from __future__ import annotations

from typing import Any

from app.application.sql.generator_service import SQLGeneratorService
from app.application.sql.step_patch_service import SQLDraftStepPatchService
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairRuntimeDraftBuilder:
    """Build repaired SQL drafts for runtime repair attempts."""

    ROLE_SCOPE_PATCH_NOTE = "角色范围漂移仅重编译受影响的 SQL/派生步骤，减少对未受影响步骤的扰动"
    DEPENDENCY_DRIFT_PATCH_NOTE = (
        "依赖/算子链漂移仅重编译受影响的 SQL/派生步骤，减少对未受影响步骤的扰动"
        "；依赖合同/绑定链已按当前 logical_plan 回正"
    )

    def __init__(
        self,
        *,
        step_patch_service: SQLDraftStepPatchService,
        sql_generator: SQLGeneratorService,
    ) -> None:
        self.step_patch_service = step_patch_service
        self.sql_generator = sql_generator

    def build(
        self,
        *,
        repaired_request: StructuredQueryRequest,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        current_failure: ExecutionResult,
        strategy: str,
        row_limit: int,
    ) -> tuple[SqlDraft, str]:
        repaired_draft = self._attempt_role_scope_patch(
            repaired_request=repaired_request,
            repaired_semantic=repaired_semantic,
            current_plan=current_plan,
            grounded_context=grounded_context,
            current_draft=current_draft,
            strategy=strategy,
            row_limit=row_limit,
        )
        if repaired_draft is not None:
            return repaired_draft, self._append_strategy_note(
                strategy, self.ROLE_SCOPE_PATCH_NOTE
            )

        repaired_draft = self._attempt_dependency_drift_patch(
            repaired_request=repaired_request,
            repaired_semantic=repaired_semantic,
            current_plan=current_plan,
            grounded_context=grounded_context,
            current_draft=current_draft,
            current_failure=current_failure,
            strategy=strategy,
            row_limit=row_limit,
        )
        if repaired_draft is not None:
            return repaired_draft, self._append_strategy_note(
                strategy, self.DEPENDENCY_DRIFT_PATCH_NOTE
            )

        return (
            self.sql_generator.generate(
                repaired_request,
                current_plan,
                grounded_context,
                repaired_semantic,
                row_limit,
            ),
            strategy,
        )

    def _attempt_role_scope_patch(
        self,
        *,
        repaired_request: StructuredQueryRequest,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        strategy: str,
        row_limit: int,
    ) -> SqlDraft | None:
        if not self.step_patch_service.should_attempt_role_scope_patch(
            [strategy], current_plan
        ):
            return None
        return self.step_patch_service.attempt_role_scope_patch(
            repaired_request,
            repaired_semantic,
            current_plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )

    def _attempt_dependency_drift_patch(
        self,
        *,
        repaired_request: StructuredQueryRequest,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        current_failure: ExecutionResult,
        strategy: str,
        row_limit: int,
    ) -> SqlDraft | None:
        if not self.step_patch_service.should_attempt_dependency_drift_patch(
            strategy,
            current_failure,
            current_plan,
        ):
            return None
        return self.step_patch_service.attempt_dependency_drift_patch(
            repaired_request,
            repaired_semantic,
            current_plan,
            grounded_context,
            current_draft,
            failure=current_failure,
            row_limit=row_limit,
        )

    @staticmethod
    def _append_strategy_note(strategy: str, note: str) -> str:
        if note in strategy:
            return strategy
        return f"{strategy}；{note}"
