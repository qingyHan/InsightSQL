"""tasks API 测试。

覆盖后台任务列表、详情、摘要、简报、交接和任务中心导出端点。
不覆盖后台任务执行器的所有业务任务实现。
"""

from __future__ import annotations

import io
import time
import zipfile
from datetime import UTC, datetime

from app.core.database import SessionLocal
from app.main import app
from app.models.db import BackgroundTaskModel
from app.models.enums import AuditEntityType, BackgroundTaskStatus, BackgroundTaskType
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, ANALYST_HEADERS, build_query_fixture

BUSINESS_USER_HEADERS = {"X-User-Id": "biz-chaoyang", "X-User-Role": "business_user"}


def test_task_center_empty_queue_is_not_reported_as_a_blocker() -> None:
    empty_actor_headers = {
        "X-User-Id": "business-user-without-tasks",
        "X-User-Role": "business_user",
    }
    with TestClient(app) as client:
        response = client.get("/api/tasks/summary", headers=empty_actor_headers)

        assert response.status_code == 200
        payload = response.json()
        assert payload["overview"]["visible_task_count"] == 0
        assert payload["blockers"] == []
        assert payload["next_actions"] == []


def wait_for_task(client: TestClient, task_id: str, headers: dict[str, str]) -> None:
    for _ in range(80):
        response = client.get(f"/api/tasks/{task_id}", headers=headers)
        if response.status_code == 200 and response.json()["status"] in {"succeeded", "failed"}:
            return
        time.sleep(0.05)
    raise AssertionError("后台任务在预期时间内没有完成")


def test_task_center_summary_and_list_include_async_query_tasks() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-tasks",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 200
        task_id = approve_response.json()["task"]["id"]
        wait_for_task(client, task_id, ANALYST_HEADERS)

        list_response = client.get("/api/tasks", headers=ADMIN_HEADERS)
        assert list_response.status_code == 200
        tasks = list_response.json()
        assert any(item["id"] == task_id for item in tasks)

        summary_response = client.get("/api/tasks/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary = summary_response.json()
        assert summary["overview"]["visible_task_count"] >= 1
        assert summary["overview"]["query_execution_count"] >= 1
        assert any(item["id"] == task_id for item in summary["recent_tasks"])


def test_task_center_business_user_scope_isolated() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)

        analyst_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收如何"},
            headers=ANALYST_HEADERS,
        )
        assert analyst_session_response.status_code == 200
        analyst_session = analyst_session_response.json()
        analyst_task_response = client.post(
            f"/api/query-sessions/{analyst_session['id']}/approval-tasks",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert analyst_task_response.status_code == 200
        analyst_task_id = analyst_task_response.json()["task"]["id"]

        business_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天门店营收如何"},
            headers=BUSINESS_USER_HEADERS,
        )
        assert business_session_response.status_code == 200
        business_session = business_session_response.json()
        business_task_response = client.post(
            f"/api/query-sessions/{business_session['id']}/approval-tasks",
            json={"approved": True},
            headers=BUSINESS_USER_HEADERS,
        )
        assert business_task_response.status_code == 200
        business_task_id = business_task_response.json()["task"]["id"]

        wait_for_task(client, analyst_task_id, ANALYST_HEADERS)
        wait_for_task(client, business_task_id, BUSINESS_USER_HEADERS)

        list_response = client.get("/api/tasks", headers=BUSINESS_USER_HEADERS)
        assert list_response.status_code == 200
        tasks = list_response.json()
        assert tasks
        assert all(item["submitted_by_user_id"] == "biz-chaoyang" for item in tasks)
        assert all(item["id"] != analyst_task_id for item in tasks)

        own_task_response = client.get(f"/api/tasks/{business_task_id}", headers=BUSINESS_USER_HEADERS)
        assert own_task_response.status_code == 200

        forbidden_response = client.get(f"/api/tasks/{analyst_task_id}", headers=BUSINESS_USER_HEADERS)
        assert forbidden_response.status_code == 403


def test_task_center_exports_are_available() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收如何"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()
        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-tasks",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 200
        wait_for_task(client, approve_response.json()["task"]["id"], ANALYST_HEADERS)

        briefing_response = client.get("/api/tasks/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        assert "current_stage" in briefing_response.json()

        handoff_response = client.get("/api/tasks/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff = handoff_response.json()
        assert any(item["key"] == "share_md" for item in handoff["export_targets"])

        briefing_md_response = client.get("/api/tasks/export/briefing.md", headers=ADMIN_HEADERS)
        assert briefing_md_response.status_code == 200
        assert briefing_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 后台任务简报" in briefing_md_response.text

        handoff_json_response = client.get("/api/tasks/export/handoff", headers=ADMIN_HEADERS)
        assert handoff_json_response.status_code == 200
        assert handoff_json_response.headers["content-type"].startswith("application/json")

        handoff_md_response = client.get("/api/tasks/export/handoff.md", headers=ADMIN_HEADERS)
        assert handoff_md_response.status_code == 200
        assert handoff_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 后台任务交接单" in handoff_md_response.text

        share_response = client.get("/api/tasks/export/share.md", headers=ADMIN_HEADERS)
        assert share_response.status_code == 200
        assert share_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 后台任务分享摘要" in share_response.text
        assert "## 分享落点" in share_response.text

        manifest_response = client.get("/api/tasks/export/archive-manifest", headers=ADMIN_HEADERS)
        assert manifest_response.status_code == 200
        manifest = manifest_response.json()
        assert manifest["title"] == "InsightSQL 后台任务归档包"
        assert any(item["key"] == "queue_sync" for item in manifest["landing_paths"])

        archive_response = client.get("/api/tasks/export/archive.zip", headers=ADMIN_HEADERS)
        assert archive_response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "task-center-share-latest.md" in names
        assert "task-center-summary-latest.json" in names
        assert "task-center-handoff-latest.json" in names


def test_task_center_openapi_uses_typed_handoff_evidence_summary() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        openapi = response.json()
        handoff_schema = openapi["components"]["schemas"]["TaskCenterHandoffRead"]
        evidence_schema = openapi["components"]["schemas"].get(
            "TaskCenterHandoffEvidenceSummaryRead", {}
        )

        assert handoff_schema["properties"]["evidence_summary"]["$ref"] == (
            "#/components/schemas/TaskCenterHandoffEvidenceSummaryRead"
        )
        task_center_evidence_fields = {
            "visible_task_count",
            "queue_count",
            "pending_count",
            "running_count",
            "failed_count",
            "query_execution_count",
            "monitor_rule_run_count",
            "last_failed_task_id",
            "failed_without_error_detail_count",
            "current_actor_role",
            "current_actor_visible_task_count",
            "recent_task_count",
        }
        assert task_center_evidence_fields <= set(evidence_schema.get("properties", {}))


def test_task_center_falls_back_for_archived_failed_task_without_error_detail() -> None:
    with TestClient(app) as client:
        with SessionLocal() as db:
            task = BackgroundTaskModel(
                tenant_id="default",
                task_type=BackgroundTaskType.QUERY_EXECUTION.value,
                entity_type=AuditEntityType.QUERY_SESSION.value,
                entity_id="archived-failed-session",
                status=BackgroundTaskStatus.FAILED.value,
                submitted_by_user_id="demo-admin",
                submitted_by_role="admin",
                payload_json={},
                result_json={},
                error_message="",
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            task_id = task.id

        expected_message = "已归档失败任务未记录错误详情，请结合会话与审计日志复盘。"

        list_response = client.get("/api/tasks", headers=ADMIN_HEADERS)
        assert list_response.status_code == 200
        listed = next(item for item in list_response.json() if item["id"] == task_id)
        assert listed["error_message"] == expected_message

        detail_response = client.get(f"/api/tasks/{task_id}", headers=ADMIN_HEADERS)
        assert detail_response.status_code == 200
        assert detail_response.json()["error_message"] == expected_message

        summary_response = client.get("/api/tasks/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary = summary_response.json()
        assert summary["overview"]["failed_without_error_detail_count"] >= 1
        assert any(item["key"] == "failed_task_error_detail_missing" for item in summary["blockers"])
