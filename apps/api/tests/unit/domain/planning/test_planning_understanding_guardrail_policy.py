"""Understanding 到 planning guardrail 策略测试。

覆盖低置信 slot、window ranking、comparison 和 drilldown 扩展抑制规则。"""

from __future__ import annotations

from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.enums import IntentType
from app.models.schemas import StructuredQueryRequest


def test_low_confidence_slots_are_normalized_and_sorted() -> None:
    policy = PlanningUnderstandingGuardrailPolicy()

    slots = policy.understanding_low_confidence_slots(
        {
            "understanding_low_confidence_slots": [
                {"slot": "metrics", "score": 0.7, "reasons": ["ambiguous metric"]},
                {"slot": "dimensions", "score": 0.41, "reasons": [None, "weak match"]},
                {"slot": "", "score": 0.1},
                "invalid",
            ]
        }
    )

    assert slots == [
        {"slot": "dimensions", "score": 0.41, "reasons": ["weak match"]},
        {"slot": "metrics", "score": 0.7, "reasons": ["ambiguous metric"]},
    ]


def test_window_ranking_guardrail_suppresses_low_confidence_window_expansion() -> None:
    policy = PlanningUnderstandingGuardrailPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        result_limit=10,
        partition_dimensions=["region_name"],
        ranking_window_function="dense_rank",
    )
    low_confidence_slots = [
        {"slot": "partition_dimensions", "score": 0.61, "reasons": ["weak partition"]},
        {"slot": "metrics", "score": 0.82, "reasons": []},
    ]

    metadata = policy.window_ranking_guardrail_metadata(request, low_confidence_slots)

    assert policy.should_suppress_window_ranking(request, low_confidence_slots) is True
    assert metadata is not None
    assert metadata["code"] == "understanding_low_confidence_window_ranking_suppressed"
    assert metadata["suppressed_path"] == "window_ranking"


def test_comparison_and_drilldown_suppression_rules_are_scoped() -> None:
    policy = PlanningUnderstandingGuardrailPolicy()
    comparison_request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-02-01"},
        comparison_basis="period_over_period",
    )
    low_confidence_slots = [
        {"slot": "comparison_basis", "score": 0.71, "reasons": ["weak cue"]},
        {"slot": "dimensions", "score": 0.6, "reasons": ["ambiguous dimension"]},
    ]

    assert policy.should_suppress_comparison_step(
        comparison_request, low_confidence_slots
    )
    assert policy.should_suppress_comparison_rollup(
        comparison_request, low_confidence_slots
    )
    assert policy.should_suppress_drilldown_expansion(
        comparison_request, low_confidence_slots
    )


def test_explanation_is_augmented_only_when_guardrails_suppress_expansion() -> None:
    policy = PlanningUnderstandingGuardrailPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        result_limit=5,
        ranking_window_function="rank",
    )
    low_confidence_slots = [{"slot": "dimensions", "score": 0.6, "reasons": []}]

    explanation = policy.augment_explanation_with_understanding_uncertainty(
        "采用排名查询。",
        request,
        low_confidence_slots,
        suppress_comparison_step=False,
        suppress_comparison_rollup=False,
        suppress_drilldown_expansion=False,
        suppress_window_ranking=True,
    )

    assert "窗口排名" in explanation
    assert "维度（0.60）" in explanation
    assert (
        policy.augment_explanation_with_understanding_uncertainty(
            "采用排名查询。",
            request,
            low_confidence_slots,
            suppress_comparison_step=False,
            suppress_comparison_rollup=False,
            suppress_drilldown_expansion=False,
            suppress_window_ranking=False,
        )
        == "采用排名查询。"
    )
