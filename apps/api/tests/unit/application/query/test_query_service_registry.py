"""query application 服务注册与显式边界测试。

覆盖 QueryService 直接成员、registry 分拆服务暴露、审批 guard 拒绝路径和异步失败状态漂移回收。
不覆盖 route 层 HTTP 权限与响应序列化。
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.application.audit.service import AuditService
from app.application.query.service import QueryService
from app.application.query.session_lifecycle import SessionLifecycleService
from app.application.query.session_state_history import SessionStateHistoryService
from app.application.query_service_registry import build_query_service_registry
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import DomainError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.main import app
from app.models.db import BackgroundTaskModel, DatasourceModel, QuerySessionModel
from app.models.enums import (
    ApprovalStatus,
    AuditEntityType,
    BackgroundTaskStatus,
    BackgroundTaskType,
    DatasourceStatus,
    QuerySessionStatus,
    UserRole,
)
from tests.utils.client import TestClient


def test_query_service_limits_direct_members_to_facade_surface():
    service = QueryService()

    assert sorted(service.__dict__.keys()) == [
        "_support",
        "analysis_orchestrator",
        "command_service",
        "execution_orchestrator",
        "feedback_service",
        "runtime_recovery_service",
        "session_service",
    ]
    assert "__getattr__" not in type(service).__dict__


def test_query_service_registry_exposes_split_services_without_reaching_through_routes():
    registry = build_query_service_registry()

    assert registry.query_commands.command_service is registry.query_service.command_service
    assert registry.query_sessions.session_service is registry.query_service.session_service
    assert registry.query_feedback.feedback_service is registry.query_service.feedback_service
    assert registry.query_exports.read_use_cases is registry.query_sessions
    assert registry.query_session_service is registry.query_service.session_service
    assert registry.query_feedback_service is registry.query_service.feedback_service
    assert registry.query_runtime_recovery_service is registry.query_service.runtime_recovery_service
    assert registry.correction_repository_service is registry.query_service.correction_repository_service
    assert registry.session_projection_service is registry.query_service.projection_service
    assert registry.session_diagnostics_service is registry.query_service.diagnostics_service
    assert registry.session_repair_attempt_service is registry.query_service.repair_attempt_service
    assert registry.session_state_history_service is registry.query_service.state_history_service
    assert registry.llm_runtime_settings_holders


def test_runtime_recovery_service_reconciles_historical_async_failure_state_drift() -> None:
    registry = build_query_service_registry()
    tenant_id = f"runtime-recovery-tenant-{uuid4().hex}"
    datasource_id = f"runtime-recovery-ds-{uuid4().hex}"
    session_id = f"runtime-recovery-session-{uuid4().hex}"
    now = datetime.now(UTC)

    with TestClient(app):
        with SessionLocal() as db:
            datasource = DatasourceModel(
                id=datasource_id,
                tenant_id=tenant_id,
                name=f"runtime-recovery-ds-{uuid4().hex}",
                db_type="sqlite",
                database_name=":memory:",
                status=DatasourceStatus.ACTIVE.value,
                options_json={},
            )
            session = QuerySessionModel(
                id=session_id,
                tenant_id=tenant_id,
                user_id="demo-admin",
                user_role=UserRole.ADMIN.value,
                datasource_id=datasource_id,
                raw_question="上个月各门店营收和毛利对比如何",
                status=QuerySessionStatus.EXECUTING.value,
                approval_status=ApprovalStatus.APPROVED.value,
                execution_result_json={},
                state_history_json=[],
                audit_log_json=[],
            )
            task = BackgroundTaskModel(
                tenant_id=tenant_id,
                task_type=BackgroundTaskType.QUERY_EXECUTION.value,
                entity_type=AuditEntityType.QUERY_SESSION.value,
                entity_id=session_id,
                status=BackgroundTaskStatus.FAILED.value,
                submitted_by_user_id=session.user_id,
                submitted_by_role=session.user_role,
                payload_json={"session_id": session_id},
                result_json={},
                error_message="[RuntimeError] historical async failure",
                started_at=now,
                finished_at=now,
            )
            db.add_all([datasource, session, task])
            db.commit()

            actor = RequestContext(
                user_id="system-reconcile",
                user_role=UserRole.ADMIN,
                auth_mode="system_script",
                tenant_id=tenant_id,
            )
            preview = registry.query_runtime_recovery_service.reconcile_async_failure_state_drift(
                db,
                actor=actor,
                session_ids=[session_id],
                dry_run=True,
            )
            assert preview["candidate_count"] == 1
            assert preview["reconciled_count"] == 1
            assert preview["items"][0]["applied"] is False

            applied = registry.query_runtime_recovery_service.reconcile_async_failure_state_drift(
                db,
                actor=actor,
                session_ids=[session_id],
                dry_run=False,
            )
            assert applied["candidate_count"] == 1
            assert applied["reconciled_count"] == 1
            assert applied["items"][0]["applied"] is True

            reconciled_session = db.get(QuerySessionModel, session_id)
            assert reconciled_session is not None
            assert reconciled_session.status == QuerySessionStatus.FAILED.value
            assert reconciled_session.execution_result_json["status"] == "error"
            assert (
                "historical async failure"
                in reconciled_session.execution_result_json["message"]
            )
            assert any(
                event["module"] == "reconciliation" and event["to_status"] == "failed"
                for event in reconciled_session.state_history_json
            )
            assert any(
                event["action"] == "async_failure_reconciled"
                for event in reconciled_session.audit_log_json
            )


def test_query_commands_mark_async_execution_unhandled_failure_updates_session() -> None:
    registry = build_query_service_registry()
    tenant_id = f"async-failure-tenant-{uuid4().hex}"
    datasource_id = f"async-failure-ds-{uuid4().hex}"
    session_id = f"async-failure-session-{uuid4().hex}"
    actor = RequestContext(
        user_id="demo-admin",
        user_role=UserRole.ADMIN,
        tenant_id=tenant_id,
    )

    with TestClient(app):
        with SessionLocal() as db:
            db.add(
                DatasourceModel(
                    id=datasource_id,
                    tenant_id=tenant_id,
                    name=f"async-failure-ds-{uuid4().hex}",
                    db_type="sqlite",
                    database_name=":memory:",
                    status=DatasourceStatus.ACTIVE.value,
                    options_json={},
                )
            )
            db.add(
                QuerySessionModel(
                    id=session_id,
                    tenant_id=tenant_id,
                    user_id=actor.user_id,
                    user_role=actor.user_role.value,
                    datasource_id=datasource_id,
                    raw_question="上个月各门店营收和毛利对比如何",
                    status=QuerySessionStatus.EXECUTING.value,
                    approval_status=ApprovalStatus.APPROVED.value,
                    execution_result_json={"status": "running"},
                    state_history_json=[],
                    audit_log_json=[],
                )
            )
            db.commit()

            registry.query_commands.mark_async_execution_unhandled_failure(
                db,
                session_id,
                actor=actor,
                exc=RuntimeError("async execution boom"),
            )

            failed_session = db.get(QuerySessionModel, session_id)
            assert failed_session is not None
            assert failed_session.status == QuerySessionStatus.FAILED.value
            assert failed_session.execution_result_json["status"] == "error"
            assert (
                failed_session.execution_result_json["error_type"]
                == "UNKNOWN"
            )
            assert "async execution boom" in failed_session.execution_result_json["message"]
            assert any(
                event["module"] == "execution" and event["to_status"] == "failed"
                for event in failed_session.state_history_json
            )
            assert any(
                event["action"] == "execution_async_unhandled_failure"
                for event in failed_session.audit_log_json
            )


def test_query_services_scope_sessions_by_actor_tenant() -> None:
    query_service = QueryService()
    lifecycle_service = SessionLifecycleService(
        AuditService(),
        SessionStateHistoryService(get_settings()),
    )
    tenant_a = RequestContext(
        user_id="admin-a",
        user_role=UserRole.ADMIN,
        tenant_id="tenant-a",
    )
    tenant_b = RequestContext(
        user_id="admin-b",
        user_role=UserRole.ADMIN,
        tenant_id="tenant-b",
    )
    unique_suffix = uuid4().hex[:8]

    with TestClient(app):
        with SessionLocal() as db:
            datasource_a = DatasourceModel(
                tenant_id=tenant_a.tenant_id,
                name=f"tenant-a-query-datasource-{unique_suffix}",
                db_type="sqlite",
                database_name=":memory:",
                status=DatasourceStatus.ACTIVE.value,
                options_json={},
            )
            datasource_b = DatasourceModel(
                tenant_id=tenant_b.tenant_id,
                name=f"tenant-b-query-datasource-{unique_suffix}",
                db_type="sqlite",
                database_name=":memory:",
                status=DatasourceStatus.ACTIVE.value,
                options_json={},
            )
            db.add_all([datasource_a, datasource_b])
            db.flush()
            session_a = QuerySessionModel(
                tenant_id=tenant_a.tenant_id,
                user_id=tenant_a.user_id,
                user_role=tenant_a.user_role.value,
                datasource_id=datasource_a.id,
                raw_question="租户 A 问题",
                status=QuerySessionStatus.COMPLETED.value,
                approval_status=ApprovalStatus.APPROVED.value,
            )
            session_b = QuerySessionModel(
                tenant_id=tenant_b.tenant_id,
                user_id=tenant_b.user_id,
                user_role=tenant_b.user_role.value,
                datasource_id=datasource_b.id,
                raw_question="租户 B 问题",
                status=QuerySessionStatus.COMPLETED.value,
                approval_status=ApprovalStatus.APPROVED.value,
            )
            db.add_all([session_a, session_b])
            db.commit()

            try:
                scoped_sessions = query_service.list_sessions(db, tenant_a)
                scoped_session_ids = {item.id for item in scoped_sessions}
                assert session_a.id in scoped_session_ids
                assert session_b.id not in scoped_session_ids

                with pytest.raises(PermissionDeniedError):
                    lifecycle_service.get_session(db, session_b.id, actor=tenant_a)
            finally:
                db.query(QuerySessionModel).filter(
                    QuerySessionModel.id.in_([session_a.id, session_b.id])
                ).delete(synchronize_session=False)
                db.query(DatasourceModel).filter(
                    DatasourceModel.id.in_([datasource_a.id, datasource_b.id])
                ).delete(synchronize_session=False)
                db.commit()


def test_query_service_rejects_approval_when_hard_guard_exists():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "high_scan_without_time_range",
                        "severity": "high",
                        "message": "当前 logical_plan 缺少时间范围约束，可能触发高风险的大范围扫描。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "high_scan_without_time_range" in exc_info.value.message


def test_query_service_rejects_approval_when_multitable_scan_guard_exists():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "multi_table_scan_without_focus",
                        "severity": "high",
                        "message": "当前 logical_plan 同时涉及多张表，但缺少时间范围或过滤约束，扫描范围过宽。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "multi_table_scan_without_focus" in exc_info.value.message


def test_query_service_rejects_approval_when_raw_business_object_guard_exists():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "raw_business_object_for_metric_query",
                        "severity": "high",
                        "message": "当前业务指标查询仍落在原始对象 raw_sales_orders 上，应先回到理解/语义层重新生成业务化对象。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "raw_business_object_for_metric_query" in exc_info.value.message


def test_query_service_rejects_approval_when_denied_sensitive_field_guard_exists():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "denied_sensitive_field_access",
                        "severity": "high",
                        "message": "当前请求显式命中了禁止访问的敏感字段：客户等级。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "denied_sensitive_field_access" in exc_info.value.message


def test_query_service_rejects_approval_when_user_filter_conflicts_with_role_scope():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "user_filter_conflicts_with_role_scope",
                        "severity": "high",
                        "message": "当前用户显式过滤条件与角色范围过滤冲突：门店。建议先调整请求口径或更换授权范围后再重新生成草案。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "user_filter_conflicts_with_role_scope" in exc_info.value.message


def test_query_service_rejects_approval_when_role_scope_filter_is_unenforceable():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_filter_unenforceable",
                        "severity": "high",
                        "message": "当前角色范围过滤字段未能进入 grounding 保留范围：客户等级。继续执行可能导致权限约束无法稳定下沉到 SQL。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_filter_unenforceable" in exc_info.value.message


def test_query_service_rejects_approval_when_role_scope_policy_dimension_is_missing():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_policy_dimension_not_found",
                        "severity": "high",
                        "message": "当前角色范围策略引用了语义层不存在的维度：区域。继续执行会导致权限策略无法生效。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_policy_dimension_not_found" in exc_info.value.message


def test_query_service_rejects_approval_when_role_scope_join_path_is_unresolved():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_join_path_unresolved",
                        "severity": "high",
                        "message": "当前角色范围过滤依赖的关联路径未解析完成：区域。继续执行可能导致权限过滤无法稳定下沉到 SQL。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_join_path_unresolved" in exc_info.value.message


def test_query_service_rejects_approval_when_role_scope_table_coverage_has_gap():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_table_coverage_gap",
                        "severity": "high",
                        "message": "当前查询触达了角色范围无法稳定约束的表：finance_ledger。继续执行可能绕开现有权限过滤边界。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_table_coverage_gap" in exc_info.value.message


def test_query_service_rejects_approval_when_sql_target_table_exceeds_role_scope():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_sql_target_table_gap",
                        "severity": "high",
                        "message": "当前最终 SQL 实际触达了角色范围无法稳定约束的表：finance_ledger。这说明生成结果已经偏离规划阶段的权限边界。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_sql_target_table_gap" in exc_info.value.message


def test_query_service_rejects_approval_when_primary_target_table_drifts_outside_allowed_main_object():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_primary_target_table_drift",
                        "severity": "high",
                        "message": "当前最终 SQL 以 finance_ledger 作为主事实表/主对象，但角色范围下可解释的主落点仅有 sales_orders。这说明 compiler 或 repair 已把主分析对象漂移到其他表。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_primary_target_table_drift" in exc_info.value.message


def test_query_service_rejects_approval_when_followup_step_target_table_drifts():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_step_target_table_drift",
                        "severity": "high",
                        "message": "当前多步 SQL 中有步骤把主事实表/主对象漂移到了角色范围下不可解释的对象：comparison -> finance_ledger。当前 scope 下允许的主落点仅有 sales_orders。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_step_target_table_drift" in exc_info.value.message


def test_query_service_rejects_approval_when_derived_step_depends_on_drifted_source_step():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_derived_source_step_drift",
                        "severity": "high",
                        "message": "当前派生步骤依赖了主对象已漂移的 SQL source step：comparison_rollup_1 <- comparison。继续执行会把越界对象的结果继续传递到 compare/share_of_total 等非 SQL 步骤。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_derived_source_step_drift" in exc_info.value.message


def test_query_service_rejects_approval_when_role_scope_cannot_anchor_business_object():
    service = QueryService()
    session = SimpleNamespace(
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "role_scope_business_object_unreachable",
                        "severity": "high",
                        "message": "当前业务对象 finance_ledger 无法通过角色范围锚点稳定约束。继续执行可能绕开现有权限边界。",
                    }
                ]
            }
        }
    )

    with pytest.raises(DomainError) as exc_info:
        service._ensure_approval_guards_allow_execution(session)

    assert exc_info.value.status_code == 400
    assert "role_scope_business_object_unreachable" in exc_info.value.message
