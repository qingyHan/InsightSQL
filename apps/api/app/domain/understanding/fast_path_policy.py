"""Deterministic understanding fast-path policy and trace builders."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)


class UnderstandingFastPathPolicy:
    """Decide and describe deterministic understanding paths that skip LLM fusion."""

    _TRACE_SPECS = {
        "deterministic_share_of_total_fast_path": {
            "model": "deterministic-share-of-total",
            "message": "高置信贡献/构成/占比问题已由确定性语义解析覆盖，跳过远程 LLM 融合。",
        },
        "deterministic_ranking_display_fast_path": {
            "model": "deterministic-ranking-display",
            "message": "高置信多指标排名展示问题已由确定性语义解析覆盖，跳过远程 LLM 融合。",
        },
        "deterministic_ambiguous_reason_fast_path": {
            "model": "deterministic-ambiguous-reason",
            "message": "缺少明确维度的原因/变化问题已由确定性语义解析覆盖，跳过远程 LLM 维度推断。",
        },
    }

    @staticmethod
    def should_use_share_of_total(projection: Mapping[str, Any]) -> bool:
        if projection.get("aggregation_mode") != "share_of_total":
            return False
        metric_backstop = list(projection.get("metrics") or projection.get("fallback_metrics") or [])
        dimension_backstop = list(
            projection.get("dimensions") or projection.get("fallback_dimensions") or []
        )
        intent_type = projection.get("intent_type")
        return bool(
            metric_backstop
            and dimension_backstop
            and projection.get("business_object")
            and isinstance(intent_type, IntentType)
            and intent_type != IntentType.UNKNOWN
        )

    @staticmethod
    def should_use_ranking_display(question: str, projection: Mapping[str, Any]) -> bool:
        if projection.get("intent_type") != IntentType.RANKING:
            return False
        if projection.get("aggregation_mode") != "ranking":
            return False
        metrics = list(projection.get("metrics") or projection.get("fallback_metrics") or [])
        dimensions = list(projection.get("dimensions") or projection.get("fallback_dimensions") or [])
        if len(metrics) < 2 or not dimensions or not projection.get("business_object"):
            return False
        if projection.get("result_limit") is not None or projection.get("metric_filters"):
            return False
        normalized_question = question.strip()
        if not normalized_question or "排名" not in normalized_question:
            return False
        return any(
            term in normalized_question for term in ("显示", "对应", "分别", "同时", "以及", "和")
        )

    @staticmethod
    def should_use_ambiguous_reason(
        *,
        is_ambiguous_reason_without_dimension: bool,
        request: StructuredQueryRequest,
    ) -> bool:
        if not is_ambiguous_reason_without_dimension:
            return False
        return bool(request.metrics and request.business_object)

    def llm_trace(self, reason: str) -> dict[str, Any]:
        spec = self._TRACE_SPECS[reason]
        return {
            "stage": "understanding",
            "provider": "heuristic_fast_path",
            "model": spec["model"],
            "attempts": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "llm_fusion_applied": False,
            "reason": reason,
            "message": spec["message"],
        }

    @staticmethod
    def analysis_stage_trace(reason: str) -> list[dict[str, Any]]:
        return [
            {
                "stage": "build_llm_candidate",
                "status": "skipped",
                "reason": reason,
                "llm_candidate_present": False,
            },
            {
                "stage": "validate_normalize_llm_candidate",
                "status": "skipped",
                "reason": reason,
            },
            {
                "stage": "heuristic_fallback_guardrail",
                "status": "applied",
                "reason": reason,
            },
            {
                "stage": "final_arbitration",
                "status": "completed",
                "decision_source": reason,
            },
        ]
