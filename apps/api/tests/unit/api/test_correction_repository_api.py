"""correction repository API 测试。

覆盖系统运行态修正库公开读取端点与查询链路沉淀修正记录后的可见性。
不覆盖修正策略本身的分类算法。
"""

from __future__ import annotations

from app.main import app
from tests.utils.client import TestClient
from tests.utils.demo_db import build_query_fixture


def test_correction_repository_records_and_aggregates_preflight_repairs() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_metric_table=True)

        for _ in range(2):
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
            )
            assert session_response.status_code == 200

        repository_response = client.get(
            f"/api/system-runtime/correction-repository?datasource_id={datasource['id']}",
        )
        assert repository_response.status_code == 200
        payload = repository_response.json()

        assert payload["total_count"] >= 1
        assert payload["top_category"] == "missing_table"
        entry = next(
            item for item in payload["entries"] if item["primary_category"] == "missing_table"
        )
        assert entry["trigger"] == "preflight"
        assert entry["usage_count"] == 2
        assert entry["success_count"] == 2
        assert entry["issue_snapshot"]["error_type"] == "PREFLIGHT"


def test_correction_repository_records_runtime_repairs() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近7天各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
        )
        assert approve_response.status_code == 200

        repository_response = client.get(
            f"/api/system-runtime/correction-repository?datasource_id={datasource['id']}",
        )
        assert repository_response.status_code == 200
        payload = repository_response.json()

        runtime_entry = next(item for item in payload["entries"] if item["trigger"] == "runtime")
        assert runtime_entry["primary_category"] == "time_range_expand"
        assert runtime_entry["usage_count"] >= 1
        assert runtime_entry["issue_snapshot"]["error_type"] == "EMPTY_RESULT"
