"""SQL HAVING 条件策略测试。

覆盖参数化 HAVING clause 构建和非法条件诊断。"""

from types import SimpleNamespace

from app.domain.sql.having_policy import SQLHavingPolicy


def test_sql_having_policy_builds_parameterized_clauses() -> None:
    policy = SQLHavingPolicy()
    metric_map = {"营收": SimpleNamespace(expression="SUM(order_amount)")}

    clauses, params, unresolved = policy.build_clauses(
        [{"metric_name": "营收", "operator": ">", "value": 1000}],
        metric_map,
        "t0",
        {"order_amount"},
        "main",
    )

    assert clauses == ["SUM(t0.order_amount) > :h_main_0"]
    assert params == {"h_main_0": 1000}
    assert unresolved == []


def test_sql_having_policy_reports_invalid_conditions() -> None:
    policy = SQLHavingPolicy()
    metric_map = {"营收": SimpleNamespace(expression="SUM(order_amount)")}

    clauses, params, unresolved = policy.build_clauses(
        [
            {"metric_name": "营收", "operator": "LIKE", "value": 1000},
            {"metric_name": "客单价", "operator": ">", "value": 50},
            {"metric_name": "营收", "operator": ">", "value": None},
            "bad",
        ],
        metric_map,
        "t0",
        {"order_amount"},
        "main",
    )

    assert clauses == []
    assert params == {}
    assert unresolved == ["营收", "客单价", "营收", "having_3"]
