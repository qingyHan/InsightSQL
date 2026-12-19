"""SQL preview diff 测试。

覆盖 changed clauses 诊断和归一化等价 SQL 判断。"""

from __future__ import annotations

from evaluation.metrics.sql_preview_diff import build_sql_preview_diff


def test_sql_preview_diff_ignores_alias_noise_but_reports_real_clause_drift() -> None:
    diff = build_sql_preview_diff(
        'SELECT store_name AS "门店", SUM(order_amount) AS "营收" FROM sales_orders GROUP BY store_name LIMIT 50',
        "SELECT store_name AS 门店, SUM(order_amount) AS 营收 FROM sales_orders t0 GROUP BY store_name ORDER BY 营收 DESC LIMIT 50",
    )

    assert diff["normalized_equal"] is False
    assert diff["changed_clauses"] == ["order by"]
    assert diff["preview_clauses"]["group by"] == "store_name"
    assert diff["production_clauses"]["limit"] == "50"


def test_sql_preview_diff_treats_compiler_aliases_and_bind_names_as_equivalent() -> None:
    diff = build_sql_preview_diff(
        'SELECT store_name AS "门店", SUM(order_amount) AS "营收"\n'
        "FROM sales_orders\n"
        "WHERE order_date >= :time_start AND order_date < :time_end\n"
        "GROUP BY store_name\n"
        "ORDER BY 营收 DESC\n"
        "LIMIT 50",
        "SELECT t0.store_name AS 门店, SUM(t0.order_amount) AS 营收\n"
        "FROM sales_orders t0\n"
        "WHERE t0.order_date >= :t_range_start_main AND t0.order_date < :t_range_end_main\n"
        "GROUP BY t0.store_name\n"
        "ORDER BY 营收 DESC\n"
        "LIMIT 50",
    )

    assert diff["normalized_equal"] is True
    assert diff["changed_clauses"] == []


def test_sql_preview_diff_reports_normalized_equal_sql() -> None:
    diff = build_sql_preview_diff(
        "SELECT *\nFROM sales_orders\nLIMIT 10",
        " select * from sales_orders limit 10 ",
    )

    assert diff["normalized_equal"] is True
    assert diff["changed_clauses"] == []
