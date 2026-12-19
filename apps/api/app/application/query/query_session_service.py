from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.application.query.feedback_service import QueryFeedbackService
from app.application.query.session_briefing import SessionBriefingService
from app.application.query.session_lifecycle import SessionLifecycleService
from app.application.query.session_projection import SessionProjectionService
from app.core.request_context import RequestContext
from app.models.db import QuerySessionModel
from app.models.enums import AuditEntityType, QuerySessionStatus, UserRole
from app.models.query_session_schemas import (
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
    QuerySessionSummaryRead,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.semantic.service import SemanticService


class QuerySessionService:
    """Read-oriented session access, summaries and export payload assembly."""

    def __init__(
        self,
        *,
        semantic_service: SemanticService,
        lifecycle_service: SessionLifecycleService,
        projection_service: SessionProjectionService,
        briefing_service: SessionBriefingService,
        feedback_service: QueryFeedbackService,
        audit_service: AuditService,
    ) -> None:
        self.semantic_service = semantic_service
        self.lifecycle_service = lifecycle_service
        self.projection_service = projection_service
        self.briefing_service = briefing_service
        self.feedback_service = feedback_service
        self.audit_service = audit_service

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
        limit = min(limit, 500)
        query = db.query(QuerySessionModel).filter(QuerySessionModel.tenant_id == actor.tenant_id)
        if actor.user_role == UserRole.BUSINESS_USER:
            query = query.filter(QuerySessionModel.user_id == actor.user_id)
        if datasource_id:
            query = query.filter(QuerySessionModel.datasource_id == datasource_id)
        if status:
            query = query.filter(QuerySessionModel.status == status)
        elif not include_archived:
            # 默认过滤 ARCHIVED 软删除会话；显式传 status="archived" 或
            # include_archived=True 可访问回收站（管理面板用例）。
            query = query.filter(QuerySessionModel.status != QuerySessionStatus.ARCHIVED.value)
        if keyword:
            search_text = f"%{keyword.strip()}%"
            query = query.filter(
                QuerySessionModel.raw_question.ilike(search_text)
                | QuerySessionModel.understanding_summary.ilike(search_text)
            )

        sessions = (
            query.order_by(QuerySessionModel.created_at.desc()).offset(offset).limit(limit).all()
        )
        return [QuerySessionSummaryRead.model_validate(session) for session in sessions]

    def get_session(self, db: Session, session_id: str, actor: RequestContext) -> QuerySessionRead:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    def archive_session(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionRead:
        """查询会话软删除：状态置 ``QuerySessionStatus.ARCHIVED``。

        软删使用状态标记而非物理删除，保留 raw_question、understanding_summary
        和阶段轨迹供 GDPR 数据访问请求与审计回溯。``lifecycle_service.get_session``
        会执行 actor + tenant + business_user 隔离校验：tenant 不匹配返回 403，
        business_user 试图删别人的会话也返回 403。重复调用幂等。
        """
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        if session.status == QuerySessionStatus.ARCHIVED.value:
            # 幂等：已 ARCHIVED 不再写入审计行
            semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
            return self.projection_service.serialize(
                session, db=db, actor=actor, semantic=semantic
            )

        previous_status = session.status
        session.status = QuerySessionStatus.ARCHIVED.value
        session.version = (session.version or 1) + 1
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "query_session.archived",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"previous_status": previous_status},
        )
        db.commit()
        db.refresh(session)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        return self.projection_service.serialize(session, db=db, actor=actor, semantic=semantic)

    def export_evidence_pack(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionEvidencePackRead:
        session_model = self.lifecycle_service.get_session(db, session_id, actor=actor)
        semantic = self.semantic_service.get_config(db, session_model.datasource_id, actor=actor)
        session = self.projection_service.serialize(
            session_model, db=db, actor=actor, semantic=semantic
        )
        feedback_entries = self.feedback_service.list_feedback_for_session(db, session_model)
        return self.briefing_service.export_evidence_pack(session, feedback_entries)

    def get_session_briefing(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionBriefingRead:
        session_model = self.lifecycle_service.get_session(db, session_id, actor=actor)
        semantic = self.semantic_service.get_config(db, session_model.datasource_id, actor=actor)
        session = self.projection_service.serialize(
            session_model, db=db, actor=actor, semantic=semantic
        )
        feedback_entries = self.feedback_service.list_feedback_for_session(db, session_model)
        return self.briefing_service.get_session_briefing(session, feedback_entries)

    def get_session_handoff(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> QuerySessionHandoffRead:
        evidence_pack = self.export_evidence_pack(db, session_id, actor=actor)
        briefing = self.get_session_briefing(db, session_id, actor=actor)
        return self.briefing_service.get_session_handoff(evidence_pack, briefing)
