from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from sqlalchemy.orm import Session, object_session

from app.application.query.components import QueryServiceComponents
from app.core.request_context import RequestContext
from app.domain.query.approval_policy import ApprovalGuardPolicy
from app.models.db import QuerySessionModel
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.query_session_schemas import (
    QuerySessionApprove,
    QuerySessionBriefingRead,
    QuerySessionClarify,
    QuerySessionClose,
    QuerySessionCreate,
    QuerySessionEvidencePackRead,
    QuerySessionFeedbackCreate,
    QuerySessionFeedbackRead,
    QuerySessionFollowUpCreate,
    QuerySessionHandoffRead,
    QuerySessionRead,
    QuerySessionSummaryRead,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.execution.service import ExecutionService
    from app.application.insight.service import InsightService
    from app.application.planning.service import PlanningService
    from app.application.query.session_diagnostics import SessionDiagnosticsService
    from app.application.query.session_projection import SessionProjectionService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.query.session_state_history import SessionStateHistoryService
    from app.application.result.visualization_preference import VisualizationPreferenceService
    from app.application.semantic.service import SemanticService
    from app.application.sql.correction_repository import CorrectionRepositoryService
    from app.application.sql.generator_service import SQLGeneratorService
    from app.application.sql.repair_service import SQLRepairService
    from app.application.understanding.service import UnderstandingService
    from app.core.config import Settings


class QueryService:
    approval_guard_policy = ApprovalGuardPolicy()

    # ── Security guards: MUST hard-block execution ──────────────────────
    APPROVAL_HARD_BLOCK_GUARD_CODES = ApprovalGuardPolicy.HARD_BLOCK_GUARD_CODES

    # ── Compiler contract drift: review-required warnings, NOT hard blocks ─
    # These detect structural drift between the logical plan and compiled SQL.
    # They are correctness signals, not security violations.  Downgraded from
    # hard-block so sessions are no longer permanently stuck at approval_pending.
    APPROVAL_REVIEW_REQUIRED_GUARD_CODES = ApprovalGuardPolicy.REVIEW_REQUIRED_GUARD_CODES

    def __init__(self, components: QueryServiceComponents | None = None) -> None:
        if components is None:
            from app.application.query.composition import build_query_service_components

            components = build_query_service_components()
        self._support = components.support
        self.command_service = components.command_service
        self.execution_orchestrator = components.execution_orchestrator
        self.analysis_orchestrator = components.analysis_orchestrator
        self.feedback_service = components.feedback_service
        self.session_service = components.session_service
        self.runtime_recovery_service = components.runtime_recovery_service

    @property
    def audit_service(self) -> AuditService:
        return self._support.audit_service

    @property
    def diagnostics_service(self) -> SessionDiagnosticsService:
        return self._support.diagnostics_service

    @property
    def repair_attempt_service(self) -> SessionRepairAttemptService:
        return self._support.repair_attempt_service

    @property
    def state_history_service(self) -> SessionStateHistoryService:
        return self._support.state_history_service

    @property
    def projection_service(self) -> SessionProjectionService:
        return self._support.projection_service

    @property
    def settings(self) -> Settings:
        return self._support.settings

    @property
    def semantic_service(self) -> SemanticService:
        return self._support.semantic_service

    @property
    def repair_service(self) -> SQLRepairService:
        return self._support.repair_service

    @property
    def correction_repository_service(self) -> CorrectionRepositoryService:
        return self._support.correction_repository_service

    @property
    def planning_service(self) -> PlanningService:
        return self._support.planning_service

    @property
    def sql_generator_service(self) -> SQLGeneratorService:
        return self._support.sql_generator_service

    @property
    def execution_service(self) -> ExecutionService:
        return self._support.execution_service

    @property
    def understanding_service(self) -> UnderstandingService:
        return self._support.understanding_service

    @property
    def insight_service(self) -> InsightService:
        return self._support.insight_service

    @property
    def visualization_preference_service(self) -> VisualizationPreferenceService:
        return self._support.visualization_preference_service

    async def create_session(
        self, db: Session, payload: QuerySessionCreate, actor: RequestContext
    ) -> QuerySessionRead:
        return await self.command_service.create_session(db, payload, actor)

    async def create_follow_up_session(
        self,
        db: Session,
        parent_session_id: str,
        payload: QuerySessionFollowUpCreate,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return await self.command_service.create_follow_up_session(
            db, parent_session_id, payload, actor
        )

    async def resume_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        return await self.command_service.resume_session(db, session_id, actor)

    async def clarify_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionClarify,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return await self.command_service.clarify_session(db, session_id, payload, actor)

    async def approve_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return await self.command_service.approve_session(db, session_id, payload, actor)

    def prepare_async_approval(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return self.command_service.prepare_async_approval(db, session_id, payload, actor)

    def _approval_guard_blockers(self, session: QuerySessionModel) -> list[dict[str, str]]:
        command_service = self.__dict__.get("command_service")
        if command_service is not None:
            return cast(
                "list[dict[str, str]]",
                command_service.approval_guard_blockers(session),
            )
        return self.approval_guard_policy.approval_guard_blockers(session.query_plan_json or {})

    def _ensure_approval_guards_allow_execution(self, session: QuerySessionModel) -> None:
        command_service = self.__dict__.get("command_service")
        if command_service is not None:
            command_service.ensure_approval_guards_allow_execution(session)
            return
        self.approval_guard_policy.ensure_allows_execution(session.query_plan_json or {})

    async def execute_prepared_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        return await self.command_service.execute_prepared_session(db, session_id, actor)

    def close_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionClose,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return self.command_service.close_session(db, session_id, payload, actor)

    def mark_async_execution_unhandled_failure(
        self,
        db: Session,
        session_id: str,
        *,
        actor: RequestContext,
        exc: Exception,
    ) -> None:
        self.command_service.mark_async_execution_unhandled_failure(
            db, session_id, actor=actor, exc=exc
        )

    def list_sessions(
        self,
        db: Session,
        actor: RequestContext,
        *,
        keyword: str | None = None,
        datasource_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
        include_archived: bool = False,
    ) -> list[QuerySessionSummaryRead]:
        # 分页上限保护：limit 在 session_service 内 clamp 到 ≤500。
        return self.session_service.list_sessions(
            db,
            actor,
            keyword=keyword,
            datasource_id=datasource_id,
            status=status,
            limit=limit,
            offset=offset,
            include_archived=include_archived,
        )

    def get_session(self, db: Session, session_id: str, actor: RequestContext) -> QuerySessionRead:
        return self.session_service.get_session(db, session_id, actor)

    def archive_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        """查询会话软删除（GDPR 数据留存最小化），转交 ``QuerySessionService.archive_session``。"""
        return self.session_service.archive_session(db, session_id, actor)

    def export_evidence_pack(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionEvidencePackRead:
        return self.session_service.export_evidence_pack(db, session_id, actor)

    def get_session_briefing(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionBriefingRead:
        return self.session_service.get_session_briefing(db, session_id, actor)

    def get_session_handoff(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionHandoffRead:
        return self.session_service.get_session_handoff(db, session_id, actor)

    def list_feedback(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> list[QuerySessionFeedbackRead]:
        return self.feedback_service.list_feedback(db, session_id, actor)

    def submit_feedback(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionFeedbackCreate,
        actor: RequestContext,
    ) -> QuerySessionFeedbackRead:
        return self.feedback_service.submit_feedback(db, session_id, payload, actor)

    def _build_feedback_trace(self, session: QuerySessionModel) -> dict[str, Any]:
        db = object_session(session)
        if db is None:
            raise RuntimeError("反馈链路追踪要求 QuerySessionModel 已绑定数据库会话。")
        return self.feedback_service.build_feedback_trace(db, session)

    def collect_async_failure_state_drift(
        self,
        db: Session,
        *,
        session_ids: list[str] | None = None,
        tenant_id: str | None = None,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.runtime_recovery_service.collect_async_failure_state_drift(
            db,
            session_ids=session_ids,
            tenant_id=tenant_id,
            user_id=user_id,
        )

    def reconcile_async_failure_state_drift(
        self,
        db: Session,
        *,
        actor: RequestContext,
        session_ids: list[str] | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        return self.runtime_recovery_service.reconcile_async_failure_state_drift(
            db,
            actor=actor,
            session_ids=session_ids,
            dry_run=dry_run,
        )

    async def _run_analysis(
        self,
        db: Session,
        session: QuerySessionModel,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        actor: RequestContext,
        overrides: dict[str, str] | None = None,
        parent_request: StructuredQueryRequest | None = None,
        follow_up_context: dict[str, Any] | None = None,
    ) -> None:
        await self.analysis_orchestrator.run_analysis(
            db,
            session,
            semantic,
            snapshot,
            actor=actor,
            overrides=overrides,
            parent_request=parent_request,
            follow_up_context=follow_up_context,
        )

    def _append_repair_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self.analysis_orchestrator.append_repair_attempts(db, session, attempts)
