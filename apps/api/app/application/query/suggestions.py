from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.models.query_session_schemas import (
    QuerySuggestionRead,
)

if TYPE_CHECKING:
    from app.application.query.suggestion_service import QuerySuggestionService


@dataclass(frozen=True)
class QuerySuggestionUseCases:
    suggestion_service: QuerySuggestionService

    def build(
        self,
        db: Session,
        actor: RequestContext,
        *,
        datasource_id: str | None = None,
        keyword: str | None = None,
        limit: int = 8,
    ) -> QuerySuggestionRead:
        return self.suggestion_service.build(
            db, actor=actor, datasource_id=datasource_id, keyword=keyword, limit=limit
        )
