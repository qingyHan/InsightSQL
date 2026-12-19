"""SQL share-of-total 策略测试。

覆盖父级 partition 识别、filter specs 和百分比阈值解析。"""

from __future__ import annotations

from app.domain.sql.share_of_total_policy import SQLShareOfTotalPolicy


def test_share_of_total_policy_detects_parent_partition_from_question() -> None:
    policy = SQLShareOfTotalPolicy()

    assert policy.partition_fields(["区域", "门店", "品类"], "各区域每个门店品类营收占比") == [
        "区域",
        "门店",
    ]
    assert policy.partition_fields(["区域"], "各区域营收占比") == []
    assert policy.partition_fields(["区域", "门店"], "整体门店营收占比") == []


def test_share_of_total_policy_parses_filter_specs_and_percent_thresholds() -> None:
    policy = SQLShareOfTotalPolicy()
    specs = policy.filter_specs(
        [
            {"metric_name": "营收", "operator": ">", "value": "30%"},
            {"metric_name": "营收", "operator": ">", "value": "30%"},
            {"metric_name": "订单量", "operator": ">", "value": "10%"},
            {"metric_name": "营收", "operator": "contains", "value": "30%"},
        ],
        "营收",
    )

    clauses, bind_params = policy.filter_clauses(
        specs,
        share_expression="b.revenue * 1.0 / NULLIF(t.total, 0)",
        step_id="main",
    )

    assert specs == [{"operator": ">", "value": "30%"}]
    assert clauses == ["b.revenue * 1.0 / NULLIF(t.total, 0) > :share_main_0"]
    assert bind_params == {"share_main_0": 0.3}
