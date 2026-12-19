"""SQL 平均阈值策略测试。

覆盖平均值语义识别和 metric filter 去重抽取规则。"""

from __future__ import annotations

from app.domain.sql.average_threshold_policy import SQLAverageThresholdPolicy


def test_average_threshold_policy_recognizes_average_tokens() -> None:
    assert SQLAverageThresholdPolicy.is_average_threshold_value("平均")
    assert SQLAverageThresholdPolicy.is_average_threshold_value("AVG")
    assert not SQLAverageThresholdPolicy.is_average_threshold_value("30%")


def test_average_threshold_policy_extracts_unique_metric_filters() -> None:
    policy = SQLAverageThresholdPolicy()

    assert policy.filter_specs(
        [
            {"metric_name": "营收", "operator": ">", "value": "平均"},
            {"metric_name": "营收", "operator": ">", "value": "avg"},
            {"metric_name": "营收", "operator": "=", "value": "平均"},
            {"metric_name": "订单量", "operator": ">", "value": "平均"},
        ],
        "营收",
    ) == [{"operator": ">"}]
