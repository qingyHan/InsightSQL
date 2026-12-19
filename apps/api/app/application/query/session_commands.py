from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.application.datasource.policy import requires_semantic_governance
from app.core.errors import DomainError
from app.core.request_context import RequestContext
from app.domain.query.approval_policy import ApprovalGuardPolicy
from app.models.db import QuerySessionModel
from app.models.enums import (
    ApprovalStatus,
    AuditEntityType,
    ExecutionErrorType,
    QuerySessionStatus,
    UserRole,
)
from app.models.query_session_schemas import (
    QuerySessionApprove,
    QuerySessionClarify,
    QuerySessionClose,
    QuerySessionCreate,
    QuerySessionFollowUpCreate,
    QuerySessionRead,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.datasource.service import DatasourceService
    from app.application.query.analysis_orchestrator import QueryAnalysisOrchestrator
    from app.application.query.execution_orchestrator import QueryExecutionOrchestrator
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.query.session_projection import SessionProjectionService
    from app.application.result.session_result_dataset import SessionResultDatasetService
    from app.application.semantic.service import SemanticService


@dataclass
class QuerySessionCommandService:
    datasource_service: DatasourceService
    semantic_service: SemanticService
    lifecycle_service: SessionLifecycleService
    projection_service: SessionProjectionService
    audit_service: AuditService
    analysis_orchestrator: QueryAnalysisOrchestrator
    execution_orchestrator: QueryExecutionOrchestrator
    session_result_dataset_service: SessionResultDatasetService
    approval_guard_policy: ApprovalGuardPolicy = field(default_factory=ApprovalGuardPolicy)

    def _ensure_session_datasource_is_queryable(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
    ) -> None:
        datasource = self.datasource_service.get(db, session.datasource_id, actor=actor)
        if not requires_semantic_governance(datasource):
            raise DomainError(
                "当前会话的数据源已调整为原始输入源，不能继续分析或执行；请选择问数数据源重新提问"
            )

    async def create_session(
        self, db: Session, payload: QuerySessionCreate, actor: RequestContext
    ) -> QuerySessionRead:
        datasource = self.datasource_service.get(db, payload.datasource_id, actor=actor)
        if not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能直接创建问数会话；请选择问数数据源"
            )
        snapshot = self.datasource_service.latest_snapshot(db, payload.datasource_id, actor=actor)
        semantic = self.semantic_service.get_config(db, payload.datasource_id, actor=actor)
        resolved_user_id = (
            actor.user_id
            if actor.user_role == UserRole.BUSINESS_USER
            else (payload.user_id or actor.user_id)
        )
        resolved_user_role = (
            actor.user_role.value
            if actor.user_role == UserRole.BUSINESS_USER
            else (payload.user_role or actor.user_role.value)
        )
        session = QuerySessionModel(
            tenant_id=actor.tenant_id,
            parent_session_id=None,
            user_id=resolved_user_id,
            user_role=resolved_user_role,
            datasource_id=payload.datasource_id,
            raw_question=payload.question,
            status=QuerySessionStatus.CREATED.value,
            approval_status=ApprovalStatus.PENDING.value,
            follow_up_context_json={},
            repair_attempts_json=[],
            state_history_json=[],
            audit_log_json=[],
        )
        db.add(session)
        db.flush()
        self.audit_service.append_session_event(
            session, actor, "created", {"question": payload.question}
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.created",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"question": payload.question},
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.UNDERSTANDING,
            actor,
            module="understanding",
            note="启动问题理解",
        )
        db.commit()
        db.refresh(session)

        await self.analysis_orchestrator.run_analysis(
            db,
            session,
            semantic,
            snapshot.snapshot_json,
            actor=actor,
        )
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    async def create_follow_up_session(
        self,
        db: Session,
        parent_session_id: str,
        payload: QuerySessionFollowUpCreate,
        actor: RequestContext,
    ) -> QuerySessionRead:
        parent = self.lifecycle_service.get_session(db, parent_session_id, actor=actor)
        datasource = self.datasource_service.get(db, parent.datasource_id, actor=actor)
        if not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能创建追问会话；请选择问数数据源"
            )
        snapshot = self.datasource_service.latest_snapshot(db, parent.datasource_id, actor=actor)
        semantic = self.semantic_service.get_config(db, parent.datasource_id, actor=actor)
        parent_request = self.projection_service.coerce_request(
            parent.structured_request_json or {}
        )
        follow_up_context = {
            "inherit_time_range": payload.inherit_time_range,
            "focus_dimension": payload.focus_dimension,
            "focus_value": payload.focus_value,
            "target_dimension": payload.target_dimension,
            "source_session_id": parent.id,
        }
        session = QuerySessionModel(
            tenant_id=actor.tenant_id,
            parent_session_id=parent.id,
            user_id=actor.user_id,
            user_role=actor.user_role.value,
            datasource_id=parent.datasource_id,
            raw_question=payload.question,
            status=QuerySessionStatus.CREATED.value,
            approval_status=ApprovalStatus.PENDING.value,
            follow_up_context_json=follow_up_context,
            repair_attempts_json=[],
            state_history_json=[],
            audit_log_json=[],
        )
        db.add(session)
        db.flush()
        self.audit_service.append_session_event(
            session,
            actor,
            "follow_up_created",
            {"parent_session_id": parent.id, "question": payload.question},
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.follow_up_created",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"parent_session_id": parent.id, "question": payload.question},
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.UNDERSTANDING,
            actor,
            module="understanding",
            note="启动追问理解",
        )
        db.commit()
        db.refresh(session)

        await self.analysis_orchestrator.run_analysis(
            db,
            session,
            semantic,
            snapshot.snapshot_json,
            actor=actor,
            parent_request=parent_request,
            follow_up_context=follow_up_context,
        )
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    async def resume_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        if (
            session.status == QuerySessionStatus.FAILED.value
            and session.approval_status == ApprovalStatus.APPROVED.value
        ):
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.APPROVAL_PENDING,
                actor,
                module="resume",
                note="恢复失败会话并重新执行",
            )
            db.commit()
            return await self.approve_session(
                db, session.id, QuerySessionApprove(approved=True), actor
            )
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    async def clarify_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionClarify,
        actor: RequestContext,
    ) -> QuerySessionRead:
        session = self.lifecycle_service.get_session(
            db,
            session_id,
            actor=actor,
            expected_version=payload.expected_version,
        )
        if session.status != QuerySessionStatus.CLARIFY_PENDING.value:
            raise DomainError("当前会话不处于待澄清状态")

        self._ensure_session_datasource_is_queryable(db, session, actor)
        snapshot = self.datasource_service.latest_snapshot(db, session.datasource_id, actor=actor)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        parent_request = None
        if session.parent_session_id:
            parent = self.lifecycle_service.get_session(db, session.parent_session_id, actor=actor)
            parent_request = self.projection_service.coerce_request(
                parent.structured_request_json or {}
            )
        session.clarification_answers = {**session.clarification_answers, **payload.answers}
        self.audit_service.append_session_event(session, actor, "clarified", payload.answers)
        self.audit_service.record(
            db,
            actor,
            "query_session.clarified",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"answer_keys": list(payload.answers.keys())},
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.UNDERSTANDING,
            actor,
            module="understanding",
            note="收到澄清答案后重新分析",
        )
        await self.analysis_orchestrator.run_analysis(
            db,
            session,
            semantic,
            snapshot.snapshot_json,
            actor=actor,
            overrides=payload.answers,
            parent_request=parent_request,
            follow_up_context=session.follow_up_context_json or {},
        )
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    async def approve_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> QuerySessionRead:
        session, semantic = self._load_approvable_session(db, session_id, payload, actor)
        if not payload.approved:
            session.approval_status = ApprovalStatus.REJECTED.value
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.CANCELLED,
                actor,
                module="approval",
                note="用户驳回执行",
            )
            self.audit_service.append_session_event(
                session, actor, "rejected", {"comment": payload.comment}
            )
            self.audit_service.record(
                db,
                actor,
                "query_session.rejected",
                AuditEntityType.QUERY_SESSION,
                session.id,
                datasource_id=session.datasource_id,
                detail={"comment": payload.comment or ""},
            )
            db.commit()
            return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

        self.lifecycle_service.mark_session_approved_for_execution(
            db, session, actor, payload.comment
        )
        await self.execution_orchestrator.execute_prepared_session(db, session, actor)
        db.commit()
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    def prepare_async_approval(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> QuerySessionRead:
        if not payload.approved:
            raise DomainError("异步审批接口仅用于批准执行")
        session, semantic = self._load_approvable_session(db, session_id, payload, actor)
        self.lifecycle_service.mark_session_approved_for_execution(
            db, session, actor, payload.comment
        )
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    async def execute_prepared_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        self._ensure_session_datasource_is_queryable(db, session, actor)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        await self.execution_orchestrator.execute_prepared_session(db, session, actor)
        db.commit()
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    def close_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionClose,
        actor: RequestContext,
    ) -> QuerySessionRead:
        session = self.lifecycle_service.get_session(
            db,
            session_id,
            actor=actor,
            expected_version=payload.expected_version,
        )
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        if session.status not in {
            QuerySessionStatus.CLARIFY_PENDING.value,
            QuerySessionStatus.CREATED.value,
            QuerySessionStatus.UNDERSTANDING.value,
            QuerySessionStatus.PLANNED.value,
        }:
            raise DomainError("当前会话状态不支持关闭")

        session.approval_status = ApprovalStatus.REJECTED.value
        close_note = payload.comment or "用户关闭当前会话"
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.CANCELLED,
            actor,
            module="session_close",
            note=close_note,
        )
        self.audit_service.append_session_event(
            session,
            actor,
            "closed",
            {"comment": payload.comment or ""},
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.closed",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"comment": payload.comment or ""},
        )
        db.commit()
        db.refresh(session)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    def mark_async_execution_unhandled_failure(
        self,
        db: Session,
        session_id: str,
        *,
        actor: RequestContext,
        exc: Exception,
    ) -> None:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        error_message = str(exc).strip() or repr(exc)
        session.execution_result_json = self.session_result_dataset_service.store_execution_result(
            db,
            session,
            self.projection_service.coerce_execution_result(
                {
                    **(session.execution_result_json or {}),
                    "status": "error",
                    "error_type": ExecutionErrorType.UNKNOWN.value,
                    "message": f"异步执行发生未捕获异常：{error_message}",
                }
            ),
        )
        if session.status != QuerySessionStatus.FAILED.value:
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.FAILED,
                actor,
                module="execution",
                note="异步执行发生未捕获异常",
            )
        self.audit_service.append_session_event(
            session,
            actor,
            "execution_async_unhandled_failure",
            {"error_type": ExecutionErrorType.UNKNOWN.value, "message": error_message},
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.execution_async_unhandled_failure",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"error_type": ExecutionErrorType.UNKNOWN.value, "message": error_message},
        )
        db.commit()

    def approval_guard_blockers(self, session: QuerySessionModel) -> list[dict[str, str]]:
        return self.approval_guard_policy.approval_guard_blockers(session.query_plan_json or {})

    def ensure_approval_guards_allow_execution(self, session: QuerySessionModel) -> None:
        self.approval_guard_policy.ensure_allows_execution(session.query_plan_json or {})

    def _load_approvable_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> tuple[QuerySessionModel, SemanticConfig]:
        session = self.lifecycle_service.get_session(
            db,
            session_id,
            actor=actor,
            expected_version=payload.expected_version,
        )
        self._ensure_session_datasource_is_queryable(db, session, actor)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        if session.status not in {
            QuerySessionStatus.APPROVAL_PENDING.value,
            QuerySessionStatus.SQL_DRAFT_READY.value,
        }:
            raise DomainError("当前会话不可执行审批")
        self.ensure_approval_guards_allow_execution(session)
        return session, semantic
