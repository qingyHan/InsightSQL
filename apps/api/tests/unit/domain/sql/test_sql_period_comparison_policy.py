"""SQL 周期对比策略测试。

覆盖 previous period 去重、整月区间、同比标签和变化指标问题识别。"""

from app.domain.sql.period_comparison_policy import SQLPeriodComparisonPolicy
from app.models.enums import IntentType
from app.models.schemas import LogicalPlanNode, StructuredQueryRequest


def test_sql_period_comparison_policy_deduplicates_previous_period_filters() -> None:
    policy = SQLPeriodComparisonPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        metrics=["营收", "库存量"],
        metric_filters=[
            {"metric_name": "营收", "operator": "<", "value": "previous_period"},
            {"metric_name": "营收", "operator": "<", "value": "上期"},
            {"metric_name": "库存量", "operator": "=", "value": "previous_period"},
        ],
    )
    logical_node = LogicalPlanNode(
        node_id="having_1",
        node_type="having",
        having=[{"metric_name": "库存量", "operator": ">", "value": "上一期"}],
    )

    specs = policy.metric_filter_specs(request, logical_node, ["营收", "库存量"])

    assert specs == [
        {"metric_name": "营收", "operator": "<"},
        {"metric_name": "库存量", "operator": ">"},
    ]


def test_sql_period_comparison_policy_resolves_full_month_labels_and_range() -> None:
    policy = SQLPeriodComparisonPolicy()
    time_range = {"start": "2026-03-01", "end": "2026-04-01"}

    assert policy.is_full_month_range(time_range) is True
    assert policy.metric_labels("营收", time_range, "period_over_period") == ("营收", "上月营收")
    assert policy.previous_time_range(time_range, "period_over_period") == {
        "start": "2026-02-01",
        "end": "2026-03-01",
    }


def test_sql_period_comparison_policy_uses_year_over_year_label() -> None:
    policy = SQLPeriodComparisonPolicy()

    assert policy.metric_labels(
        "营收",
        {"start": "2026-03-01", "end": "2026-04-01"},
        "year_over_year",
    ) == ("营收", "去年同期营收")


def test_sql_period_comparison_policy_detects_change_metric_question() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        source_question="哪些门店环比下降最明显？",
        metrics=["营收"],
    )

    assert SQLPeriodComparisonPolicy.should_emit_change_metric(request) is True
