"""system-runtime API 测试。

覆盖系统运行态简报、交接、修正库和导出端点的响应与下载行为。
不覆盖底层运行态指标采集器的全部统计分支。
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.database import SessionLocal
from app.main import app
from app.models.db import BackgroundTaskModel, QuerySessionModel, SessionRepairAttemptModel
from app.models.enums import (
    ApprovalStatus,
    AuditEntityType,
    BackgroundTaskStatus,
    BackgroundTaskType,
    QuerySessionStatus,
)
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, ANALYST_HEADERS, build_query_fixture


def test_system_runtime_briefing_api_returns_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "current_stage" in payload
        assert "stage_summary" in payload
        assert "blockers" in payload
        assert "next_actions" in payload
        assert "recommended_commands" in payload
        assert "endpoints" in payload
        assert "metrics" in payload
        assert "completion_sla_rate_pct" in payload["metrics"]
        assert "avg_time_to_completion_ms" in payload["metrics"]
        assert "runtime_repair_session_count" in payload["metrics"]
        assert "repair_activation_session_count" in payload["metrics"]
        assert "repair_activation_rate_pct" in payload["metrics"]
        assert "repair_recovery_rate_pct" in payload["metrics"]
        assert "runtime_repair_recovery_rate_pct" in payload["metrics"]
        assert "repair_category_counts" in payload["metrics"]
        assert "top_repair_category" in payload["metrics"]
        assert "event_broker_configured_backend" in payload["metrics"]
        assert "event_broker_active_backend" in payload["metrics"]
        assert "event_broker_supports_multi_instance" in payload["metrics"]
        assert "scheduler_configured_backend" in payload["metrics"]
        assert "scheduler_active_backend" in payload["metrics"]
        assert "scheduler_running" in payload["metrics"]
        assert "scheduler_owner_id" in payload["metrics"]
        assert "scheduler_last_tick_owner_id" in payload["metrics"]
        assert "scheduler_lock_skip_count" in payload["metrics"]
        assert any(item["key"] == "event_broker" for item in payload["stage_summary"])
        assert any(item["key"] == "scheduler" for item in payload["stage_summary"])
        assert any("verify_event_broker.py" in item["command"] for item in payload["recommended_commands"])
        assert any("verify_scheduler_runtime.py" in item["command"] for item in payload["recommended_commands"])


def test_system_runtime_briefing_markdown_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/briefing.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert 'attachment; filename="system-runtime-briefing-latest.md"' in response.headers["content-disposition"]
        assert "InsightSQL 系统运行简报" in response.text
        assert "## 运行性能" in response.text
        assert "事件总线配置" in response.text
        assert "调度器配置模式" in response.text


def test_system_runtime_handoff_api_returns_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/handoff", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "briefing" in payload
        assert "operational_highlights" in payload
        assert "export_targets" in payload
        assert "evidence_summary" in payload
        assert "completion_sla_rate_pct" in payload["evidence_summary"]
        assert "repair_recovery_rate_pct" in payload["evidence_summary"]
        assert "runtime_repair_recovery_rate_pct" in payload["evidence_summary"]
        assert "event_broker_active_backend" in payload["evidence_summary"]
        assert "scheduler_active_backend" in payload["evidence_summary"]
        assert "scheduler_owner_id" in payload["evidence_summary"]
        assert "scheduler_lock_skip_count" in payload["evidence_summary"]
        assert any(item["key"] == "share_md" for item in payload["export_targets"])
        assert any(item["key"] == "archive_manifest" for item in payload["export_targets"])


def test_system_runtime_openapi_uses_typed_handoff_evidence_summary() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        openapi = response.json()
        handoff_schema = openapi["components"]["schemas"]["SystemRuntimeHandoffRead"]
        evidence_schema = openapi["components"]["schemas"].get(
            "SystemRuntimeHandoffEvidenceSummaryRead", {}
        )

        assert handoff_schema["properties"]["evidence_summary"]["$ref"] == (
            "#/components/schemas/SystemRuntimeHandoffEvidenceSummaryRead"
        )
        system_runtime_evidence_fields = {
            "current_stage",
            "completion_sla_rate_pct",
            "repair_recovery_rate_pct",
            "runtime_repair_recovery_rate_pct",
            "event_broker_active_backend",
            "event_broker_supports_multi_instance",
            "scheduler_active_backend",
            "scheduler_owner_id",
            "scheduler_lock_skip_count",
            "approval_review_required_session_count",
            "clarify_stale_session_count",
        }
        assert system_runtime_evidence_fields <= set(evidence_schema.get("properties", {}))


def test_system_runtime_handoff_json_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/handoff", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert 'attachment; filename="system-runtime-handoff-latest.json"' in response.headers["content-disposition"]
        payload = response.json()
        assert "briefing" in payload


def test_system_runtime_handoff_markdown_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/handoff.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert 'attachment; filename="system-runtime-handoff-latest.md"' in response.headers["content-disposition"]
        assert "InsightSQL 系统运行交接单" in response.text
        assert "## 运行性能" in response.text


def test_system_runtime_share_markdown_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/share.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert 'attachment; filename="system-runtime-share-latest.md"' in response.headers["content-disposition"]
        assert "InsightSQL 系统运行分享摘要" in response.text
        assert "## 分享落点" in response.text
        assert "## 可复制同步文案" in response.text


def test_system_runtime_archive_manifest_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/archive-manifest", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert 'attachment; filename="system-runtime-archive-manifest-latest.json"' in response.headers["content-disposition"]
        payload = response.json()
        assert payload["title"] == "InsightSQL 系统运行归档包"
        assert payload["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "status_sync" for item in payload["landing_paths"])
        assert any(item["key"] == "share_md" for item in payload["artifacts"])


def test_system_runtime_briefing_aggregates_query_sla_metrics() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert payload["metrics"]["recent_timing_sample_count"] >= 1
        assert payload["metrics"]["timed_completion_sample_count"] >= 1
        assert payload["metrics"]["avg_time_to_completion_ms"] >= 0
        assert payload["metrics"]["completion_sla_rate_pct"] >= 0
        assert any(item["key"] == "performance" for item in payload["stage_summary"])


def test_system_runtime_briefing_counts_sessions_from_runtime_metrics() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近7天各门店营收怎么样"},
            headers=ADMIN_HEADERS,
        )
        assert session_response.status_code == 200

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.json()["metrics"]["session_count"] >= 1


def test_system_runtime_briefing_aggregates_repair_hotspots() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_metrics = before_response.json()["metrics"]
        before_all = before_metrics.get("repair_category_counts", {})
        before_preflight = before_metrics.get("preflight_repair_category_counts", {})

        datasource = build_query_fixture(client, broken_metric_column=True, broken_dimension_column=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        metrics = payload["metrics"]
        assert metrics["repair_category_counts"]["missing_column"] >= before_all.get("missing_column", 0) + 1
        assert metrics["preflight_repair_category_counts"]["missing_column"] >= before_preflight.get("missing_column", 0) + 1
        assert metrics["top_repair_category"] in metrics["repair_category_counts"]


def test_system_runtime_briefing_exposes_repair_activation_and_recovery_rates() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_metrics = before_response.json()["metrics"]

        datasource = build_query_fixture(client)
        recovered_session_id = uuid4().hex
        pending_session_id = uuid4().hex
        now = datetime.now(UTC)
        recovered_attempt = {
            "attempt_no": 1,
            "strategy": "运行时绑定字段已修复并重新执行成功",
            "categories": ["runtime_binding"],
            "status": "succeeded",
            "trigger": "runtime",
            "message": "自动修复后执行成功",
            "timestamp": now.isoformat(),
        }
        pending_attempt = {
            "attempt_no": 1,
            "strategy": "扩大时间窗口以缓解空结果问题",
            "categories": ["time_range_expand"],
            "status": "failed",
            "trigger": "runtime",
            "message": "自动修复后仍未收敛，需要用户确认更明确的时间范围",
            "timestamp": now.isoformat(),
        }

        with SessionLocal() as db:
            recovered_session = QuerySessionModel(
                id=recovered_session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource["id"],
                raw_question="最近7天各门店营收怎么样",
                status=QuerySessionStatus.COMPLETED.value,
                approval_status=ApprovalStatus.APPROVED.value,
                understanding_summary="系统运行态修复恢复率测试会话",
                structured_request_json={},
                sql_draft_json={},
                execution_result_json={"status": "success", "elapsed_ms": 120},
                clarification_questions=[],
                clarification_answers={},
                follow_up_context_json={},
                repair_attempts_json=[recovered_attempt],
                state_history_json=[],
                audit_log_json=[],
                created_at=now,
                updated_at=now,
            )
            pending_session = QuerySessionModel(
                id=pending_session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource["id"],
                raw_question="最近7天各门店营收为什么为空",
                status=QuerySessionStatus.CLARIFY_PENDING.value,
                approval_status=ApprovalStatus.APPROVED.value,
                understanding_summary="系统运行态修复待追问测试会话",
                structured_request_json={},
                sql_draft_json={},
                execution_result_json={},
                clarification_questions=[],
                clarification_answers={},
                follow_up_context_json={},
                repair_attempts_json=[pending_attempt],
                state_history_json=[],
                audit_log_json=[],
                created_at=now,
                updated_at=now,
            )
            db.add(recovered_session)
            db.add(pending_session)
            db.add(
                SessionRepairAttemptModel(
                    tenant_id="default",
                    session_id=recovered_session_id,
                    attempt_index=1,
                    trigger="runtime",
                    status="succeeded",
                    strategy_text=recovered_attempt["strategy"],
                    occurred_at=now,
                    payload_json=recovered_attempt,
                )
            )
            db.add(
                SessionRepairAttemptModel(
                    tenant_id="default",
                    session_id=pending_session_id,
                    attempt_index=1,
                    trigger="runtime",
                    status="failed",
                    strategy_text=pending_attempt["strategy"],
                    occurred_at=now,
                    payload_json=pending_attempt,
                )
            )
            db.commit()

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        metrics = payload["metrics"]
        assert metrics["repair_activation_session_count"] >= before_metrics.get("repair_activation_session_count", 0) + 2
        assert metrics["repair_recovered_session_count"] >= before_metrics.get("repair_recovered_session_count", 0) + 1
        assert metrics["repair_pending_followup_session_count"] >= before_metrics.get("repair_pending_followup_session_count", 0) + 1
        assert metrics["runtime_repair_activation_session_count"] >= before_metrics.get("runtime_repair_activation_session_count", 0) + 2
        assert metrics["runtime_repair_recovered_session_count"] >= before_metrics.get("runtime_repair_recovered_session_count", 0) + 1
        assert isinstance(metrics["repair_activation_rate_pct"], (int, float))
        assert isinstance(metrics["repair_recovery_rate_pct"], (int, float))
        assert isinstance(metrics["runtime_repair_recovery_rate_pct"], (int, float))
        assert any(item["key"] == "repair_pending_followup" for item in payload["blockers"])


def test_system_runtime_briefing_aggregates_approval_review_pressure() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_metrics = before_response.json()["metrics"]

        sensitive_datasource = build_query_fixture(client, sensitive_customer_level_access="mask")
        sensitive_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": sensitive_datasource["id"], "question": "最近30天按客户等级看营收"},
            headers=ANALYST_HEADERS,
        )
        assert sensitive_session_response.status_code == 200
        assert sensitive_session_response.json()["status"] == "approval_pending"

        drilldown_datasource = build_query_fixture(client)
        drilldown_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": drilldown_datasource["id"], "question": "上个月各门店营收为什么有差异"},
        )
        assert drilldown_session_response.status_code == 200
        assert drilldown_session_response.json()["status"] == "approval_pending"

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        metrics = payload["metrics"]
        assert metrics["approval_pending_session_count"] >= before_metrics.get("approval_pending_session_count", 0) + 2
        assert metrics["approval_review_required_session_count"] >= before_metrics.get("approval_review_required_session_count", 0) + 2
        assert metrics["approval_high_risk_session_count"] >= before_metrics.get("approval_high_risk_session_count", 0) + 1
        assert metrics["approval_sensitive_session_count"] >= before_metrics.get("approval_sensitive_session_count", 0) + 1
        assert metrics["approval_runtime_binding_session_count"] >= before_metrics.get("approval_runtime_binding_session_count", 0) + 1
        assert any(item["key"] == "approval" for item in payload["stage_summary"])
        assert any(item["key"] == "approval_review_pressure" for item in payload["blockers"])
        assert payload["next_actions"][0]["key"] == "review_pending_approvals"


def test_system_runtime_briefing_flags_async_failure_state_drift() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
        )
        assert session_response.status_code == 200
        session_id = session_response.json()["id"]

        with SessionLocal() as db:
            session = db.get(QuerySessionModel, session_id)
            assert session is not None
            session.status = QuerySessionStatus.EXECUTING.value
            session.approval_status = ApprovalStatus.APPROVED.value
            session.execution_result_json = {}
            task = BackgroundTaskModel(
                tenant_id=session.tenant_id,
                task_type=BackgroundTaskType.QUERY_EXECUTION.value,
                entity_type=AuditEntityType.QUERY_SESSION.value,
                entity_id=session.id,
                status=BackgroundTaskStatus.FAILED.value,
                submitted_by_user_id=session.user_id,
                submitted_by_role=session.user_role,
                payload_json={"session_id": session.id},
                result_json={},
                error_message="[RuntimeError] drift failure",
            )
            db.add(task)
            db.commit()

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert payload["metrics"]["stale_async_failed_session_count"] >= 1
        assert any(item["key"] == "async_failure_state_drift" for item in payload["blockers"])


def test_system_runtime_startup_guide_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/startup-guide.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert 'attachment; filename="insightsql-startup-guide.md"' in response.headers["content-disposition"]
        assert "项目启动与运行指南" in response.text


def test_system_runtime_archive_export() -> None:
    with TestClient(app) as client:
        response = client.get("/api/system-runtime/export/archive.zip", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/zip")
        assert 'attachment; filename="system-runtime-archive-latest.zip"' in response.headers["content-disposition"]
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "system-runtime-share-latest.md" in names
        assert "system-runtime-archive-manifest-latest.json" in names
        assert "system-runtime-briefing-latest.json" in names
        assert "system-runtime-briefing-latest.md" in names
        assert "system-runtime-handoff-latest.json" in names
        assert "system-runtime-handoff-latest.md" in names
        assert "insightsql-startup-guide.md" in names
        readme_payload = archive.read("README.md").decode("utf-8")
        share_payload = archive.read("system-runtime-share-latest.md").decode("utf-8")
        assert "推荐打开顺序" in readme_payload
        assert "## 分享落点" in share_payload


def test_system_runtime_briefing_exposes_approval_queue_risks() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        now = datetime.now(UTC)
        approval_session_id = f"approval-review-{uuid4().hex}"
        duplicate_session_id = f"approval-review-{uuid4().hex}"
        clarify_session_id = f"clarify-review-{uuid4().hex}"

        with SessionLocal() as db:
            approval_session = QuerySessionModel(
                id=approval_session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource["id"],
                raw_question="最近7天的总销售额是多少？",
                status=QuerySessionStatus.APPROVAL_PENDING.value,
                approval_status=ApprovalStatus.PENDING.value,
                understanding_summary="我理解您想分析 raw_order_line，核心指标是 记录数。",
                structured_request_json={
                    "ir_version": "1.0",
                    "intent_type": "overview",
                    "source_question": "最近7天的总销售额是多少？",
                    "business_object": "raw_order_line",
                    "metrics": [],
                    "dimensions": [],
                    "time_range": {"start": "2026-03-19", "end": "2026-03-27"},
                    "filters": [],
                    "comparison_basis": None,
                    "drilldown_target": None,
                    "aggregation_mode": "aggregate",
                    "evidence_expectation": "basic",
                    "clarified_slots": [],
                    "requires_clarification": False,
                    "assumptions": ["未显式识别到指标，先使用记录数作为默认指标"],
                    "scoped_filters": [],
                    "confidence": 0.85,
                },
                sql_draft_json={
                    "approval_required": True,
                    "steps": [
                        {
                            "step_id": "main",
                            "sql": "SELECT COUNT(*) AS record_count FROM raw_order_line LIMIT 500",
                            "rationale": "使用 raw_order_line 生成草案",
                            "execution_mode": "sql",
                            "risk_summary": ["未显式限制时间范围，请确认扫描范围是否符合分析预期"],
                            "target_tables": ["raw_order_line"],
                            "target_fields": ["record_count"],
                            "risk_level": "high",
                            "estimated_scan_level": "high",
                            "sensitive_fields": [],
                            "runtime_bindings": [],
                            "derived_spec": {},
                            "bind_params": {},
                        }
                    ],
                },
                clarification_questions=[],
                clarification_answers={},
                follow_up_context_json={},
                repair_attempts_json=[],
                state_history_json=[],
                audit_log_json=[],
                created_at=now - timedelta(days=2),
                updated_at=now - timedelta(days=2),
            )
            duplicate_session = QuerySessionModel(
                id=duplicate_session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource["id"],
                raw_question="最近7天的总销售额是多少？",
                status=QuerySessionStatus.APPROVAL_PENDING.value,
                approval_status=ApprovalStatus.PENDING.value,
                understanding_summary="我理解您想分析 raw_order_line，核心指标是 记录数。",
                structured_request_json=approval_session.structured_request_json,
                sql_draft_json=approval_session.sql_draft_json,
                clarification_questions=[],
                clarification_answers={},
                follow_up_context_json={},
                repair_attempts_json=[],
                state_history_json=[],
                audit_log_json=[],
                created_at=now - timedelta(days=1),
                updated_at=now - timedelta(days=1),
            )
            clarify_session = QuerySessionModel(
                id=clarify_session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource["id"],
                raw_question="各地区销售总额是多少？",
                status=QuerySessionStatus.CLARIFY_PENDING.value,
                approval_status=ApprovalStatus.PENDING.value,
                understanding_summary="我理解您想分析 vw_sales_order_item_enriched，时间范围未指定。",
                structured_request_json={
                    "ir_version": "1.0",
                    "intent_type": "overview",
                    "source_question": "各地区销售总额是多少？",
                    "business_object": "vw_sales_order_item_enriched",
                    "metrics": ["营收"],
                    "dimensions": ["区域"],
                    "time_range": None,
                    "filters": [],
                    "comparison_basis": None,
                    "drilldown_target": None,
                    "aggregation_mode": "aggregate",
                    "evidence_expectation": "basic",
                    "clarified_slots": [],
                    "requires_clarification": True,
                    "assumptions": [],
                    "scoped_filters": [],
                    "confidence": 0.9,
                },
                clarification_questions=[
                    {
                        "key": "time_range",
                        "question": "当前时间范围不明确，请补充要查看的时间段。",
                        "options": ["最近7天", "最近30天"],
                        "required": True,
                    }
                ],
                clarification_answers={},
                follow_up_context_json={},
                repair_attempts_json=[],
                state_history_json=[],
                audit_log_json=[],
                created_at=now - timedelta(days=5),
                updated_at=now - timedelta(days=5),
            )
            db.add(approval_session)
            db.add(duplicate_session)
            db.add(clarify_session)
            db.commit()

        response = client.get("/api/system-runtime/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        metrics = payload["metrics"]
        blocker_keys = {item["key"] for item in payload["blockers"]}

        assert metrics["approval_duplicate_question_cluster_count"] >= 1
        assert metrics["approval_duplicate_session_count"] >= 2
        assert metrics["approval_semantic_misaligned_session_count"] >= 2
        assert metrics["approval_default_metric_fallback_session_count"] >= 2
        assert metrics["approval_raw_business_object_session_count"] >= 2
        assert metrics["clarify_pending_session_count"] >= 1
        assert metrics["clarify_stale_session_count"] >= 1
        assert "approval_semantic_misalignment" in blocker_keys
        assert "approval_duplicate_queue" in blocker_keys
        assert "clarify_queue_stale" in blocker_keys
