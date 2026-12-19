"""SQL 修复策略序列测试。

覆盖 operator/window repair 优先级、时间窗保护、category dispatch 和策略去重。"""

from __future__ import annotations

from app.domain.sql.repair_strategy_policy import SQLRepairStrategyPolicy
from app.models.enums import ExecutionErrorType, IntentType
from app.models.schemas import (
    ExecutionResult,
    MetricFilterCondition,
    StructuredQueryRequest,
)


def test_strategy_sequence_prefers_operator_chain_for_operator_contract_drift() -> None:
    policy = SQLRepairStrategyPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["total_revenue"],
    )
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
        message="wrapper operator chain drifted from logical_plan step graph",
    )

    sequence = policy.default_strategy_category_sequence(failure, request)

    assert sequence == ["operator_chain", "conservative_regeneration"]


def test_strategy_sequence_uses_window_policy_before_conservative_regeneration() -> None:
    policy = SQLRepairStrategyPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        ranking_window_function="dense_rank",
    )
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.SYNTAX_ERROR,
        message="near DENSE_RANK window function",
    )

    sequence = policy.default_strategy_category_sequence(failure, request)

    assert sequence[0] == "window_ranking_fallback"
    assert "conservative_regeneration" in sequence


def test_strategy_sequence_does_not_expand_explicit_comparison_time_ranges() -> None:
    policy = SQLRepairStrategyPolicy()
    comparison_request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        source_question="今年和去年同期营收对比",
        metrics=["total_revenue"],
        time_range={"start": "2024-01-01", "end": "2024-01-31"},
        comparison_basis="year_over_year",
    )
    period_filter_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["growth_rate"],
        time_range={"start": "2024-01-01", "end": "2024-01-31"},
        metric_filters=[
            MetricFilterCondition(
                metric_name="growth_rate",
                operator=">",
                value="previous_period",
            )
        ],
    )

    assert policy.allows_time_range_expansion(comparison_request) is False
    assert policy.allows_time_range_expansion(period_filter_request) is False


def test_window_alignment_mutates_only_repair_request_fields() -> None:
    policy = SQLRepairStrategyPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        partition_dimensions=["channel_name"],
        ranking_window_function="dense_rank",
    )

    partition_strategy = policy.align_window_partition_dimensions(request)
    order_strategy = policy.align_window_order(request)
    ranking_strategy = policy.relax_window_ranking_function(request)

    assert partition_strategy is not None
    assert order_strategy is not None
    assert ranking_strategy is not None
    assert request.dimensions == ["channel_name", "store_name"]
    assert request.ranking_order == "desc"
    assert request.ranking_window_function == "rank"


def test_apply_window_repair_category_dispatches_supported_window_repairs() -> None:
    policy = SQLRepairStrategyPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        partition_dimensions=["channel_name"],
        ranking_window_function="rank",
    )

    assert policy.apply_window_repair_category(
        request, "window_partition_alignment"
    ) is not None
    assert request.dimensions == ["channel_name", "store_name"]
    assert policy.apply_window_repair_category(request, "window_order_alignment") is not None
    assert request.ranking_order == "desc"
    assert policy.apply_window_repair_category(request, "window_ranking_fallback") is not None
    assert request.ranking_window_function == "row_number"
    assert policy.apply_window_repair_category(request, "unknown") is None


def test_merge_strategy_category_sequence_deduplicates_preferred_and_default() -> None:
    policy = SQLRepairStrategyPolicy()

    sequence = policy.merge_strategy_category_sequence(
        ["filter_relaxation", "", "filter_relaxation"],
        ["time_range_expand", "filter_relaxation", "conservative_regeneration"],
    )

    assert sequence == [
        "filter_relaxation",
        "time_range_expand",
        "conservative_regeneration",
    ]
