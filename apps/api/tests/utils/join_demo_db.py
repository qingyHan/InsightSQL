"""测试工具：构建带门店和客户维表的 SQLite join 样例库，覆盖 join API 测试夹具。"""

import sqlite3
from pathlib import Path

ROWS = [
    (1, "2026-01-03", 101, 201, "门店", 12600.0, 3900.0),
    (2, "2026-01-05", 101, 202, "门店", 8200.0, 2100.0),
    (3, "2026-01-08", 102, 201, "小程序", 16800.0, 5100.0),
    (4, "2026-01-10", 102, 202, "小程序", 7300.0, 1700.0),
    (5, "2026-01-12", 103, 201, "门店", 9100.0, 2200.0),
    (6, "2026-01-18", 103, 201, "门店", 6400.0, 1600.0),
    (7, "2026-02-03", 101, 201, "门店", 8700.0, 2200.0),
    (8, "2026-02-06", 101, 202, "门店", 9600.0, 2400.0),
    (9, "2026-02-09", 102, 201, "小程序", 15400.0, 4400.0),
    (10, "2026-02-10", 102, 202, "小程序", 7900.0, 1900.0),
    (11, "2026-02-12", 103, 201, "门店", 9800.0, 2500.0),
    (12, "2026-02-16", 103, 201, "门店", 5100.0, 1100.0),
    (13, "2026-02-20", 101, 201, "小程序", 4900.0, 1200.0),
    (14, "2026-02-22", 102, 201, "门店", 8600.0, 2100.0),
    (15, "2026-02-24", 103, 202, "门店", 4300.0, 900.0),
    (16, "2026-02-26", 101, 201, "门店", 6100.0, 1500.0),
]

STORES = [
    (101, "朝阳店", "北京"),
    (102, "海淀店", "北京"),
    (103, "通州店", "北京"),
]

CUSTOMERS = [
    (201, "会员"),
    (202, "新客"),
]

SCHEMA_SQL = """
PRAGMA foreign_keys = OFF;
DROP TABLE IF EXISTS sales_orders;
DROP TABLE IF EXISTS dim_stores;
DROP TABLE IF EXISTS dim_customers;
CREATE TABLE dim_stores (
    store_id INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    city_name TEXT NOT NULL
);
CREATE TABLE dim_customers (
    customer_id INTEGER PRIMARY KEY,
    customer_level TEXT NOT NULL
);
CREATE TABLE sales_orders (
    order_id INTEGER PRIMARY KEY,
    order_date TEXT NOT NULL,
    store_id INTEGER NOT NULL,
    customer_id INTEGER NOT NULL,
    channel_name TEXT NOT NULL,
    order_amount REAL NOT NULL,
    gross_profit REAL NOT NULL,
    FOREIGN KEY (store_id) REFERENCES dim_stores(store_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id)
);
PRAGMA foreign_keys = ON;
"""


def seed_sqlite_join_demo(db_path: Path) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.cursor()
        cursor.executescript(SCHEMA_SQL)
        cursor.executemany(
            "INSERT INTO dim_stores (store_id, store_name, city_name) VALUES (?, ?, ?)",
            STORES,
        )
        cursor.executemany(
            "INSERT INTO dim_customers (customer_id, customer_level) VALUES (?, ?)",
            CUSTOMERS,
        )
        cursor.executemany(
            """
            INSERT INTO sales_orders (
                order_id,
                order_date,
                store_id,
                customer_id,
                channel_name,
                order_amount,
                gross_profit
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ROWS,
        )
        connection.commit()
    finally:
        connection.close()
    return db_path
