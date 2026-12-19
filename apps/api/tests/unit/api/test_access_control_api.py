"""access-control API 测试。

覆盖权限治理摘要、简报、交接和导出端点的响应结构、下载响应与历史脏数据巡检。
不覆盖权限治理 builder 的内部字段推导细节。
"""

from __future__ import annotations

import io
import zipfile

from app.core.database import SessionLocal
from app.main import app
from app.models.db import DatasourceModel, SemanticModel
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, build_query_fixture

BUSINESS_USER_HEADERS = {"X-User-Id": "biz-chaoyang", "X-User-Role": "business_user"}


def test_access_control_summary_returns_role_matrix_and_governance_gaps() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)

        response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert "current_actor" in payload
        assert payload["current_actor"]["user_role"] == "admin"
        assert "overview" in payload
        assert payload["overview"]["datasource_count"] >= 1
        assert "role_matrix" in payload
        assert any(item["role"] == "admin" for item in payload["role_matrix"])
        assert any(item["role"] == "business_user" for item in payload["role_matrix"])
        admin_row = next(item for item in payload["role_matrix"] if item["role"] == "admin")
        assert any(feature["workspace"] == "task-center" for feature in admin_row["features"])
        assert any(workspace["key"] == "task-center" for workspace in admin_row["workspaces"])
        feature_descriptions = {
            feature["key"]: feature["description"] for feature in admin_row["features"]
        }
        assert feature_descriptions["runtime_feedback.observe"] == (
            "查看反馈记录、偏好样本、修订反馈与图表切换信号。"
        )
        assert feature_descriptions["runtime_feedback.refresh"] == (
            "在线重刷反馈看板、训练候选包与下游训练运营资产。"
        )
        assert feature_descriptions["training_ops.observe"] == (
            "查看就绪状态、合并训练资产、留出集和治理报告汇总。"
        )
        assert feature_descriptions["training_ops.refresh"] == (
            "在线或离线刷新训练、治理、留出集和就绪快照。"
        )
        for key in (
            "runtime_feedback.observe",
            "runtime_feedback.refresh",
            "training_ops.observe",
            "training_ops.refresh",
        ):
            assert not any(
                raw_word in feature_descriptions[key]
                for raw_word in (
                    "revision",
                    "dashboard",
                    "training pack",
                    "readiness",
                    "combined",
                    "holdout",
                )
            )
        assert "datasource_policies" in payload

        datasource_policy = next(item for item in payload["datasource_policies"] if item["datasource_id"] == datasource["id"])
        assert datasource_policy["semantic_ready"] is True
        assert datasource_policy["role_policy_count"] == 0
        assert datasource_policy["sensitive_field_count"] == 0
        assert any(item["key"] == "missing_role_policies" for item in payload["blockers"])
        assert any(item["key"] == "repair_role_policies" for item in payload["next_actions"])


def test_access_control_summary_excludes_archived_datasources() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)

        before_response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_payload = before_response.json()
        assert any(
            item["datasource_id"] == datasource["id"]
            for item in before_payload["datasource_policies"]
        )

        archive_response = client.delete(
            f"/api/datasources/{datasource['id']}", headers=ADMIN_HEADERS
        )
        assert archive_response.status_code == 200

        after_response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert after_response.status_code == 200
        after_payload = after_response.json()
        assert after_payload["overview"]["datasource_count"] == (
            before_payload["overview"]["datasource_count"] - 1
        )
        assert all(
            item["datasource_id"] != datasource["id"]
            for item in after_payload["datasource_policies"]
        )


def test_access_control_does_not_require_semantic_model_for_source_datasource() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        with SessionLocal() as db:
            model = db.query(DatasourceModel).filter_by(id=datasource["id"]).one()
            model.options_json = {"data_role": "source"}
            semantic_model = db.query(SemanticModel).filter_by(datasource_id=datasource["id"]).one()
            db.delete(semantic_model)
            db.commit()

        response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        policy = next(
            item
            for item in payload["datasource_policies"]
            if item["datasource_id"] == datasource["id"]
        )
        assert policy["data_role"] == "source"
        assert policy["semantic_governance_required"] is False
        assert policy["coverage_status"] == "ready"
        expected_missing_semantic = sum(
            1
            for item in payload["datasource_policies"]
            if item["semantic_governance_required"] and not item["semantic_ready"]
        )
        assert (
            payload["overview"]["datasource_without_semantic_count"]
            == expected_missing_semantic
        )
        missing_semantic_blocker_present = any(
            item["key"] == "missing_semantic" for item in payload["blockers"]
        )
        assert missing_semantic_blocker_present is (expected_missing_semantic > 0)


def test_access_control_summary_detects_invalid_filters_for_business_user_scope() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        semantic_response = client.get(f"/api/semantic-models/{datasource['id']}", headers=ADMIN_HEADERS)
        assert semantic_response.status_code == 200
        config = semantic_response.json()["config"]
        config["role_policies"] = [
            {
                "role": "business_user",
                "user_ids": ["biz-chaoyang"],
                "description": "测试无效维度过滤",
                "filters": [{"dimension_name": "不存在维度", "operator": "=", "value": "朝阳店"}],
            }
        ]
        config["sensitive_fields"] = [{"table": "sales_orders", "field": "customer_level", "access": "mask"}]

        # 公开 API 已经阻止无效 role policy 入库，这里直灌坏配置，用于验证治理巡检能发现历史脏数据。
        with SessionLocal() as db:
            model = db.query(SemanticModel).filter_by(datasource_id=datasource["id"]).first()
            assert model is not None
            model.config_json = config
            db.commit()

        response = client.get("/api/access-control/summary", headers=BUSINESS_USER_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["current_actor"]["user_role"] == "business_user"
        assert payload["overview"]["invalid_policy_count"] >= 1
        assert payload["current_actor"]["scoped_datasource_count"] >= 1
        datasource_policy = next(item for item in payload["datasource_policies"] if item["datasource_id"] == datasource["id"])
        assert datasource_policy["matched_policy_count"] == 1
        assert datasource_policy["invalid_policy_count"] >= 1


def test_access_control_summary_includes_llm_egress_policy_audit() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_overview = before_response.json()["overview"]
        before_violation_count = before_overview.get("llm_policy_violation_count", 0)

        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
            headers=ADMIN_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=ADMIN_HEADERS,
        )
        assert approve_response.status_code == 200

        response = client.get("/api/access-control/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["overview"]["llm_policy_audited_event_count"] >= 2
        assert payload["overview"]["llm_policy_violation_count"] == before_violation_count
        assert payload["llm_data_policy"]["policy_version"] == "llm_minimal_egress_current"
        assert payload["llm_data_policy"]["summary"]["audited_event_count"] >= 2
        assert "security_baseline" in payload
        assert payload["security_baseline"]["summary"]["check_count"] >= 1
        security_checks = {item["key"]: item for item in payload["security_baseline"]["checks"]}
        assert "identity_trust_boundary" in security_checks
        assert "runtime_secret_key" in security_checks
        stages = {item["stage"]: item for item in payload["llm_data_policy"]["stage_profiles"]}
        assert stages["understanding"]["audited_event_count"] >= 1
        assert stages["insight"]["audited_event_count"] >= 1


def test_access_control_exports_are_available() -> None:
    with TestClient(app) as client:
        build_query_fixture(client)

        briefing_response = client.get("/api/access-control/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert "current_stage" in briefing
        assert "stage_summary" in briefing
        assert "metrics" in briefing

        handoff_response = client.get("/api/access-control/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff = handoff_response.json()
        assert "briefing" in handoff
        assert "operational_highlights" in handoff
        assert any(item["key"] == "share_md" for item in handoff["export_targets"])

        briefing_md_response = client.get("/api/access-control/export/briefing.md", headers=ADMIN_HEADERS)
        assert briefing_md_response.status_code == 200
        assert briefing_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 权限治理简报" in briefing_md_response.text

        handoff_json_response = client.get("/api/access-control/export/handoff", headers=ADMIN_HEADERS)
        assert handoff_json_response.status_code == 200
        assert handoff_json_response.headers["content-type"].startswith("application/json")

        handoff_md_response = client.get("/api/access-control/export/handoff.md", headers=ADMIN_HEADERS)
        assert handoff_md_response.status_code == 200
        assert handoff_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 权限治理交接单" in handoff_md_response.text

        share_response = client.get("/api/access-control/export/share.md", headers=ADMIN_HEADERS)
        assert share_response.status_code == 200
        assert share_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 权限治理分享摘要" in share_response.text
        assert "## 分享落点" in share_response.text

        manifest_response = client.get("/api/access-control/export/archive-manifest", headers=ADMIN_HEADERS)
        assert manifest_response.status_code == 200
        assert manifest_response.headers["content-type"].startswith("application/json")
        manifest = manifest_response.json()
        assert manifest["title"] == "InsightSQL 权限治理归档包"
        assert manifest["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "access_sync" for item in manifest["landing_paths"])

        archive_response = client.get("/api/access-control/export/archive.zip", headers=ADMIN_HEADERS)
        assert archive_response.status_code == 200
        assert archive_response.headers["content-type"].startswith("application/zip")
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "access-control-share-latest.md" in names
        assert "access-control-summary-latest.json" in names
        assert "access-control-briefing-latest.md" in names
        assert "access-control-handoff-latest.json" in names


def test_access_control_openapi_uses_typed_handoff_evidence_summary() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        openapi = response.json()
        handoff_schema = openapi["components"]["schemas"]["AccessControlHandoffRead"]
        evidence_schema = openapi["components"]["schemas"].get(
            "AccessControlHandoffEvidenceSummaryRead", {}
        )

        assert handoff_schema["properties"]["evidence_summary"]["$ref"] == (
            "#/components/schemas/AccessControlHandoffEvidenceSummaryRead"
        )
        access_control_evidence_fields = {
            "datasource_count",
            "active_datasource_count",
            "datasource_without_role_policy_count",
            "datasource_without_sensitive_policy_count",
            "invalid_policy_count",
            "llm_policy_audited_event_count",
            "llm_policy_violation_count",
            "security_baseline_ready",
            "current_actor_role",
            "current_actor_scoped_datasource_count",
            "role_matrix_role_count",
        }
        assert access_control_evidence_fields <= set(evidence_schema.get("properties", {}))
