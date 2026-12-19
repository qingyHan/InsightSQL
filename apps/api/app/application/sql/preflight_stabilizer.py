from __future__ import annotations

from typing import Any

from app.application.sql.attempt_payload import SQLRepairAttemptPayloadAssembler
from app.application.sql.baseline_preparer import SQLRepairBaselinePreparer
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairPreflightStabilizer:
    """Prepare pre-execution repair baselines and preflight repair attempts."""

    def __init__(
        self,
        *,
        baseline_preparer: SQLRepairBaselinePreparer,
        role_scope_repair_policy: SQLRoleScopeRepairPolicy,
        repair_artifact_service: SQLRepairArtifactService,
        attempt_payload_assembler: SQLRepairAttemptPayloadAssembler,
    ) -> None:
        self.baseline_preparer = baseline_preparer
        self.role_scope_repair_policy = role_scope_repair_policy
        self.repair_artifact_service = repair_artifact_service
        self.attempt_payload_assembler = attempt_payload_assembler

    def stabilize_before_approval(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> tuple[StructuredQueryRequest, QueryPlan, SqlDraft, list[dict[str, Any]]]:
        (
            repaired_request,
            repaired_plan,
            repaired_semantic,
            repaired_draft,
            normalized_strategies,
            final_draft_changed,
            final_plan_changed,
        ) = self.baseline_preparer.prepare(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )
        role_scope_alignment_diagnostics = (
            self.role_scope_repair_policy.build_role_scope_alignment_diagnostics(
                original_request=request,
                repaired_request=repaired_request,
                original_semantic=semantic,
                repaired_semantic=repaired_semantic,
                original_draft=current_draft,
                repaired_draft=repaired_draft,
                grounded_context=grounded_context,
            )
        )
        artifact_summary = self.repair_artifact_service.build_repair_artifact_summary(
            original_request=request,
            repaired_request=repaired_request,
            original_semantic=semantic,
            repaired_semantic=repaired_semantic,
            original_plan=plan,
            repaired_plan=repaired_plan,
            original_draft=current_draft,
            repaired_draft=repaired_draft,
            role_scope_alignment_diagnostics=role_scope_alignment_diagnostics,
        )
        if not normalized_strategies:
            return request, repaired_plan, current_draft, []

        strategy = "；".join(normalized_strategies)
        if not final_draft_changed and not final_plan_changed:
            return (
                request,
                repaired_plan,
                current_draft,
                [
                    self.attempt_payload_assembler.build_attempt_payload(
                        attempt_no=1,
                        strategy=strategy,
                        status="skipped",
                        trigger="preflight",
                        message="审批前静默校验识别到潜在问题，但重生成草案与当前版本一致。",
                        artifact_summary=artifact_summary,
                    )
                ],
            )

        return (
            repaired_request,
            repaired_plan,
            repaired_draft,
            [
                self.attempt_payload_assembler.build_attempt_payload(
                    attempt_no=1,
                    strategy=strategy,
                    status="succeeded",
                    trigger="preflight",
                    message="审批前静默校验已修正 SQL 草案中的表名、字段、关联路径或绑定链问题。",
                    draft=repaired_draft,
                    artifact_summary=artifact_summary,
                )
            ],
        )

    def align_execution_baseline(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> tuple[StructuredQueryRequest, QueryPlan, SemanticConfig, SqlDraft]:
        (
            repaired_request,
            repaired_plan,
            repaired_semantic,
            repaired_draft,
            _strategies,
            _draft_changed,
            _plan_changed,
        ) = self.baseline_preparer.prepare(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )
        return repaired_request, repaired_plan, repaired_semantic, repaired_draft
