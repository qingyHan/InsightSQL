"""system-runtime application 审批队列巡检测试。

覆盖语义错配、重复、stale clarify 和 review rows summary 复用。
不覆盖系统运行态导出 API。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.application.system_runtime.approval_queue_review import approval_queue_review_service
from app.core.database import SessionLocal
from app.main import app
from app.models.db import DatasourceModel, QuerySessionModel
from app.models.enums import ApprovalStatus, DatasourceStatus, QuerySessionStatus
from tests.utils.client import TestClient


def test_approval_queue_review_service_flags_semantic_mismatch_duplicates_and_stale_clarify() -> None:
    now = datetime.now(UTC)
    tenant_id = f"approval-review-tenant-{int(now.timestamp())}"
    datasource_id = f"approval-review-ds-{int(now.timestamp())}"
    first_session_id = "approval-review-session-1"
    second_session_id = "approval-review-session-2"
    clarify_session_id = "approval-review-session-clarify"

    with TestClient(app):
        with SessionLocal() as db:
            datasource = DatasourceModel(
                id=datasource_id,
                tenant_id=tenant_id,
                name=f"approval-review-ds-{now.timestamp()}",
                db_type="sqlite",
                database_name=":memory:",
                status=DatasourceStatus.ACTIVE.value,
                options_json={},
            )
            first_session = QuerySessionModel(
                id=first_session_id,
                tenant_id=tenant_id,
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource_id,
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
            second_session = QuerySessionModel(
                id=second_session_id,
                tenant_id=tenant_id,
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource_id,
                raw_question="最近7天的总销售额是多少？",
                status=QuerySessionStatus.APPROVAL_PENDING.value,
                approval_status=ApprovalStatus.PENDING.value,
                understanding_summary="我理解您想分析 raw_order_line，核心指标是 记录数。",
                structured_request_json=first_session.structured_request_json,
                sql_draft_json=first_session.sql_draft_json,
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
                tenant_id=tenant_id,
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource_id,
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
            db.add(datasource)
            db.add(first_session)
            db.add(second_session)
            db.add(clarify_session)
            db.commit()

            summary_payload = approval_queue_review_service.build_summary(db, tenant_id=tenant_id)
            payload = approval_queue_review_service.build_review(db, tenant_id=tenant_id)

    summary = payload["summary"]
    assert summary_payload == summary
    assert summary["approval_pending_session_count"] == 2
    assert summary["clarify_pending_session_count"] == 1
    assert summary["approval_duplicate_question_cluster_count"] == 1
    assert summary["approval_duplicate_session_count"] == 2
    assert summary["approval_semantic_misaligned_session_count"] == 2
    assert summary["approval_recommended_reject_session_count"] == 2
    assert summary["clarify_stale_session_count"] == 1

    items = {item["session_id"]: item for item in payload["items"]}
    assert items[first_session_id]["semantic_misaligned"] is True
    assert items[first_session_id]["recommended_action"] == "reject_and_regenerate"
    assert items[second_session_id]["duplicate_cluster_size"] == 2
    assert items[clarify_session_id]["clarify_stale"] is True
    assert items[clarify_session_id]["recommended_action"] == "resolve_required_clarification"


def test_approval_queue_review_reuses_review_rows_for_summary(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    now = datetime.now(UTC)
    tenant_id = f"approval-review-row-reuse-{int(now.timestamp())}"
    datasource_id = f"approval-review-row-reuse-ds-{int(now.timestamp())}"

    with TestClient(app):
        with SessionLocal() as db:
            db.add(
                DatasourceModel(
                    id=datasource_id,
                    tenant_id=tenant_id,
                    name=f"approval-review-row-reuse-ds-{now.timestamp()}",
                    db_type="sqlite",
                    database_name=":memory:",
                    status=DatasourceStatus.ACTIVE.value,
                    options_json={},
                )
            )
            db.add(
                QuerySessionModel(
                    id="approval-review-row-reuse-session",
                    tenant_id=tenant_id,
                    user_id="demo-admin",
                    user_role="admin",
                    datasource_id=datasource_id,
                    raw_question="最近7天的总销售额是多少？",
                    status=QuerySessionStatus.APPROVAL_PENDING.value,
                    approval_status=ApprovalStatus.PENDING.value,
                    structured_request_json={
                        "business_object": "sales_orders",
                        "metrics": ["营收"],
                        "time_range": {"start": "2026-03-19", "end": "2026-03-27"},
                    },
                    sql_draft_json={
                        "approval_required": True,
                        "steps": [
                            {
                                "step_id": "main",
                                "sql": "SELECT 1",
                                "rationale": "测试审批队列行复用",
                                "execution_mode": "sql",
                                "target_tables": ["sales_orders"],
                                "target_fields": ["revenue"],
                                "risk_level": "low",
                                "estimated_scan_level": "low",
                                "sensitive_fields": [],
                                "runtime_bindings": [],
                                "risk_summary": [],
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
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()

            def _fail_if_summary_rows_are_queried(*_args, **_kwargs):  # type: ignore[no-untyped-def]
                raise AssertionError("build_review should reuse loaded review rows for summary")

            monkeypatch.setattr(approval_queue_review_service, "_build_summary_rows", _fail_if_summary_rows_are_queried)

            payload = approval_queue_review_service.build_review(db, tenant_id=tenant_id)

    assert payload["summary"]["approval_pending_session_count"] == 1
    assert len(payload["items"]) == 1
