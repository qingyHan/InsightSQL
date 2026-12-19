"""SQL schema 漂移修复策略测试。

覆盖缺失 identifier、可达表、字段收集、join path 修复和缺失表裁剪。"""

from __future__ import annotations

import pytest

from app.domain.sql.schema_repair_policy import SQLSchemaRepairPolicy
from app.models.schemas import (
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


@pytest.fixture
def policy() -> SQLSchemaRepairPolicy:
    return SQLSchemaRepairPolicy()


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        default_entity_table="orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(order_amount)",
                source_table="orders",
                default_time_column="order_dt",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_nm",
                source_table="orders",
            ),
            SemanticDimensionDefinition(
                name="category",
                display_name="品类",
                column="category_name",
                source_table="products_archive",
            ),
        ],
    )


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("no such column: store_id", "store_id"),
        ("unknown column 'store_id'", "store_id"),
        ('column "store_id" does not exist', "store_id"),
        ("no such column: orders.store_id", "store_id"),
        ("some random error", None),
    ],
)
def test_extract_missing_identifier(policy: SQLSchemaRepairPolicy, message: str, expected: str | None) -> None:
    assert policy.extract_missing_identifier(message) == expected


def test_reachable_tables_respects_depth_limit(policy: SQLSchemaRepairPolicy) -> None:
    graph = {"A": {"B"}, "B": {"A", "C"}, "C": {"B", "D"}, "D": {"C", "E"}, "E": {"D"}}

    reachable = policy.reachable_tables("A", graph, max_depth=2)

    assert "B" in reachable
    assert "C" in reachable
    assert "D" not in reachable
    assert "E" not in reachable
    assert policy.reachable_tables("", {"A": {"B"}}) == set()
    assert policy.reachable_tables("X", {"A": {"B"}}) == set()


def test_collect_missing_columns_detects_dimension_metric_and_time_fields(
    policy: SQLSchemaRepairPolicy,
) -> None:
    semantic = _semantic()
    request = StructuredQueryRequest(metrics=["total_revenue"], dimensions=["store_name"])
    table_columns = {"orders": {"amount", "order_date"}}

    missing = policy.collect_missing_columns(request, semantic, table_columns)

    assert missing == ["store_nm", "order_amount", "order_dt"]


def test_repair_missing_column_updates_semantic_references(
    policy: SQLSchemaRepairPolicy,
) -> None:
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )
    table_columns = {"orders": {"store_name", "amount", "order_date"}}

    strategies = [
        *policy.repair_missing_column(
            request, semantic, table_columns, "no such column: store_nm"
        ),
        *policy.repair_missing_column(
            request, semantic, table_columns, "no such column: order_amount"
        ),
        *policy.repair_missing_column(
            request, semantic, table_columns, "no such column: order_dt"
        ),
    ]

    assert semantic.dimensions[0].column == "store_name"
    assert semantic.metrics[0].expression == "SUM(amount)"
    assert semantic.metrics[0].default_time_column == "order_date"
    assert any("维度 store_name" in strategy for strategy in strategies)
    assert any("指标 total_revenue" in strategy for strategy in strategies)


def test_repair_join_paths_moves_dimension_to_reachable_table(
    policy: SQLSchemaRepairPolicy,
) -> None:
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["category"],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "orders", "columns": [{"name": "id"}, {"name": "amount"}]},
            {
                "name": "products",
                "columns": [{"name": "category_name"}],
                "foreign_keys": [{"referred_table": "orders"}],
            },
        ]
    }
    table_columns = {
        "orders": {"id", "amount"},
        "products": {"category_name"},
        "products_archive": {"category_name"},
    }

    strategies = policy.repair_join_paths(request, semantic, grounded_context, table_columns)

    assert semantic.dimensions[1].source_table == "products"
    assert semantic.dimensions[1].column == "category_name"
    assert strategies == ["将维度 category 的关联路径从 products_archive.category_name 调整到 products.category_name"]


def test_missing_table_repair_keeps_only_dimensions_on_target_table(
    policy: SQLSchemaRepairPolicy,
) -> None:
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="missing_orders",
        metrics=["total_revenue"],
        dimensions=["store_name", "category"],
    )

    strategies = policy.repair_missing_table(
        request,
        semantic,
        ["orders"],
        {"orders": {"store_nm"}},
    )

    assert request.business_object == "orders"
    assert request.dimensions == ["store_name"]
    assert strategies == ["将业务主体切换到可用表 orders", "移除与当前表不匹配的维度字段"]


def test_has_unresolved_join_path_reads_draft_risks(policy: SQLSchemaRepairPolicy) -> None:
    draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                risk_summary=["以下过滤条件未找到可用关联路径：category"],
            )
        ]
    )

    assert policy.has_unresolved_join_path(draft) is True
