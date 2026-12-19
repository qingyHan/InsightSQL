from __future__ import annotations

import json
from typing import Any

from app.utils.time_parser import normalize_time_range_payload


def summarize_slot_level_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate slot-level case diagnostics into report summary fields."""

    total = max(len(cases), 1)
    observed_case_count = sum(1 for item in cases if item.get("slot_level_observed"))
    evaluated_slot_count = sum(
        _safe_int(item.get("slot_level_evaluated_slot_count")) for item in cases
    )
    matched_slot_count = sum(
        _safe_int(item.get("slot_level_matched_slot_count")) for item in cases
    )
    mismatch_counts: dict[str, int] = {}
    match_counts_by_slot: dict[str, int] = {}
    eval_counts_by_slot: dict[str, int] = {}
    for item in cases:
        mismatched_slots = item.get("slot_level_mismatched_slots")
        if isinstance(mismatched_slots, list):
            for slot_name in mismatched_slots:
                normalized_slot = str(slot_name)
                mismatch_counts[normalized_slot] = mismatch_counts.get(normalized_slot, 0) + 1

        details = item.get("slot_level_details")
        if not isinstance(details, dict):
            continue
        for slot_name, detail in details.items():
            if not isinstance(detail, dict):
                continue
            normalized_slot = str(slot_name)
            eval_counts_by_slot[normalized_slot] = eval_counts_by_slot.get(normalized_slot, 0) + 1
            if detail.get("matched"):
                match_counts_by_slot[normalized_slot] = (
                    match_counts_by_slot.get(normalized_slot, 0) + 1
                )

    match_rate_by_slot = {
        slot_name: round(match_counts_by_slot.get(slot_name, 0) / eval_count, 4)
        for slot_name, eval_count in eval_counts_by_slot.items()
        if eval_count > 0
    }

    return {
        "slot_level_observed_case_count": observed_case_count,
        "slot_level_observed_case_rate": round(observed_case_count / total, 4),
        "slot_level_evaluated_slot_count": evaluated_slot_count,
        "slot_level_matched_slot_count": matched_slot_count,
        "slot_level_match_rate": round(matched_slot_count / evaluated_slot_count, 4)
        if evaluated_slot_count
        else 0.0,
        "slot_level_mismatch_counts": mismatch_counts,
        "slot_level_match_rate_by_slot": match_rate_by_slot,
        "metrics_slot_match_rate": match_rate_by_slot.get("metrics", 0.0),
        "dimensions_slot_match_rate": match_rate_by_slot.get("dimensions", 0.0),
        "time_range_slot_match_rate": match_rate_by_slot.get("time_range", 0.0),
        "filters_slot_match_rate": match_rate_by_slot.get("filters", 0.0),
        "metric_filters_slot_match_rate": match_rate_by_slot.get("metric_filters", 0.0),
    }


def summarize_slot_decision_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate slot decision observability fields across cases."""

    total = max(len(cases), 1)
    observed_case_count = sum(1 for item in cases if item.get("slot_decision_observed"))
    low_confidence_case_count = sum(
        1
        for item in cases
        if _safe_int(item.get("slot_decision_low_confidence_slot_count")) > 0
    )
    low_confidence_slot_count = sum(
        _safe_int(item.get("slot_decision_low_confidence_slot_count")) for item in cases
    )
    source_counts: dict[str, int] = {}
    for item in cases:
        raw_source_counts = item.get("slot_decision_source_counts")
        if not isinstance(raw_source_counts, dict):
            continue
        for source_name, raw_count in raw_source_counts.items():
            count = _safe_int(raw_count)
            if count <= 0:
                continue
            normalized_source = str(source_name)
            source_counts[normalized_source] = source_counts.get(normalized_source, 0) + count

    return {
        "slot_decision_observed_case_count": observed_case_count,
        "slot_decision_observed_case_rate": round(observed_case_count / total, 4),
        "avg_slot_decision_slot_count": round(
            sum(_safe_float(item.get("slot_decision_slot_count")) for item in cases) / total,
            4,
        ),
        "avg_slot_decision_evidence_count": round(
            sum(_safe_float(item.get("slot_decision_evidence_count")) for item in cases) / total,
            4,
        ),
        "slot_decision_low_confidence_case_count": low_confidence_case_count,
        "slot_decision_low_confidence_case_rate": round(
            low_confidence_case_count / total,
            4,
        ),
        "slot_decision_low_confidence_slot_count": low_confidence_slot_count,
        "slot_decision_source_counts": source_counts,
    }


def summarize_slot_decision_trace(understanding_trace: Any) -> dict[str, Any]:
    """Summarize slot decision observability fields for one trace."""

    by_slot = SlotLevelEvaluator.slot_decisions_by_slot(understanding_trace)
    if not by_slot:
        return empty_slot_decision_summary()

    decision_source_counts: dict[str, int] = {}
    evidence_count_by_slot: dict[str, int] = {}
    low_confidence_slots: list[dict[str, Any]] = []
    total_evidence_count = 0
    for slot_name, decision in by_slot.items():
        decision_source = str(decision.get("decision_source") or "unknown")
        decision_source_counts[decision_source] = decision_source_counts.get(decision_source, 0) + 1
        evidence = decision.get("evidence")
        evidence_count = len(evidence) if isinstance(evidence, list) else 0
        evidence_count_by_slot[slot_name] = evidence_count
        total_evidence_count += evidence_count
        confidence = SlotLevelEvaluator._coerce_float_or_none(decision.get("confidence"))
        if confidence is not None and confidence < 0.72:
            low_confidence_slots.append(
                {
                    "slot": slot_name,
                    "confidence": round(confidence, 4),
                    "decision_source": decision_source,
                    "resolution_code": decision.get("resolution_code"),
                }
            )
    return {
        "observed": True,
        "slot_count": len(by_slot),
        "low_confidence_slot_count": len(low_confidence_slots),
        "low_confidence_slots": low_confidence_slots,
        "decision_source_counts": decision_source_counts,
        "evidence_count": total_evidence_count,
        "evidence_count_by_slot": evidence_count_by_slot,
    }


def empty_slot_decision_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "slot_count": 0,
        "low_confidence_slot_count": 0,
        "low_confidence_slots": [],
        "decision_source_counts": {},
        "evidence_count": 0,
        "evidence_count_by_slot": {},
    }


def build_slot_level_match_summary(
    *,
    expected_metrics: list[str],
    expected_dimensions: list[str],
    observed_metrics: list[str],
    observed_dimensions: list[str],
    understanding_trace: Any,
    semantic_synonym_map: dict[str, str] | None = None,
    expected_time_range: Any | None = None,
    observed_time_range: Any | None = None,
    expected_filters: Any | None = None,
    observed_filters: Any | None = None,
    expected_metric_filters: Any | None = None,
    observed_metric_filters: Any | None = None,
) -> dict[str, Any]:
    return SlotLevelEvaluator(semantic_synonym_map).build_match_summary(
        expected_metrics=expected_metrics,
        expected_dimensions=expected_dimensions,
        observed_metrics=observed_metrics,
        observed_dimensions=observed_dimensions,
        understanding_trace=understanding_trace,
        expected_time_range=expected_time_range,
        observed_time_range=observed_time_range,
        expected_filters=expected_filters,
        observed_filters=observed_filters,
        expected_metric_filters=expected_metric_filters,
        observed_metric_filters=observed_metric_filters,
    )


def expected_reference_ir(item: dict[str, Any]) -> dict[str, Any]:
    reference = item.get("reference")
    if not isinstance(reference, dict):
        return {}
    target_ir = reference.get("target_ir")
    return target_ir if isinstance(target_ir, dict) else {}


def expected_slot_payload(
    item: dict[str, Any],
    expected: dict[str, Any],
    reference_ir: dict[str, Any],
    slot_name: str,
) -> Any | None:
    if expected.get(slot_name) is not None:
        return expected.get(slot_name)
    if reference_ir.get(slot_name) is not None:
        return reference_ir.get(slot_name)
    return None


def expected_time_range(item: dict[str, Any], expected: dict[str, Any]) -> Any | None:
    if expected.get("time_range") is not None:
        return expected.get("time_range")
    reference_ir = expected_reference_ir(item)
    if reference_ir.get("time_range") is not None:
        return reference_ir.get("time_range")
    clarification_answers = item.get("clarification_answers")
    if isinstance(clarification_answers, dict) and clarification_answers.get("time_range"):
        return clarification_answers.get("time_range")
    return None


def summarize_native_slot_decision_consistency_trace(
    understanding_trace: Any,
) -> dict[str, Any]:
    """Summarize native-vs-canonical SlotDecision consistency for one trace."""

    if not isinstance(understanding_trace, dict):
        return _empty_native_slot_decision_consistency_summary()
    consistency_payload = understanding_trace.get("slot_decision_consistency")
    if not isinstance(consistency_payload, dict):
        return _empty_native_slot_decision_consistency_summary()

    checked_slot_count = 0
    consistent_slot_count = 0
    inconsistent_slots: list[dict[str, Any]] = []
    for slot_name, payload in consistency_payload.items():
        if not isinstance(payload, dict):
            continue
        checked_slot_count += 1
        if payload.get("consistent") is True:
            consistent_slot_count += 1
            continue
        inconsistent_slots.append(
            {
                "slot": str(slot_name),
                "native_final_value": payload.get("native_final_value"),
                "canonical_final_value": payload.get("canonical_final_value"),
            }
        )

    return {
        "observed": checked_slot_count > 0,
        "checked_slot_count": checked_slot_count,
        "consistent_slot_count": consistent_slot_count,
        "consistency_rate": round(consistent_slot_count / checked_slot_count, 4)
        if checked_slot_count
        else 0.0,
        "inconsistent_slot_count": len(inconsistent_slots),
        "inconsistent_slots": inconsistent_slots,
    }


def summarize_native_slot_decision_consistency_cases(
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate native SlotDecision consistency across evaluation cases."""

    total = max(len(cases), 1)
    observed_case_count = sum(
        1 for item in cases if item.get("native_slot_decision_consistency_observed")
    )
    checked_slot_count = sum(
        _safe_int(item.get("native_slot_decision_checked_slot_count")) for item in cases
    )
    consistent_slot_count = sum(
        _safe_int(item.get("native_slot_decision_consistent_slot_count")) for item in cases
    )
    inconsistent_case_count = sum(
        1
        for item in cases
        if _safe_int(item.get("native_slot_decision_inconsistent_slot_count")) > 0
    )
    inconsistent_slot_count = sum(
        _safe_int(item.get("native_slot_decision_inconsistent_slot_count"))
        for item in cases
    )
    inconsistent_slot_counts: dict[str, int] = {}
    for item in cases:
        inconsistent_slots = item.get("native_slot_decision_inconsistent_slots")
        if not isinstance(inconsistent_slots, list):
            continue
        for payload in inconsistent_slots:
            if not isinstance(payload, dict):
                continue
            slot_name = str(payload.get("slot") or "")
            if not slot_name:
                continue
            inconsistent_slot_counts[slot_name] = inconsistent_slot_counts.get(slot_name, 0) + 1

    return {
        "native_slot_decision_observed_case_count": observed_case_count,
        "native_slot_decision_observed_case_rate": round(observed_case_count / total, 4),
        "native_slot_decision_checked_slot_count": checked_slot_count,
        "native_slot_decision_consistent_slot_count": consistent_slot_count,
        "native_slot_decision_consistency_rate": round(
            consistent_slot_count / checked_slot_count,
            4,
        )
        if checked_slot_count
        else 0.0,
        "native_slot_decision_inconsistent_case_count": inconsistent_case_count,
        "native_slot_decision_inconsistent_case_rate": round(
            inconsistent_case_count / total,
            4,
        ),
        "native_slot_decision_inconsistent_slot_count": inconsistent_slot_count,
        "native_slot_decision_inconsistent_slot_counts": inconsistent_slot_counts,
    }


def summarize_arbitration_rejection_trace(understanding_trace: Any) -> dict[str, Any]:
    """Summarize structured LLM arbitration rejection events for one trace."""

    if not isinstance(understanding_trace, dict):
        return _empty_arbitration_rejection_summary()
    contract = understanding_trace.get("llm_arbitration_contract")
    if not isinstance(contract, dict):
        return _empty_arbitration_rejection_summary()
    events = _normalize_rejection_events(contract.get("rejection_events"))
    reason_counts: dict[str, int] = {}
    slot_counts: dict[str, int] = {}
    for event in events:
        reason = event["reason"]
        slot = event["slot"]
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
        slot_counts[slot] = slot_counts.get(slot, 0) + 1
    return {
        "observed": bool(events),
        "event_count": len(events),
        "reason_counts": reason_counts,
        "slot_counts": slot_counts,
        "events": events,
    }


def summarize_arbitration_rejection_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate LLM arbitration rejection events across cases."""

    total = max(len(cases), 1)
    observed_case_count = sum(1 for item in cases if item.get("arbitration_rejection_observed"))
    event_count = sum(_safe_int(item.get("arbitration_rejection_event_count")) for item in cases)
    reason_counts: dict[str, int] = {}
    slot_counts: dict[str, int] = {}
    for item in cases:
        raw_reason_counts = item.get("arbitration_rejection_reason_counts")
        if isinstance(raw_reason_counts, dict):
            for reason, raw_count in raw_reason_counts.items():
                count = _safe_int(raw_count)
                if count > 0:
                    normalized_reason = str(reason)
                    reason_counts[normalized_reason] = (
                        reason_counts.get(normalized_reason, 0) + count
                    )
        raw_slot_counts = item.get("arbitration_rejection_slot_counts")
        if isinstance(raw_slot_counts, dict):
            for slot, raw_count in raw_slot_counts.items():
                count = _safe_int(raw_count)
                if count > 0:
                    normalized_slot = str(slot)
                    slot_counts[normalized_slot] = slot_counts.get(normalized_slot, 0) + count

    return {
        "arbitration_rejection_observed_case_count": observed_case_count,
        "arbitration_rejection_observed_case_rate": round(observed_case_count / total, 4),
        "arbitration_rejection_event_count": event_count,
        "arbitration_rejection_reason_counts": reason_counts,
        "arbitration_rejection_slot_counts": slot_counts,
    }


def _empty_native_slot_decision_consistency_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "checked_slot_count": 0,
        "consistent_slot_count": 0,
        "consistency_rate": 0.0,
        "inconsistent_slot_count": 0,
        "inconsistent_slots": [],
    }


def _empty_arbitration_rejection_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "event_count": 0,
        "reason_counts": {},
        "slot_counts": {},
        "events": [],
    }


def _normalize_rejection_events(payload: Any) -> list[dict[str, str]]:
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


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


class SlotLevelEvaluator:
    """Canonicalize and compare understanding slot-level decisions."""

    def __init__(self, semantic_synonym_map: dict[str, str] | None = None) -> None:
        self.semantic_synonym_map = semantic_synonym_map or {}

    def build_match_summary(
        self,
        *,
        expected_metrics: list[str],
        expected_dimensions: list[str],
        observed_metrics: list[str],
        observed_dimensions: list[str],
        understanding_trace: Any,
        expected_time_range: Any | None = None,
        observed_time_range: Any | None = None,
        expected_filters: Any | None = None,
        observed_filters: Any | None = None,
        expected_metric_filters: Any | None = None,
        observed_metric_filters: Any | None = None,
    ) -> dict[str, Any]:
        decisions_by_slot = self.slot_decisions_by_slot(understanding_trace)
        slot_specs: list[tuple[str, Any, Any, str]] = [
            ("metrics", expected_metrics, observed_metrics, "semantic_list"),
            ("dimensions", expected_dimensions, observed_dimensions, "semantic_list"),
        ]
        normalized_expected_time_range = self.normalize_time_range_for_compare(
            expected_time_range
        )
        if normalized_expected_time_range is not None:
            slot_specs.append(
                (
                    "time_range",
                    normalized_expected_time_range,
                    observed_time_range,
                    "time_range",
                )
            )
        normalized_expected_filters = self.normalize_filter_conditions_for_compare(
            expected_filters,
            name_key="dimension_name",
        )
        if normalized_expected_filters is not None:
            slot_specs.append(
                (
                    "filters",
                    normalized_expected_filters,
                    observed_filters,
                    "dimension_filters",
                )
            )
        normalized_expected_metric_filters = self.normalize_filter_conditions_for_compare(
            expected_metric_filters,
            name_key="metric_name",
        )
        if normalized_expected_metric_filters is not None:
            slot_specs.append(
                (
                    "metric_filters",
                    normalized_expected_metric_filters,
                    observed_metric_filters,
                    "metric_filters",
                )
            )

        slots: dict[str, dict[str, Any]] = {}
        matched_slot_count = 0
        mismatched_slots: list[str] = []
        for slot_name, expected_values, observed_values, compare_kind in slot_specs:
            decision = decisions_by_slot.get(slot_name, {})
            final_values: Any
            normalized_observed_values: Any
            decision_matched: bool | None
            if compare_kind == "time_range":
                final_values = self.normalize_time_range_for_compare(
                    decision.get("final_value")
                )
                normalized_observed_values = self.normalize_time_range_for_compare(
                    observed_values
                )
                request_matched = normalized_observed_values == expected_values
                decision_matched = final_values == expected_values if decision else None
            elif compare_kind in {"dimension_filters", "metric_filters"}:
                name_key = "metric_name" if compare_kind == "metric_filters" else "dimension_name"
                final_values = self.normalize_filter_conditions_for_compare(
                    decision.get("final_value"),
                    name_key=name_key,
                )
                normalized_observed_values = self.normalize_filter_conditions_for_compare(
                    observed_values,
                    name_key=name_key,
                )
                request_matched = normalized_observed_values == expected_values
                decision_matched = final_values == expected_values if decision else None
            else:
                final_values = self.normalize_slot_value_list(decision.get("final_value"))
                normalized_observed_values = self.normalize_slot_value_list(observed_values)
                request_matched = sorted(normalized_observed_values) == sorted(expected_values)
                decision_matched = (
                    sorted(final_values) == sorted(expected_values) if decision else None
                )

            matched = bool(decision_matched if decision_matched is not None else request_matched)
            if matched:
                matched_slot_count += 1
            else:
                mismatched_slots.append(slot_name)
            evidence = decision.get("evidence")
            confidence = self._coerce_float_or_none(decision.get("confidence"))
            slots[slot_name] = {
                "expected": expected_values
                if compare_kind == "time_range"
                else list(expected_values),
                "observed_request": normalized_observed_values,
                "decision_final_value": final_values,
                "matched": matched,
                "request_matched": request_matched,
                "decision_matched": decision_matched,
                "decision_source": decision.get("decision_source"),
                "resolution_code": decision.get("resolution_code"),
                "confidence": confidence,
                "confidence_reasons": decision.get("confidence_reasons")
                if isinstance(decision.get("confidence_reasons"), list)
                else [],
                "evidence_count": len(evidence) if isinstance(evidence, list) else 0,
            }

        evaluated_slot_count = len(slot_specs)
        return {
            "observed": bool(decisions_by_slot),
            "evaluated_slot_count": evaluated_slot_count,
            "matched_slot_count": matched_slot_count,
            "match_rate": round(matched_slot_count / evaluated_slot_count, 4),
            "mismatched_slots": mismatched_slots,
            "slots": slots,
        }

    @staticmethod
    def slot_decisions_by_slot(understanding_trace: Any) -> dict[str, dict[str, Any]]:
        if not isinstance(understanding_trace, dict):
            return {}
        slot_decisions = understanding_trace.get("slot_decisions")
        if not isinstance(slot_decisions, dict):
            return {}
        raw_by_slot = slot_decisions.get("by_slot")
        if isinstance(raw_by_slot, dict):
            return {
                str(slot_name): decision
                for slot_name, decision in raw_by_slot.items()
                if isinstance(decision, dict)
            }
        raw_slots = slot_decisions.get("slots")
        by_slot: dict[str, dict[str, Any]] = {}
        if isinstance(raw_slots, list):
            for item in raw_slots:
                if not isinstance(item, dict):
                    continue
                slot_name = item.get("slot")
                if isinstance(slot_name, str) and slot_name:
                    by_slot[slot_name] = item
        return by_slot

    def normalize_slot_value_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list | tuple | set):
            raw_values = [str(item) for item in value if item is not None]
        elif isinstance(value, str):
            raw_values = [value] if value else []
        else:
            raw_values = [str(value)]
        return self.normalize_semantic_names(raw_values)

    def normalize_semantic_names(self, names: list[str]) -> list[str]:
        return [self.semantic_synonym_map.get(name, name) for name in names]

    @staticmethod
    def normalize_time_range_for_compare(value: Any) -> dict[str, str] | None:
        normalized = normalize_time_range_payload(value)
        if normalized is None:
            return None
        return {
            str(key): str(normalized[key])
            for key in ("start", "end", "grain")
            if normalized.get(key) is not None
        }

    def normalize_filter_conditions_for_compare(
        self,
        value: Any,
        *,
        name_key: str,
    ) -> list[dict[str, Any]] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            return []
        normalized_filters: list[dict[str, Any]] = []
        for item in value:
            if hasattr(item, "model_dump"):
                item = item.model_dump(mode="json")
            if not isinstance(item, dict):
                continue
            raw_name = item.get(name_key)
            if raw_name is None:
                continue
            normalized_name = self.normalize_semantic_names([str(raw_name)])[0]
            normalized_filters.append(
                {
                    name_key: normalized_name,
                    "operator": self.normalize_filter_operator(item.get("operator")),
                    "value": self.normalize_filter_value(item.get("value")),
                }
            )
        return sorted(
            normalized_filters,
            key=lambda item: (
                str(item.get(name_key, "")),
                str(item.get("operator", "")),
                json.dumps(item.get("value"), ensure_ascii=False, sort_keys=True),
            ),
        )

    @staticmethod
    def normalize_filter_operator(value: Any) -> str:
        operator = str(value or "=").strip().upper()
        aliases = {
            "==": "=",
            "EQ": "=",
            "NE": "!=",
            "<>": "!=",
            "LIKE": "LIKE",
            "IN": "IN",
        }
        return aliases.get(operator, operator)

    def normalize_filter_value(self, value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return self.normalize_filter_value(value.model_dump(mode="json"))
        if isinstance(value, dict):
            return {
                str(key): self.normalize_filter_value(item)
                for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            }
        if isinstance(value, list | tuple | set):
            return sorted(
                [self.normalize_filter_value(item) for item in value],
                key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True),
            )
        if isinstance(value, str):
            stripped = value.strip()
            return self.semantic_synonym_map.get(stripped, stripped)
        return value

    @staticmethod
    def _coerce_float_or_none(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
