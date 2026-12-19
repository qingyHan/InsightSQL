"""查询反馈 trace 单元测试。

覆盖运行反馈导出和 evaluation dashboard 依赖的可信观测 trace 摘要契约。
"""

from __future__ import annotations

from app.application.query.feedback_service import QueryFeedbackService
from app.models.db import QuerySessionModel
from app.models.observability_schemas import SemanticContextRead


def test_trusted_observability_summary_uses_projected_semantic_context_version() -> None:
    service = QueryFeedbackService.__new__(QueryFeedbackService)
    session = QuerySessionModel(
        id="session-1",
        tenant_id="default",
        user_id="demo-admin",
        user_role="admin",
        datasource_id="demo-ds",
        raw_question="最近7天各门店营收怎么样",
        status="completed",
        approval_status="approved",
        grounded_context_json={},
    )

    summary = service._build_trusted_observability_summary(
        session=session,
        trace_events=[],
        semantic_context={
            "semantic_version": "semantic:demo-ds:7",
            "matched_metrics": [{"name": "营收"}, {"name": "客单价"}],
            "matched_dimensions": [{"name": "门店"}],
            "matched_terms": [{"term": "销售额"}],
            "time_rules": [{"phrase": "最近7天", "mode": "recent_days", "value": 7}],
            "sensitive_fields": [{"table": "orders", "field": "customer_phone"}],
            "role_policies": [{"role": "analyst"}],
            "schema_warnings": ["orders.legacy_store_id 不在当前 schema 快照中"],
        },
        safety_decisions=[],
        repair_attempts=[],
    )

    assert summary["semantic_version"] == "semantic:demo-ds:7"
    assert summary["semantic_matched_metric_count"] == 2
    assert summary["semantic_matched_dimension_count"] == 1
    assert summary["semantic_matched_term_count"] == 1
    assert summary["semantic_time_rule_count"] == 1
    assert summary["semantic_sensitive_field_count"] == 1
    assert summary["semantic_role_policy_count"] == 1
    assert summary["semantic_schema_warning_count"] == 1


def test_trusted_observability_summary_counts_semantic_context_model() -> None:
    service = QueryFeedbackService.__new__(QueryFeedbackService)
    session = QuerySessionModel(
        id="session-2",
        tenant_id="default",
        user_id="demo-admin",
        user_role="admin",
        datasource_id="demo-ds",
        raw_question="最近7天各门店营收怎么样",
        status="completed",
        approval_status="approved",
        grounded_context_json={},
    )

    summary = service._build_trusted_observability_summary(
        session=session,
        trace_events=[],
        semantic_context=SemanticContextRead(
            semantic_version="semantic:demo-ds:8",
            matched_metrics=[{"name": "营收"}],
            matched_dimensions=[{"name": "门店"}],
            schema_warnings=["orders.legacy_store_id 不在当前 schema 快照中"],
        ),
        safety_decisions=[],
        repair_attempts=[],
    )

    assert summary["semantic_version"] == "semantic:demo-ds:8"
    assert summary["semantic_matched_metric_count"] == 1
    assert summary["semantic_matched_dimension_count"] == 1
    assert summary["semantic_schema_warning_count"] == 1


def test_trusted_observability_summary_counts_sql_generation_provenance() -> None:
    service = QueryFeedbackService.__new__(QueryFeedbackService)
    session = QuerySessionModel(
        id="session-3",
        tenant_id="default",
        user_id="demo-admin",
        user_role="admin",
        datasource_id="demo-ds",
        raw_question="最近7天各门店营收怎么样",
        status="completed",
        approval_status="approved",
        grounded_context_json={},
        sql_draft_json={
            "approval_required": True,
            "steps": [
                {
                    "step_id": "main",
                    "sql": "SELECT store_name, SUM(amount) AS revenue FROM sales_orders GROUP BY store_name",
                    "rationale": "按门店聚合营收",
                    "derived_spec": {
                        "generation_provenance": {
                            "source": "logical_plan_compiler",
                            "owner": "multi_source_sql_compiler",
                            "compiler_mode": "multi_source_metric_cte",
                            "dialect": "sqlite",
                        }
                    },
                },
                {
                    "step_id": "detail",
                    "sql": "SELECT * FROM sales_orders",
                    "rationale": "查看明细",
                    "derived_spec": {},
                },
            ],
        },
    )

    summary = service._build_trusted_observability_summary(
        session=session,
        trace_events=[],
        semantic_context={},
        safety_decisions=[],
        repair_attempts=[],
    )

    assert summary["evidence_type_distribution"]["sql_generation_provenance"] == 1


def test_trusted_observability_summary_tracks_missing_evidence_distribution() -> None:
    service = QueryFeedbackService.__new__(QueryFeedbackService)
    session = QuerySessionModel(
        id="session-4",
        tenant_id="default",
        user_id="demo-admin",
        user_role="admin",
        datasource_id="demo-ds",
        raw_question="最近7天各门店营收怎么样",
        status="completed",
        approval_status="approved",
        grounded_context_json={},
        sql_draft_json={"approval_required": True, "steps": []},
    )

    summary = service._build_trusted_observability_summary(
        session=session,
        trace_events=[
            {
                "trace_id": "trace-understanding",
                "stage": "understanding",
                "status": "succeeded",
            }
        ],
        semantic_context={},
        safety_decisions=[],
        repair_attempts=[],
    )

    assert summary["evidence_type_distribution"] == {"trace_events": 1}
    assert summary["missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 1,
    }
    assert "repair_attempts" not in summary["missing_evidence_distribution"]


def test_trusted_observability_summary_extracts_failed_trace_event_samples() -> None:
    service = QueryFeedbackService.__new__(QueryFeedbackService)
    session = QuerySessionModel(
        id="session-5",
        tenant_id="default",
        user_id="demo-admin",
        user_role="admin",
        datasource_id="demo-ds",
        raw_question="最近7天各门店营收怎么样",
        status="completed",
        approval_status="approved",
        grounded_context_json={},
    )

    summary = service._build_trusted_observability_summary(
        session=session,
        trace_events=[
            {
                "trace_id": "trace-grounding",
                "stage": "grounding",
                "status": "succeeded",
                "risk_flags": [{"code": "schema_drift"}],
            },
            {
                "trace_id": "trace-execution",
                "stage": "execution",
                "status": "failed",
                "message": "SQL execution failed",
                "error_type": "SQLITE_ERROR",
                "risk_flags": [{"code": "runtime_binding_drift"}],
            },
        ],
        semantic_context={},
        safety_decisions=[],
        repair_attempts=[],
    )

    assert summary["trace_failed_stage_count"] == 1
    assert summary["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert summary["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-execution",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]
