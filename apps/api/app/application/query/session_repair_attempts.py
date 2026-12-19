from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.db import QuerySessionModel, SessionRepairAttemptModel


class SessionRepairAttemptService:
    """Persists full repair attempts while keeping a bounded session-row tail."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def append_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not attempts:
            return self.load_attempts(db, session)
        next_index = self.count_attempts(db, session.id) + 1
        for offset, attempt in enumerate(attempts):
            db.add(
                SessionRepairAttemptModel(
                    tenant_id=session.tenant_id,
                    session_id=session.id,
                    attempt_index=next_index + offset,
                    trigger=self._coerce_str(attempt.get("trigger")),
                    status=self._coerce_str(attempt.get("status")),
                    error_type=self._coerce_str(attempt.get("error_type")),
                    strategy_text=self._coerce_str(attempt.get("strategy")),
                    occurred_at=self._coerce_datetime(attempt.get("timestamp")),
                    payload_json=attempt,
                )
            )
        merged_attempts = [*(session.repair_attempts_json or []), *attempts]
        session.repair_attempts_json = self.trim_embedded_attempts(merged_attempts)
        return merged_attempts

    def load_attempts(
        self,
        db: Session | None,
        session: QuerySessionModel,
    ) -> list[dict[str, Any]]:
        if db is None:
            return list(session.repair_attempts_json or [])
        rows = (
            db.query(SessionRepairAttemptModel)
            .filter(SessionRepairAttemptModel.session_id == session.id)
            .order_by(
                SessionRepairAttemptModel.attempt_index.asc(),
                SessionRepairAttemptModel.occurred_at.asc(),
            )
            .all()
        )
        if rows:
            return [row.payload_json or {} for row in rows]
        return list(session.repair_attempts_json or [])

    def load_attempt_map(
        self,
        db: Session,
        session_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        if not session_ids:
            return {}
        rows = (
            db.query(SessionRepairAttemptModel)
            .filter(SessionRepairAttemptModel.session_id.in_(session_ids))
            .order_by(
                SessionRepairAttemptModel.session_id.asc(),
                SessionRepairAttemptModel.attempt_index.asc(),
            )
            .all()
        )
        result: dict[str, list[dict[str, Any]]] = {session_id: [] for session_id in session_ids}
        for row in rows:
            result.setdefault(row.session_id, []).append(row.payload_json or {})
        return result

    def count_attempts(
        self,
        db: Session,
        session_id: str,
    ) -> int:
        count = (
            db.query(func.count(SessionRepairAttemptModel.id))
            .filter(SessionRepairAttemptModel.session_id == session_id)
            .scalar()
        )
        return int(count or 0)

    def backfill_attempts(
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
            attempts = [
                item for item in (session.repair_attempts_json or []) if isinstance(item, dict)
            ]
            if not attempts:
                skipped += 1
                continue
            eligible += 1
            if self.count_attempts(db, session.id) > 0:
                skipped += 1
                items.append({"session_id": session.id, "status": "already_backfilled"})
                continue
            self.append_attempts(db, session, attempts)
            backfilled += 1
            items.append(
                {"session_id": session.id, "status": "backfilled", "attempt_count": len(attempts)}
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

    def trim_embedded_attempts(
        self,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        limit = max(int(self.settings.session_repair_attempt_embedded_tail_limit), 0)
        if limit <= 0:
            return []
        if len(attempts) <= limit:
            return attempts
        return attempts[-limit:]

    def _coerce_str(self, value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value or None

    def _coerce_datetime(self, value: Any) -> datetime | None:
        if not isinstance(value, str) or not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
