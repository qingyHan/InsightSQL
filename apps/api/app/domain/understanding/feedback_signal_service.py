"""Runtime feedback signal consumption for understanding."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)


class UnderstandingFeedbackSignalService:
    """Normalize and apply feedback signals to understanding candidates."""

    def build_feedback_signal_trace(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        trace = payload if isinstance(payload, dict) else {}
        signals = trace.get("signals", []) if isinstance(trace.get("signals"), list) else []
        summary = trace.get("summary", {}) if isinstance(trace.get("summary"), dict) else {}
        return {
            "scope": trace.get("scope", {}) if isinstance(trace.get("scope"), dict) else {},
            "signals": signals,
            "summary": {
                "signal_count": int(summary.get("signal_count", len(signals)) or 0),
                "active_signal_count": int(
                    summary.get(
                        "active_signal_count",
                        sum(1 for item in signals if isinstance(item, dict) and item.get("active")),
                    )
                    or 0
                ),
                "active_signal_types": [
                    str(item.get("signal_type"))
                    for item in signals
                    if isinstance(item, dict) and item.get("active")
                ],
                "negative_feedback_sample_count": int(
                    summary.get("negative_feedback_sample_count", 0) or 0
                ),
                "clarification_session_sample_count": int(
                    summary.get("clarification_session_sample_count", 0) or 0
                ),
            },
        }

    def safe_build_feedback_signal_trace(
        self,
        feedback_signal_builder: Callable[
            [StructuredQueryRequest, list[ClarificationQuestion]], dict[str, Any] | None
        ]
        | None,
        structured_request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
    ) -> dict[str, Any]:
        if feedback_signal_builder is None:
            return self.build_feedback_signal_trace(None)
        try:
            payload = feedback_signal_builder(
                structured_request.model_copy(deep=True), clarification_questions
            )
        except Exception as exc:
            return {
                "scope": {},
                "signals": [],
                "summary": {
                    "signal_count": 0,
                    "active_signal_count": 0,
                    "active_signal_types": [],
                    "negative_feedback_sample_count": 0,
                    "clarification_session_sample_count": 0,
                    "error": str(exc),
                },
            }
        return self.build_feedback_signal_trace(payload)

    def apply_feedback_signals(
        self,
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
        feedback_signal_trace: dict[str, Any],
    ) -> list[dict[str, Any]]:
        signals = (
            feedback_signal_trace.get("signals", [])
            if isinstance(feedback_signal_trace.get("signals"), list)
            else []
        )
        active_signals = [item for item in signals if isinstance(item, dict) and item.get("active")]
        effects: list[dict[str, Any]] = []
        if not active_signals:
            return effects

        priority_by_slot: dict[str, float] = {}
        for signal in active_signals:
            signal_type = str(signal.get("signal_type", ""))
            if signal_type == "default_metric_fallback_negative" and not request.metrics:
                request.assumptions = list(
                    dict.fromkeys(
                        [
                            *request.assumptions,
                            "历史相似问题里，默认记录数指标经常被否定，本次优先保留指标澄清。",
                        ]
                    )
                )
                priority_by_slot["metric"] = max(
                    priority_by_slot.get("metric", 0.0),
                    float(signal.get("match_rate", 0.0) or 0.0),
                )
                effects.append(
                    {
                        "signal_type": signal_type,
                        "effect_type": "clarification_priority",
                        "target": "metric",
                    }
                )
            elif signal_type == "clarification_slot_frequency":
                slot = signal.get("slot")
                if isinstance(slot, str) and slot:
                    priority_by_slot[slot] = max(
                        priority_by_slot.get(slot, 0.0),
                        float(signal.get("match_rate", 0.0) or 0.0),
                    )
                    effects.append(
                        {
                            "signal_type": signal_type,
                            "effect_type": "clarification_priority",
                            "target": slot,
                        }
                    )
            elif signal_type == "semantic_object_mismatch":
                request.assumptions = list(
                    dict.fromkeys(
                        [
                            *request.assumptions,
                            f"历史相似问题在 {request.business_object or '当前对象'} 上出现过语义偏差，本次降低自动识别置信度。",
                        ]
                    )
                )
                effects.append(
                    {
                        "signal_type": signal_type,
                        "effect_type": "confidence_penalty",
                        "target": request.business_object or "business_object",
                    }
                )

        if priority_by_slot:
            ordered_questions = sorted(
                clarification_questions,
                key=lambda item: (
                    -(priority_by_slot.get(item.key, 0.0)),
                    item.key,
                ),
            )
            clarification_questions[:] = ordered_questions
        return effects

    def slot_conflicts_between_requests(
        self,
        heuristic_projection: dict[str, Any] | None,
        llm_request: StructuredQueryRequest,
        slot_name: str,
    ) -> bool:
        return self.slot_has_value(
            self.projection_slot_value(heuristic_projection, slot_name)
        ) and (
            self.projection_slot_value(heuristic_projection, slot_name)
            != self.slot_value(llm_request, slot_name)
        )

    def adopt_heuristic_slot_for_rerank(
        self,
        reranked_request: StructuredQueryRequest,
        heuristic_projection: dict[str, Any] | None,
        slot_name: str,
    ) -> bool:
        heuristic_value = self.projection_slot_value(heuristic_projection, slot_name)
        if not self.slot_has_value(heuristic_value):
            return False
        if slot_name == "metrics":
            reranked_request.metrics = list(
                heuristic_projection.get("metrics", [])
                if isinstance(heuristic_projection, dict)
                else []
            )
            return True
        if slot_name == "dimensions":
            reranked_request.dimensions = list(
                heuristic_projection.get("dimensions", [])
                if isinstance(heuristic_projection, dict)
                else []
            )
            return True
        if slot_name == "business_object":
            reranked_request.business_object = (
                heuristic_projection.get("business_object")
                if isinstance(heuristic_projection, dict)
                else None
            )
            return True
        if slot_name == "time_range":
            reranked_request.time_range = (
                dict(heuristic_projection["time_range"])
                if isinstance(heuristic_projection, dict)
                and isinstance(heuristic_projection.get("time_range"), dict)
                else None
            )
            return True
        return False

    def apply_feedback_candidate_rerank(
        self,
        heuristic_projection: dict[str, Any] | None,
        llm_request: StructuredQueryRequest,
        feedback_signal_trace: dict[str, Any],
        *,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[StructuredQueryRequest, list[dict[str, Any]]]:
        reranked_request = llm_request.model_copy(deep=True)
        slot_confidence = slot_confidence or {}
        signals = (
            feedback_signal_trace.get("signals", [])
            if isinstance(feedback_signal_trace.get("signals"), list)
            else []
        )
        active_signals = [item for item in signals if isinstance(item, dict) and item.get("active")]
        if not active_signals:
            return reranked_request, []

        effects: list[dict[str, Any]] = []
        slot_name_by_signal = {
            "metric": "metrics",
            "dimension": "dimensions",
            "business_object": "business_object",
            "time_range": "time_range",
        }
        prioritized_signals: list[tuple[float, dict[str, Any], str | None]] = []
        for signal in active_signals:
            signal_type = str(signal.get("signal_type", ""))
            slot_name: str | None
            if signal_type == "semantic_object_mismatch":
                slot_name = "business_object"
            elif signal_type == "clarification_slot_frequency":
                slot_name = slot_name_by_signal.get(str(signal.get("slot", ""))) or None
            elif signal_type == "default_metric_fallback_negative":
                slot_name = "metrics"
            else:
                slot_name = None
            score = float(slot_confidence.get(slot_name or "", {}).get("score", 0.99))
            prioritized_signals.append((score, signal, slot_name))

        for slot_score, signal, slot_name in sorted(prioritized_signals, key=lambda item: item[0]):
            signal_type = str(signal.get("signal_type", ""))
            if signal_type == "semantic_object_mismatch":
                if slot_score >= 0.78:
                    continue
                if self.slot_conflicts_between_requests(
                    heuristic_projection, reranked_request, "business_object"
                ) and self.adopt_heuristic_slot_for_rerank(
                    reranked_request, heuristic_projection, "business_object"
                ):
                    reranked_request.assumptions = self.merge_string_values(
                        reranked_request.assumptions,
                        ["历史反馈提示业务对象容易漂移，本次优先保留启发式识别的业务主体。"],
                    )
                    effects.append(
                        {
                            "signal_type": signal_type,
                            "effect_type": "candidate_rerank",
                            "target": "business_object",
                            "strategy": "prefer_heuristic_slot",
                            "slot_confidence": slot_score,
                        }
                    )
            elif signal_type == "clarification_slot_frequency":
                slot = str(signal.get("slot", ""))
                match_rate = float(signal.get("match_rate", 0.0) or 0.0)
                if not slot_name or match_rate < 0.6 or slot_score >= 0.78:
                    continue
                if self.slot_conflicts_between_requests(
                    heuristic_projection, reranked_request, slot_name
                ) and self.adopt_heuristic_slot_for_rerank(
                    reranked_request, heuristic_projection, slot_name
                ):
                    reranked_request.assumptions = self.merge_string_values(
                        reranked_request.assumptions,
                        [f"历史反馈显示 {slot} 槽位经常需要确认，本次优先保留启发式候选。"],
                    )
                    effects.append(
                        {
                            "signal_type": signal_type,
                            "effect_type": "candidate_rerank",
                            "target": slot,
                            "strategy": "prefer_heuristic_slot",
                            "slot_confidence": slot_score,
                        }
                    )
            elif signal_type == "default_metric_fallback_negative":
                match_rate = float(signal.get("match_rate", 0.0) or 0.0)
                if slot_score >= 0.78 or match_rate < 0.6:
                    continue
                if self.slot_conflicts_between_requests(
                    heuristic_projection, reranked_request, "metrics"
                ) and self.adopt_heuristic_slot_for_rerank(
                    reranked_request, heuristic_projection, "metrics"
                ):
                    reranked_request.assumptions = self.merge_string_values(
                        reranked_request.assumptions,
                        ["历史反馈提示默认指标回退风险较高，本次优先保留启发式识别的指标。"],
                    )
                    effects.append(
                        {
                            "signal_type": signal_type,
                            "effect_type": "candidate_rerank",
                            "target": "metric",
                            "strategy": "prefer_heuristic_slot",
                            "slot_confidence": slot_score,
                        }
                    )
        return reranked_request, effects

    @staticmethod
    def has_active_feedback_signals(feedback_signal_trace: dict[str, Any] | None) -> bool:
        if not isinstance(feedback_signal_trace, dict):
            return False
        summary = feedback_signal_trace.get("summary", {})
        if isinstance(summary, dict) and int(summary.get("active_signal_count", 0) or 0) > 0:
            return True
        return False

    @staticmethod
    def merge_string_values(current_values: list[str], extra_values: list[str]) -> list[str]:
        return list(
            dict.fromkeys(
                value
                for value in [*current_values, *extra_values]
                if isinstance(value, str) and value
            )
        )

    @staticmethod
    def slot_has_value(value: Any) -> bool:
        if value in (None, "", [], {}, ()):
            return False
        return True

    @staticmethod
    def slot_value(request: StructuredQueryRequest, slot: str) -> Any:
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

    @staticmethod
    def projection_slot_value(projection: dict[str, Any] | None, slot: str) -> Any:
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
            return []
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
