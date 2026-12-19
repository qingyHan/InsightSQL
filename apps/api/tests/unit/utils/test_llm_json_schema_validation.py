"""LLM JSON schema 校验测试。

覆盖候选理解结果的 intent、metrics、dimensions、filters 和 time_range 字段类型校验。
不覆盖 JSON 文本提取、LLM 调用或 understanding pipeline 端到端行为。
"""

from app.utils.llm_json import validate_candidate_schema


def test_validate_candidate_schema_accepts_empty_dict() -> None:
    """验证空字典可通过校验，因为所有字段都是可选项。"""
    is_valid, error_msg = validate_candidate_schema({})
    assert is_valid is True
    assert error_msg is None


def test_validate_candidate_schema_accepts_valid_intent() -> None:
    """验证 intent 字段必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema({"intent_type": "TREND"})
    assert is_valid is True

    is_valid, error_msg = validate_candidate_schema({"intent": "TREND"})
    assert is_valid is True


def test_validate_candidate_schema_rejects_non_string_intent() -> None:
    """验证 intent 字段拒绝数字或列表。"""
    is_valid, error_msg = validate_candidate_schema({"intent_type": 123})
    assert is_valid is False
    assert "intent must be string" in error_msg


def test_validate_candidate_schema_accepts_valid_metrics_list() -> None:
    """验证 metrics 必须是字符串列表。"""
    is_valid, error_msg = validate_candidate_schema({"metrics": ["营收", "毛利"]})
    assert is_valid is True


def test_validate_candidate_schema_rejects_metrics_non_list() -> None:
    """验证 metrics 拒绝非列表值。"""
    is_valid, error_msg = validate_candidate_schema({"metrics": "营收"})
    assert is_valid is False
    assert "metrics must be list" in error_msg


def test_validate_candidate_schema_rejects_metrics_non_string_items() -> None:
    """验证 metrics 列表项必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema({"metrics": ["营收", 123]})
    assert is_valid is False
    assert "metrics items must be strings" in error_msg


def test_validate_candidate_schema_accepts_valid_dimensions_list() -> None:
    """验证 dimensions 必须是字符串列表。"""
    is_valid, error_msg = validate_candidate_schema({"dimensions": ["门店", "品类"]})
    assert is_valid is True


def test_validate_candidate_schema_rejects_dimensions_non_list() -> None:
    """验证 dimensions 拒绝非列表值。"""
    is_valid, error_msg = validate_candidate_schema({"dimensions": "门店"})
    assert is_valid is False
    assert "dimensions must be list" in error_msg


def test_validate_candidate_schema_accepts_valid_time_range() -> None:
    """验证 time_range 必须是包含字符串 start/end 的字典。"""
    is_valid, error_msg = validate_candidate_schema(
        {"time_range": {"start": "2024-01-01", "end": "2024-12-31"}}
    )
    assert is_valid is True


def test_validate_candidate_schema_accepts_null_time_range() -> None:
    """验证 time_range 允许为空。"""
    is_valid, error_msg = validate_candidate_schema({"time_range": None})
    assert is_valid is True


def test_validate_candidate_schema_rejects_time_range_non_dict() -> None:
    """验证 time_range 只允许字典或空值。"""
    is_valid, error_msg = validate_candidate_schema({"time_range": "2024-01-01"})
    assert is_valid is False
    assert "time_range must be dict" in error_msg


def test_validate_candidate_schema_rejects_time_range_non_string_start() -> None:
    """验证 time_range.start 必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema(
        {"time_range": {"start": 12345, "end": "2024-12-31"}}
    )
    assert is_valid is False
    assert "time_range.start must be string" in error_msg


def test_validate_candidate_schema_accepts_valid_business_object() -> None:
    """验证 business_object 允许字符串或空值。"""
    is_valid, error_msg = validate_candidate_schema({"business_object": "sales_orders"})
    assert is_valid is True

    is_valid, error_msg = validate_candidate_schema({"business_object": None})
    assert is_valid is True


def test_validate_candidate_schema_rejects_business_object_non_string() -> None:
    """验证 business_object 拒绝非字符串值。"""
    is_valid, error_msg = validate_candidate_schema({"business_object": 123})
    assert is_valid is False
    assert "business_object must be string" in error_msg


def test_validate_candidate_schema_accepts_valid_comparison_basis() -> None:
    """验证 comparison_basis 只接受标准对比枚举。"""
    is_valid, error_msg = validate_candidate_schema({"comparison_basis": "year_over_year"})
    assert is_valid is True

    is_valid, error_msg = validate_candidate_schema({"comparison_basis": "period_over_period"})
    assert is_valid is True


def test_validate_candidate_schema_accepts_null_comparison_basis() -> None:
    """验证 comparison_basis 允许为空。"""
    is_valid, error_msg = validate_candidate_schema({"comparison_basis": None})
    assert is_valid is True


def test_validate_candidate_schema_rejects_comparison_basis_invalid_value() -> None:
    """验证 comparison_basis 拒绝未定义枚举值。"""
    is_valid, error_msg = validate_candidate_schema({"comparison_basis": "invalid_value"})
    assert is_valid is False
    assert "comparison_basis invalid value" in error_msg


def test_validate_candidate_schema_accepts_valid_aggregation_mode() -> None:
    """验证 aggregation_mode 接受全部标准枚举值。"""
    for mode in {"auto", "aggregate", "comparison", "share_of_total", "ranking", "trend"}:
        is_valid, error_msg = validate_candidate_schema({"aggregation_mode": mode})
        assert is_valid is True, f"Mode {mode} should be valid"


def test_validate_candidate_schema_rejects_aggregation_mode_invalid_value() -> None:
    """验证 aggregation_mode 拒绝未定义枚举值。"""
    is_valid, error_msg = validate_candidate_schema({"aggregation_mode": "invalid_mode"})
    assert is_valid is False
    assert "aggregation_mode invalid value" in error_msg


def test_validate_candidate_schema_accepts_valid_evidence_expectation() -> None:
    """验证 evidence_expectation 接受全部标准枚举值。"""
    for level in {"basic", "standard", "strict"}:
        is_valid, error_msg = validate_candidate_schema({"evidence_expectation": level})
        assert is_valid is True, f"Level {level} should be valid"


def test_validate_candidate_schema_rejects_evidence_expectation_invalid_value() -> None:
    """验证 evidence_expectation 拒绝未定义枚举值。"""
    is_valid, error_msg = validate_candidate_schema({"evidence_expectation": "invalid_level"})
    assert is_valid is False
    assert "evidence_expectation invalid value" in error_msg


def test_validate_candidate_schema_accepts_valid_filters() -> None:
    """验证 filters 必须是包含必要字段的字典列表。"""
    is_valid, error_msg = validate_candidate_schema(
        {
            "filters": [
                {"dimension_name": "门店", "operator": "=", "value": "北京"},
                {"dimension_name": "品类", "operator": "IN", "value": ["电子", "服装"]},
            ]
        }
    )
    assert is_valid is True


def test_validate_candidate_schema_rejects_filters_non_list() -> None:
    """验证 filters 拒绝非列表值。"""
    is_valid, error_msg = validate_candidate_schema({"filters": "门店=北京"})
    assert is_valid is False
    assert "filters must be list" in error_msg


def test_validate_candidate_schema_rejects_filters_non_dict_items() -> None:
    """验证 filters 列表项必须是字典。"""
    is_valid, error_msg = validate_candidate_schema({"filters": ["invalid_item"]})
    assert is_valid is False
    assert "filter items must be dicts" in error_msg


def test_validate_candidate_schema_rejects_filter_non_string_dimension_name() -> None:
    """验证 filter.dimension_name 必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema(
        {"filters": [{"dimension_name": 123, "operator": "=", "value": "value"}]}
    )
    assert is_valid is False
    assert "filter.dimension_name must be string" in error_msg


def test_validate_candidate_schema_accepts_valid_metric_filters() -> None:
    """验证 metric_filters 支持聚合阈值约束。"""
    is_valid, error_msg = validate_candidate_schema(
        {
            "metric_filters": [
                {"metric_name": "营收", "operator": ">", "value": 20000},
                {"field": "毛利率", "operator": "<=", "value": 0.2},
            ]
        }
    )
    assert is_valid is True
    assert error_msg is None


def test_validate_candidate_schema_rejects_metric_filters_non_list() -> None:
    """验证 metric_filters 拒绝非列表值。"""
    is_valid, error_msg = validate_candidate_schema({"metric_filters": "营收 > 20000"})
    assert is_valid is False
    assert "metric_filters must be list" in error_msg


def test_validate_candidate_schema_rejects_metric_filter_non_string_metric_name() -> None:
    """验证 metric_filter.metric_name 必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema(
        {"metric_filters": [{"metric_name": 123, "operator": ">", "value": 20000}]}
    )
    assert is_valid is False
    assert "metric_filter.metric_name must be string" in error_msg


def test_validate_candidate_schema_accepts_valid_result_limit() -> None:
    """验证 result_limit 允许正整数或空值。"""
    is_valid, error_msg = validate_candidate_schema({"result_limit": 5})
    assert is_valid is True
    assert error_msg is None


def test_validate_candidate_schema_rejects_non_integer_result_limit() -> None:
    """验证 result_limit 拒绝非整数值。"""
    is_valid, error_msg = validate_candidate_schema({"result_limit": "5"})
    assert is_valid is False
    assert "result_limit must be integer" in error_msg


def test_validate_candidate_schema_rejects_non_positive_result_limit() -> None:
    """验证 result_limit 必须为正整数。"""
    is_valid, error_msg = validate_candidate_schema({"result_limit": 0})
    assert is_valid is False
    assert "result_limit must be positive" in error_msg


def test_validate_candidate_schema_accepts_partition_dimensions_and_ranking_order() -> None:
    """验证分组排名字段接受规范化值。"""
    is_valid, error_msg = validate_candidate_schema(
        {
            "partition_dimensions": ["渠道"],
            "ranking_order": "desc",
        }
    )
    assert is_valid is True
    assert error_msg is None


def test_validate_candidate_schema_rejects_invalid_partition_dimensions() -> None:
    """验证 partition_dimensions 必须是字符串列表。"""
    is_valid, error_msg = validate_candidate_schema({"partition_dimensions": "渠道"})
    assert is_valid is False
    assert "partition_dimensions must be list" in error_msg


def test_validate_candidate_schema_rejects_invalid_ranking_order() -> None:
    """验证 ranking_order 只接受 asc/desc。"""
    is_valid, error_msg = validate_candidate_schema({"ranking_order": "top"})
    assert is_valid is False
    assert "ranking_order invalid value" in error_msg


def test_validate_candidate_schema_accepts_ranking_window_function() -> None:
    """验证 ranking_window_function 支持标准排名窗口函数。"""
    for value in {"row_number", "rank", "dense_rank"}:
        is_valid, error_msg = validate_candidate_schema({"ranking_window_function": value})
        assert is_valid is True
        assert error_msg is None


def test_validate_candidate_schema_rejects_invalid_ranking_window_function() -> None:
    """验证 ranking_window_function 拒绝未支持的窗口函数。"""
    is_valid, error_msg = validate_candidate_schema({"ranking_window_function": "ntile"})
    assert is_valid is False
    assert "ranking_window_function invalid value" in error_msg


def test_validate_candidate_schema_accepts_valid_confidence() -> None:
    """验证 confidence 允许整数或浮点数。"""
    is_valid, error_msg = validate_candidate_schema({"confidence": 0.85})
    assert is_valid is True

    is_valid, error_msg = validate_candidate_schema({"confidence": 85})
    assert is_valid is True


def test_validate_candidate_schema_accepts_null_confidence() -> None:
    """验证 confidence 允许为空。"""
    is_valid, error_msg = validate_candidate_schema({"confidence": None})
    assert is_valid is True


def test_validate_candidate_schema_rejects_confidence_non_numeric() -> None:
    """验证 confidence 拒绝非数值类型。"""
    is_valid, error_msg = validate_candidate_schema({"confidence": "0.85"})
    assert is_valid is False
    assert "confidence must be numeric" in error_msg


def test_validate_candidate_schema_accepts_valid_assumptions() -> None:
    """验证 assumptions 必须是字符串列表。"""
    is_valid, error_msg = validate_candidate_schema(
        {"assumptions": ["追问沿用历史维度", "LLM补充了指标"]}
    )
    assert is_valid is True


def test_validate_candidate_schema_rejects_assumptions_non_list() -> None:
    """验证 assumptions 拒绝非列表值。"""
    is_valid, error_msg = validate_candidate_schema({"assumptions": "some assumption"})
    assert is_valid is False
    assert "assumptions must be list" in error_msg


def test_validate_candidate_schema_rejects_assumptions_non_string_items() -> None:
    """验证 assumptions 列表项必须是字符串。"""
    is_valid, error_msg = validate_candidate_schema({"assumptions": ["valid", 123]})
    assert is_valid is False
    assert "assumptions items must be strings" in error_msg


def test_validate_candidate_schema_accepts_complex_valid_response() -> None:
    """验证真实完整的 LLM 响应结构可以通过校验。"""
    response = {
        "intent_type": "TREND",
        "metrics": ["营收", "毛利"],
        "dimensions": ["门店", "品类"],
        "time_range": {"start": "2024-01-01", "end": "2024-12-31"},
        "business_object": "sales_orders",
        "comparison_basis": "year_over_year",
        "aggregation_mode": "trend",
        "evidence_expectation": "standard",
        "filters": [{"dimension_name": "门店", "operator": "=", "value": "北京"}],
        "metric_filters": [{"metric_name": "营收", "operator": ">", "value": 20000}],
        "result_limit": 5,
        "partition_dimensions": ["渠道"],
        "ranking_order": "desc",
        "ranking_window_function": "rank",
        "confidence": 0.92,
        "assumptions": ["LLM 补充了意图", "用户关心年度趋势"],
    }
    is_valid, error_msg = validate_candidate_schema(response)
    assert is_valid is True
    assert error_msg is None


def test_validate_candidate_schema_rejects_invalid_type() -> None:
    """验证候选结果必须是字典。"""
    is_valid, error_msg = validate_candidate_schema("not a dict")  # type: ignore
    assert is_valid is False
    assert "Expected dict" in error_msg
