"""Demo enterprise 原始数据生成测试。

覆盖 raw manifest、SQLite 数据库和生成资产完整性。"""

from __future__ import annotations

import json
import sqlite3

from evaluation.datasets.enterprise_demo_environment import (
    DEMO_ENTERPRISE_RAW_SEED_MANIFEST,
    DEMO_ENTERPRISE_RAW_SQLITE,
    ensure_demo_enterprise_raw_sqlite,
)


def test_demo_enterprise_raw_manifest_and_sqlite() -> None:
    ensure_demo_enterprise_raw_sqlite(force_rebuild=True)

    manifest = json.loads(DEMO_ENTERPRISE_RAW_SEED_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["table_counts"]["raw_service_case"] >= 1
    assert manifest["anomaly_counts"]["inventory_backlog_beauty_west_rows"] >= 1
    assert manifest["anomaly_counts"]["campaign_high_sales_low_margin_lines"] >= 1

    connection = sqlite3.connect(DEMO_ENTERPRISE_RAW_SQLITE)
    try:
        cursor = connection.execute("SELECT COUNT(*) FROM raw_order_line")
        row_count = cursor.fetchone()[0]
    finally:
        connection.close()

    assert row_count == manifest["table_counts"]["raw_order_line"]
