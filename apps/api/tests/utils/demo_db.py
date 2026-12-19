"""测试工具：构建销售订单 SQLite 样例库与查询 API 夹具，覆盖 datasource/API 验证。"""

import sqlite3
from pathlib import Path
from uuid import uuid4

from app.core.database import SessionLocal
from app.models.db import SemanticModel
from tests.utils.client import TestClient
from tests.utils.runtime_paths import TEST_RUNTIME_DIR

ANALYST_HEADERS = {"X-User-Id": "analyst-user", "X-User-Role": "analyst"}
ADMIN_HEADERS = {"X-User-Id": "admin-user", "X-User-Role": "admin"}
AUDITOR_HEADERS = {"X-User-Id": "auditor-user", "X-User-Role": "auditor"}

ROWS = [
    (1, "2026-01-03", "朝阳店", "服装", "门店", "会员", 12600.0, 3900.0),
    (2, "2026-01-05", "朝阳店", "食品", "门店", "新客", 8200.0, 2100.0),
    (3, "2026-01-08", "海淀店", "服装", "小程序", "会员", 16800.0, 5100.0),
    (4, "2026-01-10", "海淀店", "日化", "小程序", "新客", 7300.0, 1700.0),
    (5, "2026-01-12", "通州店", "食品", "门店", "会员", 9100.0, 2200.0),
    (6, "2026-01-18", "通州店", "服装", "门店", "会员", 6400.0, 1600.0),
    (7, "2026-02-03", "朝阳店", "服装", "门店", "会员", 8700.0, 2200.0),
    (8, "2026-02-06", "朝阳店", "食品", "门店", "新客", 9600.0, 2400.0),
    (9, "2026-02-09", "海淀店", "服装", "小程序", "会员", 15400.0, 4400.0),
    (10, "2026-02-10", "海淀店", "日化", "小程序", "新客", 7900.0, 1900.0),
    (11, "2026-02-12", "通州店", "食品", "门店", "会员", 9800.0, 2500.0),
    (12, "2026-02-16", "通州店", "服装", "门店", "会员", 5100.0, 1100.0),
    (13, "2026-02-20", "朝阳店", "日化", "小程序", "会员", 4900.0, 1200.0),
    (14, "2026-02-22", "海淀店", "食品", "门店", "会员", 8600.0, 2100.0),
    (15, "2026-02-24", "通州店", "日化", "门店", "新客", 4300.0, 900.0),
    (16, "2026-02-26", "朝阳店", "服装", "门店", "会员", 6100.0, 1500.0),
]

SCHEMA_SQL = """
DROP TABLE IF EXISTS sales_orders;
CREATE TABLE sales_orders (
    order_id INTEGER PRIMARY KEY,
    order_date TEXT NOT NULL,
    store_name TEXT NOT NULL,
    category_name TEXT NOT NULL,
    channel_name TEXT NOT NULL,
    customer_level TEXT NOT NULL,
    order_amount REAL NOT NULL,
    gross_profit REAL NOT NULL
);
"""


def seed_sqlite_demo(db_path: Path, extra_rows: list[tuple] | None = None) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.cursor()
        cursor.executescript(SCHEMA_SQL)
        cursor.executemany(
            """
            INSERT INTO sales_orders (
                order_id,
                order_date,
                store_name,
                category_name,
                channel_name,
                customer_level,
                order_amount,
                gross_profit
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [*ROWS, *(extra_rows or [])],
        )
        connection.commit()
    finally:
        connection.close()
    return db_path


def build_profile_fixture(client: TestClient) -> dict:
    temp_dir = TEST_RUNTIME_DIR
    business_db_path = seed_sqlite_demo(temp_dir / f"profile-demo-{uuid4().hex}.sqlite")
    response = client.post(
        "/api/datasources",
        json={
            "name": f"profile-test-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(business_db_path),
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200
    return response.json()


def build_query_fixture(
    client: TestClient,
    *,
    extra_demo_rows: list[tuple] | None = None,
    broken_metric_table: bool = False,
    broken_metric_column: bool = False,
    broken_dimension_column: bool = False,
    broken_join_dimension_source: bool = False,
    broken_drilldown_dimension_source: bool = False,
    multi_level_drilldown: bool = False,
    sensitive_customer_level_access: str | None = None,
    deny_category_dimension: bool = False,
    role_policies: list[dict] | None = None,
    force_direct_semantic_insert: bool = False,
) -> dict:
    temp_dir = TEST_RUNTIME_DIR
    business_db_path = seed_sqlite_demo(
        temp_dir / f"query-demo-{uuid4().hex}.sqlite",
        extra_rows=extra_demo_rows,
    )

    datasource = client.post(
        "/api/datasources",
        json={
            "name": f"query-test-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(business_db_path),
        },
    ).json()

    metric_table = "sales_orderz" if broken_metric_table else "sales_orders"
    metric_expression = "SUM(order_amunt)" if broken_metric_column else "SUM(order_amount)"
    store_dimension_column = "store_nam" if broken_dimension_column else "store_name"
    dimensions = [
        {
            "name": "门店",
            "source_table": "dim_stores" if broken_join_dimension_source else "sales_orders",
            "column": store_dimension_column,
            "display_name": "门店",
            "synonyms": ["店铺"],
            "drilldown_to": ["品类"],
        },
        {
            "name": "品类",
            "source_table": "dim_categories" if broken_drilldown_dimension_source else "sales_orders",
            "column": "category_name",
            "display_name": "品类",
            "synonyms": ["分类"],
            "drilldown_to": ["渠道"] if multi_level_drilldown else [],
        },
    ]
    if multi_level_drilldown:
        dimensions.append(
            {
                "name": "渠道",
                "source_table": "sales_orders",
                "column": "channel_name",
                "display_name": "渠道",
                "synonyms": ["来源渠道"],
                "drilldown_to": [],
            }
        )
    sensitive_fields: list[dict] = []
    if deny_category_dimension:
        sensitive_fields.append(
            {
                "table": "sales_orders",
                "field": "category_name",
                "access": "deny",
            }
        )
    if sensitive_customer_level_access:
        dimensions.append(
            {
                "name": "客户等级",
                "source_table": "sales_orders",
                "column": "customer_level",
                "display_name": "客户等级",
                "synonyms": ["会员等级"],
                "drilldown_to": [],
            }
        )
        sensitive_fields.append(
            {
                "table": "sales_orders",
                "field": "customer_level",
                "access": sensitive_customer_level_access,
                "mask_pattern": "{value}-已脱敏" if sensitive_customer_level_access == "mask" else None,
            }
        )

    semantic_payload = {
        "metrics": [
            {
                "name": "营收",
                "expression": metric_expression,
                "source_table": metric_table,
                "display_name": "营收",
                "synonyms": ["销售额"],
                "default_time_column": "order_date",
                "priority": 10,
            },
            {
                "name": "毛利",
                "expression": "SUM(gross_profit)",
                "source_table": "sales_orders",
                "display_name": "毛利",
                "synonyms": ["利润", "毛利润"],
                "default_time_column": "order_date",
                "priority": 20,
            },
            {
                "name": "订单数",
                "expression": "COUNT(order_id)",
                "source_table": "sales_orders",
                "display_name": "订单数",
                "synonyms": ["订单量"],
                "default_time_column": "order_date",
                "priority": 30,
            },
            {
                "name": "毛利率",
                "expression": "SUM(gross_profit) / NULLIF(SUM(order_amount), 0)",
                "source_table": "sales_orders",
                "display_name": "毛利率",
                "synonyms": ["利润率"],
                "default_time_column": "order_date",
                "priority": 40,
            },
            {
                "name": "客单价",
                "expression": "SUM(order_amount) / NULLIF(COUNT(order_id), 0)",
                "source_table": "sales_orders",
                "display_name": "客单价",
                "synonyms": ["平均订单金额", "平均客单价"],
                "default_time_column": "order_date",
                "priority": 50,
            },
        ],
        "dimensions": dimensions,
        "business_terms": [],
        "time_rules": [],
        "sensitive_fields": sensitive_fields,
        "drilldown_rules": [
            {
                "metric_name": "营收",
                "dimensions": ["门店", "品类", "渠道"] if multi_level_drilldown else ["门店", "品类"],
                "description": "门店异常后继续按品类、渠道下钻" if multi_level_drilldown else "门店异常后优先按品类下钻",
            },
            {
                "metric_name": "毛利率",
                "dimensions": ["门店", "品类", "渠道"] if multi_level_drilldown else ["门店", "品类"],
                "description": "毛利率分析默认沿门店到品类继续下钻",
            },
            {
                "metric_name": "客单价",
                "dimensions": ["门店", "品类", "渠道"] if multi_level_drilldown else ["门店", "品类"],
                "description": "客单价分析默认沿门店到品类继续下钻",
            },
        ],
        "role_policies": role_policies or [],
        "default_entity_table": "sales_orders",
    }

    has_broken_semantic = any(
        [
            broken_metric_table,
            broken_metric_column,
            broken_dimension_column,
            broken_join_dimension_source,
            broken_drilldown_dimension_source,
            force_direct_semantic_insert,
        ]
    )
    if has_broken_semantic:
        # 修复链路需要历史坏配置样本，这里绕过公开 API 校验，直接写入系统库。
        with SessionLocal() as db:
            db.add(SemanticModel(datasource_id=datasource["id"], config_json=semantic_payload))
            db.commit()
    else:
        semantic_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": semantic_payload},
        )
        assert semantic_response.status_code == 200
    return datasource
