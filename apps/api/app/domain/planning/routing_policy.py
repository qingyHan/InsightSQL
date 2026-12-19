"""Planning route scoring and deterministic fast-path policy."""

from __future__ import annotations

from typing import Any

from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)


class PlanningRoutingPolicy:
    """Score plan complexity and decide deterministic planning fast paths."""

    def __init__(
        self,
        understanding_guardrail_policy: PlanningUnderstandingGuardrailPolicy | None = None,
    ) -> None:
        self.understanding_guardrail_policy = (
            understanding_guardrail_policy or PlanningUnderstandingGuardrailPolicy()
        )

    def should_use_deterministic_share_of_total_plan_fast_path(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        baseline_plan: QueryPlan,
    ) -> bool:
        if request.aggregation_mode != "share_of_total":
            return False
        if not request.business_object or not request.metrics or not request.dimensions:
            return False
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        if self.understanding_guardrail_policy.has_low_confidence_slot(
            low_confidence_slots,
            {"dimensions", "business_object", "metrics", "time_range"},
            threshold=0.72,
        ):
            return False
        return any(
            signal.get("code") == "structured_share_of_total"
            and signal.get("decision") in {"expand", "compile_in_sql"}
            for signal in baseline_plan.planning_signal_trace
            if isinstance(signal, dict)
        )

    def should_use_deterministic_ranking_display_plan_fast_path(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        baseline_plan: QueryPlan,
    ) -> bool:
        if request.intent_type != IntentType.RANKING or request.aggregation_mode != "ranking":
            return False
        if not request.business_object or len(request.metrics) < 2 or not request.dimensions:
            return False
        if request.result_limit is not None or request.metric_filters:
            return False
        if baseline_plan.strategy != "single_sql":
            return False
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        if self.understanding_guardrail_policy.has_low_confidence_slot(
            low_confidence_slots,
            {"business_object", "metrics", "dimensions", "ranking_order"},
            threshold=0.72,
        ):
            return False
        return any(
            signal.get("code") == "structured_aggregation_mode"
            and signal.get("decision") in {"compile_in_sql", "single_sql"}
            for signal in baseline_plan.planning_signal_trace
            if isinstance(signal, dict)
        ) or request.ranking_order in {"asc", "desc"}

    def should_use_deterministic_comparison_reason_plan_fast_path(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        baseline_plan: QueryPlan,
    ) -> bool:
        if request.intent_type not in {IntentType.REASON, IntentType.ANOMALY}:
            return False
        if request.comparison_basis != "period_over_period":
            return False
        if not request.business_object or not request.metrics or not request.time_range:
            return False
        if request.dimensions:
            return False
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        if self.understanding_guardrail_policy.has_low_confidence_slot(
            low_confidence_slots,
            {"business_object", "metrics", "time_range", "comparison_basis"},
            threshold=0.72,
        ):
            return False
        return any(
            signal.get("code") == "structured_comparison_basis"
            and signal.get("decision") == "expand"
            for signal in baseline_plan.planning_signal_trace
            if isinstance(signal, dict)
        )

    @staticmethod
    def decomposition_score(question: str, request: StructuredQueryRequest) -> int:
        score = 0
        has_reasoning_cue = any(
            keyword in question for keyword in ["原因", "为什么", "贡献", "构成", "归因", "拖累"]
        )
        has_anomaly_cue = any(
            keyword in question for keyword in ["异常", "风险", "波动", "下滑", "问题"]
        )
        if request.comparison_basis:
            score += 1
        if request.aggregation_mode == "share_of_total":
            score += 1
        if request.drilldown_target:
            score += 1
        if request.evidence_expectation == "strict":
            score += 1
        if has_reasoning_cue:
            score += 1
        elif has_anomaly_cue:
            score += 1
        if len(request.dimensions) >= 2:
            score += 1
        if request.intent_type == IntentType.REASON:
            score += 1
        elif request.intent_type == IntentType.ANOMALY and has_reasoning_cue:
            score += 1
        if any(keyword in question for keyword in ["继续", "再按", "展开"]):
            score += 1
        return score

    @staticmethod
    def route_score(
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        decomposition_score: int,
    ) -> int:
        score = 0
        if len(grounded_context.get("candidate_tables", [])) > 5:
            score += 1
        if len(request.metrics) > 2:
            score += 1
        if request.comparison_basis and request.time_range:
            score += 1
        if request.aggregation_mode == "share_of_total":
            score += 1
        if request.drilldown_target:
            score += 1
        if request.evidence_expectation == "strict":
            score += 1
        if decomposition_score >= 2:
            score += 1
        if request.requires_clarification or request.intent_type in {
            IntentType.REASON,
            IntentType.ANOMALY,
        }:
            score += 1
        return score
