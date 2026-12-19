"""Planning 风险 flag 构建测试。

覆盖 grounding、低置信、logical plan validation 错误映射和去重。"""

from __future__ import annotations

from app.application.planning.service import PlanningService
from app.models.enums import IntentType
from app.models.schemas import LogicalPlan, QueryPlan, StructuredQueryRequest


def test_risk_builder_maps_grounding_and_low_confidence_flags() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收是多少",
        metrics=["营收"],
        requires_clarification=True,
    )
    plan = QueryPlan(strategy="single_sql", decomposition_score=2)

    flags = service.risk_flag_builder.build(
        request,
        {
            "token_stats": {"trimmed": True},
            "required_tables": ["sales", "stores"],
            "join_path_candidates": [],
            "understanding_low_confidence_slots": [
                {"slot": "metrics", "score": 0.42, "reasons": ["llm_conflict"]}
            ],
        },
        plan,
    )
    codes = [item["code"] for item in flags]

    assert codes == [
        "grounding_trimmed",
        "join_path_unresolved",
        "request_requires_clarification",
        "complex_question_single_sql",
        "understanding_low_confidence_slot",
    ]
    confidence_flag = flags[-1]
    assert confidence_flag["severity"] == "high"
    assert confidence_flag["score"] == 0.42


def test_risk_builder_maps_logical_plan_validation_errors_and_dedupes() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"])
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            validation_errors=["logical_plan 出现循环依赖", "logical_plan 出现循环依赖"],
        ),
    )

    flags = service.risk_flag_builder.build(request, {}, plan)

    assert [item["code"] for item in flags] == [
        "logical_plan_cycle",
        "logical_plan_validation_pending",
    ]
