"""理解 slot 仲裁规格测试。

覆盖 semantic、scalar、condition 三类 slot 仲裁 specs 的构建和签名采集。"""

from __future__ import annotations

from app.domain.understanding.arbitration_specs import (
    build_condition_slot_arbitration_specs,
    build_scalar_slot_arbitration_specs,
    build_semantic_slot_arbitration_specs,
)
from app.models.schemas import (
    FilterCondition,
    MetricFilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
)


def test_build_semantic_slot_arbitration_specs_for_metrics_and_dimensions() -> None:
    semantic = SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                column="store_name",
                source_table="sales",
            )
        ],
    )

    specs = build_semantic_slot_arbitration_specs(semantic)

    assert [spec.slot_name for spec in specs] == ["metrics", "dimensions"]
    assert specs[0].attr_name == "metrics"
    assert specs[0].override_key == "metric"
    assert specs[0].semantic_items == semantic.metrics
    assert specs[0].replace_assumption_if_empty == "LLM 融合理解补充了核心指标"
    assert specs[1].attr_name == "dimensions"
    assert specs[1].override_key == "dimension"
    assert specs[1].semantic_items == semantic.dimensions
    assert specs[1].replace_assumption_if_present == "LLM 融合理解校正分析维度"


def test_build_scalar_slot_arbitration_specs_captures_overrides_and_order() -> None:
    specs = build_scalar_slot_arbitration_specs(
        {
            "time_range_start": "2024-01-01",
            "time_range_end": "2024-02-01",
            "result_limit": "10",
            "ranking_order": "desc",
        }
    )

    by_slot = {spec.slot_name: spec for spec in specs}
    assert [spec.slot_name for spec in specs] == [
        "time_range",
        "business_object",
        "result_limit",
        "partition_dimensions",
        "ranking_order",
        "ranking_window_function",
        "comparison_basis",
        "drilldown_target",
        "aggregation_mode",
        "evidence_expectation",
    ]
    assert by_slot["time_range"].override_present is True
    assert by_slot["result_limit"].override_present is True
    assert by_slot["ranking_order"].override_present is True
    assert by_slot["business_object"].override_present is False
    assert by_slot["aggregation_mode"].assumption_text is None
    assert by_slot["comparison_basis"].assumption_text == "LLM 融合理解补充了对比基线"


def test_build_condition_slot_arbitration_specs_captures_signatures() -> None:
    specs = build_condition_slot_arbitration_specs()
    by_slot = {spec.slot_name: spec for spec in specs}

    assert [spec.slot_name for spec in specs] == ["filters", "metric_filters"]
    assert by_slot["filters"].attr_name == "filters"
    assert by_slot["filters"].signature_builder(
        FilterCondition(dimension_name="区域", operator="=", value="华东")
    ) == ("区域", "=", "华东")
    assert by_slot["filters"].merge_metrics_from_metric_filters is False
    assert by_slot["metric_filters"].attr_name == "metric_filters"
    assert by_slot["metric_filters"].signature_builder(
        MetricFilterCondition(metric_name="营收", operator=">=", value=20000)
    ) == ("营收", ">=", "20000")
    assert by_slot["metric_filters"].merge_metrics_from_metric_filters is True
    assert by_slot["metric_filters"].assumption_text == "LLM 融合理解补充了指标阈值条件"
