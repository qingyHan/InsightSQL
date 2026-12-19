"""query-sessions API 测试。

覆盖查询会话创建、澄清、审批、执行、导出、反馈、任务化审批和错误恢复主链路。
职责边界：验证公开 HTTP 契约、鉴权上下文、状态流转和应用服务 wiring 是否按 query-sessions API 语义协同。
不覆盖底层 SQL 编译器与所有领域策略的穷尽分支。
"""

import io
import json
import time
from datetime import UTC, datetime
from typing import Any
from zipfile import ZipFile

from app.api.routes import query_sessions as query_sessions_route
from app.application.query.report_export import ReportExportService
from app.main import app
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.enums import ApprovalStatus, QuerySessionStatus
from app.models.query_contracts import (
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.query_session_schemas import (
    QuerySessionApprove,
    QuerySessionBriefingRead,
    QuerySessionCreate,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
)
from app.models.result_schemas import ExecutionDataset, ExecutionResult
from tests.utils.client import TestClient
from tests.utils.demo_db import (
    ADMIN_HEADERS,
    ANALYST_HEADERS,
    AUDITOR_HEADERS,
    build_query_fixture,
)


def _provider_override_session(
    *,
    session_id: str,
    datasource_id: str,
    question: str,
    status: QuerySessionStatus,
    approval_status: ApprovalStatus,
    execution_result: ExecutionResult | None = None,
) -> QuerySessionRead:
    now = datetime.now(UTC)
    return QuerySessionRead(
        id=session_id,
        tenant_id="default",
        user_id="analyst-user",
        user_role="analyst",
        datasource_id=datasource_id,
        raw_question=question,
        status=status,
        approval_status=approval_status,
        understanding_summary="local-hybrid provider override summary",
        structured_request=StructuredQueryRequest(
            source_question=question,
            business_object="sales_orders",
            metrics=["营收"],
            dimensions=["门店"],
            time_range={"start": "2026-02-09", "end": "2026-03-10"},
            aggregation_mode="comparison",
            confidence=0.91,
        ),
        sql_draft=SqlDraft(
            steps=[
                SqlDraftStep(
                    step_id="main",
                    sql="SELECT store_name, SUM(order_amount) AS revenue FROM sales_orders GROUP BY store_name",
                    rationale="provider override keeps API test at the HTTP contract boundary",
                    target_tables=["sales_orders"],
                    target_fields=["store_name", "order_amount"],
                )
            ]
        ),
        execution_result=execution_result,
        audit_log=[
            {"action": "llm_understanding_used"},
            *([{"action": "completed"}] if status == QuerySessionStatus.COMPLETED else []),
        ],
        created_at=now,
        updated_at=now,
    )


class _ProviderOverrideQueryCommands:
    def __init__(self) -> None:
        self.session_id = "session-local-provider"
        self.datasource_id = "datasource-local-provider"
        self.question = "最近30天店铺销售额对比如何"

    async def create_session(
        self, db: Any, payload: QuerySessionCreate, actor: Any
    ) -> QuerySessionRead:
        self.datasource_id = payload.datasource_id
        self.question = payload.question
        return _provider_override_session(
            session_id=self.session_id,
            datasource_id=payload.datasource_id,
            question=payload.question,
            status=QuerySessionStatus.APPROVAL_PENDING,
            approval_status=ApprovalStatus.PENDING,
        )

    async def approve_session(
        self, db: Any, session_id: str, payload: QuerySessionApprove, actor: Any
    ) -> QuerySessionRead:
        assert session_id == self.session_id
        assert payload.approved is True
        return _provider_override_session(
            session_id=session_id,
            datasource_id=self.datasource_id,
            question=self.question,
            status=QuerySessionStatus.COMPLETED,
            approval_status=ApprovalStatus.APPROVED,
            execution_result=ExecutionResult(
                status="success",
                datasets=[
                    ExecutionDataset(
                        step_id="main",
                        title="门店营收",
                        columns=["门店", "营收"],
                        rows=[{"门店": "上海旗舰店", "营收": 128000}],
                        row_count=1,
                    )
                ],
            ),
        )


class _SecretExportUseCases:
    def __init__(self) -> None:
        self.raw_secret = "sk-queryroute123456"
        now = datetime.now(UTC)
        self.session = QuerySessionRead(
            id="session-secret-route",
            tenant_id="default",
            user_id="analyst-user",
            user_role="analyst",
            datasource_id="datasource-secret-route",
            raw_question=f"最近 7 天门店营收 token={self.raw_secret}",
            status=QuerySessionStatus.COMPLETED,
            approval_status=ApprovalStatus.APPROVED,
            understanding_summary=f"provider_token={self.raw_secret}",
            understanding_trace={
                "provider_response_preview": f"Authorization=Bearer {self.raw_secret}"
            },
            structured_request={},
            sql_draft=SqlDraft(steps=[]),
            execution_result=ExecutionResult(status="success"),
            chart_specs=[],
            insight_report={"summary": f"token={self.raw_secret}"},
            follow_up_context={},
            repair_attempts=[],
            state_history=[],
            audit_log=[],
            created_at=now,
            updated_at=now,
        )
        self.evidence_pack = QuerySessionEvidencePackRead(
            exported_at=now,
            session=self.session,
            summary={"provider_token": self.raw_secret},
            trace_summary={"provider_error": f"Bearer {self.raw_secret}"},
        )
        self.briefing = QuerySessionBriefingRead(
            exported_at=now,
            session_id=self.session.id,
            current_stage="completed",
            metrics={"provider_token": self.raw_secret},
        )
        self.handoff = QuerySessionHandoffRead(
            exported_at=now,
            session_id=self.session.id,
            briefing=self.briefing,
            evidence_summary={"insight_summary": f"Bearer {self.raw_secret}"},
            operational_highlights=[
                {"label": "provider", "detail": f"Authorization=Bearer {self.raw_secret}"}
            ],
        )
        self.report_export_service = ReportExportService()

    def get_session(self, db: Any, session_id: str, actor: Any) -> QuerySessionRead:
        assert session_id == self.session.id
        return self.session

    def get_session_briefing(
        self, db: Any, session_id: str, actor: Any
    ) -> QuerySessionBriefingRead:
        assert session_id == self.session.id
        return self.briefing

    def get_session_handoff(
        self, db: Any, session_id: str, actor: Any
    ) -> QuerySessionHandoffRead:
        assert session_id == self.session.id
        return self.handoff

    def export_evidence_pack(
        self, db: Any, session_id: str, actor: Any
    ) -> QuerySessionEvidencePackRead:
        assert session_id == self.session.id
        return self.evidence_pack

    def render_session_html(
        self,
        session: QuerySessionRead,
        *,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        return self.report_export_service.render_session_html(
            session, briefing=briefing, handoff=handoff
        )

    def render_session_briefing_markdown(self, briefing: QuerySessionBriefingRead) -> str:
        return self.report_export_service.render_session_briefing_markdown(briefing)

    def render_session_handoff_markdown(self, handoff: QuerySessionHandoffRead) -> str:
        return self.report_export_service.render_session_handoff_markdown(handoff)

    def render_session_share_markdown(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        return self.report_export_service.render_session_share_markdown(
            session, briefing, handoff
        )

    def build_session_archive_manifest(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> dict[str, object]:
        return self.report_export_service.build_session_archive_manifest(
            session, briefing, handoff
        )

    def redact_session_export_text(self, value: Any) -> str:
        return self.report_export_service.redact_session_export_text(value)

    def render_session_export_json(
        self,
        value: Any,
        *,
        indent: int | None = None,
        compact: bool = False,
    ) -> str:
        return self.report_export_service.render_session_export_json(
            value,
            indent=indent,
            compact=compact,
        )

def test_query_suggestions_api_returns_semantic_templates() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        response = client.get(
            f"/api/query-sessions/suggestions?datasource_id={datasource['id']}&q=营收&limit=6",
            headers=ANALYST_HEADERS,
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["datasource_id"] == datasource["id"]
        assert payload["strategy"] == "semantic_and_recent_sessions"
        assert payload["boundaries"]
        assert payload["suggestions"]
        assert all("营收" in item["question"] or "营收" in item["title"] for item in payload["suggestions"])
        assert any(item["source"] == "semantic_template" for item in payload["suggestions"])


def test_query_session_auto_repairs_missing_table() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_metric_table=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"
        assert "sales_orders" in session["sql_draft"]["steps"][0]["sql"]
        assert session["repair_attempts"]
        assert session["repair_attempts"][-1]["trigger"] == "preflight"
        assert session["repair_attempts"][-1]["status"] == "succeeded"
        assert any(event["action"] == "sql_draft_preflight_repaired" for event in session["audit_log"])

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        assert approved_session["repair_attempts"]
        assert approved_session["repair_attempts"][-1]["trigger"] == "preflight"
        assert "sales_orders" in approved_session["sql_draft"]["steps"][0]["sql"]
        assert approved_session["execution_result"]["status"] == "success"


def test_query_session_blocks_when_role_scope_policy_dimension_is_missing() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(
            client,
            role_policies=[
                {
                    "role": "analyst",
                    "user_ids": ["analyst-user"],
                    "description": "错误示例：引用了不存在的维度",
                    "filters": [{"dimension_name": "区域", "operator": "=", "value": "华北"}],
                }
            ],
            force_direct_semantic_insert=True,
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"
        assert any(
            item["code"] == "role_scope_policy_dimension_not_found"
            for item in session["query_plan"]["logical_plan"]["guard_flags"]
        )

        briefing_response = client.get(f"/api/query-sessions/{session['id']}/briefing", headers=ANALYST_HEADERS)
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert "role_scope_policy_dimension_not_found" in briefing["metrics"]["approval_guard_blocker_codes"]
        guard_blocker = next(item for item in briefing["blockers"] if item["key"] == "approval_guard_blocked")
        assert "role_policy" in guard_blocker["description"]

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 400
        assert "role_scope_policy_dimension_not_found" in approve_response.json()["detail"]

        approval_task_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-tasks",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approval_task_response.status_code == 400
        assert "role_scope_policy_dimension_not_found" in approval_task_response.json()["detail"]


def test_query_session_openapi_uses_approval_task_path_without_async_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/approval-tasks" in paths
        assert "/api/query-sessions/{session_id}/approve-async" not in paths


def test_query_session_openapi_uses_approval_decisions_without_approve_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/approval-decisions" in paths
        assert "/api/query-sessions/{session_id}/approve" not in paths


def test_query_session_openapi_uses_closures_without_close_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/closures" in paths
        assert "/api/query-sessions/{session_id}/close" not in paths


def test_query_session_openapi_uses_follow_up_sessions_without_follow_up_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/follow-up-sessions" in paths
        assert "/api/query-sessions/{session_id}/follow-up" not in paths


def test_query_session_openapi_uses_resumptions_without_resume_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/resumptions" in paths
        assert "/api/query-sessions/{session_id}/resume" not in paths


def test_query_session_openapi_uses_clarification_responses_without_clarify_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/query-sessions/{session_id}/clarification-responses" in paths
        assert "/api/query-sessions/{session_id}/clarify" not in paths


def test_query_session_openapi_exposes_structured_safety_decision_details() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        schema = response.json()["components"]["schemas"]["SafetyDecisionRead"]

    properties = schema["properties"]
    assert properties["blocked_fields"]["type"] == "array"
    assert properties["blocked_statement"]["anyOf"][0]["type"] == "string"
    assert properties["remediation"]["anyOf"][0]["type"] == "string"


def test_query_session_openapi_exposes_structured_repair_attempt_details() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        openapi = response.json()

    session_schema = openapi["components"]["schemas"]["QuerySessionRead"]
    assert session_schema["properties"]["repair_attempts"]["items"]["$ref"].endswith("/RepairAttemptRead")

    schema = openapi["components"]["schemas"]["RepairAttemptRead"]
    properties = schema["properties"]
    assert properties["category"]["type"] == "string"
    assert properties["success"]["type"] == "boolean"
    assert properties["error_source"]["type"] == "string"
    assert properties["before_sql"]["anyOf"][0]["type"] == "string"
    assert properties["after_sql"]["anyOf"][0]["type"] == "string"
    assert properties["hint"]["type"] == "string"
    assert properties["confidence"]["type"] == "number"


def test_query_session_http_contract_uses_command_provider_for_local_llm_completion() -> None:
    commands = _ProviderOverrideQueryCommands()
    app.dependency_overrides[query_sessions_route.get_query_command_use_cases] = lambda: commands
    try:
        with TestClient(app) as client:
            session_response = client.post(
                "/api/query-sessions",
                json={
                    "datasource_id": "datasource-local-provider",
                    "question": "最近30天店铺销售额对比如何",
                },
            )
            assert session_response.status_code == 200
            session = session_response.json()
            assert session["status"] == "approval_pending"

            approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
            assert approve_response.status_code == 200
            approved_session = approve_response.json()
            assert approved_session["status"] == "completed"
            assert approved_session["execution_result"]["status"] == "success"
            assert approved_session["execution_result"]["datasets"][0]["row_count"] > 0
            assert approved_session["structured_request"]["metrics"] == ["营收"]
            assert approved_session["structured_request"]["dimensions"] == ["门店"]

            understanding_events = [
                event for event in approved_session["audit_log"] if event.get("action") == "llm_understanding_used"
            ]
            completed_events = [
                event for event in approved_session["audit_log"] if event.get("action") == "completed"
            ]
            assert understanding_events
            assert completed_events
    finally:
        app.dependency_overrides.pop(query_sessions_route.get_query_command_use_cases, None)


def test_query_session_auto_repairs_broken_columns_with_similarity_mapping() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_metric_column=True, broken_dimension_column=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        step_sql = session["sql_draft"]["steps"][0]["sql"]
        assert "order_amount" in step_sql
        assert "store_name" in step_sql
        assert session["repair_attempts"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        assert approved_session["repair_attempts"]
        repaired_sql = approved_session["sql_draft"]["steps"][0]["sql"]
        assert "order_amount" in repaired_sql
        assert "store_name" in repaired_sql
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] > 0
        assert "门店" in dataset["columns"]


def test_query_session_auto_repairs_unresolved_join_path() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_join_dimension_source=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        step = session["sql_draft"]["steps"][0]
        assert "store_name AS 门店" in step["sql"]
        assert "GROUP BY t0.store_name" in step["sql"]
        assert all("未找到可用关联路径" not in item for item in step["risk_summary"])

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        repaired_sql = approved_session["sql_draft"]["steps"][0]["sql"]
        assert "store_name AS 门店" in repaired_sql
        assert "GROUP BY t0.store_name" in repaired_sql
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] > 0
        assert "门店" in dataset["columns"]


def test_query_session_auto_repairs_empty_result_by_expanding_time_range() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近7天各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert ":t_range_start_main" in session["sql_draft"]["steps"][0]["sql"]  # P0-A: 时间参数化

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        assert approved_session["repair_attempts"]
        assert any(attempt.get("trigger") == "runtime" for attempt in approved_session["repair_attempts"])
        assert approved_session["execution_result"]["datasets"][0]["row_count"] > 0


def test_query_session_clarification_response_continues_structured_session() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "各地区销售总额是多少？"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "clarify_pending"
        assert session["approval_status"] == "pending"
        clarification_keys = {item["key"] for item in session["clarification_questions"]}
        assert {"metric", "business_object"}.issubset(clarification_keys)

        clarify_response = client.post(
            f"/api/query-sessions/{session['id']}/clarification-responses",
            json={"answers": {"metric": "营收", "business_object": "sales_orders"}},
        )
        assert clarify_response.status_code == 200
        continued_session = clarify_response.json()
        assert continued_session["status"] == "approval_pending"
        assert continued_session["structured_request"]["metrics"] == ["营收"]
        assert continued_session["structured_request"]["business_object"] == "sales_orders"


def test_query_session_approve_rejects_stale_expected_version() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True, "expected_version": session["version"] + 1},
        )
        assert approve_response.status_code == 409
        assert "期望版本" in approve_response.json()["detail"]


def test_query_session_clarify_rejects_stale_expected_version() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "各地区销售总额是多少？"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "clarify_pending"

        clarify_response = client.post(
            f"/api/query-sessions/{session['id']}/clarification-responses",
            json={
                "answers": {"metric": "营收", "business_object": "sales_orders"},
                "expected_version": session["version"] + 1,
            },
        )
        assert clarify_response.status_code == 409
        assert "期望版本" in clarify_response.json()["detail"]


def test_query_session_close_cancels_stale_clarify_session() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "各地区销售总额是多少？"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "clarify_pending"

        close_response = client.post(
            f"/api/query-sessions/{session['id']}/closures",
            json={"comment": "关闭：已有后续完成版会话覆盖，本条澄清请求视为过期。"},
            headers=ADMIN_HEADERS,
        )
        assert close_response.status_code == 200
        closed_session = close_response.json()
        assert closed_session["status"] == "cancelled"
        assert closed_session["approval_status"] == "rejected"
        assert any(event["action"] == "closed" for event in closed_session["audit_log"])
        assert any(
            item["to_status"] == "cancelled" and item["module"] == "session_close"
            for item in closed_session["state_history"]
        )


def test_query_session_close_rejects_non_clarify_execution_states() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"

        close_response = client.post(
            f"/api/query-sessions/{session['id']}/closures",
            json={"comment": "关闭测试"},
            headers=ADMIN_HEADERS,
        )
        assert close_response.status_code == 400
        assert "不支持关闭" in close_response.json()["detail"]


def test_query_session_preserves_preflight_and_runtime_repair_history() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_metric_column=True, broken_dimension_column=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近7天各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert any(attempt.get("trigger") == "preflight" for attempt in session["repair_attempts"])

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        assert any(attempt.get("trigger") == "preflight" for attempt in approved_session["repair_attempts"])
        assert any(attempt.get("trigger") == "runtime" for attempt in approved_session["repair_attempts"])

        briefing_response = client.get(f"/api/query-sessions/{session['id']}/briefing")
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert briefing["metrics"]["preflight_repair_attempt_count"] >= 1
        assert briefing["metrics"]["runtime_repair_attempt_count"] >= 1
        assert "missing_column" in briefing["metrics"]["repair_category_counts"]
        assert "time_range_expand" in briefing["metrics"]["repair_category_counts"]
        assert briefing["metrics"]["latest_repair_layer"] in {"compiler_fix", "sql_text_fix", "plan_fix"}
        assert "latest_repair_draft_sources" in briefing["metrics"]
        assert "repair_layer_counts" in briefing["metrics"]


def test_query_session_briefing_prioritizes_approval_checklist_when_pending() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, broken_metric_column=True, broken_dimension_column=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"

        briefing_response = client.get(f"/api/query-sessions/{session['id']}/briefing")
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert briefing["next_actions"][0]["key"] == "approval_checklist"
        assert briefing["next_actions"][0]["target"] == "overview"
        assert "修复" in briefing["next_actions"][0]["reason"] or "风险" in briefing["next_actions"][0]["reason"]


def test_query_session_briefing_returns_approval_summary() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, sensitive_customer_level_access="mask")
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天按客户等级看营收"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"

        briefing_response = client.get(f"/api/query-sessions/{session['id']}/briefing", headers=ANALYST_HEADERS)
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert briefing["session_id"] == session["id"]
        assert briefing["metrics"]
        assert briefing["blockers"]
        assert briefing["next_actions"]


def test_query_session_executes_runtime_drilldown_step() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收为什么有差异"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["query_plan"]["strategy"] == "multi_step"
        assert len(session["sql_draft"]["steps"]) == 2
        assert "{{main.门店}}" in session["sql_draft"]["steps"][1]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        datasets = approved_session["execution_result"]["datasets"]
        assert len(datasets) == 2
        assert datasets[0]["step_id"] == "main"
        assert datasets[1]["step_id"] == "drilldown_1"
        assert "品类" in datasets[1]["columns"]
        main_top_store = datasets[0]["rows"][0]["门店"]
        assert main_top_store == "海淀店"
        drilldown_categories = {row["品类"] for row in datasets[1]["rows"]}
        assert drilldown_categories == {"服装", "日化", "食品"}
        assert "comparison_delta" not in approved_session["execution_result"]["derived_metrics"]


def test_query_session_executes_sorted_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收排名如何"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] > 0
        assert dataset["rows"][0]["门店"] == "海淀店"


def test_query_session_keeps_global_superlative_as_full_ranking_results() -> None:
    with TestClient(app) as client:
        cases = [
            ("上个月哪个门店营收最高", {}, "门店"),
            ("上个月哪个品类营收最高", {}, "品类"),
            ("上个月哪个渠道营收最高", {"multi_level_drilldown": True}, "渠道"),
            ("上个月哪个客户等级营收最高", {"sensitive_customer_level_access": "mask"}, "客户等级"),
        ]
        for question, fixture_kwargs, expected_dimension in cases:
            datasource = build_query_fixture(client, **fixture_kwargs)
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": question},
            )
            assert session_response.status_code == 200
            session = session_response.json()
            assert session["structured_request"]["intent_type"] == "ranking"
            assert expected_dimension in session["structured_request"]["dimensions"]
            assert session["structured_request"]["ranking_order"] == "desc"
            assert session["structured_request"]["result_limit"] is None
            assert "LIMIT 1" not in session["sql_draft"]["steps"][0]["sql"]

            approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
            assert approve_response.status_code == 200
            approved_session = approve_response.json()
            dataset = approved_session["execution_result"]["datasets"][0]
            assert dataset["row_count"] > 1
            if expected_dimension == "门店":
                assert dataset["rows"][0]["门店"] == "海淀店"


def test_query_session_limits_top_n_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月营收前2名的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["result_limit"] == 2
        assert "LIMIT 2" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 2
        assert [row["门店"] for row in dataset["rows"]] == ["海淀店", "朝阳店"]


def test_query_session_executes_grouped_top_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, multi_level_drilldown=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月每个渠道营收最高的门店是哪家"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["dimensions"] == ["渠道", "门店"]
        assert session["structured_request"]["partition_dimensions"] == ["渠道"]
        assert session["structured_request"]["ranking_order"] == "desc"
        assert session["structured_request"]["result_limit"] == 1
        assert "ROW_NUMBER()" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 2
        result_pairs = {(row["渠道"], row["门店"]) for row in dataset["rows"]}
        assert result_pairs == {("门店", "朝阳店"), ("小程序", "海淀店")}
        revenue_by_channel = {row["渠道"]: row["营收"] for row in dataset["rows"]}
        assert revenue_by_channel == {"门店": 24400.0, "小程序": 23300.0}


def test_query_session_executes_grouped_bottom_n_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, multi_level_drilldown=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月每个渠道营收倒数2名的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["dimensions"] == ["渠道", "门店"]
        assert session["structured_request"]["partition_dimensions"] == ["渠道"]
        assert session["structured_request"]["ranking_order"] == "asc"
        assert session["structured_request"]["result_limit"] == 2
        assert "ROW_NUMBER()" in session["sql_draft"]["steps"][0]["sql"]
        assert "ORDER BY 营收 ASC" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 4
        assert dataset["rows"] == [
            {"渠道": "小程序", "门店": "朝阳店", "营收": 4900.0},
            {"渠道": "小程序", "门店": "海淀店", "营收": 23300.0},
            {"渠道": "门店", "门店": "海淀店", "营收": 8600.0},
            {"渠道": "门店", "门店": "通州店", "营收": 19200.0},
        ]


def test_query_session_executes_grouped_ties_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(
            client,
            multi_level_drilldown=True,
            extra_demo_rows=[
                (17, "2026-02-28", "朝阳店", "食品", "小程序", "会员", 18400.0, 4600.0),
            ],
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月每个渠道营收前1名含并列的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["dimensions"] == ["渠道", "门店"]
        assert session["structured_request"]["partition_dimensions"] == ["渠道"]
        assert session["structured_request"]["ranking_order"] == "desc"
        assert session["structured_request"]["ranking_window_function"] == "rank"
        assert session["structured_request"]["result_limit"] == 1
        assert "RANK()" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 3
        result_pairs = {(row["渠道"], row["门店"]) for row in dataset["rows"]}
        assert result_pairs == {("门店", "朝阳店"), ("小程序", "海淀店"), ("小程序", "朝阳店")}
        revenue_by_pair = {(row["渠道"], row["门店"]): row["营收"] for row in dataset["rows"]}
        assert revenue_by_pair == {
            ("门店", "朝阳店"): 24400.0,
            ("小程序", "海淀店"): 23300.0,
            ("小程序", "朝阳店"): 23300.0,
        }


def test_query_session_executes_dense_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(
            client,
            extra_demo_rows=[
                (17, "2026-02-28", "朝阳店", "食品", "门店", "会员", 2600.0, 600.0),
            ],
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月营收按密集排名前2名的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["dimensions"] == ["门店"]
        assert session["structured_request"]["ranking_order"] == "desc"
        assert session["structured_request"]["ranking_window_function"] == "dense_rank"
        assert session["structured_request"]["result_limit"] == 2
        assert "DENSE_RANK()" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 3
        assert {row["门店"] for row in dataset["rows"][:2]} == {"海淀店", "朝阳店"}
        assert {row["营收"] for row in dataset["rows"][:2]} == {31900.0}
        assert dataset["rows"][-1] == {"门店": "通州店", "营收": 19200.0}


def test_query_session_executes_grouped_dense_ranking_results() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(
            client,
            multi_level_drilldown=True,
            extra_demo_rows=[
                (17, "2026-02-28", "朝阳店", "食品", "小程序", "会员", 18400.0, 4600.0),
            ],
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月每个渠道营收按密集排名前1名的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["intent_type"] == "ranking"
        assert session["structured_request"]["dimensions"] == ["渠道", "门店"]
        assert session["structured_request"]["partition_dimensions"] == ["渠道"]
        assert session["structured_request"]["ranking_order"] == "desc"
        assert session["structured_request"]["ranking_window_function"] == "dense_rank"
        assert session["structured_request"]["result_limit"] == 1
        assert "DENSE_RANK() OVER (PARTITION BY 渠道 ORDER BY 营收 DESC)" in session["sql_draft"]["steps"][0]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 3
        result_pairs = {(row["渠道"], row["门店"]) for row in dataset["rows"]}
        assert result_pairs == {("门店", "朝阳店"), ("小程序", "海淀店"), ("小程序", "朝阳店")}


def test_query_session_applies_metric_threshold_filter() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月营收超过20000的门店有哪些"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["metrics"] == ["营收"]
        assert session["structured_request"]["dimensions"] == ["门店"]
        assert session["structured_request"]["metric_filters"] == [
            {"metric_name": "营收", "operator": ">", "value": 20000}
        ]
        assert "HAVING" in session["sql_draft"]["steps"][0]["sql"]
        assert session["sql_draft"]["steps"][0]["bind_params"]["h_main_0"] == 20000

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] == 2
        assert [row["门店"] for row in dataset["rows"]] == ["海淀店", "朝阳店"]
        assert {row["门店"] for row in dataset["rows"]} == {"海淀店", "朝阳店"}


def test_query_session_executes_multi_level_runtime_drilldown_steps() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, multi_level_drilldown=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收为什么有差异"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["query_plan"]["strategy"] == "multi_step"
        assert [step["step_id"] for step in session["query_plan"]["steps"]] == ["main", "drilldown_1", "drilldown_2"]
        assert "{{main.门店}}" in session["sql_draft"]["steps"][1]["sql"]
        assert "{{main.门店}}" in session["sql_draft"]["steps"][2]["sql"]
        assert "{{drilldown_1.品类}}" in session["sql_draft"]["steps"][2]["sql"]

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        datasets = approved_session["execution_result"]["datasets"]
        assert len(datasets) == 3
        assert [dataset["step_id"] for dataset in datasets] == ["main", "drilldown_1", "drilldown_2"]
        assert datasets[0]["rows"][0]["门店"] == "海淀店"
        assert datasets[1]["rows"][0]["品类"] == "服装"
        assert {row["渠道"] for row in datasets[2]["rows"]} == {"小程序"}
        main_chart = next(chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "main")
        first_drilldown_chart = next(chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "drilldown_1")
        second_drilldown_chart = next(chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "drilldown_2")
        assert approved_session["chart_specs"][0]["dataset_step_id"] == "main"
        assert main_chart["layout"]["template"] == "drilldown_storyboard"
        assert main_chart["layout"]["role"] == "focus_overview"
        assert first_drilldown_chart["layout"]["role"] == "drilldown_primary"
        assert second_drilldown_chart["layout"]["role"] == "drilldown_secondary"


def test_query_session_preflight_prunes_unstable_runtime_binding_chain() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(
            client,
            multi_level_drilldown=True,
            deny_category_dimension=True,
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收为什么有差异"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"
        assert session["query_plan"]["strategy"] == "single_sql"
        assert [step["step_id"] for step in session["query_plan"]["steps"]] == ["main"]
        assert [step["step_id"] for step in session["sql_draft"]["steps"]] == ["main"]
        assert session["repair_attempts"]
        assert session["repair_attempts"][-1]["trigger"] == "preflight"
        assert session["repair_attempts"][-1]["status"] == "succeeded"

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        datasets = approved_session["execution_result"]["datasets"]
        assert [dataset["step_id"] for dataset in datasets] == ["main"]


def test_query_session_executes_cross_step_aggregate_rollup() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, multi_level_drilldown=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收差异主要由哪些品类贡献"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert [step["step_id"] for step in session["query_plan"]["steps"]] == ["main", "drilldown_1", "aggregate_1"]
        aggregate_step = session["sql_draft"]["steps"][2]
        assert aggregate_step["step_id"] == "aggregate_1"
        assert aggregate_step["execution_mode"] == "derived"
        assert aggregate_step["derived_spec"]["operation"] == "share_of_total"
        assert aggregate_step["derived_spec"]["source_step_id"] == "drilldown_1"

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"

        datasets = approved_session["execution_result"]["datasets"]
        assert [dataset["step_id"] for dataset in datasets] == ["main", "drilldown_1", "aggregate_1"]
        aggregate_rows = datasets[2]["rows"]
        assert aggregate_rows
        assert "品类" in datasets[2]["columns"]
        assert "营收" in datasets[2]["columns"]
        assert "贡献占比" in datasets[2]["columns"]
        total_ratio = round(sum(float(row["贡献占比"]) for row in aggregate_rows), 4)
        assert total_ratio == 1.0
        assert aggregate_rows[0]["品类"] == "服装"

        aggregate_chart = next((chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "aggregate_1"), None)
        assert aggregate_chart is not None
        assert aggregate_chart["chart_type"] == "donut"
        assert approved_session["chart_specs"][0]["dataset_step_id"] == "aggregate_1"
        assert aggregate_chart["layout"]["template"] == "contribution_storyboard"
        assert aggregate_chart["layout"]["role"] == "contribution_share"
        drilldown_chart = next((chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "drilldown_1"), None)
        main_chart = next((chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "main"), None)
        assert drilldown_chart is not None
        assert main_chart is not None
        assert drilldown_chart["layout"]["role"] == "contribution_detail"
        assert main_chart["layout"]["role"] == "context_overview"


def test_query_session_executes_comparison_rollup_step() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收环比变化怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert [step["step_id"] for step in session["query_plan"]["steps"]] == ["main", "comparison", "comparison_rollup_1"]
        comparison_rollup_step = session["sql_draft"]["steps"][2]
        assert comparison_rollup_step["step_id"] == "comparison_rollup_1"
        assert comparison_rollup_step["execution_mode"] == "derived"
        assert comparison_rollup_step["derived_spec"]["operation"] == "compare_datasets"
        assert comparison_rollup_step["derived_spec"]["current_step_id"] == "main"
        assert comparison_rollup_step["derived_spec"]["baseline_step_id"] == "comparison"

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"

        datasets = approved_session["execution_result"]["datasets"]
        assert [dataset["step_id"] for dataset in datasets] == ["main", "comparison", "comparison_rollup_1"]
        comparison_rows = datasets[2]["rows"]
        assert comparison_rows
        assert datasets[2]["columns"] == ["门店", "营收", "对比基线", "变化值", "变化率", "变化贡献"]
        assert comparison_rows[0]["门店"] == "朝阳店"
        assert comparison_rows[0]["对比基线"] == 8200.0
        assert comparison_rows[0]["变化值"] == 21100.0
        assert comparison_rows[1]["门店"] == "海淀店"
        assert round(sum(abs(float(row["变化贡献"])) for row in comparison_rows), 4) == 1.0

        comparison_chart = next((chart for chart in approved_session["chart_specs"] if chart["dataset_step_id"] == "comparison_rollup_1"), None)
        assert comparison_chart is not None
        assert comparison_chart["chart_type"] == "variance_bar"
        assert comparison_chart["layout"]["template"] == "comparison_storyboard"
        assert comparison_chart["layout"]["role"] == "change_rank"
        assert comparison_chart["interaction"]["view_role"] == "change_rank"
        assert approved_session["chart_specs"][0]["chart_type"] == "variance_bar"
        waterfall_chart = next((chart for chart in approved_session["chart_specs"] if chart["chart_type"] == "waterfall"), None)
        assert waterfall_chart is not None
        assert waterfall_chart["layout"]["role"] == "total_change"
        grouped_comparison_chart = next(
            (chart for chart in approved_session["chart_specs"] if chart["title"] == "当前结果 vs 对比基线"),
            None,
        )
        assert grouped_comparison_chart is not None
        assert grouped_comparison_chart["layout"]["role"] == "baseline_compare"


def test_query_session_supports_ratio_metric_comparison_without_waterfall() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店毛利率环比变化怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["metrics"] == ["毛利率"]
        main_sql = session["sql_draft"]["steps"][0]["sql"]
        assert "SUM(t0.gross_profit) / NULLIF(SUM(t0.order_amount), 0) AS 毛利率" in main_sql

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"

        chart_types = [chart["chart_type"] for chart in approved_session["chart_specs"]]
        assert "grouped_bar" in chart_types
        assert "variance_bar" in chart_types
        assert "waterfall" not in chart_types
        variance_chart = next(chart for chart in approved_session["chart_specs"] if chart["chart_type"] == "variance_bar")
        grouped_comparison_chart = next(chart for chart in approved_session["chart_specs"] if chart["title"] == "当前结果 vs 对比基线")
        assert variance_chart["layout"]["template"] == "comparison_storyboard"
        assert variance_chart["layout"]["role"] == "change_rank"
        assert grouped_comparison_chart["layout"]["role"] == "baseline_compare"
        assert "main_metric_average" in approved_session["execution_result"]["derived_metrics"]
        assert "comparison_average_delta" in approved_session["execution_result"]["derived_metrics"]


def test_query_session_supports_explicit_multi_metric_query() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"
        assert session["clarification_questions"] == []
        assert session["structured_request"]["metrics"] == ["营收", "毛利"]
        sql = session["sql_draft"]["steps"][0]["sql"]
        assert "SUM(t0.order_amount) AS 营收" in sql
        assert "SUM(t0.gross_profit) AS 毛利" in sql

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"

        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["columns"] == ["门店", "营收", "毛利", "毛利率"]
        assert dataset["rows"][0]["门店"] == "海淀店"
        assert dataset["rows"][0]["毛利率"] > 0
        assert approved_session["chart_specs"][0]["chart_type"] == "combo_bar_line"
        assert approved_session["chart_specs"][0]["data_binding"] == {
            "x": "门店",
            "bars": ["营收", "毛利"],
            "lines": ["毛利率"],
        }
        assert "metric_totals" in approved_session["execution_result"]["derived_metrics"]
        assert approved_session["execution_result"]["derived_metrics"]["auto_derived_columns"]["main"] == ["毛利率"]
        assert approved_session["execution_result"]["derived_metrics"]["metric_totals"]["营收"] > 0
        assert approved_session["execution_result"]["derived_metrics"]["metric_totals"]["毛利"] > 0
        assert any("毛利率最高" in item["statement"] for item in approved_session["insight_report"]["reasons"])


def test_query_session_builds_structural_signals_for_multi_metric_comparison() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收、毛利和订单数环比变化如何"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["structured_request"]["metrics"] == ["营收", "毛利", "订单数"]
        main_sql = session["sql_draft"]["steps"][0]["sql"]
        assert "SUM(t0.order_amount) AS 营收" in main_sql
        assert "SUM(t0.gross_profit) AS 毛利" in main_sql
        assert "COUNT(t0.order_id) AS 订单数" in main_sql

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"

        derived_metrics = approved_session["execution_result"]["derived_metrics"]
        assert derived_metrics["auto_derived_columns"]["main"] == ["毛利率", "客单价"]
        signal_types = {signal["signal_type"] for signal in derived_metrics["structural_signals"]}
        assert "增收不增利" in signal_types
        assert "订单涨但客单价跌" in signal_types
        assert "利润增速跑输营收" in signal_types
        assert any("结构性变化分析识别出" in item["statement"] for item in approved_session["insight_report"]["comparison"])
        assert any("增收不增利" in item["statement"] for item in approved_session["insight_report"]["reasons"])
        signal_chart = next((chart for chart in approved_session["chart_specs"] if chart["chart_type"] == "signal_bar"), None)
        assert signal_chart is not None
        assert signal_chart["layout"]["template"] == "comparison_storyboard"
        assert signal_chart["layout"]["role"] == "signal_summary"


def test_query_follow_up_inherits_context_and_focus_filter() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        root_session = session_response.json()

        approve_root = client.post(f"/api/query-sessions/{root_session['id']}/approval-decisions", json={"approved": True})
        assert approve_root.status_code == 200
        approved_root = approve_root.json()
        assert approved_root["status"] == "completed"

        follow_up_response = client.post(
            f"/api/query-sessions/{root_session['id']}/follow-up-sessions",
            json={
                "question": "继续按品类展开",
                "focus_dimension": "门店",
                "focus_value": "朝阳店",
                "inherit_time_range": True,
            },
        )
        assert follow_up_response.status_code == 200
        child_session = follow_up_response.json()
        assert child_session["parent_session_id"] == root_session["id"]
        assert child_session["structured_request"]["metrics"] == ["营收"]
        assert child_session["structured_request"]["dimensions"] == ["品类"]
        assert child_session["structured_request"]["filters"][0]["dimension_name"] == "门店"

        approve_child = client.post(f"/api/query-sessions/{child_session['id']}/approval-decisions", json={"approved": True})
        assert approve_child.status_code == 200
        approved_child = approve_child.json()
        assert approved_child["status"] == "completed"
        rows = approved_child["execution_result"]["datasets"][0]["rows"]
        assert rows
        categories = {row["品类"] for row in rows}
        assert categories
        assert approved_child["follow_up_context"]["focus_value"] == "朝阳店"


def test_query_follow_up_uses_target_dimension_from_chart_interaction() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收为什么有差异"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_root = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_root.status_code == 200
        approved_root = approve_root.json()
        main_chart = next(chart for chart in approved_root["chart_specs"] if chart["dataset_step_id"] == "main")
        assert main_chart["interaction"]["suggested_next_dimension"] == "品类"
        assert main_chart["interaction"]["suggested_question"] == "继续按品类展开"

        follow_up_response = client.post(
            f"/api/query-sessions/{session['id']}/follow-up-sessions",
            json={
                "question": "继续分析",
                "focus_dimension": "门店",
                "focus_value": "海淀店",
                "target_dimension": "品类",
                "inherit_time_range": True,
            },
        )
        assert follow_up_response.status_code == 200
        child_session = follow_up_response.json()
        assert child_session["structured_request"]["dimensions"] == ["品类"]
        assert child_session["follow_up_context"]["target_dimension"] == "品类"
        assert child_session["structured_request"]["filters"][0]["dimension_name"] == "门店"


def test_query_generation_drops_denied_sensitive_dimension() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, sensitive_customer_level_access="deny")
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天按客户等级看营收"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        step = session["sql_draft"]["steps"][0]
        assert "customer_level" not in step["sql"]
        assert any("敏感维度" in item for item in step["risk_summary"])
        assert step["risk_level"] == "medium"
        assert step["estimated_scan_level"] == "medium"
        assert step["target_fields"] == ["营收"]


def test_query_results_mask_sensitive_fields_for_non_admin() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, sensitive_customer_level_access="mask")
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "最近30天按客户等级看营收"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()
        step = session["sql_draft"]["steps"][0]
        assert step["sensitive_fields"] == ["客户等级"]
        assert step["risk_level"] == "high"
        assert step["estimated_scan_level"] == "medium"
        assert "客户等级" in step["target_fields"]

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert "客户等级" in dataset["masked_fields"]
        assert any("脱敏" in warning for warning in approved_session["execution_result"]["warnings"])
        first_value = dataset["rows"][0]["客户等级"]
        assert isinstance(first_value, str)
        assert first_value.endswith("-已脱敏")
        assert approved_session["chart_specs"][0]["interaction"]["drilldown"] is False

        admin_view_response = client.get(
            f"/api/query-sessions/{session['id']}/result",
            headers=ADMIN_HEADERS,
        )
        assert admin_view_response.status_code == 200
        admin_view = admin_view_response.json()
        admin_dataset = admin_view["execution_result"]["datasets"][0]
        assert admin_dataset["masked_fields"] == []
        assert admin_dataset["rows"][0]["客户等级"] in {"会员", "新客"}
        assert not any(warning.startswith("结果已按权限对字段脱敏") for warning in admin_view["execution_result"]["warnings"])
        assert admin_view["chart_specs"][0]["interaction"]["drilldown"] is False

        auditor_view_response = client.get(
            f"/api/query-sessions/{session['id']}/result",
            headers=AUDITOR_HEADERS,
        )
        assert auditor_view_response.status_code == 200
        auditor_view = auditor_view_response.json()
        auditor_dataset = auditor_view["execution_result"]["datasets"][0]
        assert "客户等级" in auditor_dataset["masked_fields"]
        assert auditor_view["chart_specs"][0]["interaction"]["drilldown"] is False
        chart_payload = json.dumps(auditor_view["chart_specs"], ensure_ascii=False)
        assert "会员-已脱敏" in chart_payload or "新客-已脱敏" in chart_payload


def test_query_session_websocket_streams_state_events() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        with client.websocket_connect(f"/api/query-sessions/{session['id']}/events") as websocket:
            snapshot = websocket.receive_json()
            assert snapshot["event_type"] == "snapshot"
            assert snapshot["payload"]["status"] == "approval_pending"
            assert snapshot["payload"]["understanding_trace"] == session["understanding_trace"]
            client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})

            received_types: list[str] = []
            for _ in range(8):
                event = websocket.receive_json()
                received_types.append(event["event_type"])
                if event["event_type"] == "state_transition" and event["payload"]["to_status"] == "executing":
                    break
            assert "state_transition" in received_types


def test_query_session_records_llm_stage_audit_events() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        create_actions = [event["action"] for event in session["audit_log"]]
        assert "llm_understanding_used" in create_actions

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        approve_actions = [event["action"] for event in approved_session["audit_log"]]
        assert "llm_insight_used" in approve_actions


def test_query_session_list_supports_keyword_status_and_datasource_filters() -> None:
    with TestClient(app) as client:
        primary_datasource = build_query_fixture(client)
        secondary_datasource = build_query_fixture(client)

        root_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": primary_datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert root_response.status_code == 200
        root_session = root_response.json()

        approve_response = client.post(f"/api/query-sessions/{root_session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200

        follow_up_response = client.post(
            f"/api/query-sessions/{root_session['id']}/follow-up-sessions",
            json={"question": "继续按品类展开", "inherit_time_range": True},
        )
        assert follow_up_response.status_code == 200
        follow_up_session = follow_up_response.json()
        assert follow_up_session["status"] == "approval_pending"

        secondary_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": secondary_datasource["id"], "question": "最近30天各门店毛利怎么样"},
        )
        assert secondary_response.status_code == 200
        secondary_session = secondary_response.json()

        keyword_list = client.get(f"/api/query-sessions?q=品类&datasource_id={primary_datasource['id']}")
        assert keyword_list.status_code == 200
        assert [item["id"] for item in keyword_list.json()] == [follow_up_session["id"]]

        status_list = client.get("/api/query-sessions?status=completed")
        assert status_list.status_code == 200
        assert root_session["id"] in {item["id"] for item in status_list.json()}
        assert follow_up_session["id"] not in {item["id"] for item in status_list.json()}

        datasource_list = client.get(f"/api/query-sessions?datasource_id={secondary_datasource['id']}")
        assert datasource_list.status_code == 200
        datasource_ids = {item["id"] for item in datasource_list.json()}
        assert secondary_session["id"] in datasource_ids
        assert root_session["id"] not in datasource_ids


def test_query_session_can_export_html_report() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/html")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/html")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert "InsightSQL 经营洞察报告" in export_response.text
        assert "上个月各门店营收和毛利对比如何" in export_response.text
        assert "运行性能与SLA" in export_response.text
        assert "诊断摘要" in export_response.text
        assert "可信观测证据" in export_response.text
        assert "证据类型分布" in export_response.text
        assert "Trace 事件" in export_response.text
        assert "语义上下文" in export_response.text
        assert "trusted_observability" not in export_response.text
        assert "完整完成 25s 目标" in export_response.text
        assert "交接与下一步" in export_response.text
        assert "可视化编排" in export_response.text
        assert "图表类型：combo_bar_line" in export_response.text
        assert "字段绑定：x=门店；bars=营收 / 毛利；lines=毛利率" in export_response.text
        assert "结构化洞察" in export_response.text


def test_query_session_can_export_comparison_storyboard_summary_in_html_report() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收环比变化怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/html")
        assert export_response.status_code == 200
        assert "可视化编排" in export_response.text
        assert "编排模板：对比分析视图" in export_response.text
        assert "变化排序" in export_response.text
        assert "总量拆解" in export_response.text
        assert "基线对比" in export_response.text


def test_query_session_can_export_contribution_storyboard_summary_in_html_report() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client, multi_level_drilldown=True)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收差异主要由哪些品类贡献"},
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/html")
        assert export_response.status_code == 200
        assert "可视化编排" in export_response.text
        assert "编排模板：贡献拆解视图" in export_response.text
        assert "贡献概览" in export_response.text
        assert "来源明细" in export_response.text
        assert "背景总览" in export_response.text


def test_query_session_can_export_pdf_report() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/pdf")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("application/pdf")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert export_response.content.startswith(b"%PDF")
        assert len(export_response.content) > 1024


def test_query_session_can_export_evidence_pack() -> None:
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

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "result_quality",
                "helpful": True,
                "rating": 4,
                "comment": "结果可信，可继续下钻。",
                "tags": ["accepted"],
                "ui_context": {"workspace": "feedback"},
            },
        )
        assert feedback_response.status_code == 200
        feedback_payload = feedback_response.json()
        assert feedback_payload["trace"]["provider_summary"]["understanding_provider"]
        assert "understanding_used_fallback" in feedback_payload["trace"]["provider_summary"]
        assert feedback_payload["trace"]["repair_summary"]["repair_attempt_count"] >= 0
        assert feedback_payload["trace"]["execution_summary"]["session_status"] == "completed"

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/evidence")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("application/json")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        payload = export_response.json()
        assert payload["session"]["id"] == session["id"]
        assert payload["summary"]["feedback_count"] == 1
        assert payload["summary"]["chart_count"] >= 1
        assert payload["summary"]["time_to_sql_draft_ms"] >= 0
        assert payload["summary"]["time_to_completion_ms"] >= 0
        assert payload["summary"]["execution_elapsed_ms"] >= 0
        assert payload["summary"]["result_quality_observed"] is True
        assert payload["summary"]["visualization_quality_observed"] is True
        assert "visualization_chart_explanation_coverage" in payload["summary"]
        assert "visualization_chart_result_mismatch_count" in payload["summary"]
        assert payload["summary"]["insight_quality_observed"] is True
        assert "insight_suggestion_actionability_coverage" in payload["summary"]
        result_quality_warning_codes = payload["summary"]["result_quality_warning_codes"]
        assert isinstance(result_quality_warning_codes, list)
        assert payload["summary"]["result_quality_warning_labels"] == [
            RESULT_QUALITY_WARNING_LABELS.get(code, code)
            for code in result_quality_warning_codes
        ]
        assert payload["trace_summary"]
        assert payload["trace_summary"]["audit_event_count"] >= 1
        trusted_distribution = payload["trace_summary"][
            "trusted_observability_evidence_type_distribution"
        ]
        assert trusted_distribution["trace_events"] == len(payload["session"]["trace_events"])
        assert trusted_distribution["semantic_context"] == 1
        assert payload["trace_summary"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ] == trusted_distribution
        assert len(payload["feedback_entries"]) == 1
        assert len(payload["next_actions"]) >= 1


def test_query_session_can_get_briefing() -> None:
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

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "visualization_preference",
                "helpful": True,
                "rating": 5,
                "comment": "图表切换后更适合汇报。",
                "tags": ["visual_override"],
                "ui_context": {"workspace": "canvas"},
            },
        )
        assert feedback_response.status_code == 200

        briefing_response = client.get(f"/api/query-sessions/{session['id']}/briefing")
        assert briefing_response.status_code == 200
        payload = briefing_response.json()
        assert payload["session_id"] == session["id"]
        assert payload["current_stage"] == "completed"
        assert payload["metrics"]["feedback_count"] == 1
        assert payload["metrics"]["end_to_end_elapsed_ms"] >= 0
        assert payload["metrics"]["time_to_sql_draft_ms"] >= 0
        assert payload["metrics"]["execution_elapsed_ms"] >= 0
        assert "top_repair_category" in payload["metrics"]
        assert "dominant_latency_stage" in payload["metrics"]
        assert "耗时" in payload["stage_summary"][0]["detail"] or "耗时" in payload["stage_summary"][1]["detail"]
        assert len(payload["stage_summary"]) >= 4
        assert len(payload["next_actions"]) >= 1
        assert isinstance(payload["recommended_follow_ups"], list)
        assert payload["memory_summary"]["tenant_id"] == "default"
        assert payload["memory_summary"]["session_id"] == session["id"]
        assert "营收" in payload["memory_summary"]["metrics"]
        assert payload["memory_summary"]["feedback_memory"]["feedback_count"] == 1
        assert payload["memory_summary"]["next_step_hints"]


def test_query_session_visualization_feedback_reorders_future_recommendation_summary() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        first_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert first_session_response.status_code == 200
        first_session = first_session_response.json()

        first_approve_response = client.post(f"/api/query-sessions/{first_session['id']}/approval-decisions", json={"approved": True})
        assert first_approve_response.status_code == 200
        completed_first_session = first_approve_response.json()
        first_chart = completed_first_session["chart_specs"][0]
        chart_key = f"{first_chart['dataset_step_id']}-{first_chart['title']}"

        feedback_response = client.post(
            f"/api/query-sessions/{completed_first_session['id']}/feedback",
            json={
                "feedback_type": "visualization_preference",
                "helpful": True,
                "rating": 5,
                "comment": "门店营收排序时改成柱状图更好讲述。",
                "tags": ["visual_override"],
                "ui_context": {
                    "page": "query_workbench",
                    "visualization_overrides": [{"chart_key": chart_key, "chart_type": "bar"}],
                },
            },
        )
        assert feedback_response.status_code == 200

        second_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert second_session_response.status_code == 200
        second_session = second_session_response.json()

        second_approve_response = client.post(f"/api/query-sessions/{second_session['id']}/approval-decisions", json={"approved": True})
        assert second_approve_response.status_code == 200
        completed_second_session = second_approve_response.json()
        recommendation = completed_second_session["chart_specs"][0]["recommendation"]

        assert completed_second_session["chart_specs"][0]["chart_type"] == "donut"
        assert recommendation["preference_summary"]["matched_signal_count"] >= 1
        assert any(
            item["chart_type"] == "bar"
            for item in recommendation["preference_summary"]["boosted_chart_types"]
        )
        assert "bar" in {
            item["chart_type"]
            for item in [recommendation["selected"], *recommendation["alternatives"]]
        }


def test_query_session_can_export_briefing_markdown() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/briefing.md")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/markdown")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert "# InsightSQL 查询会话简报" in export_response.text
        assert "## 阶段摘要" in export_response.text
        assert "## 性能概览" in export_response.text
        assert "## 诊断摘要" in export_response.text
        assert "完整完成 25s 目标" in export_response.text
        assert "## 下一步动作" in export_response.text


def test_query_session_direct_export_downloads_redact_raw_secrets() -> None:
    exports = _SecretExportUseCases()
    app.dependency_overrides[query_sessions_route.get_query_export_use_cases] = lambda: exports
    try:
        with TestClient(app) as client:
            export_paths = [
                f"/api/query-sessions/{exports.session.id}/export/html",
                f"/api/query-sessions/{exports.session.id}/export/evidence",
                f"/api/query-sessions/{exports.session.id}/export/handoff",
                f"/api/query-sessions/{exports.session.id}/export/briefing.md",
                f"/api/query-sessions/{exports.session.id}/export/handoff.md",
                f"/api/query-sessions/{exports.session.id}/export/share.md",
                f"/api/query-sessions/{exports.session.id}/export/archive-manifest",
            ]
            response_texts: list[str] = []
            for path in export_paths:
                response = client.get(path)
                assert response.status_code == 200
                response_texts.append(response.content.decode("utf-8", errors="ignore"))

        serialized_exports = "\n".join(response_texts)
        assert exports.raw_secret not in serialized_exports
        assert f"Bearer {exports.raw_secret}" not in serialized_exports
        assert "[redacted:query_archive_secret]" in serialized_exports
    finally:
        app.dependency_overrides.pop(query_sessions_route.get_query_export_use_cases, None)


def test_query_session_can_get_handoff() -> None:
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
        approved_session = approve_response.json()

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "result_quality",
                "helpful": True,
                "rating": 4,
                "comment": "结果可作为复盘依据。",
                "tags": ["accepted"],
                "ui_context": {"workspace": "canvas"},
            },
        )
        assert feedback_response.status_code == 200

        handoff_response = client.get(f"/api/query-sessions/{session['id']}/handoff")
        assert handoff_response.status_code == 200
        payload = handoff_response.json()
        assert payload["session_id"] == session["id"]
        assert payload["briefing"]["session_id"] == session["id"]
        assert payload["evidence_summary"]["feedback_count"] == 1
        assert payload["evidence_summary"]["end_to_end_elapsed_ms"] >= 0
        assert payload["evidence_summary"]["time_to_sql_draft_ms"] >= 0
        assert payload["evidence_summary"]["execution_elapsed_ms"] >= 0
        assert "top_repair_category" in payload["evidence_summary"]
        assert "dominant_latency_stage" in payload["evidence_summary"]
        assert "within_target_first_result" in payload["evidence_summary"]
        assert "within_target_completion" in payload["evidence_summary"]
        assert payload["evidence_summary"]["result_quality_observed"] is True
        assert "visualization_chart_explanation_coverage" in payload["evidence_summary"]
        assert "insight_suggestion_actionability_coverage" in payload["evidence_summary"]
        result_quality_warning_codes = payload["evidence_summary"]["result_quality_warning_codes"]
        assert isinstance(result_quality_warning_codes, list)
        assert payload["evidence_summary"]["result_quality_warning_labels"] == [
            RESULT_QUALITY_WARNING_LABELS.get(code, code)
            for code in result_quality_warning_codes
        ]
        trusted_distribution = payload["evidence_summary"][
            "trusted_observability_evidence_type_distribution"
        ]
        assert trusted_distribution["trace_events"] == len(approved_session["trace_events"])
        assert trusted_distribution["semantic_context"] == 1
        assert payload["evidence_summary"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ] == trusted_distribution
        assert len(payload["feedback_highlights"]) == 1
        assert len(payload["operational_highlights"]) >= 1
        assert len(payload["export_targets"]) >= 8
        assert any(item["key"] == "share_md" for item in payload["export_targets"])
        assert any(item["key"] == "archive_manifest" for item in payload["export_targets"])


def test_query_session_can_export_handoff_markdown() -> None:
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

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "result_quality",
                "helpful": True,
                "rating": 4,
                "comment": "适合继续交接给运营同学复盘。",
                "tags": ["handoff"],
                "ui_context": {"workspace": "canvas"},
            },
        )
        assert feedback_response.status_code == 200

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/handoff.md")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/markdown")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert "# InsightSQL 查询会话交接单" in export_response.text
        assert "## 性能概览" in export_response.text
        assert "## 诊断摘要" in export_response.text
        assert "## 可信观测证据" in export_response.text
        assert "证据类型分布" in export_response.text
        assert "Trace 事件" in export_response.text
        assert "语义上下文" in export_response.text
        assert "trusted_observability_evidence_type_distribution" not in export_response.text
        assert "## 运营高亮" in export_response.text
        assert "完整完成 25s 目标" in export_response.text
        assert "## 建议导出目标" in export_response.text
        assert "训练合并集、反馈混合包和就绪报告汇总" in export_response.text
        assert "combined" not in export_response.text
        assert "feedback mix" not in export_response.text
        assert "readiness" not in export_response.text


def test_query_session_can_export_share_markdown() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/share.md")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/markdown")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert "# InsightSQL 查询会话分享摘要" in export_response.text
        assert "## 可信观测证据" in export_response.text
        assert "证据类型分布" in export_response.text
        assert "Trace 事件" in export_response.text
        assert "语义上下文" in export_response.text
        assert "trusted_observability" not in export_response.text
        assert "## 分享落点" in export_response.text
        assert "## 可复制同步文案" in export_response.text
        assert "Markdown 分享摘要" in export_response.text


def test_query_session_can_export_handoff_json() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/handoff")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("application/json")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        payload = export_response.json()
        assert payload["session_id"] == session["id"]
        assert len(payload["export_targets"]) >= 8
        assert any(item["key"] == "share_md" for item in payload["export_targets"])
        assert any(item["key"] == "archive_manifest" for item in payload["export_targets"])


def test_query_session_can_export_archive_manifest_json() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/archive-manifest")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("application/json")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        payload = export_response.json()
        assert payload["session_id"] == session["id"]
        assert payload["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "business_sync" for item in payload["landing_paths"])
        assert any(item["key"] == "session_json" for item in payload["artifacts"])
        trusted_observability = payload["trusted_observability"]
        assert trusted_observability["evidence_type_distribution"]["trace_events"] > 0
        assert trusted_observability["evidence_type_distribution"]["semantic_context"] == 1
        assert trusted_observability["semantic_version"]


def test_query_session_can_export_archive_zip() -> None:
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

        export_response = client.get(f"/api/query-sessions/{session['id']}/export/archive.zip")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("application/zip")
        assert "attachment; filename=" in export_response.headers["content-disposition"]
        assert len(export_response.content) > 0
        session_id_short = session["id"][:8]
        with ZipFile(io.BytesIO(export_response.content)) as archive:
            names = set(archive.namelist())
            assert "README.md" in names
            assert f"insightsql-share-{session_id_short}.md" in names
            assert f"insightsql-report-{session_id_short}.html" in names
            assert f"insightsql-report-{session_id_short}.pdf" in names
            assert f"insightsql-archive-manifest-{session_id_short}.json" in names
            assert f"insightsql-briefing-{session_id_short}.json" in names
            readme_payload = archive.read("README.md").decode("utf-8")
            share_payload = archive.read(f"insightsql-share-{session_id_short}.md").decode("utf-8")
            html_payload = archive.read(f"insightsql-report-{session_id_short}.html").decode("utf-8")
            assert "推荐打开顺序" in readme_payload
            assert "## 可信观测证据" in readme_payload
            assert "证据类型分布" in readme_payload
            assert "Trace 事件" in readme_payload
            assert "语义上下文" in readme_payload
            assert "trusted_observability" not in readme_payload
            assert "## 分享落点" in share_payload
            assert "运行性能与SLA" in html_payload
            assert "诊断摘要" in html_payload


def test_query_session_can_create_approval_task() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["status"] == "approval_pending"

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-tasks",
            json={"approved": True},
        )
        assert approve_response.status_code == 200
        payload = approve_response.json()
        assert payload["session"]["status"] == "executing"
        task_id = payload["task"]["id"]

        final_task = None
        for _ in range(40):
            task_response = client.get(f"/api/tasks/{task_id}")
            assert task_response.status_code == 200
            final_task = task_response.json()
            if final_task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.05)
        assert final_task is not None
        assert final_task["status"] == "succeeded"
        assert final_task["result"]["status"] == "completed"

        session_result = client.get(f"/api/query-sessions/{session['id']}/result")
        assert session_result.status_code == 200
        completed_session = session_result.json()
        assert completed_session["status"] == "completed"
        assert completed_session["execution_result"]["status"] == "success"
