"""SQL 安全服务测试。

覆盖只读 SQL 校验、危险语句拦截、语义配置表白名单和字段引用保护。
不覆盖真实数据库执行、SQL 编译器生成质量或 API 权限边界。
"""

from __future__ import annotations

import pytest
import sqlglot

from app.models.schemas import SemanticConfig
from app.security.sql_safety_service import SQLSafetyService, SQLSafetyViolation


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
                }
            ],
        }
    )


def test_column_whitelist_allows_cte_aliases_for_semantic_columns() -> None:
    sql = """
    WITH __metric_src_0 AS (
      SELECT src.store_name AS __d_0, SUM(src.order_amount) AS __m_0
      FROM sales_orders src
      GROUP BY src.store_name
    ),
    __metric_src_1 AS (
      SELECT src.store_name AS __d_0, SUM(src.stock_qty) AS __m_1
      FROM inventory_snapshots src
      GROUP BY src.store_name
    )
    SELECT COALESCE(a0.__m_0, 0) AS 营收, COALESCE(a1.__m_1, 0) AS 库存量
    FROM __metric_src_0 a0
    LEFT JOIN __metric_src_1 a1 ON a0.__d_0 = a1.__d_0
    LIMIT 50
    """

    result = SQLSafetyService().validate(sql, _semantic_config(), grounded_context={})

    assert result.warnings
    assert result.decisions[0]["decision"] == "allow"
    assert result.decisions[0]["policy"] == "sql_safety"


def test_column_whitelist_allows_generated_alias_with_unicode_bind_param() -> None:
    semantic = SemanticConfig.model_validate(
        {
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(order_amount)",
                    "source_table": "sales_orders",
                    "default_time_column": "order_date",
                }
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
                },
            ],
        }
    )
    sql = """
    SELECT t0.category_name AS 品类, SUM(t0.order_amount) AS 营收
    FROM sales_orders t0
    WHERE t0.order_date >= :t_range_start_drilldown_1
      AND t0.order_date < :t_range_end_drilldown_1
      AND t0.store_name = :main_门店
    GROUP BY t0.category_name
    ORDER BY 营收 DESC
    LIMIT 500
    """

    result = SQLSafetyService().validate(sql, semantic, grounded_context={})

    assert result.decisions[0]["decision"] == "allow"
    assert "未检测到 WHERE 条件，请确认扫描范围是否过大" not in result.warnings
    assert "查询未设置 LIMIT，系统将按执行层限制返回行数" not in result.warnings


def test_column_whitelist_still_blocks_unknown_alias_columns() -> None:
    sql = """
    SELECT src.password_hash
    FROM sales_orders src
    LIMIT 50
    """

    with pytest.raises(SQLSafetyViolation, match="password_hash") as exc_info:
        SQLSafetyService().validate(sql, _semantic_config(), grounded_context={})

    assert exc_info.value.decision == {
        "decision": "block",
        "reason": "查询引用了语义层未定义的字段：src.password_hash，疑似非法字段访问，请确认语义配置或联系管理员",
        "policy": "field_whitelist",
        "visible_to_user": True,
        "risk_level": "high",
        "blocked_fields": [{"field": "src.password_hash", "access": "undefined"}],
        "remediation": "请在语义层补充字段定义，或移除未授权字段引用后重试。",
    }


def test_column_whitelist_regex_fallback_blocks_unknown_bare_column(monkeypatch) -> None:
    def _raise_parse_error(*_args, **_kwargs):
        raise sqlglot.errors.ParseError("forced parser failure")

    monkeypatch.setattr(sqlglot, "parse_one", _raise_parse_error)

    sql = """
    SELECT password_hash
    FROM sales_orders
    LIMIT 50
    """

    with pytest.raises(SQLSafetyViolation, match="password_hash") as exc_info:
        SQLSafetyService().validate(sql, _semantic_config(), grounded_context={})

    assert exc_info.value.decision["policy"] == "field_whitelist"
    assert exc_info.value.decision["blocked_fields"] == [
        {"field": "password_hash", "access": "undefined"}
    ]
    assert exc_info.value.decision["remediation"] == "请在语义层补充字段定义，或移除未授权字段引用后重试。"


def test_column_whitelist_allows_window_function_projection_alias() -> None:
    sql = """
    WITH __joined_metrics AS (
      SELECT src.store_name AS 门店, SUM(src.order_amount) AS 营收
      FROM sales_orders src
      GROUP BY src.store_name
    )
    SELECT 门店, 营收, 排名
    FROM (
      SELECT 门店, 营收, RANK() OVER (ORDER BY 营收 DESC) AS 排名
      FROM __joined_metrics
    ) ranked_metrics
    ORDER BY 排名
    LIMIT 50
    """

    result = SQLSafetyService().validate(sql, _semantic_config(), grounded_context={})

    assert result.warnings


def test_sql_safety_violation_exposes_block_decision_for_sensitive_field() -> None:
    semantic = SemanticConfig.model_validate(
        {
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(order_amount)",
                    "source_table": "sales_orders",
                }
            ],
            "sensitive_fields": [
                {"table": "sales_orders", "field": "customer_phone", "access": "deny"}
            ],
        }
    )

    with pytest.raises(SQLSafetyViolation) as exc_info:
        SQLSafetyService().validate(
            "SELECT customer_phone FROM sales_orders LIMIT 50",
            semantic,
            grounded_context={},
        )

    assert exc_info.value.decision == {
        "decision": "block",
        "reason": "查询命中了敏感字段 customer_phone，默认不允许访问",
        "policy": "sensitive_field",
        "visible_to_user": True,
        "risk_level": "high",
        "blocked_fields": [
            {"table": "sales_orders", "field": "customer_phone", "access": "deny"}
        ],
        "remediation": "请移除敏感字段 customer_phone，或在语义层为该字段配置脱敏访问策略。",
    }
    assert exc_info.value.decisions == [exc_info.value.decision]


def test_sql_safety_violation_exposes_readonly_block_details() -> None:
    with pytest.raises(SQLSafetyViolation) as exc_info:
        SQLSafetyService().validate(
            "DELETE FROM sales_orders WHERE store_name = '西湖店'",
            _semantic_config(),
            grounded_context={},
        )

    assert exc_info.value.decision == {
        "decision": "block",
        "reason": "仅允许 SELECT / CTE 查询，检测到高风险语句",
        "policy": "readonly_query",
        "visible_to_user": True,
        "risk_level": "critical",
        "blocked_statement": "DELETE",
        "remediation": "请改写为 SELECT 或 WITH 只读查询，并移除写入、DDL 或多语句片段。",
    }
