from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session, object_session

from app.core.config import Settings, get_settings
from app.core.logging_config import current_request_id
from app.core.request_context import RequestContext
from app.models.audit_schemas import (
    AuditLogRead,
)
from app.models.db import AuditLogModel, QuerySessionModel
from app.models.enums import AuditEntityType, UserRole
from app.utils.serializers import to_jsonable


class AuditService:
    session_trace_prefix = "session_trace."

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def record(
        self,
        db: Session,
        actor: RequestContext,
        action: str,
        entity_type: AuditEntityType,
        entity_id: str,
        *,
        datasource_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> AuditLogModel:
        log = AuditLogModel(
            tenant_id=actor.tenant_id,
            datasource_id=datasource_id,
            actor_user_id=actor.user_id,
            actor_role=actor.user_role.value,
            action=action,
            entity_type=entity_type.value,
            entity_id=entity_id,
            detail_json=to_jsonable(detail or {}),
            # 从请求上下文提取 request_id，让审计行与结构化日志 / Prometheus
            # metrics 通过 X-Request-Id 全链路串联。未绑定 ContextVar 时写 NULL。
            request_id=current_request_id(),
        )
        db.add(log)
        db.flush()
        return log

    def append_session_event(
        self,
        session: QuerySessionModel,
        actor: RequestContext,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event = {
            "action": action,
            "actor_user_id": actor.user_id,
            "actor_role": actor.user_role.value,
            "tenant_id": actor.tenant_id,
            "payload": to_jsonable(payload or {}),
            "timestamp": datetime.now(UTC).isoformat(),
        }
        db = object_session(session)
        if db is not None:
            db.add(
                AuditLogModel(
                    tenant_id=session.tenant_id,
                    datasource_id=session.datasource_id,
                    actor_user_id=actor.user_id,
                    actor_role=actor.user_role.value,
                    action=f"{self.session_trace_prefix}{action}",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=session.id,
                    detail_json=event,
                    request_id=current_request_id(),  # 与结构化日志 / metrics 串联
                )
            )
        session.audit_log_json = self._trim_embedded_session_events(
            [*(session.audit_log_json or []), event]
        )
        return event

    def list_logs(
        self,
        db: Session,
        *,
        actor: RequestContext | None = None,
        datasource_id: str | None = None,
        entity_type: AuditEntityType | None = None,
        actor_role: str | None = None,
        limit: int = 200,
    ) -> list[AuditLogRead]:
        query = db.query(AuditLogModel)
        if actor is not None:
            query = query.filter(AuditLogModel.tenant_id == actor.tenant_id)
        if datasource_id:
            query = query.filter(AuditLogModel.datasource_id == datasource_id)
        if entity_type:
            query = query.filter(AuditLogModel.entity_type == entity_type.value)
        if actor_role:
            query = query.filter(AuditLogModel.actor_role == actor_role)
        logs = query.order_by(AuditLogModel.created_at.desc()).limit(limit).all()
        return [self.serialize(log) for log in logs]

    def serialize(self, log: AuditLogModel) -> AuditLogRead:
        return AuditLogRead(
            id=log.id,
            tenant_id=log.tenant_id,
            datasource_id=log.datasource_id,
            actor_user_id=log.actor_user_id,
            actor_role=UserRole(log.actor_role),
            action=log.action,
            entity_type=AuditEntityType(log.entity_type),
            entity_id=log.entity_id,
            detail=log.detail_json or {},
            created_at=log.created_at,
        )

    def load_session_events(
        self,
        db: Session | None,
        session: QuerySessionModel,
    ) -> list[dict[str, Any]]:
        if db is None:
            return list(session.audit_log_json or [])
        rows = (
            db.query(AuditLogModel)
            .filter(AuditLogModel.entity_type == AuditEntityType.QUERY_SESSION.value)
            .filter(AuditLogModel.entity_id == session.id)
            .filter(AuditLogModel.action.like(f"{self.session_trace_prefix}%"))
            .order_by(AuditLogModel.created_at.asc())
            .all()
        )
        if rows:
            return [self._normalize_session_trace_row(row) for row in rows]
        return list(session.audit_log_json or [])

    def load_session_event_map(
        self,
        db: Session,
        session_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        if not session_ids:
            return {}
        rows = (
            db.query(AuditLogModel)
            .filter(AuditLogModel.entity_type == AuditEntityType.QUERY_SESSION.value)
            .filter(AuditLogModel.entity_id.in_(session_ids))
            .filter(AuditLogModel.action.like(f"{self.session_trace_prefix}%"))
            .order_by(AuditLogModel.entity_id.asc(), AuditLogModel.created_at.asc())
            .all()
        )
        event_map: dict[str, list[dict[str, Any]]] = {session_id: [] for session_id in session_ids}
        for row in rows:
            event_map.setdefault(row.entity_id, []).append(self._normalize_session_trace_row(row))
        return event_map

    def latest_session_payload(
        self,
        db: Session | None,
        session: QuerySessionModel,
        action: str,
    ) -> dict[str, Any] | None:
        for event in reversed(self.load_session_events(db, session)):
            payload = event.get("payload")
            if event.get("action") == action and isinstance(payload, dict):
                return payload
        return None

    def backfill_session_events(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        limit: int | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        query = db.query(QuerySessionModel).order_by(QuerySessionModel.updated_at.desc())
        if tenant_id:
            query = query.filter(QuerySessionModel.tenant_id == tenant_id)
        sessions = query.limit(limit or 200).all()

        scanned = 0
        eligible = 0
        backfilled = 0
        skipped = 0
        items: list[dict[str, Any]] = []

        for session in sessions:
            scanned += 1
            events = [item for item in (session.audit_log_json or []) if isinstance(item, dict)]
            if not events:
                skipped += 1
                continue
            eligible += 1
            existing_count = (
                db.query(AuditLogModel)
                .filter(AuditLogModel.entity_type == AuditEntityType.QUERY_SESSION.value)
                .filter(AuditLogModel.entity_id == session.id)
                .filter(AuditLogModel.action.like(f"{self.session_trace_prefix}%"))
                .count()
            )
            if existing_count > 0:
                skipped += 1
                items.append({"session_id": session.id, "status": "already_backfilled"})
                continue
            for event in events:
                action = str(event.get("action") or "").strip()
                if not action:
                    continue
                db.add(
                    AuditLogModel(
                        tenant_id=session.tenant_id,
                        datasource_id=session.datasource_id,
                        actor_user_id=str(event.get("actor_user_id") or session.user_id),
                        actor_role=str(event.get("actor_role") or session.user_role),
                        action=f"{self.session_trace_prefix}{action}",
                        entity_type=AuditEntityType.QUERY_SESSION.value,
                        entity_id=session.id,
                        detail_json=event,
                    )
                )
            backfilled += 1
            items.append(
                {"session_id": session.id, "status": "backfilled", "event_count": len(events)}
            )

        if commit and backfilled:
            db.commit()

        return {
            "summary": {
                "scanned_session_count": scanned,
                "eligible_session_count": eligible,
                "backfilled_session_count": backfilled,
                "skipped_session_count": skipped,
            },
            "items": items,
        }

    def _normalize_session_trace_row(self, row: AuditLogModel) -> dict[str, Any]:
        detail = row.detail_json if isinstance(row.detail_json, dict) else {}
        action = row.action
        if action.startswith(self.session_trace_prefix):
            action = action[len(self.session_trace_prefix) :]
        payload = detail.get("payload", {})
        timestamp = detail.get("timestamp")
        actor_user_id = detail.get("actor_user_id", row.actor_user_id)
        actor_role = detail.get("actor_role", row.actor_role)
        tenant_id = detail.get("tenant_id", row.tenant_id)
        return {
            "action": action,
            "actor_user_id": actor_user_id,
            "actor_role": actor_role,
            "tenant_id": tenant_id,
            "payload": payload if isinstance(payload, dict) else {},
            "timestamp": timestamp or (row.created_at.isoformat() if row.created_at else None),
        }

    def _trim_embedded_session_events(
        self,
        events: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        limit = max(int(self.settings.session_audit_log_embedded_tail_limit), 0)
        if limit <= 0:
            return []
        if len(events) <= limit:
            return events
        return events[-limit:]
