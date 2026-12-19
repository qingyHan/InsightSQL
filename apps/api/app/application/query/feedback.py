from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.models.query_session_schemas import (
    QuerySessionFeedbackCreate,
    QuerySessionFeedbackRead,
)

if TYPE_CHECKING:
    from app.application.query.feedback_service import QueryFeedbackService


@dataclass(frozen=True)
class QueryFeedbackUseCases:
    feedback_service: QueryFeedbackService

    def list_feedback(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> list[QuerySessionFeedbackRead]:
        return self.feedback_service.list_feedback(db, session_id, actor=actor)

    def submit_feedback(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionFeedbackCreate,
        actor: RequestContext,
    ) -> QuerySessionFeedbackRead:
        return self.feedback_service.submit_feedback(db, session_id, payload, actor=actor)
