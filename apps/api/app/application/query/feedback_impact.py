from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.core.request_context import RequestContext
from app.models.db import QuerySessionModel

if TYPE_CHECKING:
    from app.application.audit.service import AuditService


class FeedbackImpactService:
    """Normalizes how feedback consumption is traced across services."""

    def build_understanding_impact(self, signal_trace: dict[str, Any] | None) -> dict[str, Any]:
        trace = signal_trace if isinstance(signal_trace, dict) else {}
        summary = trace.get("summary", {}) if isinstance(trace.get("summary"), dict) else {}
        signals = trace.get("signals", []) if isinstance(trace.get("signals"), list) else []
        effects = trace.get("effects", []) if isinstance(trace.get("effects"), list) else []
        active_signal_types = [
            str(item.get("signal_type"))
            for item in signals
            if isinstance(item, dict) and item.get("active")
        ]
        consumed = bool(active_signal_types and (effects or summary.get("prompt_included")))
        return {
            "consumer": "understanding",
            "consumed": consumed,
            "active_signal_count": int(
                summary.get("active_signal_count", len(active_signal_types)) or 0
            ),
            "used_signal_count": len(effects),
            "signal_types": active_signal_types,
            "effects": effects,
            "prompt_included": bool(summary.get("prompt_included")),
            "scope": trace.get("scope", {}) if isinstance(trace.get("scope"), dict) else {},
        }

    def append_understanding_impact(
        self,
        session: QuerySessionModel,
        actor: RequestContext,
        audit_service: AuditService,
        signal_trace: dict[str, Any] | None,
    ) -> dict[str, Any]:
        impact = self.build_understanding_impact(signal_trace)
        if impact["consumed"] or impact["active_signal_count"]:
            audit_service.append_session_event(session, actor, "feedback_impact_consumed", impact)
        return impact

    def build_feedback_trace_summary(
        self,
        audit_log: list[dict[str, Any]],
        *,
        understanding_trace: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        latest_payload = self._latest_audit_payload(audit_log, "feedback_impact_consumed")
        if latest_payload:
            return self._normalize_summary(latest_payload)
        signal_trace = (
            understanding_trace.get("feedback_signal_trace", {})
            if isinstance(understanding_trace, dict)
            else {}
        )
        if signal_trace:
            return self._normalize_summary(self.build_understanding_impact(signal_trace))
        return {
            "consumed": False,
            "consumer_count": 0,
            "consumers": [],
            "active_signal_count": 0,
            "used_signal_count": 0,
            "signal_types": [],
            "effects": [],
        }

    def _latest_audit_payload(
        self,
        audit_log: list[dict[str, Any]],
        action: str,
    ) -> dict[str, Any] | None:
        for event in reversed(audit_log):
            payload = event.get("payload")
            if event.get("action") == action and isinstance(payload, dict):
                return payload
        return None

    def _normalize_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        consumers = [str(payload.get("consumer"))] if payload.get("consumer") else []
        return {
            "consumed": bool(payload.get("consumed")),
            "consumer_count": len(consumers),
            "consumers": consumers,
            "active_signal_count": int(payload.get("active_signal_count", 0) or 0),
            "used_signal_count": int(payload.get("used_signal_count", 0) or 0),
            "signal_types": [
                str(item)
                for item in payload.get("signal_types", [])
                if isinstance(item, str) and item
            ],
            "effects": payload.get("effects", [])
            if isinstance(payload.get("effects"), list)
            else [],
        }
