from __future__ import annotations

from enum import Enum
from typing import Any

from app.models.query_contracts import (
    StructuredQueryRequest,
)


class UnderstandingArbitrationContractService:
    """Build, apply, and serialize LLM arbitration contracts."""

    slot_names: tuple[str, ...] = (
        "intent_type",
        "metrics",
        "dimensions",
        "time_range",
        "business_object",
        "result_limit",
        "partition_dimensions",
        "ranking_order",
        "ranking_window_function",
        "comparison_basis",
        "drilldown_target",
        "aggregation_mode",
        "evidence_expectation",
        "filters",
        "metric_filters",
    )

    def extract_contract(
        self,
        base_request: StructuredQueryRequest,
        merged_request: StructuredQueryRequest,
        *,
        candidate_confidence: float,
    ) -> dict[str, Any]:
        slot_updates: dict[str, dict[str, Any]] = {}
        for slot_name in self.slot_names:
            current_value = getattr(base_request, slot_name)
            next_value = getattr(merged_request, slot_name)
            if self.slot_values_equal(current_value, next_value):
                continue
            slot_updates[slot_name] = {
                "value": self.clone_value(next_value),
            }

        assumptions_to_add = [
            value
            for value in merged_request.assumptions
            if isinstance(value, str) and value not in base_request.assumptions
        ]
        annotation_updates: dict[str, Any] = {
            "clarified_slots": self.clone_value(merged_request.clarified_slots),
        }
        if candidate_confidence:
            annotation_updates["confidence"] = float(candidate_confidence)
        return {
            "slot_updates": slot_updates,
            "assumptions_to_add": assumptions_to_add,
            "annotation_updates": annotation_updates,
        }

    def apply_contract(
        self,
        base_request: StructuredQueryRequest,
        contract: dict[str, Any] | None,
    ) -> StructuredQueryRequest:
        merged = base_request.model_copy(deep=True)
        if not isinstance(contract, dict):
            return merged

        slot_updates = contract.get("slot_updates", {})
        if isinstance(slot_updates, dict):
            for slot_name, payload in slot_updates.items():
                if not hasattr(merged, slot_name):
                    continue
                if not isinstance(payload, dict):
                    continue
                if "value" not in payload:
                    continue
                setattr(merged, slot_name, self.clone_value(payload["value"]))

        assumptions_to_add = contract.get("assumptions_to_add", [])
        if isinstance(assumptions_to_add, list):
            merged.assumptions = self._merge_string_values(merged.assumptions, assumptions_to_add)

        annotation_updates = contract.get("annotation_updates", {})
        if isinstance(annotation_updates, dict):
            clarified_slots = annotation_updates.get("clarified_slots")
            if isinstance(clarified_slots, list):
                merged.clarified_slots = self._merge_string_values([], clarified_slots)
            confidence = annotation_updates.get("confidence")
            if confidence is not None:
                try:
                    merged.confidence = float(confidence)
                except (TypeError, ValueError):
                    pass
        return merged

    def dump_contract(self, contract: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(contract, dict):
            return {}

        slot_updates = contract.get("slot_updates", {})
        dumped_slot_updates: dict[str, Any] = {}
        if isinstance(slot_updates, dict):
            for slot_name, payload in slot_updates.items():
                if not isinstance(payload, dict):
                    continue
                dumped_slot_updates[slot_name] = {
                    "value": self.serialize_value(payload.get("value")),
                }

        annotation_updates = contract.get("annotation_updates", {})
        dumped_annotations = (
            {
                key: self.serialize_value(value)
                for key, value in annotation_updates.items()
            }
            if isinstance(annotation_updates, dict)
            else {}
        )
        rejection_events = self._dump_rejection_events(contract.get("rejection_events"))
        return {
            "slot_updates": dumped_slot_updates,
            "assumptions_to_add": [
                value for value in contract.get("assumptions_to_add", []) if isinstance(value, str)
            ],
            "annotation_updates": dumped_annotations,
            "rejection_events": rejection_events,
        }

    def build_decision_trace(
        self,
        contract: dict[str, Any] | None,
        slot_arbitration: dict[str, dict[str, Any]],
        slot_confidence: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Build a readable per-slot view of LLM arbitration outcomes."""

        contract_payload = contract if isinstance(contract, dict) else {}
        slot_updates = contract_payload.get("slot_updates", {})
        if not isinstance(slot_updates, dict):
            slot_updates = {}
        rejection_events_by_slot = self._rejection_events_by_slot(
            contract_payload.get("rejection_events")
        )

        decisions: list[dict[str, Any]] = []
        for slot_name in self.slot_names:
            arbitration_view = slot_arbitration.get(slot_name, {})
            if not isinstance(arbitration_view, dict):
                arbitration_view = {}
            confidence_view = slot_confidence.get(slot_name, {})
            if not isinstance(confidence_view, dict):
                confidence_view = {}
            update_payload = slot_updates.get(slot_name, {})
            has_update = isinstance(update_payload, dict) and "value" in update_payload
            rejection_events = rejection_events_by_slot.get(slot_name, [])
            decisions.append(
                {
                    "slot": slot_name,
                    "action": "updated" if has_update else "rejected" if rejection_events else "retained",
                    "contract_value": self.serialize_value(update_payload.get("value"))
                    if has_update
                    else None,
                    "final_value": self.serialize_value(arbitration_view.get("final_value")),
                    "decision_source": arbitration_view.get("decision_source"),
                    "resolution_code": arbitration_view.get("resolution_code"),
                    "confidence": self._optional_float(confidence_view.get("score")),
                    "confidence_reasons": [
                        str(item) for item in confidence_view.get("reasons", []) or []
                    ],
                    "rejection_reasons": [
                        str(item.get("reason"))
                        for item in rejection_events
                        if isinstance(item.get("reason"), str)
                    ],
                    "rejection_events": [dict(item) for item in rejection_events],
                }
            )
        return decisions

    def clone_value(self, value: Any) -> Any:
        if isinstance(value, list):
            return [
                item.model_copy(deep=True)
                if hasattr(item, "model_copy")
                else dict(item)
                if isinstance(item, dict)
                else item
                for item in value
            ]
        if isinstance(value, dict):
            return dict(value)
        return value

    def serialize_value(self, value: Any) -> Any:
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, list):
            return [self.serialize_value(item) for item in value]
        if hasattr(value, "model_dump"):
            return self.serialize_value(value.model_dump(mode="json"))
        if isinstance(value, dict):
            return {key: self.serialize_value(item) for key, item in value.items()}
        return value

    def slot_values_equal(self, left: Any, right: Any) -> bool:
        return bool(self.serialize_value(left) == self.serialize_value(right))

    @staticmethod
    def _optional_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _merge_string_values(current_values: list[str], extra_values: list[Any]) -> list[str]:
        merged: list[str] = [value for value in current_values if isinstance(value, str)]
        for value in extra_values:
            if isinstance(value, str) and value not in merged:
                merged.append(value)
        return merged

    def _dump_rejection_events(self, payload: Any) -> list[dict[str, str]]:
        if not isinstance(payload, list):
            return []
        events: list[dict[str, str]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            slot = item.get("slot")
            reason = item.get("reason")
            message = item.get("message")
            if not isinstance(slot, str) or not isinstance(reason, str):
                continue
            event = {"slot": slot, "reason": reason}
            if isinstance(message, str):
                event["message"] = message
            events.append(event)
        return events

    def _rejection_events_by_slot(self, payload: Any) -> dict[str, list[dict[str, str]]]:
        by_slot: dict[str, list[dict[str, str]]] = {}
        for item in self._dump_rejection_events(payload):
            by_slot.setdefault(item["slot"], []).append(item)
        return by_slot
