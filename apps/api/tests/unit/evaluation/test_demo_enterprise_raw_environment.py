"""Demo enterprise 原始环境测试。

覆盖 raw assets、SQLite 初始化和 API bootstrap 环境契约。"""

from __future__ import annotations

import json

from evaluation.datasets.enterprise_demo_environment import (
    DEMO_ENTERPRISE_RAW_SEED_MANIFEST,
    ensure_demo_enterprise_raw_sqlite,
    prepare_demo_enterprise_raw_via_api,
)

from app.main import app
from tests.utils.client import TestClient


def test_demo_enterprise_raw_assets_and_api_bootstrap() -> None:
    sqlite_path = ensure_demo_enterprise_raw_sqlite(force_rebuild=True)

    assert sqlite_path.exists()
    manifest = json.loads(DEMO_ENTERPRISE_RAW_SEED_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["table_counts"]["raw_order_header"] > 0
    assert manifest["anomaly_counts"]["missing_campaign_codes"] > 0

    with TestClient(app) as client:
        datasource = prepare_demo_enterprise_raw_via_api(client, force_rebuild=True)
        datasource_response = client.get("/api/datasources")

    datasource_response.raise_for_status()
    payload = datasource_response.json()
    assert any(item["id"] == datasource["id"] for item in payload)
