"""Serialization helpers for understanding summaries and heuristic traces."""

from __future__ import annotations

from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)


class UnderstandingTraceSerializationService:
    """Build stable user-facing summaries and debug trace payloads."""

    @staticmethod
    def build_summary(request: StructuredQueryRequest) -> str:
        metric_text = "、".join(request.metrics) if request.metrics else "记录数"
        dimension_text = "、".join(request.dimensions) if request.dimensions else "不分维度"
        time_text = "未指定"
        if request.time_range:
            time_text = f"{request.time_range['start']} 至 {request.time_range['end']}"
        filter_parts: list[str] = []
        if request.filters:
            filter_parts.append(f"{len(request.filters)} 个维度过滤条件")
        if request.metric_filters:
            filter_parts.append(f"{len(request.metric_filters)} 个指标阈值条件")
        filter_text = f"，并附加 {'、'.join(filter_parts)}" if filter_parts else ""
        limit_text = f"，结果数量限制为前 {request.result_limit} 条" if request.result_limit else ""
        partition_text = (
            f"，按 {'、'.join(request.partition_dimensions)} 分组内排名"
            if request.partition_dimensions
            else ""
        )
        tie_text = (
            "，按含并列名次处理"
            if request.ranking_window_function == "rank"
            else "，按密集名次处理"
            if request.ranking_window_function == "dense_rank"
            else ""
        )
        return (
            f"我理解您想分析 {request.business_object or '业务数据'}，"
            f"核心指标是 {metric_text}，"
            f"维度为 {dimension_text}，"
            f"时间范围为 {time_text}，"
            f"意图属于 {request.intent_type.value}{filter_text}{limit_text}{partition_text}{tie_text}。"
        )

    @staticmethod
    def dump_heuristic_projection(projection: dict[str, Any] | None) -> dict[str, Any]:
        projection = projection or {}
        filters = projection.get("filters") or []
        metric_filters = projection.get("metric_filters") or []
        intent_value = projection.get("intent_type")
        return {
            "intent_type": intent_value.value if isinstance(intent_value, IntentType) else intent_value,
            "business_object": projection.get("business_object"),
            "metrics": list(projection.get("metrics", [])),
            "dimensions": list(projection.get("dimensions", [])),
            "fallback_metrics": list(projection.get("fallback_metrics", [])),
            "fallback_dimensions": list(projection.get("fallback_dimensions", [])),
            "time_range": (
                dict(projection["time_range"])
                if isinstance(projection.get("time_range"), dict)
                else projection.get("time_range")
            ),
            "filters": [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in filters
            ],
            "metric_filters": [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in metric_filters
            ],
            "result_limit": projection.get("result_limit"),
            "partition_dimensions": list(projection.get("partition_dimensions", [])),
            "ranking_order": projection.get("ranking_order"),
            "ranking_window_function": projection.get("ranking_window_function"),
            "comparison_basis": projection.get("comparison_basis"),
            "drilldown_target": projection.get("drilldown_target"),
            "aggregation_mode": projection.get("aggregation_mode"),
            "evidence_expectation": projection.get("evidence_expectation"),
            "assumptions": list(projection.get("assumptions", [])),
        }

    @staticmethod
    def dump_heuristic_signals(heuristic_signals: dict[str, Any] | None) -> dict[str, Any]:
        heuristic_signals = heuristic_signals or {}
        filters = heuristic_signals.get("filters") or []
        metric_filters = heuristic_signals.get("metric_filters") or []
        return {
            "metrics": list(heuristic_signals.get("metrics", [])),
            "metric_candidate_source": heuristic_signals.get("metric_candidate_source"),
            "metric_synonym_hints": list(heuristic_signals.get("metric_synonym_hints", [])),
            "metric_spans": [list(item) for item in heuristic_signals.get("metric_spans", [])],
            "metric_match_trace": list(heuristic_signals.get("metric_match_trace", [])),
            "metric_business_term_hints": list(
                heuristic_signals.get("metric_business_term_hints", [])
            ),
            "dimensions": list(heuristic_signals.get("dimensions", [])),
            "dimension_candidate_source": heuristic_signals.get("dimension_candidate_source"),
            "dimension_synonym_hints": list(heuristic_signals.get("dimension_synonym_hints", [])),
            "dimension_match_trace": list(heuristic_signals.get("dimension_match_trace", [])),
            "dimension_business_term_hints": list(
                heuristic_signals.get("dimension_business_term_hints", [])
            ),
            "metric_filters": [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in metric_filters
            ],
            "filters": [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in filters
            ],
            "result_limit": heuristic_signals.get("result_limit"),
            "detected_intent": (
                detected_intent.value
                if isinstance(
                    detected_intent := heuristic_signals.get("detected_intent"), IntentType
                )
                else detected_intent
            ),
            "intent": (
                intent.value
                if isinstance(intent := heuristic_signals.get("intent"), IntentType)
                else intent
            ),
            "intent_candidate_details": list(heuristic_signals.get("intent_candidate_details", [])),
            "ranking_order": heuristic_signals.get("ranking_order"),
            "ranking_window_function": heuristic_signals.get("ranking_window_function"),
            "partition_dimensions": list(heuristic_signals.get("partition_dimensions", [])),
            "time_range": (
                dict(heuristic_signals["time_range"])
                if isinstance(heuristic_signals.get("time_range"), dict)
                else heuristic_signals.get("time_range")
            ),
            "comparison_basis": heuristic_signals.get("comparison_basis"),
        }

    @staticmethod
    def build_field_level_trace(
        *,
        slot_arbitration: dict[str, dict[str, Any]],
        metric_matches: list[Any],
        dimension_matches: list[Any],
    ) -> dict[str, Any]:
        return {
            "metrics": {
                "heuristic_matches": metric_matches,
                **slot_arbitration["metrics"],
            },
            "dimensions": {
                "heuristic_matches": dimension_matches,
                **slot_arbitration["dimensions"],
            },
            "intent_type": dict(slot_arbitration["intent_type"]),
            "time_range": dict(slot_arbitration["time_range"]),
            "business_object": dict(slot_arbitration["business_object"]),
            "result_limit": dict(slot_arbitration["result_limit"]),
            "partition_dimensions": dict(slot_arbitration["partition_dimensions"]),
            "ranking_order": dict(slot_arbitration["ranking_order"]),
            "ranking_window_function": dict(slot_arbitration["ranking_window_function"]),
            "filters": dict(slot_arbitration["filters"]),
            "metric_filters": dict(slot_arbitration["metric_filters"]),
        }

    @staticmethod
    def build_conflict_trace(
        slot_arbitration: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []
        for slot, view in slot_arbitration.items():
            if view["heuristic_value"] != view["final_value"]:
                conflicts.append(
                    {
                        "slot": slot,
                        "heuristic_value": view["heuristic_value"],
                        "llm_candidate": view["llm_raw_value"],
                        "llm_validated_value": view["llm_normalized_value"],
                        "llm_materialized_value": view["llm_materialized_value"],
                        "final_value": view["final_value"],
                        "resolution": "final_value_selected",
                        "resolution_code": view["resolution_code"],
                    }
                )
        return conflicts

    @staticmethod
    def build_arbitration_trace(
        slot_arbitration: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return [dict(view) for view in slot_arbitration.values()]
