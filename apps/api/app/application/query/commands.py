from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.application.query.session_commands import QuerySessionCommandService
from app.core.request_context import RequestContext
from app.models.query_session_schemas import (
    QuerySessionApprove,
    QuerySessionClarify,
    QuerySessionClose,
    QuerySessionCreate,
    QuerySessionFollowUpCreate,
    QuerySessionRead,
)


@dataclass(frozen=True)
class QueryCommandUseCases:
    command_service: QuerySessionCommandService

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

    def close_session(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionClose,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return self.command_service.close_session(db, session_id, payload, actor)

    def prepare_async_approval(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionApprove,
        actor: RequestContext,
    ) -> QuerySessionRead:
        return self.command_service.prepare_async_approval(db, session_id, payload, actor)

    async def execute_prepared_session(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionRead:
        return await self.command_service.execute_prepared_session(db, session_id, actor)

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
