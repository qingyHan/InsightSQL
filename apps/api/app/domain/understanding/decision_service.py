from __future__ import annotations

from typing import Any

from app.domain.understanding.contracts import (
    SlotCandidate,
    SlotDecision,
    SlotEvidence,
    UnderstandingDecisionTrace,
)


class UnderstandingDecisionService:
    """Build structured slot-level decisions from understanding traces."""

    def build_trace(
        self,
        slot_arbitration: dict[str, dict[str, Any]],
        slot_confidence: dict[str, dict[str, Any]],
        *,
        slot_candidates: dict[str, Any] | None = None,
    ) -> UnderstandingDecisionTrace:
        candidate_payload = slot_candidates or {}
        decisions: list[SlotDecision] = []
        for slot, arbitration_view in slot_arbitration.items():
            confidence_view = slot_confidence.get(slot, {})
            slot_candidate_view = candidate_payload.get(slot, {})
            if not isinstance(slot_candidate_view, dict):
                slot_candidate_view = {}
            decisions.append(
                self.build_slot_decision(
                    slot=slot,
                    arbitration_view=arbitration_view,
                    confidence_view=confidence_view,
                    slot_candidate_view=slot_candidate_view,
                )
            )
        return UnderstandingDecisionTrace(slots=decisions)

    def build_slot_decision(
        self,
        *,
        slot: str,
        arbitration_view: dict[str, Any],
        confidence_view: dict[str, Any] | None = None,
        slot_candidate_view: dict[str, Any] | None = None,
    ) -> SlotDecision:
        """Build one slot decision from the current trace views."""

        confidence_view = confidence_view or {}
        slot_candidate_view = slot_candidate_view or {}
        return SlotDecision(
            slot=slot,
            candidates=self._build_slot_candidates(arbitration_view),
            final_value=arbitration_view.get("final_value"),
            decision_source=self._optional_str(arbitration_view.get("decision_source")),
            resolution_code=self._optional_str(arbitration_view.get("resolution_code")),
            confidence=self._optional_float(confidence_view.get("score")),
            confidence_reasons=[str(item) for item in confidence_view.get("reasons", []) or []],
            evidence=self._build_slot_evidence(slot_candidate_view.get("heuristic_matches")),
        )

    def build_native_sidecar(
        self,
        slots: tuple[str, ...],
        slot_arbitration: dict[str, dict[str, Any]],
        slot_confidence: dict[str, dict[str, Any]],
        slot_candidates: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        """Build native per-slot decision sidecars for selected slots."""

        native_decisions: dict[str, dict[str, Any]] = {}
        for slot in slots:
            arbitration_view = slot_arbitration.get(slot)
            if not isinstance(arbitration_view, dict):
                continue
            confidence_view = slot_confidence.get(slot, {})
            if not isinstance(confidence_view, dict):
                confidence_view = {}
            candidate_view = slot_candidates.get(slot, {})
            if not isinstance(candidate_view, dict):
                candidate_view = {}
            native_decisions[slot] = self.build_slot_decision(
                slot=slot,
                arbitration_view=arbitration_view,
                confidence_view=confidence_view,
                slot_candidate_view=candidate_view,
            ).model_dump()
        return native_decisions

    @staticmethod
    def build_consistency_trace(
        native_slot_decisions: dict[str, dict[str, Any]],
        canonical_slot_decisions: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        """Compare native per-slot sidecars with the canonical decision trace."""

        canonical_by_slot = canonical_slot_decisions.get("by_slot")
        if not isinstance(canonical_by_slot, dict):
            canonical_by_slot = {}
        consistency: dict[str, dict[str, Any]] = {}
        for slot, native_decision in native_slot_decisions.items():
            canonical_decision = canonical_by_slot.get(slot)
            consistency[slot] = {
                "consistent": native_decision == canonical_decision,
                "native_final_value": native_decision.get("final_value"),
                "canonical_final_value": canonical_decision.get("final_value")
                if isinstance(canonical_decision, dict)
                else None,
            }
        return consistency

    @staticmethod
    def _build_slot_candidates(arbitration_view: dict[str, Any]) -> list[SlotCandidate]:
        return [
            SlotCandidate("heuristic", arbitration_view.get("heuristic_value")),
            SlotCandidate("llm_raw", arbitration_view.get("llm_raw_value")),
            SlotCandidate("llm_normalized", arbitration_view.get("llm_normalized_value")),
            SlotCandidate("llm_materialized", arbitration_view.get("llm_materialized_value")),
        ]

    @staticmethod
    def _build_slot_evidence(payload: Any) -> list[SlotEvidence]:
        if not isinstance(payload, list):
            return []
        evidence: list[SlotEvidence] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_type = item.get("slot_type") or item.get("source_type")
            canonical_name = item.get("canonical_name")
            matched_term = item.get("matched_term")
            match_source = item.get("match_source")
            start_index = item.get("start_index")
            end_index = item.get("end_index")
            term_length = item.get("term_length")
            if not isinstance(source_type, str):
                continue
            if not isinstance(canonical_name, str):
                continue
            if not isinstance(matched_term, str):
                continue
            if not isinstance(match_source, str):
                continue
            if not isinstance(start_index, int):
                continue
            if not isinstance(end_index, int):
                continue
            if not isinstance(term_length, int):
                continue
            evidence.append(
                SlotEvidence(
                    source_type=source_type,
                    canonical_name=canonical_name,
                    matched_term=matched_term,
                    match_source=match_source,
                    start_index=start_index,
                    end_index=end_index,
                    term_length=term_length,
                )
            )
        return evidence

    @staticmethod
    def _optional_str(value: Any) -> str | None:
        return value if isinstance(value, str) else None

    @staticmethod
    def _optional_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
