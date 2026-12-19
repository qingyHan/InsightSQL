from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

_STORES = ["朝阳店", "海淀店", "通州店"]
_CATEGORIES = ["服装", "食品", "日化"]
_CHANNELS = ["门店", "小程序"]
_LEVELS = ["会员", "新客"]

# Deterministic 16-row seed baseline used by focused evaluation tests.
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


def _generate_extended_rows(seed: int = 2026, months: int = 12) -> list[tuple]:
    """Generate ~1,000+ sales_orders rows across 12 months while preserving
    the same value domain (stores/categories/channels/levels) so that all
    existing sme_suite cases remain valid."""
    rng = random.Random(seed)
    rows: list[tuple] = list(ROWS)  # Start with deterministic baseline rows.
    oid = len(ROWS) + 1
    start_date = date(2025, 7, 1)

    for month_offset in range(months):
        month_start = date(
            start_date.year + (start_date.month + month_offset - 1) // 12,
            (start_date.month + month_offset - 1) % 12 + 1,
            1,
        )
        for store in _STORES:
            for _ in range(rng.randint(25, 40)):
                d = month_start + timedelta(days=rng.randint(0, 27))
                cat = rng.choice(_CATEGORIES)
                ch = rng.choice(_CHANNELS)
                lv = rng.choice(_LEVELS)
                amt = round(rng.uniform(2000, 25000), 2)
                gp = round(amt * rng.uniform(0.15, 0.38), 2)
                rows.append((oid, str(d), store, cat, ch, lv, amt, gp))
                oid += 1
    return rows


def _generate_extended_inventory(seed: int = 2026) -> list[tuple]:
    rng = random.Random(seed)
    rows: list[tuple] = list(INVENTORY_ROWS)
    sid = len(INVENTORY_ROWS) + 1
    for store in _STORES:
        for cat in _CATEGORIES:
            if (store, cat) in {
                ("朝阳店", "服装"),
                ("朝阳店", "食品"),
                ("海淀店", "服装"),
                ("通州店", "日化"),
            }:
                continue
            rows.append((sid, store, cat, rng.randint(30, 200)))
            sid += 1
    return rows


def _generate_extended_marketing(seed: int = 2026) -> list[tuple]:
    rng = random.Random(seed)
    rows: list[tuple] = list(MARKETING_ROWS)
    sid = len(MARKETING_ROWS) + 1
    channels = ["抖音", "小红书", "公众号"]
    for month_offset in range(12):
        d = date(2025, 7, 1) + timedelta(days=month_offset * 30)
        for ch in channels:
            rows.append((sid, str(d), ch, round(rng.uniform(1000, 8000), 2)))
            sid += 1
    return rows


def _generate_extended_tickets(seed: int = 2026) -> list[tuple]:
    rng = random.Random(seed)
    rows: list[tuple] = list(SUPPORT_ROWS)
    tid = len(SUPPORT_ROWS) + 1
    issues = ["物流延迟", "缺货", "售后退款", "质量问题", "服务态度"]
    for store in _STORES:
        for issue in issues:
            if (store, issue) in {
                ("朝阳店", "物流延迟"),
                ("海淀店", "缺货"),
                ("通州店", "售后退款"),
            }:
                continue
            rows.append((tid, store, issue, rng.randint(1, 8)))
            tid += 1
    return rows


INVENTORY_ROWS = [
    (1, "朝阳店", "服装", 128),
    (2, "朝阳店", "食品", 76),
    (3, "海淀店", "服装", 143),
    (4, "通州店", "日化", 58),
]

MARKETING_ROWS = [
    (1, "2026-02-01", "抖音", 5200.0),
    (2, "2026-02-08", "小红书", 3100.0),
    (3, "2026-02-12", "公众号", 1800.0),
]

SUPPORT_ROWS = [
    (1, "朝阳店", "物流延迟", 3),
    (2, "海淀店", "缺货", 2),
    (3, "通州店", "售后退款", 4),
]

SCHEMA_SQL = """
DROP TABLE IF EXISTS sales_orders;
DROP TABLE IF EXISTS inventory_snapshots;
DROP TABLE IF EXISTS marketing_spend;
DROP TABLE IF EXISTS support_tickets;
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
CREATE TABLE inventory_snapshots (
    snapshot_id INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    category_name TEXT NOT NULL,
    stock_qty INTEGER NOT NULL
);
CREATE TABLE marketing_spend (
    spend_id INTEGER PRIMARY KEY,
    spend_date TEXT NOT NULL,
    channel_name TEXT NOT NULL,
    spend_amount REAL NOT NULL
);
CREATE TABLE support_tickets (
    ticket_id INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    issue_type TEXT NOT NULL,
    ticket_count INTEGER NOT NULL
);
"""

DEFAULT_SEMANTIC_CONFIG = {
    "metrics": [
        {
            "name": "营收",
            "expression": "SUM(order_amount)",
            "source_table": "sales_orders",
            "display_name": "营收",
            "synonyms": ["销售额", "营业额", "净销售额", "GMV", "收入", "营业收入", "卖了多少"],
            "description": "默认经营规模指标，适合回答卖了多少、收入、总共赚了多少这类泛化经营规模问题。",
            "default_time_column": "order_date",
            "priority": 10,
        },
        {
            "name": "毛利",
            "expression": "SUM(gross_profit)",
            "source_table": "sales_orders",
            "display_name": "毛利",
            "synonyms": ["利润", "毛利润", "盈利"],
            "description": "默认利润类分析指标。用户说利润、赚钱能力、最赚钱时，如未明确说净利润，优先理解为毛利。",
            "default_time_column": "order_date",
            "priority": 20,
        },
        {
            "name": "毛利率",
            "expression": "SUM(gross_profit) / NULLIF(SUM(order_amount), 0)",
            "source_table": "sales_orders",
            "display_name": "毛利率",
            "synonyms": ["利润率"],
            "description": "毛利占营收的比率；仅在用户明确提到毛利率或利润率时选择。",
            "default_time_column": "order_date",
            "priority": 21,
        },
        {
            "name": "订单数",
            "expression": "COUNT(DISTINCT order_id)",
            "source_table": "sales_orders",
            "display_name": "订单数",
            "synonyms": ["订单量", "单数"],
            "description": "去重后的订单总数，衡量交易笔数。",
            "default_time_column": "order_date",
            "priority": 25,
        },
        {
            "name": "客单价",
            "expression": "SUM(order_amount) / NULLIF(COUNT(DISTINCT order_id), 0)",
            "source_table": "sales_orders",
            "display_name": "客单价",
            "synonyms": ["平均订单金额", "平均客单价", "均价"],
            "description": "平均每笔订单的金额，衡量顾客消费水平。",
            "default_time_column": "order_date",
            "priority": 26,
        },
        {
            "name": "净利润",
            "expression": "SUM(gross_profit)",
            "source_table": "sales_orders",
            "display_name": "净利润",
            "synonyms": ["净赚", "净收益"],
            "description": "更窄口径的利润指标；只有在用户明确提到净利润、净赚、净收益时才优先选择。当前 demo 数据里它是近似演示口径，不应默认覆盖毛利或营收。",
            "default_time_column": "order_date",
            "priority": 30,
        },
        {
            "name": "库存量",
            "expression": "SUM(stock_qty)",
            "source_table": "inventory_snapshots",
            "display_name": "库存量",
            "synonyms": ["库存", "库存数量", "存货"],
            "description": "各门店各品类的当前库存数量。",
            "priority": 40,
        },
        {
            "name": "营销投放",
            "expression": "SUM(spend_amount)",
            "source_table": "marketing_spend",
            "display_name": "营销投放",
            "synonyms": ["投放费用", "推广费用", "营销费用"],
            "description": "各渠道的营销投放总金额。",
            "default_time_column": "spend_date",
            "priority": 50,
        },
        {
            "name": "工单数",
            "expression": "SUM(ticket_count)",
            "source_table": "support_tickets",
            "display_name": "工单数",
            "synonyms": ["客诉量", "投诉数", "工单量", "投诉"],
            "description": "各门店各问题类型的客服工单数量。",
            "priority": 60,
        },
    ],
    "dimensions": [
        {
            "name": "门店",
            "source_table": "sales_orders",
            "column": "store_name",
            "display_name": "门店",
            "synonyms": ["店铺"],
            "drilldown_to": ["一级品类", "渠道"],
        },
        {
            "name": "一级品类",
            "source_table": "sales_orders",
            "column": "category_name",
            "display_name": "一级品类",
            "synonyms": ["品类", "大类", "分类", "类目"],
            "drilldown_to": ["渠道"],
        },
        {
            "name": "渠道",
            "source_table": "sales_orders",
            "column": "channel_name",
            "display_name": "渠道",
            "synonyms": ["来源渠道", "销售渠道"],
            "drilldown_to": [],
        },
        {
            "name": "会员等级",
            "source_table": "sales_orders",
            "column": "customer_level",
            "display_name": "会员等级",
            "synonyms": ["客户等级"],
            "drilldown_to": [],
        },
        {
            "name": "问题类型",
            "source_table": "support_tickets",
            "column": "issue_type",
            "display_name": "问题类型",
            "synonyms": ["工单类型", "投诉类型"],
            "drilldown_to": [],
        },
    ],
    "business_terms": [],
    "time_rules": [],
    "sensitive_fields": [],
    "drilldown_rules": [
        {
            "metric_name": "营收",
            "dimensions": ["门店", "一级品类", "渠道"],
            "description": "优先从门店下钻到品类、渠道",
        }
    ],
    "role_policies": [],
    "default_entity_table": "sales_orders",
    "join_relations": [
        {
            "from_table": "sales_orders",
            "to_table": "inventory_snapshots",
            "on": [
                {"from": "store_name", "to": "store_name"},
                {"from": "category_name", "to": "category_name"},
            ],
            "type": "left",
            "description": "销售订单按门店+品类关联库存快照",
        },
        {
            "from_table": "sales_orders",
            "to_table": "support_tickets",
            "on": [{"from": "store_name", "to": "store_name"}],
            "type": "left",
            "description": "销售订单按门店关联客服工单",
        },
        {
            "from_table": "sales_orders",
            "to_table": "marketing_spend",
            "on": [{"from": "channel_name", "to": "channel_name"}],
            "type": "left",
            "description": "销售订单按渠道关联营销投放",
        },
    ],
}

DEFAULT_SCHEMA_SNAPSHOT = {
    "dialect": "sqlite",
    "tables": [
        {
            "name": "sales_orders",
            "columns": [
                {"name": "order_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "order_date", "type": "TEXT", "nullable": False, "default": None},
                {"name": "store_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "category_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "channel_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "customer_level", "type": "TEXT", "nullable": False, "default": None},
                {"name": "order_amount", "type": "REAL", "nullable": False, "default": None},
                {"name": "gross_profit", "type": "REAL", "nullable": False, "default": None},
            ],
            "foreign_keys": [],
        },
        {
            "name": "inventory_snapshots",
            "columns": [
                {"name": "snapshot_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "store_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "category_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "stock_qty", "type": "INTEGER", "nullable": False, "default": None},
            ],
            "foreign_keys": [
                {"column": "store_name", "ref_table": "sales_orders", "ref_column": "store_name"},
                {
                    "column": "category_name",
                    "ref_table": "sales_orders",
                    "ref_column": "category_name",
                },
            ],
        },
        {
            "name": "marketing_spend",
            "columns": [
                {"name": "spend_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "spend_date", "type": "TEXT", "nullable": False, "default": None},
                {"name": "channel_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "spend_amount", "type": "REAL", "nullable": False, "default": None},
            ],
            "foreign_keys": [
                {
                    "column": "channel_name",
                    "ref_table": "sales_orders",
                    "ref_column": "channel_name",
                },
            ],
        },
        {
            "name": "support_tickets",
            "columns": [
                {"name": "ticket_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "store_name", "type": "TEXT", "nullable": False, "default": None},
                {"name": "issue_type", "type": "TEXT", "nullable": False, "default": None},
                {"name": "ticket_count", "type": "INTEGER", "nullable": False, "default": None},
            ],
            "foreign_keys": [
                {"column": "store_name", "ref_table": "sales_orders", "ref_column": "store_name"},
            ],
        },
    ],
}


def seed_evaluation_demo(db_path: Path, *, extended: bool = True) -> Path:
    """Seed the evaluation demo SQLite database.

    When ``extended=True`` (default), generates ~1,200 sales_orders rows across
    12 months covering the full value domain. The deterministic 16-row baseline
    is always included as the first rows so focused tests remain valid.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.cursor()
        cursor.executescript(SCHEMA_SQL)

        sales_rows = _generate_extended_rows() if extended else ROWS
        inv_rows = _generate_extended_inventory() if extended else INVENTORY_ROWS
        mkt_rows = _generate_extended_marketing() if extended else MARKETING_ROWS
        tkt_rows = _generate_extended_tickets() if extended else SUPPORT_ROWS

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
            sales_rows,
        )
        cursor.executemany(
            """
            INSERT INTO inventory_snapshots (
                snapshot_id,
                store_name,
                category_name,
                stock_qty
            ) VALUES (?, ?, ?, ?)
            """,
            inv_rows,
        )
        cursor.executemany(
            """
            INSERT INTO marketing_spend (
                spend_id,
                spend_date,
                channel_name,
                spend_amount
            ) VALUES (?, ?, ?, ?)
            """,
            mkt_rows,
        )
        cursor.executemany(
            """
            INSERT INTO support_tickets (
                ticket_id,
                store_name,
                issue_type,
                ticket_count
            ) VALUES (?, ?, ?, ?)
            """,
            tkt_rows,
        )
        connection.commit()
    finally:
        connection.close()
    return db_path
