"""多源 SQL 编译策略测试。

覆盖多表草稿、无 owner 编译、时间过滤、source filter、join metric 和 window select。"""

from __future__ import annotations

from typing import Any

from app.domain.sql.multi_source_sql_compiler import MultiSourceSQLCompiler
from app.models.enums import IntentType
from app.models.schemas import (
    LogicalPlanNode,
    PlanStep,
    QueryPlan,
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
                expression="SUM(order_amount)",
                source_table="sales_orders",
            ),
            SemanticMetricDefinition(
                name="库存量",
                expression="SUM(stock_qty)",
                source_table="inventory_snapshots",
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
            )
        ],
    )


def _grounded_context() -> dict[str, Any]:
    return {
        "candidate_tables": [
            {
                "name": "sales_orders",
                "columns": [
                    {"name": "store_name"},
                    {"name": "order_amount"},
                ],
            },
            {
                "name": "inventory_snapshots",
                "columns": [
                    {"name": "store_name"},
                    {"name": "stock_qty"},
                ],
            },
        ]
    }


def test_multi_source_sql_compiler_skips_single_source_requests() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收是多少？",
        metrics=["营收"],
    )

    draft = MultiSourceSQLCompiler().compile_draft(
        request,
        QueryPlan(steps=[PlanStep(step_id="main", name="主查询", goal="查询", step_type="query")]),
        {},
        _semantic_config(),
        row_limit=50,
    )

    assert draft is None


def test_multi_source_sql_compiler_builds_draft_directly() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收和库存量是多少？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
    )

    draft = MultiSourceSQLCompiler().compile_draft(
        request,
        QueryPlan(steps=[PlanStep(step_id="main", name="主查询", goal="查询", step_type="query")]),
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )

    assert draft is not None
    assert "WITH __metric_src_0 AS" in draft.steps[0].sql
    assert "FROM __joined_metrics" in draft.steps[0].sql
    assert draft.steps[0].derived_spec["compiler_mode"] == "multi_source_metric_cte"


def test_multi_source_sql_compiler_builds_without_application_owner() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收和库存量是多少？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
    )
    compiler = MultiSourceSQLCompiler()

    draft = compiler.compile_draft(
        request,
        QueryPlan(steps=[PlanStep(step_id="main", name="主查询", goal="查询", step_type="query")]),
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )

    assert draft is not None
    assert "WITH __metric_src_0 AS" in draft.steps[0].sql


def test_multi_source_sql_compiler_returns_none_without_candidate_tables() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收和库存量是多少？",
        metrics=["营收", "库存量"],
    )

    draft = MultiSourceSQLCompiler().compile_draft(
        request,
        QueryPlan(steps=[PlanStep(step_id="main", name="主查询", goal="查询", step_type="query")]),
        {},
        _semantic_config(),
        row_limit=50,
    )

    assert draft is None


def test_multi_source_sql_compiler_builds_period_filter_specs_once() -> None:
    compiler = MultiSourceSQLCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="营收较上期下降的门店",
        metrics=["营收", "库存量"],
        metric_filters=[
            {"metric_name": "营收", "operator": "<", "value": "previous_period"},
            {"metric_name": "营收", "operator": "<", "value": "上期"},
            {"metric_name": "库存量", "operator": "=", "value": "previous_period"},
        ],
    )

    assert compiler.period_comparison_metric_filter_specs(
        request,
        None,
        ["营收", "库存量"],
    ) == [{"metric_name": "营收", "operator": "<"}]


def test_multi_source_sql_compiler_resolves_previous_full_month_range() -> None:
    compiler = MultiSourceSQLCompiler()

    assert compiler.period_comparison_metric_labels(
        "营收",
        {"start": "2026-03-01", "end": "2026-04-01"},
        "period_over_period",
    ) == ("营收", "上月营收")
    assert compiler.previous_comparison_time_range(
        {"start": "2026-03-01", "end": "2026-04-01"},
        "period_over_period",
    ) == {"start": "2026-02-01", "end": "2026-03-01"}


def test_multi_source_sql_compiler_builds_source_filter_conditions() -> None:
    compiler = MultiSourceSQLCompiler()
    semantic = _semantic_config()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="北京门店的营收和库存量是多少？",
        metrics=["营收", "库存量"],
        filters=[{"dimension_name": "门店", "operator": "=", "value": "北京店"}],
    )

    conditions, params = compiler.build_filter_conditions(
        request,
        {dimension.name: dimension for dimension in semantic.dimensions},
        {"sales_orders": {"store_name"}, "inventory_snapshots": {"store_name"}},
        ["sales_orders", "inventory_snapshots"],
    )

    assert conditions == [
        ("sales_orders", "src.store_name = :ms_f_0_0"),
        ("inventory_snapshots", "src.store_name = :ms_f_0_1"),
    ]
    assert params == {"ms_f_0_0": "北京店", "ms_f_0_1": "北京店"}


def test_multi_source_sql_compiler_builds_joined_metric_filter_clauses() -> None:
    compiler = MultiSourceSQLCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收超过100的门店",
        metrics=["营收", "库存量"],
        metric_filters=[{"metric_name": "营收", "operator": ">", "value": 100}],
    )

    clauses, params, unresolved = compiler.build_joined_metric_filter_clauses(
        request,
        LogicalPlanNode(node_id="having_main", node_type="having"),
        ["营收", "库存量"],
        "main",
    )

    assert clauses == ["营收 > :ms_h_main_0"]
    assert params == {"ms_h_main_0": 100}
    assert unresolved == []


def test_multi_source_sql_compiler_builds_order_and_wrapper_metadata() -> None:
    compiler = MultiSourceSQLCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="库存量最多但营收最低的门店",
        metrics=["库存量", "营收"],
        dimensions=["门店"],
        result_limit=1,
    )

    assert compiler.should_apply_window(request, None, []) is True
    assert compiler.build_order_by_parts(
        request,
        None,
        ["门店", "库存量", "营收"],
        ["库存量", "营收"],
        has_group_by=True,
    ) == ["库存量 DESC", "营收 ASC"]
    assert compiler.compiled_wrapper_chain(uses_window_subquery=True) == [
        {"node_type": "cte", "wrapper_name": "__metric_sources"},
        {"node_type": "subquery", "wrapper_name": "ranked_metrics"},
    ]
    assert compiler.compiled_post_node_chain(
        [],
        has_metric_filter=True,
        has_order_by=True,
    ) == [{"node_type": "having"}, {"node_type": "sort"}]


def test_multi_source_sql_compiler_builds_window_select() -> None:
    compiler = MultiSourceSQLCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="各门店营收排名前三",
        metrics=["营收"],
        dimensions=["门店"],
        result_limit=3,
        ranking_order="desc",
    )

    sql, params = compiler.build_window_select(
        request,
        None,
        "__joined_metrics",
        ["门店", "营收"],
        ["营收"],
        "main",
        50,
        [],
    )

    assert sql is not None
    assert "RANK() OVER (ORDER BY 营收 DESC) AS 排名" in sql
    assert "WHERE 排名 <= :ms_w_main_rank_limit" in sql
    assert params == {"ms_w_main_rank_limit": 3}
