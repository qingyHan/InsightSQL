from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy.orm import Session

from app.models.db import QuerySessionFeedbackModel, QuerySessionModel
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)


class UnderstandingFeedbackAdapter:
    """Builds bounded, structured feedback signals for the understanding stage."""

    NEGATIVE_FEEDBACK_LIMIT = 120
    CLARIFICATION_SESSION_LIMIT = 120
    MIN_ACTIVE_MATCH_COUNT = 2
    MIN_ACTIVE_MATCH_RATE = 0.35
    DEFAULT_METRIC_TAGS = {"metric_mismatch", "needs_followup", "weak_evidence"}
    SEMANTIC_MISMATCH_TAGS = {"metric_mismatch", "dimension_mismatch", "needs_followup"}

    def build_signals(
        self,
        db: Session,
        *,
        session: QuerySessionModel,
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
        overrides: dict[str, str] | None = None,
        parent_request: StructuredQueryRequest | None = None,
    ) -> dict[str, Any]:
        overrides = overrides or {}
        intent_type = request.intent_type.value
        effective_intent = intent_type if intent_type != "unknown" else None
        scope = {
            "tenant_id": session.tenant_id,
            "datasource_id": session.datasource_id,
            "intent_type": request.intent_type.value,
            "error_signatures": self._current_error_signatures(request, clarification_questions),
        }
        negative_rows = self._load_negative_feedback_rows(
            db,
            tenant_id=session.tenant_id,
            datasource_id=session.datasource_id,
            intent_type=effective_intent,
        )
        clarification_rows = self._load_recent_clarification_sessions(
            db,
            tenant_id=session.tenant_id,
            datasource_id=session.datasource_id,
            intent_type=effective_intent,
        )

        signals: list[dict[str, Any]] = []
        if not request.metrics:
            signals.append(
                self._build_default_metric_signal(
                    negative_rows=negative_rows,
                    request=request,
                )
            )
        if clarification_questions:
            signals.extend(
                self._build_clarification_slot_signals(
                    clarification_rows=clarification_rows,
                    clarification_questions=clarification_questions,
                )
            )
        signals.append(
            self._build_semantic_mismatch_signal(
                negative_rows=negative_rows,
                request=request,
                allow_auto_scope=not overrides.get("business_object") and parent_request is None,
                require_object_match=bool(request.business_object),
            )
        )

        active_signals = [item for item in signals if item.get("active")]
        return {
            "scope": scope,
            "signals": signals,
            "summary": {
                "signal_count": len(signals),
                "active_signal_count": len(active_signals),
                "active_signal_types": [str(item.get("signal_type")) for item in active_signals],
                "negative_feedback_sample_count": len(negative_rows),
                "clarification_session_sample_count": len(clarification_rows),
            },
        }

    def _build_default_metric_signal(
        self,
        *,
        negative_rows: list[tuple[QuerySessionFeedbackModel, QuerySessionModel]],
        request: StructuredQueryRequest,
    ) -> dict[str, Any]:
        matched: list[dict[str, Any]] = []
        for feedback, session in negative_rows:
            structured_request = self._extract_structured_request(feedback, session)
            if structured_request.get("metrics"):
                continue
            tags = self._normalize_tags(feedback.tags_json)
            if tags and not (tags & self.DEFAULT_METRIC_TAGS):
                continue
            matched.append(
                {
                    "feedback_id": feedback.id,
                    "session_id": session.id,
                    "tags": sorted(tags),
                    "comment": (feedback.comment or "").strip()[:120],
                }
            )
        sample_count = len(negative_rows)
        match_count = len(matched)
        match_rate = round((match_count / sample_count), 4) if sample_count else 0.0
        return {
            "signal_type": "default_metric_fallback_negative",
            "error_signature": "default_metric_fallback",
            "active": self._is_active(match_count, sample_count),
            "matched_count": match_count,
            "sample_count": sample_count,
            "match_rate": match_rate,
            "current_context": {
                "intent_type": request.intent_type.value,
                "has_metric": bool(request.metrics),
            },
            "evidence_preview": matched[:3],
        }

    def _build_clarification_slot_signals(
        self,
        *,
        clarification_rows: list[QuerySessionModel],
        clarification_questions: list[ClarificationQuestion],
    ) -> list[dict[str, Any]]:
        current_slots = [
            item.key for item in clarification_questions if isinstance(item.key, str) and item.key
        ]
        slot_counter: Counter[str] = Counter()
        for row in clarification_rows:
            for slot in self._extract_clarification_slots(row):
                slot_counter[slot] += 1
        sample_count = len(clarification_rows)
        signals: list[dict[str, Any]] = []
        for slot in current_slots:
            match_count = int(slot_counter.get(slot, 0))
            match_rate = round((match_count / sample_count), 4) if sample_count else 0.0
            signals.append(
                {
                    "signal_type": "clarification_slot_frequency",
                    "error_signature": f"clarification_slot:{slot}",
                    "slot": slot,
                    "active": self._is_active(match_count, sample_count),
                    "matched_count": match_count,
                    "sample_count": sample_count,
                    "match_rate": match_rate,
                }
            )
        return signals

    def _build_semantic_mismatch_signal(
        self,
        *,
        negative_rows: list[tuple[QuerySessionFeedbackModel, QuerySessionModel]],
        request: StructuredQueryRequest,
        allow_auto_scope: bool,
        require_object_match: bool = True,
    ) -> dict[str, Any]:
        matched: list[dict[str, Any]] = []
        sample_count = 0
        for feedback, session in negative_rows:
            structured_request = self._extract_structured_request(feedback, session)
            if (
                require_object_match
                and structured_request.get("business_object") != request.business_object
            ):
                continue
            sample_count += 1
            tags = self._normalize_tags(feedback.tags_json)
            if tags and not (tags & self.SEMANTIC_MISMATCH_TAGS):
                continue
            matched.append(
                {
                    "feedback_id": feedback.id,
                    "session_id": session.id,
                    "tags": sorted(tags),
                    "comment": (feedback.comment or "").strip()[:120],
                }
            )
        match_count = len(matched)
        match_rate = round((match_count / sample_count), 4) if sample_count else 0.0
        object_signature = request.business_object or "unspecified"
        return {
            "signal_type": "semantic_object_mismatch",
            "error_signature": f"semantic_object:{object_signature}",
            "active": allow_auto_scope and self._is_active(match_count, sample_count),
            "matched_count": match_count,
            "sample_count": sample_count,
            "match_rate": match_rate,
            "current_context": {
                "business_object": request.business_object,
                "allow_auto_scope": allow_auto_scope,
            },
            "evidence_preview": matched[:3],
        }

    def _load_negative_feedback_rows(
        self,
        db: Session,
        *,
        tenant_id: str,
        datasource_id: str,
        intent_type: str | None,
    ) -> list[tuple[QuerySessionFeedbackModel, QuerySessionModel]]:
        rows = (
            db.query(QuerySessionFeedbackModel, QuerySessionModel)
            .join(QuerySessionModel, QuerySessionModel.id == QuerySessionFeedbackModel.session_id)
            .filter(QuerySessionFeedbackModel.tenant_id == tenant_id)
            .filter(QuerySessionModel.datasource_id == datasource_id)
            .filter(QuerySessionFeedbackModel.helpful.is_(False))
            .order_by(QuerySessionFeedbackModel.created_at.desc())
            .limit(self.NEGATIVE_FEEDBACK_LIMIT)
            .all()
        )
        matched_rows: list[tuple[QuerySessionFeedbackModel, QuerySessionModel]] = []
        for feedback, session in rows:
            structured_request = self._extract_structured_request(feedback, session)
            if (
                intent_type is not None
                and str(structured_request.get("intent_type") or "") != intent_type
            ):
                continue
            matched_rows.append((feedback, session))
        return matched_rows

    def _load_recent_clarification_sessions(
        self,
        db: Session,
        *,
        tenant_id: str,
        datasource_id: str,
        intent_type: str | None,
    ) -> list[QuerySessionModel]:
        rows = (
            db.query(QuerySessionModel)
            .filter(QuerySessionModel.tenant_id == tenant_id)
            .filter(QuerySessionModel.datasource_id == datasource_id)
            .order_by(QuerySessionModel.updated_at.desc())
            .limit(self.CLARIFICATION_SESSION_LIMIT)
            .all()
        )
        matched: list[QuerySessionModel] = []
        for row in rows:
            if (
                intent_type is not None
                and str((row.structured_request_json or {}).get("intent_type") or "") != intent_type
            ):
                continue
            if not self._extract_clarification_slots(row):
                continue
            matched.append(row)
        return matched

    def _extract_structured_request(
        self,
        feedback: QuerySessionFeedbackModel,
        session: QuerySessionModel,
    ) -> dict[str, Any]:
        trace = feedback.trace_json or {}
        if isinstance(trace, dict):
            understanding_trace = trace.get("understanding_trace", {})
            if isinstance(understanding_trace, dict):
                structured_request = understanding_trace.get("structured_request", {})
                if isinstance(structured_request, dict) and structured_request:
                    return structured_request
        return session.structured_request_json or {}

    def _extract_clarification_slots(self, session: QuerySessionModel) -> list[str]:
        slots: list[str] = []
        for item in session.clarification_questions or []:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if isinstance(key, str) and key and key not in slots:
                slots.append(key)
        return slots

    def _normalize_tags(self, raw_tags: Any) -> set[str]:
        if not isinstance(raw_tags, list):
            return set()
        return {str(item).strip() for item in raw_tags if isinstance(item, str) and item.strip()}

    def _current_error_signatures(
        self,
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
    ) -> list[str]:
        signatures: list[str] = []
        if not request.metrics:
            signatures.append("default_metric_fallback")
        for item in clarification_questions:
            if item.key and f"clarification_slot:{item.key}" not in signatures:
                signatures.append(f"clarification_slot:{item.key}")
        if request.business_object:
            signatures.append(f"semantic_object:{request.business_object}")
        return signatures

    def _is_active(self, match_count: int, sample_count: int) -> bool:
        if match_count < self.MIN_ACTIVE_MATCH_COUNT or sample_count <= 0:
            return False
        return (match_count / sample_count) >= self.MIN_ACTIVE_MATCH_RATE
