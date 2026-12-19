"""SQL wrapper 构建策略测试。

覆盖 CTE 与 subquery 链式包装的 SQL 结构契约。"""

from __future__ import annotations

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder


class QuotedIdentifierPolicy(SQLCompilerIdentifierPolicy):
    @classmethod
    def safe_identifier(cls, name: str) -> str:
        return f'"{name}"'


def test_compiler_wrapper_builder_wraps_cte_and_subquery_chain() -> None:
    builder = SQLCompilerWrapperBuilder(identifier_policy=QuotedIdentifierPolicy())
    base_sql = builder.build_base_sql(
        select_parts=['store_name AS "门店"', 'SUM(amount) AS "营收"'],
        target_table="sales_orders",
        target_alias="t0",
        join_clauses=["LEFT JOIN stores s ON s.id = t0.store_id"],
        where_parts=["t0.order_date >= :start"],
        group_by_parts=["store_name"],
        having_clauses=['SUM(amount) > :min_amount'],
    )

    sql, payload, wrapper_type = builder.wrap_sql(
        base_sql=base_sql,
        selected_fields=["门店", "营收"],
        order_by_parts=[],
        order_metric_alias="营收",
        wrapper_nodes=[
            {"node_type": "cte", "metadata": {"cte_name": "__base"}},
            {"node_type": "subquery", "metadata": {"subquery_alias": "ranked"}},
        ],
        limit_value=20,
    )

    assert wrapper_type == "subquery"
    assert payload["compiled_wrapper_chain"] == [
        {"node_type": "cte", "wrapper_name": '"__base"'},
        {"node_type": "subquery", "wrapper_name": '"ranked"'},
    ]
    assert 'WITH "__base" AS (' in sql
    assert 'FROM "__base"' in sql
    assert 'ORDER BY "营收" DESC' in sql
    assert sql.endswith("LIMIT 20")
