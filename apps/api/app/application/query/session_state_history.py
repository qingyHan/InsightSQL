from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.db import QuerySessionModel, SessionStateTransitionModel


class SessionStateHistoryService:
    """Persists full session state transitions while keeping a bounded session-row tail."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def append_transition(
        self,
        db: Session,
        session: QuerySessionModel,
        event: dict[str, Any],
    ) -> None:
        occurred_at = self._coerce_datetime(event.get("timestamp"))
        db.add(
            SessionStateTransitionModel(
                tenant_id=session.tenant_id,
                session_id=session.id,
                session_version=session.version or 1,
                from_status=str(event.get("from_status") or ""),
                to_status=str(event.get("to_status") or ""),
                module=str(event.get("module") or ""),
                note=str(event.get("note") or ""),
                actor_user_id=str(event.get("actor_user_id") or "") or None,
                actor_role=str(event.get("actor_role") or "") or None,
                occurred_at=occurred_at,
                payload_json=event,
            )
        )

    def load_timeline(
        self,
        db: Session | None,
        session: QuerySessionModel,
    ) -> list[dict[str, Any]]:
        if db is None:
            return list(session.state_history_json or [])
        rows = (
            db.query(SessionStateTransitionModel)
            .filter(SessionStateTransitionModel.session_id == session.id)
            .order_by(
                SessionStateTransitionModel.session_version.asc(),
                SessionStateTransitionModel.occurred_at.asc(),
            )
            .all()
        )
        if rows:
            return [row.payload_json or {} for row in rows]
        return list(session.state_history_json or [])

    def load_timeline_map(
        self,
        db: Session,
        session_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        if not session_ids:
            return {}
        rows = (
            db.query(SessionStateTransitionModel)
            .filter(SessionStateTransitionModel.session_id.in_(session_ids))
            .order_by(
                SessionStateTransitionModel.session_id.asc(),
                SessionStateTransitionModel.session_version.asc(),
                SessionStateTransitionModel.occurred_at.asc(),
            )
            .all()
        )
        timeline_map: dict[str, list[dict[str, Any]]] = {
            session_id: [] for session_id in session_ids
        }
        for row in rows:
            timeline_map.setdefault(row.session_id, []).append(row.payload_json or {})
        return timeline_map

    def trim_embedded_history(
        self,
        history: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        limit = max(int(self.settings.session_state_history_embedded_tail_limit), 0)
        if limit <= 0:
            return []
        if len(history) <= limit:
            return history
        return history[-limit:]

    def _coerce_datetime(self, value: Any) -> datetime | None:
        if not isinstance(value, str) or not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
