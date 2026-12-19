"""Enterprise demo 环境测试。

覆盖 demo enterprise assets 和 API bootstrap 的环境准备契约。"""

from __future__ import annotations

from evaluation.datasets.enterprise_demo_environment import (
    ensure_demo_enterprise_sqlite,
    load_demo_enterprise_semantic_config,
    prepare_demo_enterprise_via_api,
)

from app.main import app
from tests.utils.client import TestClient


def test_demo_enterprise_assets_and_api_bootstrap() -> None:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)
    semantic = load_demo_enterprise_semantic_config()

    assert sqlite_path.exists()
    assert semantic["metrics"]
    assert semantic["dimensions"]

    with TestClient(app) as client:
        datasource = prepare_demo_enterprise_via_api(client, force_rebuild=False)
        semantic_response = client.get(f"/api/semantic-models/{datasource['id']}")

    semantic_response.raise_for_status()
    payload = semantic_response.json()
    assert payload["config"]["metrics"]
    assert payload["config"]["dimensions"]
