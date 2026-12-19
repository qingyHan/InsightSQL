"""理解澄清策略测试。

覆盖多指标冲突、时间缺失、结构化澄清原因和澄清问题生成。"""

from __future__ import annotations

from app.application.understanding.service import UnderstandingService
from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.models.enums import IntentType
from app.models.schemas import (
    ClarificationQuestion,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
)


def _semantic_config() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales",
                display_name="营收",
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="订单数",
                expression="COUNT(DISTINCT order_id)",
                source_table="sales",
                display_name="订单数",
                default_time_column="order_date",
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
            ),
            SemanticDimensionDefinition(
                name="区域",
                source_table="dim_region",
                column="region_name",
                display_name="区域",
            ),
        ],
        default_entity_table="sales",
    )


def test_structured_reasons_detect_multi_metric_conflict() -> None:
    service = UnderstandingService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收、订单数、库存量和客诉量分别是多少",
        metrics=["营收", "订单数", "库存量", "客诉量"],
    )

    reasons = service.clarification_policy.build_structured_clarification_reasons(
        request,
        _semantic_config(),
        {},
        question="营收、订单数、库存量和客诉量分别是多少",
    )

    assert reasons[0]["slot"] == "metric"
    assert reasons[0]["reason_code"] == "multi_metric_conflict"
    assert reasons[0]["options"] == ["营收", "订单数", "库存量", "客诉量"]


def test_clarification_policy_can_use_explicit_dependencies_without_owner() -> None:
    policy = UnderstandingClarificationPolicy()
    request = StructuredQueryRequest(metrics=["营收", "订单数"])

    reasons = policy.build_structured_clarification_reasons(
        request,
        _semantic_config(),
        {},
        question="营收和订单数分别是多少",
    )

    assert reasons[0]["reason_code"] == "multi_metric_conflict"


def test_structured_reasons_detect_required_time_for_change_analysis() -> None:
    service = UnderstandingService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        source_question="营收为什么下降",
        metrics=["营收"],
    )

    reasons = service.clarification_policy.build_structured_clarification_reasons(
        request,
        _semantic_config(),
        {},
        question="营收为什么下降",
    )

    assert any(
        item["slot"] == "time_range"
        and item["reason_code"] == "time_required_for_change_analysis"
        for item in reasons
    )


def test_clarification_questions_from_reasons_ignores_malformed_payloads() -> None:
    service = UnderstandingService()

    questions = service.clarification_policy.clarification_questions_from_reasons(
        [
            {"slot": "metric", "question": "请选择指标", "options": ["营收"]},
            {"slot": "dimension", "question": None, "options": ["门店"]},
        ]
    )

    assert questions == [
        ClarificationQuestion(key="metric", question="请选择指标", options=["营收"])
    ]
