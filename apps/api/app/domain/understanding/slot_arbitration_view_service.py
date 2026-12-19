"""Slot arbitration trace and view construction for understanding."""

from __future__ import annotations

from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)


class UnderstandingSlotArbitrationViewService:
    """Builds per-slot arbitration views used by traces, confidence, and clarifications."""

    slot_trace_specs: tuple[tuple[str, str, str, str], ...] = (
        ("metrics", "metric", "metrics", "metrics"),
        ("dimensions", "dimension", "dimensions", "dimensions"),
        ("intent_type", "intent_type", "intent", "intent_type"),
        ("time_range", "time_range", "time_range", "time_range"),
        ("business_object", "business_object", "business_object", "business_object"),
        ("result_limit", "result_limit", "result_limit", "result_limit"),
        ("comparison_basis", "comparison_basis", "comparison_basis", "comparison_basis"),
        (
            "partition_dimensions",
            "partition_dimensions",
            "partition_dimensions",
            "partition_dimensions",
        ),
        ("ranking_order", "ranking_order", "ranking_order", "ranking_order"),
        (
            "ranking_window_function",
            "ranking_window_function",
            "ranking_window_function",
            "ranking_window_function",
        ),
        ("drilldown_target", "drilldown_target", "drilldown_target", "drilldown_target"),
        ("aggregation_mode", "aggregation_mode", "aggregation_mode", "aggregation_mode"),
        (
            "evidence_expectation",
            "evidence_expectation",
            "evidence_expectation",
            "evidence_expectation",
        ),
        ("filters", "filters", "filters", "filters"),
        ("metric_filters", "metric_filters", "metric_filters", "metric_filters"),
    )

    def build_views(
        self,
        heuristic_projection: dict[str, Any] | None,
        llm_materialized_request: StructuredQueryRequest | None,
        final_request: StructuredQueryRequest,
        llm_candidate: dict[str, Any],
        validated_llm_candidate: dict[str, Any],
        overrides: dict[str, str],
        clarification_questions: list[ClarificationQuestion],
    ) -> dict[str, dict[str, Any]]:
        clarification_slots = {item.key for item in clarification_questions}
        arbitration_views: dict[str, dict[str, Any]] = {}
        for (
            slot,
            override_key,
            raw_candidate_key,
            validated_candidate_key,
        ) in self.slot_trace_specs:
            raw_value = llm_candidate.get(raw_candidate_key)
            if slot == "intent_type" and raw_value is None:
                raw_value = llm_candidate.get("intent_type")
            heuristic_value = self.projection_slot_value(heuristic_projection, slot)
            llm_materialized_value = (
                self.slot_value(llm_materialized_request, slot)
                if llm_materialized_request is not None
                else None
            )
            final_value = self.slot_value(final_request, slot)
            decision_source = self.slot_decision_source(
                override_key,
                heuristic_value,
                final_value,
                raw_value,
                overrides,
                clarification_slots,
            )
            arbitration_views[slot] = {
                "slot": slot,
                "heuristic_value": heuristic_value,
                "llm_raw_value": raw_value,
                "llm_normalized_value": validated_llm_candidate.get(validated_candidate_key),
                "llm_materialized_value": llm_materialized_value,
                "final_value": final_value,
                "decision_source": decision_source,
                "resolution_code": self.resolve_slot_resolution_code(
                    decision_source=decision_source,
                    heuristic_value=heuristic_value,
                    llm_materialized_value=llm_materialized_value,
                    final_value=final_value,
                ),
                "needs_clarification": override_key in clarification_slots
                or slot in clarification_slots,
            }
        return arbitration_views

    def resolve_slot_resolution_code(
        self,
        *,
        decision_source: str,
        heuristic_value: Any,
        llm_materialized_value: Any,
        final_value: Any,
    ) -> str:
        if decision_source == "manual_override":
            return "manual_override"
        if decision_source == "clarification_required":
            return "clarification_pending"
        if decision_source == "heuristic_fallback":
            return "heuristic_fallback"
        if decision_source == "context_inheritance":
            return "context_retained"
        if self.slot_has_value(final_value) and llm_materialized_value == final_value:
            return "llm_selected"
        if decision_source == "llm_candidate":
            return "llm_arbitrated"
        if heuristic_value == final_value:
            return "heuristic_retained"
        return "final_value_selected"

    def slot_view_has_uncertainty_conflict(self, view: dict[str, Any] | None) -> bool:
        if not isinstance(view, dict):
            return False
        resolution_code = str(view.get("resolution_code") or "")
        if resolution_code not in {"llm_selected", "llm_arbitrated", "clarification_pending"}:
            return False
        heuristic_value = view.get("heuristic_value")
        final_value = view.get("final_value")
        llm_materialized_value = view.get("llm_materialized_value")
        return (
            self.slot_has_value(heuristic_value)
            and self.slot_has_value(final_value)
            and self.slot_has_value(llm_materialized_value)
            and heuristic_value != final_value
        )

    def slot_view_conflict_options(self, view: dict[str, Any] | None) -> list[Any]:
        if not isinstance(view, dict):
            return []
        heuristic_value = view.get("heuristic_value")
        final_value = view.get("final_value")
        if isinstance(heuristic_value, list) or isinstance(final_value, list):
            combined: list[Any] = []
            for value in [*(final_value or []), *(heuristic_value or [])]:
                if value not in combined:
                    combined.append(value)
            return combined[:5]
        options: list[Any] = []
        for value in (final_value, heuristic_value):
            if self.slot_has_value(value) and value not in options:
                options.append(value)
        return options[:5]

    def slot_decision_source(
        self,
        slot: str,
        heuristic_value: Any,
        final_value: Any,
        llm_value: Any,
        overrides: dict[str, str],
        clarification_slots: set[str],
    ) -> str:
        if slot in overrides or (
            slot == "time_range" and {"time_range_start", "time_range_end"} <= set(overrides)
        ):
            return "manual_override"
        if slot in clarification_slots:
            return "clarification_required"
        if heuristic_value != final_value and llm_value not in (None, [], {}):
            return "llm_candidate"
        if heuristic_value != final_value:
            return "context_inheritance"
        if self.slot_has_value(final_value) and llm_value in (None, [], {}):
            return "heuristic_fallback"
        return "heuristic"

    def slot_has_value(self, value: Any) -> bool:
        return value not in (None, "", [], {}, ())

    def slot_value(self, request: StructuredQueryRequest, slot: str) -> Any:
        if slot == "metrics":
            return list(request.metrics)
        if slot == "dimensions":
            return list(request.dimensions)
        if slot == "intent_type":
            return request.intent_type.value
        if slot == "result_limit":
            return request.result_limit
        if slot == "partition_dimensions":
            return list(request.partition_dimensions)
        if slot == "ranking_order":
            return request.ranking_order
        if slot == "ranking_window_function":
            return request.ranking_window_function
        if slot == "filters":
            return [item.model_dump(mode="json") for item in request.filters]
        if slot == "metric_filters":
            return [item.model_dump(mode="json") for item in request.metric_filters]
        return getattr(request, slot, None)

    def projection_slot_value(self, projection: dict[str, Any] | None, slot: str) -> Any:
        projection = projection or {}
        if slot == "metrics":
            return list(projection.get("metrics", []))
        if slot == "dimensions":
            return list(projection.get("dimensions", []))
        if slot == "intent_type":
            value = projection.get("intent_type")
            return value.value if isinstance(value, IntentType) else value
        if slot == "result_limit":
            return projection.get("result_limit")
        if slot == "partition_dimensions":
            return list(projection.get("partition_dimensions", []))
        if slot == "ranking_order":
            return projection.get("ranking_order")
        if slot == "ranking_window_function":
            return projection.get("ranking_window_function")
        if slot == "filters":
            filters = projection.get("filters") or []
            return [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in filters
            ]
        if slot == "metric_filters":
            metric_filters = projection.get("metric_filters") or []
            return [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in metric_filters
            ]
        value = projection.get(slot)
        if slot == "time_range" and isinstance(value, dict):
            return dict(value)
        return value
