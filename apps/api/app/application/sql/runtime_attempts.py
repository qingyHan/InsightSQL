from __future__ import annotations

from typing import Any

from app.application.sql.attempt_payload import SQLRepairAttemptPayloadAssembler
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairRuntimeAttemptRecorder:
    """Build runtime repair attempt payloads and their diagnostic artifacts."""

    def __init__(
        self,
        *,
        repair_artifact_service: SQLRepairArtifactService,
        role_scope_repair_policy: SQLRoleScopeRepairPolicy,
        attempt_payload_assembler: SQLRepairAttemptPayloadAssembler,
    ) -> None:
        self.repair_artifact_service = repair_artifact_service
        self.role_scope_repair_policy = role_scope_repair_policy
        self.attempt_payload_assembler = attempt_payload_assembler

    def build_same_state_skipped(
        self,
        *,
        attempt_no: int,
        strategy: str,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repository_recall: dict[str, Any],
        window_failure_context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return self.attempt_payload_assembler.build_attempt_payload(
            attempt_no=attempt_no,
            strategy=strategy,
            status="skipped",
            reason="修复后的结构化请求与语义状态没有产生新的可执行变化，停止重复重试",
            repository_recall=repository_recall,
            artifact_summary=self.repair_artifact_service.build_repair_artifact_summary(
                original_request=current_request,
                repaired_request=repaired_request,
                original_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                original_plan=current_plan,
                repaired_plan=current_plan,
                original_draft=current_draft,
                repaired_draft=None,
            ),
            window_failure_context=window_failure_context,
        )

    def build_duplicate_draft_skipped(
        self,
        *,
        attempt_no: int,
        strategy: str,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repaired_draft: SqlDraft,
        grounded_context: dict[str, Any],
        repository_recall: dict[str, Any],
        window_failure_context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return self.attempt_payload_assembler.build_attempt_payload(
            attempt_no=attempt_no,
            strategy=strategy,
            status="skipped",
            reason="生成出的 SQL 与已有草案一致，停止重复重试",
            repository_recall=repository_recall,
            artifact_summary=self._artifact_summary(
                current_request=current_request,
                repaired_request=repaired_request,
                current_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                current_plan=current_plan,
                current_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            ),
            window_failure_context=window_failure_context,
        )

    def build_empty_result_failed(
        self,
        *,
        attempt_no: int,
        strategy: str,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repaired_draft: SqlDraft,
        grounded_context: dict[str, Any],
        repository_recall: dict[str, Any],
        window_failure_context: dict[str, Any] | None,
        error_type: ExecutionErrorType | None,
    ) -> dict[str, Any]:
        return self.attempt_payload_assembler.build_attempt_payload(
            attempt_no=attempt_no,
            strategy=strategy,
            status="failed",
            error_type=error_type,
            message="SQL 已执行成功，但结果为空，继续尝试重规划",
            draft=repaired_draft,
            repository_recall=repository_recall,
            artifact_summary=self._artifact_summary(
                current_request=current_request,
                repaired_request=repaired_request,
                current_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                current_plan=current_plan,
                current_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            ),
            window_failure_context=window_failure_context,
        )

    def build_succeeded(
        self,
        *,
        attempt_no: int,
        strategy: str,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repaired_draft: SqlDraft,
        grounded_context: dict[str, Any],
        repository_recall: dict[str, Any],
        window_failure_context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return self.attempt_payload_assembler.build_attempt_payload(
            attempt_no=attempt_no,
            strategy=strategy,
            status="succeeded",
            message="自动修复后执行成功",
            draft=repaired_draft,
            repository_recall=repository_recall,
            artifact_summary=self._artifact_summary(
                current_request=current_request,
                repaired_request=repaired_request,
                current_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                current_plan=current_plan,
                current_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            ),
            window_failure_context=window_failure_context,
        )

    def build_execution_failed(
        self,
        *,
        attempt_no: int,
        strategy: str,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repaired_draft: SqlDraft,
        grounded_context: dict[str, Any],
        repository_recall: dict[str, Any],
        window_failure_context: dict[str, Any] | None,
        error_type: ExecutionErrorType | None,
        message: str | None,
    ) -> dict[str, Any]:
        return self.attempt_payload_assembler.build_attempt_payload(
            attempt_no=attempt_no,
            strategy=strategy,
            status="failed",
            error_type=error_type,
            message=message,
            draft=repaired_draft,
            repository_recall=repository_recall,
            artifact_summary=self._artifact_summary(
                current_request=current_request,
                repaired_request=repaired_request,
                current_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                current_plan=current_plan,
                current_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            ),
            window_failure_context=window_failure_context,
        )

    def _artifact_summary(
        self,
        *,
        current_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        current_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        current_plan: QueryPlan,
        current_draft: SqlDraft,
        repaired_draft: SqlDraft,
        grounded_context: dict[str, Any],
    ) -> dict[str, Any]:
        role_scope_alignment_diagnostics = (
            self.role_scope_repair_policy.build_role_scope_alignment_diagnostics(
                original_request=current_request,
                repaired_request=repaired_request,
                original_semantic=current_semantic,
                repaired_semantic=repaired_semantic,
                original_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            )
        )
        return self.repair_artifact_service.build_repair_artifact_summary(
            original_request=current_request,
            repaired_request=repaired_request,
            original_semantic=current_semantic,
            repaired_semantic=repaired_semantic,
            original_plan=current_plan,
            repaired_plan=current_plan,
            original_draft=current_draft,
            repaired_draft=repaired_draft,
            role_scope_alignment_diagnostics=role_scope_alignment_diagnostics,
        )
