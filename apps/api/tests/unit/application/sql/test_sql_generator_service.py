"""sql application SQL 生成服务测试。

覆盖多源指标编译、SQL IR preview、join path、ranking、share-of-total、average threshold 和 period comparison。
职责边界：验证 SQLGeneratorService 对 SQL domain compiler/policy 的应用层装配与返回契约。
不覆盖真实数据库执行结果正确性的全量评测。
"""

from __future__ import annotations

import sqlite3

from app.application.sql.generator_service import SQLGeneratorService
from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.domain.sql.compiler_join_context import SQLCompilerJoinContextResolver
from app.models.enums import IntentType
from app.models.schemas import (
    LogicalPlan,
    LogicalPlanNode,
    PlanStep,
    QueryPlan,
    SemanticConfig,
    StructuredQueryRequest,
)


def _candidate_table(name: str, columns: list[str]) -> dict:
    return {
        "name": name,
        "columns": [{"name": column, "type": "TEXT"} for column in columns],
        "foreign_keys": [],
    }


def _semantic_config() -> SemanticConfig:
    return SemanticConfig.model_validate(
        {
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(order_amount)",
                    "source_table": "sales_orders",
                    "default_time_column": "order_date",
                },
                {
                    "name": "库存量",
                    "expression": "SUM(stock_qty)",
                    "source_table": "inventory_snapshots",
                },
            ],
            "dimensions": [
                {
                    "name": "门店",
                    "source_table": "sales_orders",
                    "column": "store_name",
                },
                {
                    "name": "品类",
                    "source_table": "sales_orders",
                    "column": "category_name",
                }
            ],
            "default_entity_table": "sales_orders",
        }
    )


def _grounded_context() -> dict:
    return {
        "candidate_tables": [
            _candidate_table(
                "sales_orders",
                ["order_id", "order_date", "store_name", "category_name", "order_amount"],
            ),
            _candidate_table(
                "inventory_snapshots",
                ["snapshot_id", "store_name", "category_name", "stock_qty"],
            ),
        ]
    }


def _logical_plan_with_post_nodes(
    *,
    metrics: list[str],
    order_by: list[dict],
    limit: int | None = None,
) -> LogicalPlan:
    nodes = [
        LogicalPlanNode(
            node_id="aggregate_main",
            node_type="group_by",
            source_tables=["sales_orders", "inventory_snapshots"],
            metrics=metrics,
            dimensions=["门店"],
            group_by=["门店"],
            metadata={"step_id": "main"},
        ),
        LogicalPlanNode(
            node_id="sort_main",
            node_type="sort",
            inputs=["aggregate_main"],
            source_tables=["sales_orders", "inventory_snapshots"],
            metrics=metrics,
            dimensions=["门店"],
            group_by=["门店"],
            order_by=order_by,
            metadata={"step_id": "main"},
        ),
    ]
    root_node_id = "sort_main"
    if limit is not None:
        nodes.append(
            LogicalPlanNode(
                node_id="limit_main",
                node_type="limit",
                inputs=["sort_main"],
                source_tables=["sales_orders", "inventory_snapshots"],
                metrics=metrics,
                dimensions=["门店"],
                group_by=["门店"],
                limit=limit,
                metadata={"step_id": "main"},
            )
        )
        root_node_id = "limit_main"
    return LogicalPlan(
        root_node_id=root_node_id,
        nodes=nodes,
        validation_errors=["force multi-source fallback in unit test"],
    )


def test_multi_source_metric_compiler_aggregates_sources_before_joining() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收和库存量分别是多少？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
        time_range={"start": "2026-01-01", "end": "2026-02-01"},
    )
    plan = QueryPlan(
        steps=[
            PlanStep(
                step_id="main",
                name="主查询",
                goal="按门店比较营收与库存量",
                step_type="query",
            )
        ],
        logical_plan=LogicalPlan(
            root_node_id="join_main",
            nodes=[
                LogicalPlanNode(
                    node_id="join_main",
                    node_type="join",
                    source_tables=["sales_orders", "inventory_snapshots"],
                    metrics=["营收", "库存量"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                )
            ],
            validation_errors=["join_main intentionally invalid in test"],
        ),
    )

    grounded_context = {**_grounded_context(), "dialect": "sqlite"}
    draft = SQLGeneratorService().generate(
        request,
        plan,
        grounded_context,
        _semantic_config(),
        row_limit=50,
    )

    assert plan.logical_plan is not None
    assert plan.logical_plan.compiler_supported is True
    assert len(draft.steps) == 1
    step = draft.steps[0]
    assert step.derived_spec["compiler_mode"] == "multi_source_metric_cte"
    assert step.derived_spec["compiled_terminal_node_type"] == "join"
    assert [item["node_type"] for item in step.derived_spec["compiled_wrapper_chain"]] == ["cte"]
    assert "WITH __metric_src_0 AS" in step.sql
    assert "FROM sales_orders src" in step.sql
    assert "FROM inventory_snapshots src" in step.sql
    assert "JOIN inventory_snapshots" not in step.sql
    assert "JOIN sales_orders" not in step.sql
    assert "FROM __metric_keys k" in step.sql
    assert "LEFT JOIN __metric_src_0 a0" in step.sql
    assert "LEFT JOIN __metric_src_1 a1" in step.sql
    assert step.bind_params["ms_main_0_start"] == "2026-01-01"
    assert step.bind_params["ms_main_0_end"] == "2026-02-01"
    assert step.derived_spec["sql_ir_preview"]["status"] == "skipped"
    assert step.derived_spec["sql_ir_preview"]["mode"] == "single_table_aggregate_preview"


def test_sql_generator_adds_single_table_sql_ir_preview_without_replacing_sql() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="按门店统计营收", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    grounded_context = {**_grounded_context(), "dialect": "sqlite"}
    draft = SQLGeneratorService().generate(
        request,
        plan,
        grounded_context,
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert step.derived_spec["source"] == "logical_plan_compiler"
    provenance = step.derived_spec["generation_provenance"]
    assert provenance["source"] == "logical_plan_compiler"
    assert provenance["owner"] == "SQLLogicalPlanDraftCompiler"
    assert provenance["compiler_mode"] == "logical_plan"
    assert provenance["fallback"] is False
    assert provenance["execution_mode"] == "sql"
    assert provenance["node_id"] == "aggregate_main"
    assert provenance["dialect"] == "sqlite"
    assert "FROM sales_orders t0" in step.sql
    preview = step.derived_spec["sql_ir_preview"]
    assert preview["status"] == "available"
    assert preview["mode"] == "single_table_aggregate_preview"
    assert preview["bind_params"] == {
        "time_start": "2026-03-01",
        "time_end": "2026-04-01",
    }
    assert preview["sql"] == (
        'SELECT store_name AS "门店", SUM(order_amount) AS "营收"\n'
        "FROM sales_orders\n"
        "WHERE order_date >= :time_start AND order_date < :time_end\n"
        "GROUP BY store_name\n"
        "ORDER BY 营收 DESC\n"
        "LIMIT 50"
    )


def test_sql_generator_skips_reused_sql_ir_preview_for_dependent_drilldown_steps() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        source_question="上个月各门店营收为什么有差异？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(
                step_id="main",
                name="主查询",
                goal="按门店统计营收",
                step_type="main",
            ),
            PlanStep(
                step_id="drilldown_1",
                name="归因下钻",
                goal="沿门店继续按品类下钻",
                step_type="drilldown",
                depends_on=["main"],
                binding_dimensions=["门店"],
                target_dimension="品类",
            ),
        ],
        logical_plan=LogicalPlan(
            strategy="multi_step",
            root_node_id="drilldown_1_node",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="drilldown_1_node",
                    node_type="group_by",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "drilldown_1", "target_dimension": "品类"},
                ),
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        {**_grounded_context(), "dialect": "sqlite"},
        _semantic_config(),
        row_limit=50,
    )

    main_preview = draft.steps[0].derived_spec["sql_ir_preview"]
    drilldown_preview = draft.steps[1].derived_spec["sql_ir_preview"]
    assert main_preview["status"] == "available"
    assert drilldown_preview["status"] == "skipped"
    assert drilldown_preview["reason"] == "dependent_step_preview_not_supported"
    assert "category_name" in draft.steps[1].sql


def test_sql_generator_template_branch_uses_compiler_owned_generation_provenance() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="按门店统计营收", step_type="query")]
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert step.derived_spec["source"] == "template_generation"
    provenance = step.derived_spec["generation_provenance"]
    assert provenance["source"] == "template_generation"
    assert provenance["owner"] == "SQLTemplateDraftCompiler"
    assert provenance["compiler_mode"] == "template_generation"
    assert provenance["fallback"] is True


def test_sql_compiler_join_context_resolver_uses_join_path_policy() -> None:
    resolver = SQLCompilerJoinContextResolver(JoinPathPolicy())
    payload = {
        "from_table": "stores",
        "to_table": "sales_orders",
        "path": ["stores", "regions", "sales_orders"],
    }
    logical_node = LogicalPlanNode(
        node_id="main",
        node_type="aggregate",
        source_tables=["sales_orders"],
        metadata={"join_path": [payload]},
    )

    join_context = resolver.resolve(logical_node)

    assert join_context.join_paths == [payload]
    assert join_context.mandatory_join_tables == ["sales_orders", "regions", "stores"]


def test_multi_source_metric_sql_executes_without_fact_join_fanout() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收和库存量分别是多少？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
        time_range={"start": "2026-01-01", "end": "2026-02-01"},
    )
    plan = QueryPlan(
        steps=[
            PlanStep(
                step_id="main",
                name="主查询",
                goal="按门店比较营收与库存量",
                step_type="query",
            )
        ]
    )
    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    sql = draft.steps[0].sql

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            CREATE TABLE inventory_snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                store_name TEXT NOT NULL,
                stock_qty INTEGER NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-01-05', '朝阳店', 100.0),
                (2, '2026-01-06', '朝阳店', 200.0),
                (3, '2026-01-07', '海淀店', 50.0);
            INSERT INTO inventory_snapshots VALUES
                (1, '朝阳店', 5),
                (2, '朝阳店', 7),
                (3, '海淀店', 11);
            """
        )
        rows = [
            dict(row)
            for row in connection.execute(sql, draft.steps[0].bind_params).fetchall()
        ]
    finally:
        connection.close()

    by_store = {row["门店"]: row for row in rows}
    assert by_store["朝阳店"]["营收"] == 300.0
    assert by_store["朝阳店"]["库存量"] == 12
    assert by_store["海淀店"]["营收"] == 50.0
    assert by_store["海淀店"]["库存量"] == 11


def test_multi_source_ranking_outputs_rank_column_and_filters_rank_limit() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月哪些门店营收排名前三但库存量最低？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        result_limit=3,
        ranking_order="asc",
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="排名", step_type="query")],
        logical_plan=_logical_plan_with_post_nodes(
            metrics=["营收", "库存量"],
            order_by=[
                {"field": "营收", "direction": "DESC"},
                {"field": "库存量", "direction": "ASC"},
            ],
            limit=3,
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "RANK() OVER (ORDER BY 营收 DESC) AS 排名" in step.sql
    assert "WHERE 排名 <= :ms_w_main_rank_limit" in step.sql
    assert "ORDER BY 库存量 ASC" in step.sql
    assert step.bind_params["ms_w_main_rank_limit"] == 3
    assert "排名" in step.target_fields
    assert [item["node_type"] for item in step.derived_spec["compiled_wrapper_chain"]] == ["cte", "subquery"]
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["window", "sort"]


def test_single_source_ranking_window_without_explicit_limit_compiles() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月各门店营收排名",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        ranking_order="desc",
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="排名", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="sort_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="window_main",
                    node_type="window",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={
                        "step_id": "main",
                        "window_function": "rank",
                        "window_alias": "__rank",
                    },
                ),
                LogicalPlanNode(
                    node_id="sort_main",
                    node_type="sort",
                    inputs=["window_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert plan.logical_plan is not None
    assert plan.logical_plan.compiler_supported is True
    assert step.derived_spec["source"] == "logical_plan_compiler"
    assert "RANK() OVER (ORDER BY 营收 DESC) AS __rank" in step.sql
    assert "WHERE __rank <=" not in step.sql
    assert "ORDER BY 营收 DESC" in step.sql
    assert "LIMIT 50" in step.sql
    assert "w_main_rank_limit" not in step.bind_params
    assert step.target_fields == ["门店", "营收"]
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["window", "sort"]


def test_parent_limited_breakdown_keeps_child_rows() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月营收最高的门店的品类分布是什么？",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        result_limit=1,
        ranking_order="desc",
        drilldown_target="门店",
        assumptions=["用户希望先找出上个月营收最高的门店，然后查看该门店内各品类的营收分布。"],
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="最高门店品类分布", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="limit_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店", "品类"],
                    group_by=["门店", "品类"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="sort_main",
                    node_type="sort",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店", "品类"],
                    group_by=["门店", "品类"],
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="limit_main",
                    node_type="limit",
                    inputs=["sort_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店", "品类"],
                    group_by=["门店", "品类"],
                    limit=1,
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "WITH __breakdown_base AS" in step.sql
    assert "__parent_selection AS" in step.sql
    assert "LIMIT :parent_limit_main" in step.sql
    assert "JOIN __parent_selection p ON b.门店 = p.门店" in step.sql
    assert "LIMIT 50" in step.sql
    assert step.bind_params["parent_limit_main"] == 1
    assert step.derived_spec["compiled_node_type"] == "parent_limited_breakdown"

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-03-05', '朝阳店', '服饰', 300.0),
                (2, '2026-03-06', '朝阳店', '食品', 200.0),
                (3, '2026-03-07', '海淀店', '服饰', 400.0),
                (4, '2026-03-08', '海淀店', '食品', 50.0);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [
        {"门店": "朝阳店", "品类": "服饰", "营收": 300.0},
        {"门店": "朝阳店", "品类": "食品", "营收": 200.0},
    ]


def test_single_source_compiler_records_emitted_sort_after_having() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月哪些门店营收超过5万？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="筛选门店", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="having_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="having_main",
                    node_type="having",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    having=[{"metric_name": "营收", "operator": ">", "value": 50000}],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "HAVING SUM(t0.order_amount) > :h_main_0" in step.sql
    assert "ORDER BY 营收 DESC" in step.sql
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["having", "sort"]


def test_share_of_total_compiler_filters_on_ratio_cte() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店上个月营收占比超过60%的有哪些？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        metric_filters=[{"metric_name": "营收", "operator": ">", "value": 0.6}],
        aggregation_mode="share_of_total",
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="营收占比", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "WITH __share_base AS" in step.sql
    assert "CROSS JOIN __share_total t" in step.sql
    assert "AS 占比" in step.sql
    assert "share_main_0" in step.bind_params
    assert step.bind_params["share_main_0"] == 0.6
    assert [item["node_type"] for item in step.derived_spec["compiled_wrapper_chain"]] == ["cte"]
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["having", "sort"]

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-03-05', '朝阳店', 300.0),
                (2, '2026-03-06', '海淀店', 100.0);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [{"门店": "朝阳店", "营收": 300.0, "占比": 0.75}]


def test_share_of_total_compiler_partitions_nested_composition_by_parent() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        source_question="上个月各门店营收构成里哪些品类贡献最大",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        aggregation_mode="share_of_total",
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="门店品类营收构成", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店", "品类"],
                    group_by=["门店", "品类"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "SELECT 门店, SUM(营收) AS __total_metric FROM __share_base GROUP BY 门店" in step.sql
    assert "LEFT JOIN __share_total t ON b.门店 = t.门店" in step.sql
    assert "CROSS JOIN __share_total t" not in step.sql
    assert "ORDER BY b.门店 ASC, 占比 DESC, b.营收 DESC" in step.sql

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-03-05', 'A店', '日化', 300.0),
                (2, '2026-03-06', 'A店', '食品', 100.0),
                (3, '2026-03-07', 'B店', '服装', 200.0);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [
        {"门店": "A店", "品类": "日化", "营收": 300.0, "占比": 0.75},
        {"门店": "A店", "品类": "食品", "营收": 100.0, "占比": 0.25},
        {"门店": "B店", "品类": "服装", "营收": 200.0, "占比": 1.0},
    ]


def test_average_threshold_compiler_uses_group_average_cte() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收高于平均值的门店有哪些？",
        metrics=["营收"],
        dimensions=["门店"],
        metric_filters=[{"metric_name": "营收", "operator": ">", "value": "average"}],
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="高于平均值", step_type="query")],
        logical_plan=LogicalPlan(
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    having=[{"metric_name": "营收", "operator": ">", "value": "average"}],
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert "WITH __metric_groups AS" in step.sql
    assert "AVG(营收) AS __avg_metric" in step.sql
    assert "b.营收 > a.__avg_metric" in step.sql
    assert step.sql.count("b.营收 > a.__avg_metric") == 1
    assert [item["node_type"] for item in step.derived_spec["compiled_wrapper_chain"]] == ["cte"]
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["having", "sort"]

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-03-05', '朝阳店', 300.0),
                (2, '2026-03-06', '海淀店', 100.0),
                (3, '2026-03-07', '望京店', 50.0);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [{"门店": "朝阳店", "营收": 300.0}]


def test_multi_source_period_comparison_compiler_uses_previous_period_cte() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="哪些品类上个月营收下降了但库存增加了？",
        metrics=["营收", "库存量"],
        dimensions=["品类"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        metric_filters=[{"metric_name": "营收", "operator": "<", "value": "previous_period"}],
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="跨期异常检测", step_type="query")]
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert step.derived_spec["compiler_mode"] == "multi_source_period_comparison_cte"
    assert "WITH __period_src_0_current AS" in step.sql
    assert "营收 < 上月营收" in step.sql
    assert step.bind_params["pc_main_0_previous_start"] == "2026-02-01"
    assert step.bind_params["pc_main_0_previous_end"] == "2026-03-01"
    assert step.target_fields == ["品类", "营收", "上月营收", "库存量"]
    assert [item["node_type"] for item in step.derived_spec["compiled_wrapper_chain"]] == ["cte"]
    assert [item["node_type"] for item in step.derived_spec["compiled_post_node_chain"]] == ["having", "sort"]

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            CREATE TABLE inventory_snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                stock_qty INTEGER NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-02-05', '朝阳店', '日化', 200.0),
                (2, '2026-03-06', '朝阳店', '日化', 100.0),
                (3, '2026-02-07', '海淀店', '服装', 100.0),
                (4, '2026-03-08', '海淀店', '服装', 150.0);
            INSERT INTO inventory_snapshots VALUES
                (1, '朝阳店', '日化', 5),
                (2, '通州店', '日化', 7),
                (3, '海淀店', '服装', 11);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [{"品类": "日化", "营收": 100.0, "上月营收": 200.0, "库存量": 12}]


def test_multi_source_period_comparison_compares_each_timed_metric_direction() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="哪些品类上个月营收下降了但库存增加了？",
        metrics=["营收", "库存量"],
        dimensions=["品类"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        metric_filters=[
            {"metric_name": "营收", "operator": "<", "value": "previous_period"},
            {"metric_name": "库存量", "operator": ">", "value": "previous_period"},
        ],
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="跨期异常检测", step_type="query")]
    )
    semantic = _semantic_config()
    semantic.metrics[1].default_time_column = "snapshot_date"
    grounded_context = _grounded_context()
    grounded_context["candidate_tables"][1]["columns"].append(
        {"name": "snapshot_date", "type": "TEXT"}
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        grounded_context,
        semantic,
        row_limit=50,
    )
    step = draft.steps[0]

    assert step.derived_spec["compiler_mode"] == "multi_source_period_comparison_cte"
    assert "库存量 > 上月库存量" in step.sql
    assert step.target_fields == ["品类", "营收", "上月营收", "库存量", "上月库存量"]

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            CREATE TABLE inventory_snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                snapshot_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                stock_qty INTEGER NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-02-05', '朝阳店', '日化', 200.0),
                (2, '2026-03-06', '朝阳店', '日化', 100.0),
                (3, '2026-02-07', '海淀店', '服装', 100.0),
                (4, '2026-03-08', '海淀店', '服装', 150.0),
                (5, '2026-02-09', '通州店', '食品', 100.0),
                (6, '2026-03-09', '通州店', '食品', 80.0);
            INSERT INTO inventory_snapshots VALUES
                (1, '2026-02-28', '朝阳店', '日化', 5),
                (2, '2026-03-31', '朝阳店', '日化', 8),
                (3, '2026-02-28', '海淀店', '服装', 3),
                (4, '2026-03-31', '海淀店', '服装', 9),
                (5, '2026-02-28', '通州店', '食品', 9),
                (6, '2026-03-31', '通州店', '食品', 4);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [
        {"品类": "日化", "营收": 100.0, "上月营收": 200.0, "库存量": 8, "上月库存量": 5}
    ]


def test_logical_compiler_uses_period_comparison_cte_for_single_source_filter() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="上个月哪个门店营收下滑最明显？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        comparison_basis="period_over_period",
        metric_filters=[{"metric_name": "营收", "operator": "<", "value": "previous_period"}],
        result_limit=1,
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="门店营收下滑识别", step_type="main")],
        logical_plan=LogicalPlan(
            root_node_id="having_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    comparison_basis="period_over_period",
                    metadata={"step_id": "main", "step_type": "main"},
                ),
                LogicalPlanNode(
                    node_id="having_main",
                    node_type="having",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    having=[{"metric_name": "营收", "operator": "<", "value": "previous_period"}],
                    time_range={"start": "2026-03-01", "end": "2026-04-01"},
                    comparison_basis="period_over_period",
                    metadata={"step_id": "main", "step_type": "main"},
                ),
            ],
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    step = draft.steps[0]

    assert step.derived_spec["compiler_mode"] == "multi_source_period_comparison_cte"
    assert "WITH __period_src_0_current AS" in step.sql
    assert "营收 < 上月营收" in step.sql
    assert "营收变化" in step.sql
    assert "LIMIT 1" in step.sql

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(
            """
            CREATE TABLE sales_orders (
                order_id INTEGER PRIMARY KEY,
                order_date TEXT NOT NULL,
                store_name TEXT NOT NULL,
                category_name TEXT NOT NULL,
                order_amount REAL NOT NULL
            );
            INSERT INTO sales_orders VALUES
                (1, '2026-02-05', '朝阳店', '日化', 500.0),
                (2, '2026-03-06', '朝阳店', '日化', 300.0),
                (3, '2026-02-07', '海淀店', '服装', 200.0),
                (4, '2026-03-08', '海淀店', '服装', 120.0);
            """
        )
        rows = [dict(row) for row in connection.execute(step.sql, step.bind_params).fetchall()]
    finally:
        connection.close()

    assert rows == [{"门店": "朝阳店", "营收": 300.0, "上月营收": 500.0, "营收变化": -200.0}]


def test_multi_source_compiler_ignores_implicit_planner_limit_without_ir_limit() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="哪个门店库存量最多但营收最低？",
        metrics=["库存量", "营收"],
        dimensions=["门店"],
        result_limit=None,
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="极值对比", step_type="query")],
        logical_plan=_logical_plan_with_post_nodes(
            metrics=["库存量", "营收"],
            order_by=[
                {"field": "库存量", "direction": "DESC"},
                {"field": "营收", "direction": "DESC"},
            ],
            limit=1,
        ),
    )

    draft = SQLGeneratorService().generate(
        request,
        plan,
        _grounded_context(),
        _semantic_config(),
        row_limit=50,
    )
    sql = draft.steps[0].sql

    assert "ORDER BY 库存量 DESC, 营收 ASC" in sql
    assert "LIMIT 50" in sql
    assert "LIMIT 1" not in sql
