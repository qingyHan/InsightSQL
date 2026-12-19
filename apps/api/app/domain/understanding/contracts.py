from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class SlotEvidence:
    """Evidence supporting one semantic slot decision."""

    source_type: str
    canonical_name: str
    matched_term: str
    match_source: str
    start_index: int
    end_index: int
    term_length: int

    def model_dump(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "canonical_name": self.canonical_name,
            "matched_term": self.matched_term,
            "match_source": self.match_source,
            "start_index": self.start_index,
            "end_index": self.end_index,
            "term_length": self.term_length,
        }


@dataclass(frozen=True)
class SlotCandidate:
    """A candidate value proposed by a specific understanding source."""

    source: str
    value: Any

    def model_dump(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "value": _json_safe_value(self.value),
        }


@dataclass(frozen=True)
class SlotDecision:
    """The final decision for one slot plus candidates and confidence."""

    slot: str
    candidates: list[SlotCandidate] = field(default_factory=list)
    final_value: Any = None
    decision_source: str | None = None
    resolution_code: str | None = None
    confidence: float | None = None
    confidence_reasons: list[str] = field(default_factory=list)
    evidence: list[SlotEvidence] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        return {
            "slot": self.slot,
            "candidates": [candidate.model_dump() for candidate in self.candidates],
            "final_value": _json_safe_value(self.final_value),
            "decision_source": self.decision_source,
            "resolution_code": self.resolution_code,
            "confidence": self.confidence,
            "confidence_reasons": list(self.confidence_reasons),
            "evidence": [item.model_dump() for item in self.evidence],
        }


@dataclass(frozen=True)
class UnderstandingDecisionTrace:
    """Structured sidecar view of slot-level understanding decisions."""

    slots: list[SlotDecision] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        return {
            "slots": [slot.model_dump() for slot in self.slots],
            "by_slot": {slot.slot: slot.model_dump() for slot in self.slots},
        }


def build_understanding_decision_trace(
    slot_arbitration: dict[str, dict[str, Any]],
    slot_confidence: dict[str, dict[str, Any]],
    *,
    slot_candidates: dict[str, Any] | None = None,
) -> UnderstandingDecisionTrace:
    """Convert slot arbitration views into a stable decision contract."""

    from app.domain.understanding.decision_service import UnderstandingDecisionService

    return UnderstandingDecisionService().build_trace(
        slot_arbitration,
        slot_confidence,
        slot_candidates=slot_candidates,
    )


def _json_safe_value(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set):
        return [_json_safe_value(item) for item in value]
    if hasattr(value, "model_dump"):
        return _json_safe_value(value.model_dump(mode="json"))
    return str(value)
