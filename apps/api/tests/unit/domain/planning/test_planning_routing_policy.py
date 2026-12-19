"""Planning 路由策略测试。

覆盖复杂推理评分以及 share、ranking、comparison 快路径准入规则。"""

from __future__ import annotations

from app.domain.planning.routing_policy import PlanningRoutingPolicy
from app.models.enums import IntentType
from app.models.schemas import QueryPlan, StructuredQueryRequest


def test_route_policy_scores_complex_reasoning_requests() -> None:
    policy = PlanningRoutingPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
        requires_clarification=True,
    )
    grounded_context = {
        "candidate_tables": [
            {"name": f"table_{index}", "columns": []} for index in range(6)
        ]
    }

    decomposition_score = policy.decomposition_score(
        "上个月为什么营收和毛利同时下滑，需要进一步拆解原因",
        request,
    )
    route_score = policy.route_score(request, grounded_context, decomposition_score)

    assert decomposition_score >= 2
    assert route_score >= 4


def test_share_of_total_fast_path_requires_confident_structured_signal() -> None:
    policy = PlanningRoutingPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["region_name"],
        aggregation_mode="share_of_total",
    )
    baseline_plan = QueryPlan(
        strategy="single_sql",
        planning_signal_trace=[
            {"code": "structured_share_of_total", "decision": "expand"}
        ],
    )

    assert policy.should_use_deterministic_share_of_total_plan_fast_path(
        request, {}, baseline_plan
    )
    assert not policy.should_use_deterministic_share_of_total_plan_fast_path(
        request,
        {"understanding_low_confidence_slots": [{"slot": "dimensions", "score": 0.5}]},
        baseline_plan,
    )


def test_ranking_display_fast_path_accepts_explicit_ranking_order() -> None:
    policy = PlanningRoutingPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue", "order_count"],
        dimensions=["store_name"],
        aggregation_mode="ranking",
        ranking_order="desc",
    )
    baseline_plan = QueryPlan(strategy="single_sql")

    assert policy.should_use_deterministic_ranking_display_plan_fast_path(
        request, {}, baseline_plan
    )


def test_comparison_reason_fast_path_requires_period_over_period_expansion_signal() -> None:
    policy = PlanningRoutingPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="orders",
        metrics=["total_revenue"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    baseline_plan = QueryPlan(
        strategy="multi_step",
        planning_signal_trace=[
            {"code": "structured_comparison_basis", "decision": "expand"}
        ],
    )

    assert policy.should_use_deterministic_comparison_reason_plan_fast_path(
        request, {}, baseline_plan
    )
    baseline_plan.planning_signal_trace[0]["decision"] = "suppressed"
    assert not policy.should_use_deterministic_comparison_reason_plan_fast_path(
        request, {}, baseline_plan
    )
