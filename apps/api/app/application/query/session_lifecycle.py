from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session, object_session

from app.application.query.session_state_history import SessionStateHistoryService
from app.core.errors import NotFoundError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.infrastructure.events.query_event_broker import query_event_broker
from app.models.db import QuerySessionModel
from app.models.enums import ApprovalStatus, AuditEntityType, QuerySessionStatus, UserRole

if TYPE_CHECKING:
    from app.application.audit.service import AuditService


class SessionLifecycleService:
    """Owns session access control, optimistic locking, state transitions and
    approval-state mutations. It keeps lifecycle rules out of QueryService's
    orchestration code."""

    def __init__(
        self,
        audit_service: AuditService,
        state_history_service: SessionStateHistoryService,
    ) -> None:
        self.audit_service = audit_service
        self.state_history_service = state_history_service

    def get_session(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext | None = None,
        *,
        expected_version: int | None = None,
    ) -> QuerySessionModel:
        session = db.get(QuerySessionModel, session_id)
        if not session:
            raise NotFoundError("查询会话不存在")
        if actor is not None:
            self.ensure_session_access(session, actor)
        if expected_version is not None and (session.version or 1) != expected_version:
            from app.core.errors import ConflictError

            raise ConflictError(
                f"查询会话状态已被其他操作修改（期望版本 {expected_version}，当前版本 {session.version}）"
            )
        return session

    def ensure_session_access(self, session: QuerySessionModel, actor: RequestContext) -> None:
        if session.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该查询会话")
        if actor.user_role == UserRole.BUSINESS_USER and session.user_id != actor.user_id:
            raise PermissionDeniedError("当前业务用户无权访问该查询会话")

    def transition_state(
        self,
        session: QuerySessionModel,
        new_status: QuerySessionStatus,
        actor: RequestContext,
        *,
        module: str,
        note: str,
    ) -> None:
        current_status = session.status
        session.status = new_status.value
        session.version = (session.version or 1) + 1
        event = {
            "from_status": current_status,
            "to_status": new_status.value,
            "module": module,
            "note": note,
            "actor_user_id": actor.user_id,
            "actor_role": actor.user_role.value,
            "tenant_id": actor.tenant_id,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        db = object_session(session)
        if db is not None:
            self.state_history_service.append_transition(db, session, event)
        history = list(session.state_history_json or [])
        history.append(event)
        session.state_history_json = self.state_history_service.trim_embedded_history(history)
        query_event_broker.publish(
            session.id,
            {
                "event_type": "state_transition",
                "session_id": session.id,
                "timestamp": event["timestamp"],
                "payload": event,
            },
        )

    def mark_session_approved_for_execution(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        comment: str | None,
    ) -> None:
        session.approval_status = ApprovalStatus.APPROVED.value
        self.transition_state(
            session, QuerySessionStatus.EXECUTING, actor, module="execution", note="用户批准执行"
        )
        self.audit_service.append_session_event(session, actor, "approved", {"comment": comment})
        self.audit_service.record(
            db,
            actor,
            "query_session.approved",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"comment": comment or ""},
        )
        db.commit()
