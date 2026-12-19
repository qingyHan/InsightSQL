"""tasks application 后台任务取证测试。

覆盖异步审批后状态漂移失败的分类、任务中心取证摘要和后台任务幂等提交状态流转。
不覆盖线程池执行器调度细节。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.application.tasks.background_task_forensics_service import (
    background_task_forensics_service,
)
from app.application.tasks.background_task_service import BackgroundTaskService
from app.core.database import SessionLocal
from app.core.request_context import RequestContext
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from app.models.db import AuditLogModel, BackgroundTaskModel, DatasourceModel, QuerySessionModel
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


class _NoopExecutor:
    def submit(self, *_args, **_kwargs) -> None:  # type: ignore[no-untyped-def]
        return None


def test_background_task_service_reuses_idempotent_task_and_records_state_transitions() -> None:
    ensure_system_schema_integrity(force_create=True)
    service = BackgroundTaskService()
    service._executor = _NoopExecutor()  # type: ignore[assignment]
    actor = RequestContext(user_id="admin-user", user_role=UserRole.ADMIN)
    idempotency_key = f"unit:{uuid4().hex}"
    entity_id = f"session:{uuid4().hex}"
    created_task_id: str | None = None

    with SessionLocal() as db:
        first = service.submit(
            db,
            task_type=BackgroundTaskType.QUERY_EXECUTION,
            entity_type=AuditEntityType.QUERY_SESSION,
            entity_id=entity_id,
            actor=actor,
            payload={"source": "unit-test"},
            job=lambda task_id: {"task_id": task_id},
            idempotency_key=idempotency_key,
        )
        created_task_id = first.id

        second = service.submit(
            db,
            task_type=BackgroundTaskType.QUERY_EXECUTION,
            entity_type=AuditEntityType.QUERY_SESSION,
            entity_id=entity_id,
            actor=actor,
            payload={"source": "duplicate-submit"},
            job=lambda task_id: {"duplicate_task_id": task_id},
            idempotency_key=idempotency_key,
        )

        assert second.id == first.id
        assert second.status == BackgroundTaskStatus.PENDING
        assert second.payload["idempotency_key"] == idempotency_key
        assert second.payload["submitter_owner_id"] == service._owner_id
        assert [item["to"] for item in second.payload["state_transitions"]] == [
            BackgroundTaskStatus.PENDING.value
        ]

    service._run_task(created_task_id, lambda task_id: {"task_id": task_id})

    with SessionLocal() as db:
        task = db.get(BackgroundTaskModel, created_task_id)
        assert task is not None
        assert task.status == BackgroundTaskStatus.SUCCEEDED.value
        assert task.tenant_id == actor.tenant_id
        assert task.idempotency_key == idempotency_key
        assert task.owner_id == service._owner_id
        assert task.result_json["task_id"] == created_task_id
        assert task.result_json["owner_id"] == service._owner_id
        assert [item["to"] for item in task.payload_json["state_transitions"]] == [
            BackgroundTaskStatus.PENDING.value,
            BackgroundTaskStatus.RUNNING.value,
            BackgroundTaskStatus.SUCCEEDED.value,
        ]
        db.delete(task)
        db.commit()


def test_background_task_forensics_classifies_archived_async_failure_after_approval() -> None:
    task_id = "forensics-task-archived"
    session_id = "forensics-session-archived"
    datasource_id = "forensics-datasource-archived"
    now = datetime.now(UTC)

    with TestClient(app):
        with SessionLocal() as db:
            datasource = DatasourceModel(
                id=datasource_id,
                tenant_id="default",
                name=f"forensics-ds-{now.timestamp()}",
                db_type="sqlite",
                database_name=":memory:",
                status=DatasourceStatus.ACTIVE.value,
                options_json={},
            )
            session = QuerySessionModel(
                id=session_id,
                tenant_id="default",
                user_id="demo-admin",
                user_role="admin",
                datasource_id=datasource_id,
                raw_question="上个月哪个门店营收下滑最明显？",
                status=QuerySessionStatus.FAILED.value,
                approval_status=ApprovalStatus.APPROVED.value,
                execution_result_json={
                    "status": "error",
                    "error_type": "UNKNOWN",
                    "message": "后台异步任务失败后状态回收漂移：任务未记录错误详情，请结合会话与审计日志复盘。",
                },
                state_history_json=[],
                audit_log_json=[],
            )
            task = BackgroundTaskModel(
                id=task_id,
                tenant_id="default",
                task_type=BackgroundTaskType.QUERY_EXECUTION.value,
                entity_type=AuditEntityType.QUERY_SESSION.value,
                entity_id=session_id,
                status=BackgroundTaskStatus.FAILED.value,
                submitted_by_user_id="demo-admin",
                submitted_by_role="admin",
                payload_json={"session_id": session_id},
                result_json={},
                error_message="",
                started_at=now,
                finished_at=now,
            )
            logs = [
                AuditLogModel(
                    tenant_id="default",
                    actor_user_id="demo-admin",
                    actor_role="admin",
                    action="query_session.llm_understanding",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=session_id,
                    detail_json={
                        "backend": "local_hybrid_api",
                        "provider": "local",
                        "model": "xiyansql-qwencoder-7b-2504",
                        "used_fallback": False,
                        "route_score": 1,
                    },
                ),
                AuditLogModel(
                    tenant_id="default",
                    actor_user_id="demo-admin",
                    actor_role="admin",
                    action="query_session.sql_draft_ready",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=session_id,
                    detail_json={"step_count": 1},
                ),
                AuditLogModel(
                    tenant_id="default",
                    actor_user_id="demo-admin",
                    actor_role="admin",
                    action="query_session.approved",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=session_id,
                    detail_json={"comment": ""},
                ),
                AuditLogModel(
                    tenant_id="default",
                    actor_user_id="system-reconcile",
                    actor_role="admin",
                    action="query_session.async_failure_reconciled",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=session_id,
                    detail_json={"background_task_id": task_id},
                ),
            ]
            db.add(datasource)
            db.add(session)
            db.add(task)
            for log in logs:
                db.add(log)
            db.commit()

            payload = background_task_forensics_service.build_failed_query_execution_forensics(db, task_ids=[task_id])

    assert payload["summary"]["failed_query_task_count"] == 1
    assert payload["summary"]["missing_original_error_count"] == 1
    assert payload["summary"]["reconciled_session_count"] == 1
    item = payload["items"][0]
    assert item["failure_hypothesis"] == "archived_async_failure_after_approval_without_original_error"
    assert item["approved_before_failure"] is True
    assert item["sql_draft_ready_before_failure"] is True
    assert item["failed_immediately"] is True
    assert item["session_reconciled"] is True
    assert item["understanding_trace"]["provider"] == "local"
