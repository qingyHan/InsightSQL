"""理解快路径策略测试。

覆盖 share、ranking、ambiguous reason 快路径准入和 stage trace 契约。"""

from __future__ import annotations

from app.domain.understanding.fast_path_policy import UnderstandingFastPathPolicy
from app.models.enums import IntentType
from app.models.schemas import StructuredQueryRequest


def test_share_of_total_fast_path_requires_structured_projection_backstops() -> None:
    policy = UnderstandingFastPathPolicy()

    assert policy.should_use_share_of_total(
        {
            "aggregation_mode": "share_of_total",
            "metrics": ["total_revenue"],
            "dimensions": ["region_name"],
            "business_object": "orders",
            "intent_type": IntentType.OVERVIEW,
        }
    )
    assert not policy.should_use_share_of_total(
        {
            "aggregation_mode": "share_of_total",
            "metrics": ["total_revenue"],
            "dimensions": [],
            "business_object": "orders",
            "intent_type": IntentType.OVERVIEW,
        }
    )


def test_ranking_display_fast_path_requires_multi_metric_display_cue() -> None:
    policy = UnderstandingFastPathPolicy()
    projection = {
        "intent_type": IntentType.RANKING,
        "aggregation_mode": "ranking",
        "metrics": ["total_revenue", "order_count"],
        "dimensions": ["store_name"],
        "business_object": "orders",
    }

    assert policy.should_use_ranking_display("显示营收和订单数排名", projection)
    assert not policy.should_use_ranking_display("营收排名前十", projection)


def test_ambiguous_reason_fast_path_requires_ambiguous_reason_and_metric_anchor() -> None:
    policy = UnderstandingFastPathPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="orders",
        metrics=["total_revenue"],
    )

    assert policy.should_use_ambiguous_reason(
        is_ambiguous_reason_without_dimension=True,
        request=request,
    )
    assert not policy.should_use_ambiguous_reason(
        is_ambiguous_reason_without_dimension=False,
        request=request,
    )


def test_fast_path_trace_builders_keep_stage_contract() -> None:
    policy = UnderstandingFastPathPolicy()

    trace = policy.llm_trace("deterministic_ranking_display_fast_path")
    stage_trace = policy.analysis_stage_trace("deterministic_ranking_display_fast_path")

    assert trace["provider"] == "heuristic_fast_path"
    assert trace["model"] == "deterministic-ranking-display"
    assert trace["reason"] == "deterministic_ranking_display_fast_path"
    assert [item["stage"] for item in stage_trace] == [
        "build_llm_candidate",
        "validate_normalize_llm_candidate",
        "heuristic_fallback_guardrail",
        "final_arbitration",
    ]
