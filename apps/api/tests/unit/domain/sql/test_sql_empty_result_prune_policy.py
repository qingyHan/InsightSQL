"""SQL 空结果裁剪策略测试。

覆盖空业务对象切换、无 fallback 时维度/过滤移除和候选全空 no-op 规则。"""

from __future__ import annotations

from app.domain.sql.empty_result_prune_policy import SQLEmptyResultPrunePolicy
from app.models.schemas import (
    FilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
)


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        default_entity_table="empty_orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="empty_orders",
            ),
            SemanticDimensionDefinition(
                name="category",
                display_name="品类",
                column="category_name",
                source_table="empty_products",
            ),
        ],
    )


def test_empty_result_prune_switches_empty_business_object_to_metric_table() -> None:
    policy = SQLEmptyResultPrunePolicy()
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="empty_orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )

    strategies = policy.prune_empty_tables_for_empty_result(
        request,
        semantic,
        table_columns={"empty_orders": {"store_name"}, "orders": {"store_name", "amount"}},
        table_presence={"empty_orders": False, "orders": True},
    )

    assert request.business_object == "orders"
    assert semantic.default_entity_table == "orders"
    assert strategies == [
        "检测到主体表 empty_orders 为空，将业务主体切换到非空表 orders",
        "检测到默认实体表 empty_orders 为空，将默认实体表切换到非空表 orders",
        "检测到维度 store_name 的来源表为空，将来源从 empty_orders.store_name 调整到 orders.store_name",
    ]


def test_empty_result_prune_removes_dimension_and_filter_when_no_fallback_exists() -> None:
    policy = SQLEmptyResultPrunePolicy()
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["category"],
        filters=[
            FilterCondition(
                dimension_name="category",
                operator="=",
                value="饮料",
            )
        ],
    )

    strategies = policy.prune_empty_tables_for_empty_result(
        request,
        semantic,
        table_columns={"orders": {"amount"}, "empty_products": {"category_name"}},
        table_presence={"orders": True, "empty_products": False},
    )

    assert request.dimensions == []
    assert request.filters == []
    assert strategies == [
        "检测到维度 category 依赖空表，先从查询维度中剪除",
        "移除依赖空表维度 category 的过滤条件",
    ]


def test_empty_result_prune_noops_when_all_candidate_tables_are_empty() -> None:
    policy = SQLEmptyResultPrunePolicy()
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="empty_orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )

    strategies = policy.prune_empty_tables_for_empty_result(
        request,
        semantic,
        table_columns={"empty_orders": {"store_name"}},
        table_presence={"empty_orders": False},
    )

    assert request.business_object == "empty_orders"
    assert semantic.default_entity_table == "empty_orders"
    assert strategies == []
