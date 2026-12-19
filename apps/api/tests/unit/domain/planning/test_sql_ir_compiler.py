"""SQL IR 编译预览测试。

覆盖参数化 select、安全拒绝、最小聚合 SQL 和跨表多指标预览限制。"""

from __future__ import annotations

import pytest

from app.domain.planning.logical_plan_sql_ir_builder import (
    LogicalPlanSqlIRBuilder,
    LogicalPlanSqlIRBuildError,
)
from app.domain.sql.ir import SqlIRFilter, SqlIROrderBy, SqlIRQuery, SqlIRSelectItem
from app.domain.sql.ir_compiler import SqlIRCompileError, SqlIRCompiler
from app.models.enums import IntentType
from app.models.schemas import (
    FilterCondition,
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
                expression="SUM(net_sales)",
                source_table="sales_orders",
                display_name="营收",
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="订单数",
                expression="COUNT(order_id)",
                source_table="sales_orders",
                display_name="订单数",
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="库存量",
                expression="SUM(stock_qty)",
                source_table="inventory_snapshots",
                display_name="库存量",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
                display_name="门店",
            )
        ],
    )


def test_sql_ir_compiler_compiles_parameterized_select() -> None:
    compiler = SqlIRCompiler()

    result = compiler.compile_select(
        SqlIRQuery(
            source_table="sales_orders",
            select=[
                SqlIRSelectItem("store_name", "门店"),
                SqlIRSelectItem("SUM(net_sales)", "营收"),
            ],
            filters=[
                SqlIRFilter(
                    "order_date >= :time_start AND order_date < :time_end",
                    {"time_start": "2026-03-01", "time_end": "2026-04-01"},
                )
            ],
            group_by=["store_name"],
            order_by=[SqlIROrderBy("营收", "DESC")],
            limit=10,
        )
    )

    assert result.sql == "\n".join(
        [
            'SELECT store_name AS "门店", SUM(net_sales) AS "营收"',
            "FROM sales_orders",
            "WHERE order_date >= :time_start AND order_date < :time_end",
            "GROUP BY store_name",
            "ORDER BY 营收 DESC",
            "LIMIT 10",
        ]
    )
    assert result.bind_params == {"time_start": "2026-03-01", "time_end": "2026-04-01"}


def test_sql_ir_compiler_rejects_unsafe_table_and_expression() -> None:
    compiler = SqlIRCompiler()

    with pytest.raises(SqlIRCompileError):
        compiler.compile_select(
            SqlIRQuery(
                source_table="sales_orders;DROP",
                select=[SqlIRSelectItem("COUNT(*)", "cnt")],
            )
        )
    with pytest.raises(SqlIRCompileError):
        compiler.compile_select(
            SqlIRQuery(
                source_table="sales_orders",
                select=[SqlIRSelectItem("COUNT(*); DROP TABLE users", "cnt")],
            )
        )


def test_logical_plan_sql_ir_builder_creates_minimal_aggregate_sql() -> None:
    builder = LogicalPlanSqlIRBuilder()
    compiler = SqlIRCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="2026年3月各门店营收前5",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        filters=[FilterCondition(dimension_name="门店", operator="=", value="上海店")],
        result_limit=5,
        ranking_order="desc",
    )

    ir_query = builder.build_aggregate_query(request, _semantic_config(), row_limit=100)
    result = compiler.compile_select(ir_query)

    assert result.sql == "\n".join(
        [
            'SELECT store_name AS "门店", SUM(net_sales) AS "营收"',
            "FROM sales_orders",
            "WHERE order_date >= :time_start AND order_date < :time_end AND store_name = :filter_0",
            "GROUP BY store_name",
            "ORDER BY 营收 DESC",
            "LIMIT 5",
        ]
    )
    assert result.bind_params == {
        "time_start": "2026-03-01",
        "time_end": "2026-04-01",
        "filter_0": "上海店",
    }


def test_logical_plan_sql_ir_builder_supports_same_table_multi_metric_sql() -> None:
    builder = LogicalPlanSqlIRBuilder()
    compiler = SqlIRCompiler()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收和订单数是多少？",
        metrics=["营收", "订单数"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )

    ir_query = builder.build_aggregate_query(request, _semantic_config(), row_limit=100)
    result = compiler.compile_select(ir_query)

    assert result.sql == "\n".join(
        [
            'SELECT store_name AS "门店", SUM(net_sales) AS "营收", COUNT(order_id) AS "订单数"',
            "FROM sales_orders",
            "WHERE order_date >= :time_start AND order_date < :time_end",
            "GROUP BY store_name",
            "ORDER BY 营收 DESC",
            "LIMIT 100",
        ]
    )


def test_logical_plan_sql_ir_builder_rejects_cross_table_multi_metric_preview() -> None:
    builder = LogicalPlanSqlIRBuilder()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收和库存量是多少？",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
    )

    with pytest.raises(LogicalPlanSqlIRBuildError, match="primary metric source table"):
        builder.build_aggregate_query(request, _semantic_config(), row_limit=100)
