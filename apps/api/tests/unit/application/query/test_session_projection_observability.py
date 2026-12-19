"""query session projection observability contract tests.

覆盖可信问数闭环的 read-model 输出：SemanticContext、SafetyDecision 和统一 RepairAttempt。
不覆盖完整查询执行、WebSocket broker 或前端展示。
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from app.application.query.session_projection import SessionProjectionService
from app.domain.result.chart_service import ChartService
from app.domain.result.result_service import ResultService
from app.models.enums import ApprovalStatus, QuerySessionStatus
from app.models.semantic_schemas import (
    BusinessTermDefinition,
    RolePolicyDefinition,
    RoleScopeFilterDefinition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SensitiveFieldDefinition,
    TimeRuleDefinition,
)


class _ResultDatasetService:
    def load_execution_result_payload(self, db, session):  # type: ignore[no-untyped-def]
        return session.execution_result_json or None


class _StateHistoryService:
    def load_timeline(self, db, session):  # type: ignore[no-untyped-def]
        return session.state_history_json or []


class _RepairAttemptService:
    def load_attempts(self, db, session):  # type: ignore[no-untyped-def]
        return session.repair_attempts_json or []


class _AuditService:
    def load_session_events(self, db, session):  # type: ignore[no-untyped-def]
        return session.audit_log_json or []


def _projection() -> SessionProjectionService:
    return SessionProjectionService(
        ResultService(),
        ChartService(),
        _ResultDatasetService(),
        _StateHistoryService(),
        _RepairAttemptService(),
        _AuditService(),
    )


def _session() -> SimpleNamespace:
    now = datetime.now(UTC)
    return SimpleNamespace(
        id="session-1",
        parent_session_id=None,
        tenant_id="tenant-1",
        user_id="analyst-1",
        user_role="analyst",
        datasource_id="demo-datasource",
        raw_question="上月华东营收是多少",
        status=QuerySessionStatus.APPROVAL_PENDING.value,
        approval_status=ApprovalStatus.PENDING.value,
        understanding_summary="查询上月华东营收",
        understanding_trace=None,
        clarification_questions=[],
        clarification_answers={},
        structured_request_json={
            "source_question": "上月华东营收是多少",
            "metrics": ["营收"],
            "dimensions": ["区域"],
            "filters": [],
        },
        query_plan_json={},
        grounded_context_json={
            "semantic_version": "semantic:demo-datasource:3",
            "candidate_tables": [{"name": "orders"}],
            "schema_warnings": ["orders.legacy_region 不在当前 schema 快照中"],
            "grounding_evidence": {
                "summary": {"total_count": 2, "sensitive_field_count": 1},
                "evidence": [
                    {"scope": "metric", "name": "营收", "status": "matched"},
                    {"scope": "dimension", "name": "区域", "status": "matched"},
                ],
            },
            "role_scope_trace": [
                {
                    "role": "analyst",
                    "applied_filters": [{"field": "region", "operator": "eq", "value": "华东"}],
                }
            ],
        },
        sql_draft_json=None,
        execution_result_json=None,
        chart_specs_json=[],
        insight_report_json=None,
        follow_up_context_json={},
        repair_attempts_json=[
            {
                "attempt_no": 1,
                "strategy": "将 legacy_region 替换为 region",
                "status": "succeeded",
                "trigger": "runtime",
                "categories": ["schema_reference"],
                "failed_sql": "SELECT legacy_region, SUM(amount) FROM orders",
                "draft": {"steps": [{"sql": "SELECT region, SUM(amount) FROM orders"}]},
                "repair_taxonomy": {
                    "failure": {"family": "schema_reference"},
                    "repair": {"categories": ["schema_reference"]},
                },
            }
        ],
        state_history_json=[],
        audit_log_json=[
            {
                "action": "sql_safety_decision",
                "payload": {
                    "decision": "block",
                    "reason": "查询命中敏感字段 customer_phone",
                    "policy": "sensitive_field",
                    "visible_to_user": True,
                    "risk_level": "high",
                },
            }
        ],
        version=1,
        created_at=now,
        updated_at=now,
    )


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                display_name="营收",
                expression="SUM(amount)",
                source_table="orders",
                synonyms=["收入"],
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="区域",
                display_name="区域",
                source_table="orders",
                column="region",
            )
        ],
        business_terms=[
            BusinessTermDefinition(term="收入", target_type="metric", target_name="营收")
        ],
        time_rules=[TimeRuleDefinition(phrase="上月", mode="relative_month", value=-1)],
        sensitive_fields=[
            SensitiveFieldDefinition(table="orders", field="customer_phone", access="deny")
        ],
        role_policies=[
            RolePolicyDefinition(
                role="analyst",
                filters=[
                    RoleScopeFilterDefinition(dimension_name="区域", operator="=", value="华东")
                ],
            )
        ],
    )


def test_session_projection_exposes_trusted_query_observability_contract() -> None:
    serialized = _projection().serialize(_session(), semantic=_semantic())
    payload = serialized.model_dump(mode="json")

    assert payload["semantic_context"]["semantic_version"] == "semantic:demo-datasource:3"
    assert payload["semantic_context"]["semantic_revision"] == {
        "semantic_version": "semantic:demo-datasource:3",
        "datasource_id": "demo-datasource",
        "revision_number": 3,
        "is_versioned": True,
    }
    assert payload["semantic_context"]["governance_signals"] == [
        {
            "type": "schema_warning",
            "severity": "medium",
            "message": "orders.legacy_region 不在当前 schema 快照中",
            "action": "review_semantic_model",
        }
    ]
    assert payload["semantic_context"]["matched_metrics"][0]["name"] == "营收"
    assert payload["semantic_context"]["matched_metrics"][0]["permission_constraints"] == {
        "sensitive_fields": [
            {"table": "orders", "field": "customer_phone", "access": "deny"}
        ],
        "role_policies": [
            {
                "role": "analyst",
                "filters": [{"dimension_name": "区域", "operator": "=", "value": "华东"}],
            }
        ],
    }
    assert payload["semantic_context"]["matched_dimensions"][0]["name"] == "区域"
    assert payload["semantic_context"]["matched_terms"] == [
        {"term": "收入", "target_type": "metric", "target_name": "营收"}
    ]
    assert payload["semantic_context"]["time_rules"] == [
        {"phrase": "上月", "mode": "relative_month", "value": -1}
    ]
    assert payload["semantic_context"]["sensitive_fields"] == [
        {"table": "orders", "field": "customer_phone", "access": "deny"}
    ]
    assert payload["semantic_context"]["role_policies"][0]["role"] == "analyst"
    assert payload["semantic_context"]["schema_warnings"] == [
        "orders.legacy_region 不在当前 schema 快照中"
    ]

    assert payload["safety_decisions"] == [
        {
            "decision": "block",
            "reason": "查询命中敏感字段 customer_phone",
            "policy": "sensitive_field",
            "visible_to_user": True,
            "risk_level": "high",
        }
    ]
    assert payload["repair_attempts"][0]["category"] == "schema_reference"
    assert payload["repair_attempts"][0]["before_sql"] == (
        "SELECT legacy_region, SUM(amount) FROM orders"
    )
    assert payload["repair_attempts"][0]["after_sql"] == "SELECT region, SUM(amount) FROM orders"
    assert payload["repair_attempts"][0]["success"] is True
    assert payload["repair_attempts"][0]["error_source"] == "schema_reference"


def test_repair_attempt_normalization_preserves_dynamic_string_values() -> None:
    normalized = _projection().normalize_repair_attempt(
        {
            "category": "semantic_mismatch",
            "error_source": "compiler",
            "before_sql": "SELECT old_column FROM orders",
            "after_sql": "SELECT current_column FROM orders",
            "status": "succeeded",
        }
    )

    assert normalized["category"] == "semantic_mismatch"
    assert normalized["error_source"] == "compiler"
    assert normalized["before_sql"] == "SELECT old_column FROM orders"
    assert normalized["after_sql"] == "SELECT current_column FROM orders"
