"""Confidence and uncertainty scoring for understanding results."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.models.query_contracts import (
    StructuredQueryRequest,
)


class UnderstandingConfidenceService:
    """Compute request confidence, slot confidence, and uncertainty traces."""

    def calculate_confidence(
        self,
        request: StructuredQueryRequest,
        *,
        has_parent_request: bool,
        llm_candidate_applied: bool,
        clarification_count: int,
        feedback_penalty: float = 0.0,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        uncertainty_reasons: list[dict[str, Any]] | None = None,
        grounding_issues: list[dict[str, Any]] | None = None,
        active_feedback_signal_count: int = 0,
    ) -> float:
        return float(
            self.build_confidence_breakdown(
                request,
                has_parent_request=has_parent_request,
                llm_candidate_applied=llm_candidate_applied,
                clarification_count=clarification_count,
                feedback_penalty=feedback_penalty,
                slot_arbitration=slot_arbitration,
                uncertainty_reasons=uncertainty_reasons,
                grounding_issues=grounding_issues,
                active_feedback_signal_count=active_feedback_signal_count,
            )["final_confidence"]
        )

    def build_confidence_breakdown(
        self,
        request: StructuredQueryRequest,
        *,
        has_parent_request: bool,
        llm_candidate_applied: bool,
        clarification_count: int,
        feedback_penalty: float = 0.0,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        uncertainty_reasons: list[dict[str, Any]] | None = None,
        grounding_issues: list[dict[str, Any]] | None = None,
        active_feedback_signal_count: int = 0,
    ) -> dict[str, Any]:
        slot_arbitration = slot_arbitration or {}
        uncertainty_reasons = uncertainty_reasons or []
        grounding_issues = grounding_issues or []
        non_global_uncertainty_reasons = [
            item
            for item in uncertainty_reasons
            if isinstance(item, dict) and str(item.get("slot") or "") not in {"", "global"}
        ]
        clarification_pending_count = sum(
            1
            for view in slot_arbitration.values()
            if isinstance(view, dict) and view.get("resolution_code") == "clarification_pending"
        )
        candidate_confidence = 0.0
        for item in uncertainty_reasons:
            if not isinstance(item, dict):
                continue
            if (
                item.get("slot") == "global"
                and item.get("reason_code") == "llm_candidate_low_confidence"
            ):
                try:
                    candidate_confidence = max(
                        0.0,
                        min(float(item.get("confidence", 0.0) or 0.0), 1.0),
                    )
                except (TypeError, ValueError):
                    candidate_confidence = 0.0
                break
        low_confidence_penalty = 0.0
        if candidate_confidence and candidate_confidence < 0.85:
            low_confidence_penalty = min((0.85 - candidate_confidence) * 0.35, 0.18)
        grounding_issue_count = sum(1 for item in grounding_issues if isinstance(item, dict))
        grounding_issue_penalty = min(grounding_issue_count * 0.025, 0.15)
        active_feedback_signal_count = max(0, int(active_feedback_signal_count or 0))
        active_feedback_signal_penalty = min(active_feedback_signal_count * 0.02, 0.08)
        components = {
            "base": 0.55,
            "metrics_bonus": 0.2 if request.metrics else 0.0,
            "time_range_bonus": 0.15 if request.time_range else 0.0,
            "business_object_bonus": 0.1 if request.business_object else 0.0,
            "parent_context_bonus": 0.05 if has_parent_request else 0.0,
            "llm_candidate_bonus": 0.05 if llm_candidate_applied else 0.0,
            "clarification_penalty": min(clarification_count * 0.1, 0.25),
            "uncertainty_conflict_penalty": min(len(non_global_uncertainty_reasons) * 0.04, 0.16),
            "clarification_pending_penalty": min(clarification_pending_count * 0.03, 0.12),
            "low_confidence_penalty": low_confidence_penalty,
            "grounding_issue_penalty": grounding_issue_penalty,
            "active_feedback_signal_penalty": active_feedback_signal_penalty,
            "feedback_penalty": max(0.0, min(feedback_penalty, 0.2)),
            "uncertainty_conflict_count": len(non_global_uncertainty_reasons),
            "clarification_pending_count": clarification_pending_count,
            "grounding_issue_count": grounding_issue_count,
            "active_feedback_signal_count": active_feedback_signal_count,
            "candidate_confidence": candidate_confidence if candidate_confidence else None,
            "model_reported_confidence": (
                max(0.1, min(request.confidence, 0.99)) if request.confidence else None
            ),
        }
        confidence = (
            float(components["base"] or 0.0)
            + float(components["metrics_bonus"] or 0.0)
            + float(components["time_range_bonus"] or 0.0)
            + float(components["business_object_bonus"] or 0.0)
            + float(components["parent_context_bonus"] or 0.0)
            + float(components["llm_candidate_bonus"] or 0.0)
            - float(components["clarification_penalty"] or 0.0)
            - float(components["uncertainty_conflict_penalty"] or 0.0)
            - float(components["clarification_pending_penalty"] or 0.0)
            - float(components["low_confidence_penalty"] or 0.0)
            - float(components["grounding_issue_penalty"] or 0.0)
            - float(components["active_feedback_signal_penalty"] or 0.0)
            - float(components["feedback_penalty"] or 0.0)
        )
        if isinstance(components["model_reported_confidence"], float):
            confidence = max(confidence, components["model_reported_confidence"])
        return {
            "components": components,
            "final_confidence": max(0.1, min(confidence, 0.99)),
        }

    @staticmethod
    def llm_candidate_confidence(llm_candidate: dict[str, Any]) -> float:
        if not isinstance(llm_candidate, dict):
            return 0.0
        try:
            return max(0.0, min(float(llm_candidate.get("confidence", 0) or 0.0), 1.0))
        except (TypeError, ValueError):
            return 0.0

    def build_uncertainty_reason_trace(
        self,
        llm_candidate: dict[str, Any],
        slot_arbitration: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        reasons: list[dict[str, Any]] = []
        candidate_confidence = self.llm_candidate_confidence(llm_candidate)
        if candidate_confidence and candidate_confidence < 0.85:
            reasons.append(
                {
                    "slot": "global",
                    "reason_code": "llm_candidate_low_confidence",
                    "confidence": candidate_confidence,
                }
            )
        for slot in (
            "metrics",
            "dimensions",
            "business_object",
            "time_range",
            "result_limit",
            "partition_dimensions",
            "ranking_order",
            "ranking_window_function",
            "filters",
            "metric_filters",
        ):
            view = slot_arbitration.get(slot, {})
            heuristic_value = view.get("heuristic_value")
            final_value = view.get("final_value")
            if heuristic_value == final_value:
                continue
            reasons.append(
                {
                    "slot": slot,
                    "reason_code": "heuristic_llm_conflict",
                    "heuristic_value": heuristic_value,
                    "llm_materialized_value": view.get("llm_materialized_value"),
                    "final_value": final_value,
                    "confidence": candidate_confidence,
                    "resolution_code": view.get("resolution_code"),
                }
            )
        return reasons

    def build_slot_confidence_map(
        self,
        slot_arbitration: dict[str, dict[str, Any]],
        uncertainty_reasons: list[dict[str, Any]],
        grounding_issues: list[dict[str, Any]],
        feedback_signal_trace: dict[str, Any] | None,
    ) -> dict[str, dict[str, Any]]:
        uncertainty_by_slot: dict[str, list[dict[str, Any]]] = defaultdict(list)
        candidate_confidence = 0.0
        for item in uncertainty_reasons:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "")
            if slot:
                uncertainty_by_slot[slot].append(item)
            if slot == "global" and item.get("reason_code") == "llm_candidate_low_confidence":
                try:
                    candidate_confidence = max(
                        0.0,
                        min(float(item.get("confidence", 0.0) or 0.0), 1.0),
                    )
                except (TypeError, ValueError):
                    candidate_confidence = 0.0

        grounding_slots = {
            str(item.get("slot") or "") for item in grounding_issues if isinstance(item, dict)
        }
        active_signals = (
            feedback_signal_trace.get("signals", [])
            if isinstance(feedback_signal_trace, dict)
            and isinstance(feedback_signal_trace.get("signals"), list)
            else []
        )
        feedback_penalty_by_slot: dict[str, float] = defaultdict(float)
        for signal in active_signals:
            if not isinstance(signal, dict) or not signal.get("active"):
                continue
            signal_type = str(signal.get("signal_type", ""))
            if signal_type == "semantic_object_mismatch":
                feedback_penalty_by_slot["business_object"] = max(
                    feedback_penalty_by_slot["business_object"],
                    0.12,
                )
            elif signal_type == "clarification_slot_frequency":
                slot = self.clarification_slot_name(str(signal.get("slot", "")))
                if slot:
                    feedback_penalty_by_slot[slot] = max(
                        feedback_penalty_by_slot[slot],
                        min(float(signal.get("match_rate", 0.0) or 0.0) * 0.15, 0.15),
                    )
            elif signal_type == "default_metric_fallback_negative":
                feedback_penalty_by_slot["metrics"] = max(
                    feedback_penalty_by_slot["metrics"],
                    min(float(signal.get("match_rate", 0.0) or 0.0) * 0.15, 0.15),
                )

        slot_confidence: dict[str, dict[str, Any]] = {}
        for slot, view in slot_arbitration.items():
            score = 0.92
            reasons: list[str] = []
            resolution_code = str(view.get("resolution_code") or "")
            if resolution_code == "clarification_pending":
                score -= 0.25
                reasons.append("clarification_pending")
            elif resolution_code == "heuristic_fallback":
                score -= 0.08
                reasons.append("heuristic_fallback")

            slot_uncertainty = uncertainty_by_slot.get(slot, [])
            if slot_uncertainty:
                score -= min(len(slot_uncertainty) * 0.18, 0.28)
                reasons.extend(
                    str(item.get("reason_code") or "uncertainty")
                    for item in slot_uncertainty
                    if isinstance(item, dict)
                )

            if candidate_confidence and candidate_confidence < 0.85:
                candidate_penalty = min((0.85 - candidate_confidence) * 0.3, 0.18)
                score -= candidate_penalty
                reasons.append("llm_candidate_low_confidence")

            if slot in grounding_slots:
                score -= 0.15
                reasons.append("grounding_issue")

            feedback_penalty = feedback_penalty_by_slot.get(slot, 0.0)
            if feedback_penalty > 0:
                score -= feedback_penalty
                reasons.append("feedback_signal_penalty")

            slot_confidence[slot] = {
                "score": max(0.1, min(round(score, 4), 0.99)),
                "reasons": list(dict.fromkeys(reasons)),
            }
        return slot_confidence

    @staticmethod
    def feedback_confidence_penalty(signal_effects: list[dict[str, Any]]) -> float:
        penalties = sum(
            1 for item in signal_effects if item.get("effect_type") == "confidence_penalty"
        )
        return min(penalties * 0.08, 0.16)

    @staticmethod
    def clarification_slot_name(slot_key: str) -> str:
        if slot_key == "metric":
            return "metrics"
        if slot_key == "dimension":
            return "dimensions"
        return slot_key
