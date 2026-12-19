from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.models.query_session_schemas import (
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
    QuerySessionSummaryRead,
)

if TYPE_CHECKING:
    from app.application.query.query_session_service import QuerySessionService


@dataclass(frozen=True)
class QueryReadUseCases:
    session_service: QuerySessionService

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
        return self.session_service.get_session(db, session_id, actor=actor)

    def archive_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        return self.session_service.archive_session(db, session_id, actor=actor)

    def get_session_briefing(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionBriefingRead:
        return self.session_service.get_session_briefing(db, session_id, actor=actor)

    def get_session_handoff(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionHandoffRead:
        return self.session_service.get_session_handoff(db, session_id, actor=actor)

    def export_evidence_pack(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionEvidencePackRead:
        return self.session_service.export_evidence_pack(db, session_id, actor=actor)
