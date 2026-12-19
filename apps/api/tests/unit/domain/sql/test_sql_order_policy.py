"""SQL 排序策略测试。

覆盖 order by 字段过滤、默认 metric 排序、post-chain sort 和 window order 解析。"""

from __future__ import annotations

from app.domain.sql.order_policy import SQLOrderPolicy
from app.models.enums import IntentType
from app.models.schemas import LogicalPlanNode, StructuredQueryRequest


class QuotedIdentifierPolicy:
    @staticmethod
    def safe_identifier(value: str) -> str:
        return f'"{value}"'


def test_compiler_order_by_parts_filters_unknown_fields_and_normalizes_direction() -> None:
    policy = SQLOrderPolicy(identifier_policy=QuotedIdentifierPolicy())

    order_parts = policy.build_compiler_order_by_parts(
        [
            {"field": "total_revenue", "direction": "asc"},
            {"field": "unknown", "direction": "desc"},
            {"field": "order_count", "direction": "invalid"},
        ],
        ["total_revenue", "order_count"],
        "total_revenue",
        has_group_by=True,
    )

    assert order_parts == ['"total_revenue" ASC', '"order_count" DESC']


def test_compiler_order_by_parts_defaults_to_metric_when_grouped() -> None:
    policy = SQLOrderPolicy(identifier_policy=QuotedIdentifierPolicy())

    order_parts = policy.build_compiler_order_by_parts(
        [],
        ["store_name", "total_revenue"],
        "total_revenue",
        has_group_by=True,
    )

    assert order_parts == ['"total_revenue" DESC']


def test_post_chain_sort_uses_first_valid_sort_node() -> None:
    policy = SQLOrderPolicy(identifier_policy=QuotedIdentifierPolicy())

    order_parts = policy.post_chain_sort_order_by_parts(
        [
            {"node_type": "limit", "limit": 10},
            {"node_type": "sort", "order_by": [{"field": "total_revenue", "direction": "asc"}]},
        ],
        ["total_revenue"],
        "total_revenue",
    )

    assert order_parts == ['"total_revenue" ASC']


def test_resolve_window_order_by_spec_prefers_question_extrema_for_ranking() -> None:
    policy = SQLOrderPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="营收最高、订单数最低的门店",
        metrics=["total_revenue", "order_count"],
        dimensions=["store_name"],
        ranking_order="desc",
    )
    logical_node = LogicalPlanNode(
        node_id="window_main",
        node_type="window",
        order_by=[{"field": "fallback_metric", "direction": "ASC"}],
    )

    spec = policy.resolve_window_order_by_spec(
        request,
        logical_node,
        ["order_count"],
    )

    assert spec == [{"field": "order_count", "direction": "ASC"}]


def test_resolve_window_order_by_spec_falls_back_to_logical_node_for_non_ranking() -> None:
    policy = SQLOrderPolicy()
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW)
    logical_node = LogicalPlanNode(
        node_id="aggregate_main",
        node_type="aggregate",
        order_by=[{"field": "total_revenue", "direction": "DESC"}],
    )

    assert policy.resolve_window_order_by_spec(
        request,
        logical_node,
        ["total_revenue"],
    ) == [{"field": "total_revenue", "direction": "DESC"}]
