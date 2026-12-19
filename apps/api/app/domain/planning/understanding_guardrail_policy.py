"""Planning guardrails derived from understanding confidence signals."""

from __future__ import annotations

from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)


class PlanningUnderstandingGuardrailPolicy:
    """Decide when low-confidence understanding should suppress plan expansion."""

    @staticmethod
    def requires_comparison_rollup(request: StructuredQueryRequest) -> bool:
        return bool(request.comparison_basis and request.dimensions)

    @staticmethod
    def low_confidence_slot_details(
        low_confidence_slots: list[dict[str, Any]],
        target_slots: set[str],
    ) -> list[dict[str, Any]]:
        details: list[dict[str, Any]] = []
        for item in low_confidence_slots:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            if slot not in target_slots:
                continue
            details.append(
                {
                    "slot": slot,
                    "score": item.get("score"),
                    "reasons": list(item.get("reasons", []))
                    if isinstance(item.get("reasons"), list)
                    else [],
                }
            )
        return details

    @staticmethod
    def understanding_low_confidence_slots(
        grounded_context: dict[str, Any],
    ) -> list[dict[str, Any]]:
        payload = (
            grounded_context.get("understanding_low_confidence_slots", [])
            if isinstance(grounded_context, dict)
            else []
        )
        if not isinstance(payload, list):
            return []
        slots: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            if not slot:
                continue
            score = item.get("score")
            slots.append(
                {
                    "slot": slot,
                    "score": float(score) if isinstance(score, (int, float)) else None,
                    "reasons": [
                        str(reason)
                        for reason in item.get("reasons", [])
                        if isinstance(reason, str) and reason
                    ],
                }
            )
        slots.sort(
            key=lambda entry: (
                (entry.get("score") if isinstance(entry.get("score"), (int, float)) else 0.99),
                str(entry.get("slot") or ""),
            )
        )
        return slots

    @staticmethod
    def has_low_confidence_slot(
        low_confidence_slots: list[dict[str, Any]],
        slot_names: set[str],
        *,
        threshold: float,
    ) -> bool:
        for item in low_confidence_slots:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            score = item.get("score")
            if slot in slot_names and isinstance(score, (int, float)) and float(score) < threshold:
                return True
        return False

    def should_suppress_comparison_step(
        self,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
    ) -> bool:
        if not request.comparison_basis or not request.time_range:
            return False
        return self.has_low_confidence_slot(
            low_confidence_slots,
            {"comparison_basis", "time_range", "business_object"},
            threshold=0.72,
        )

    def should_suppress_comparison_rollup(
        self,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
    ) -> bool:
        if not self.requires_comparison_rollup(request):
            return False
        return self.has_low_confidence_slot(
            low_confidence_slots,
            {"dimensions", "business_object", "metrics"},
            threshold=0.72,
        )

    def should_suppress_drilldown_expansion(
        self,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
    ) -> bool:
        if not request.dimensions:
            return False
        return self.has_low_confidence_slot(
            low_confidence_slots,
            {"dimensions", "business_object", "time_range", "metrics"},
            threshold=0.72,
        )

    def should_suppress_window_ranking(
        self,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
    ) -> bool:
        ranking_window_requested = bool(
            request.intent_type == IntentType.RANKING
            and request.metrics
            and request.result_limit
            and (
                request.partition_dimensions
                or (request.ranking_window_function or "row_number") in {"rank", "dense_rank"}
            )
        )
        if not ranking_window_requested:
            return False
        return self.has_low_confidence_slot(
            low_confidence_slots,
            {
                "partition_dimensions",
                "ranking_order",
                "ranking_window_function",
                "result_limit",
                "dimensions",
                "business_object",
                "metrics",
            },
            threshold=0.72,
        )

    @staticmethod
    def format_understanding_slot_labels(
        low_confidence_slots: list[dict[str, Any]],
        *,
        limit: int = 2,
    ) -> list[str]:
        labels = {
            "intent_type": "意图",
            "metrics": "指标",
            "dimensions": "维度",
            "time_range": "时间范围",
            "business_object": "业务对象",
            "comparison_basis": "对比基准",
        }
        fragments: list[str] = []
        for item in low_confidence_slots[:limit]:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            if not slot:
                continue
            score = item.get("score")
            label = labels.get(slot, slot)
            if isinstance(score, (int, float)):
                fragments.append(f"{label}（{float(score):.2f}）")
            else:
                fragments.append(label)
        return fragments

    def augment_explanation_with_understanding_uncertainty(
        self,
        explanation: str,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_comparison_step: bool,
        suppress_comparison_rollup: bool,
        suppress_drilldown_expansion: bool,
        suppress_window_ranking: bool,
    ) -> str:
        suppressed_actions: list[str] = []
        if request.comparison_basis and request.time_range and suppress_comparison_step:
            suppressed_actions.append("对比基线")
        elif self.requires_comparison_rollup(request) and suppress_comparison_rollup:
            suppressed_actions.append("对比拆解")
        if request.dimensions and suppress_drilldown_expansion:
            suppressed_actions.append("自动下钻")
        if request.intent_type == IntentType.RANKING and suppress_window_ranking:
            suppressed_actions.append("窗口排名")
        if not suppressed_actions:
            return explanation
        slot_fragments = self.format_understanding_slot_labels(
            low_confidence_slots, limit=2
        )
        slot_detail = f"（低置信槽位：{'、'.join(slot_fragments)}）" if slot_fragments else ""
        return (
            f"{explanation} 理解阶段仍存在关键低置信槽位{slot_detail}，"
            f"当前先不自动扩展{'、'.join(suppressed_actions)}，优先保持保守规划。"
        )

    def window_ranking_guardrail_metadata(
        self,
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        if not self.should_suppress_window_ranking(request, low_confidence_slots):
            return None
        slot_labels = self.format_understanding_slot_labels(low_confidence_slots, limit=3)
        return {
            "code": "understanding_low_confidence_window_ranking_suppressed",
            "message": (
                "理解阶段的分组排名槽位仍低置信，当前已保守抑制窗口排名 compiler 主链。"
                + (f" 低置信槽位：{'、'.join(slot_labels)}。" if slot_labels else "")
            ),
            "low_confidence_slots": slot_labels,
            "suppressed_path": "window_ranking",
        }
