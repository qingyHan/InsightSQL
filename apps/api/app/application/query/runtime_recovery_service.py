from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.query.session_lifecycle import SessionLifecycleService
from app.application.result.session_result_dataset import SessionResultDatasetService
from app.core.request_context import RequestContext
from app.domain.query.background_task_errors import normalize_background_task_error_message
from app.models.db import BackgroundTaskModel, QuerySessionModel
from app.models.enums import (
    ApprovalStatus,
    AuditEntityType,
    BackgroundTaskStatus,
    BackgroundTaskType,
    ExecutionErrorType,
    QuerySessionStatus,
    UserRole,
)
from app.models.result_schemas import (
    ExecutionResult,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService


class QueryRuntimeRecoveryService:
    """Detects and reconciles stale async query failure drift."""

    def __init__(
        self,
        *,
        audit_service: AuditService,
        lifecycle_service: SessionLifecycleService,
        session_result_dataset_service: SessionResultDatasetService,
    ) -> None:
        self.audit_service = audit_service
        self.lifecycle_service = lifecycle_service
        self.session_result_dataset_service = session_result_dataset_service

    def collect_async_failure_state_drift(
        self,
        db: Session,
        *,
        session_ids: list[str] | None = None,
        tenant_id: str | None = None,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        allowed_session_ids = set(session_ids or [])
        candidate_statuses = {
            QuerySessionStatus.EXECUTING.value,
            QuerySessionStatus.POST_PROCESSING.value,
            QuerySessionStatus.VISUALIZING.value,
            QuerySessionStatus.INSIGHT_GENERATING.value,
        }
        failed_tasks = (
            db.query(BackgroundTaskModel)
            .filter(BackgroundTaskModel.task_type == BackgroundTaskType.QUERY_EXECUTION.value)
            .filter(BackgroundTaskModel.entity_type == AuditEntityType.QUERY_SESSION.value)
            .filter(BackgroundTaskModel.status == BackgroundTaskStatus.FAILED.value)
            .order_by(BackgroundTaskModel.finished_at.desc(), BackgroundTaskModel.created_at.desc())
            .all()
        )
        drift_items: list[dict[str, Any]] = []
        seen_session_ids: set[str] = set()
        for task in failed_tasks:
            session_id = task.entity_id
            if allowed_session_ids and session_id not in allowed_session_ids:
                continue
            if session_id in seen_session_ids:
                continue
            session = db.get(QuerySessionModel, session_id)
            if session is None:
                continue
            if tenant_id and session.tenant_id != tenant_id:
                continue
            if user_id and session.user_id != user_id:
                continue
            if session.status not in candidate_statuses:
                continue
            if session.approval_status != ApprovalStatus.APPROVED.value:
                continue
            execution_payload = session.execution_result_json or {}
            if isinstance(execution_payload, dict) and execution_payload.get("status") == "success":
                continue
            later_success_task = (
                db.query(BackgroundTaskModel)
                .filter(BackgroundTaskModel.task_type == BackgroundTaskType.QUERY_EXECUTION.value)
                .filter(BackgroundTaskModel.entity_type == AuditEntityType.QUERY_SESSION.value)
                .filter(BackgroundTaskModel.entity_id == session_id)
                .filter(BackgroundTaskModel.status == BackgroundTaskStatus.SUCCEEDED.value)
                .order_by(
                    BackgroundTaskModel.finished_at.desc(), BackgroundTaskModel.created_at.desc()
                )
                .first()
            )
            if later_success_task is not None:
                failed_finished_at = task.finished_at or task.updated_at or task.created_at
                success_finished_at = (
                    later_success_task.finished_at
                    or later_success_task.updated_at
                    or later_success_task.created_at
                )
                if success_finished_at >= failed_finished_at:
                    continue
            drift_items.append(
                {
                    "task_id": task.id,
                    "session_id": session.id,
                    "tenant_id": session.tenant_id,
                    "session_status": session.status,
                    "approval_status": session.approval_status,
                    "task_error_message": normalize_background_task_error_message(task),
                    "datasource_id": session.datasource_id,
                    "raw_question": session.raw_question,
                    "task_finished_at": task.finished_at,
                    "session_updated_at": session.updated_at,
                }
            )
            seen_session_ids.add(session_id)
        return drift_items

    def reconcile_async_failure_state_drift(
        self,
        db: Session,
        *,
        actor: RequestContext,
        session_ids: list[str] | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        drift_items = self.collect_async_failure_state_drift(
            db,
            session_ids=session_ids,
            tenant_id=actor.tenant_id,
            user_id=actor.user_id if actor.user_role == UserRole.BUSINESS_USER else None,
        )
        reconciled_items: list[dict[str, Any]] = []
        for item in drift_items:
            session = db.get(QuerySessionModel, item["session_id"])
            task = db.get(BackgroundTaskModel, item["task_id"])
            if session is None or task is None:
                continue
            error_message = (
                normalize_background_task_error_message(task)
                or "异步执行失败，但未记录明确错误详情。"
            )
            reconciled_items.append(
                {
                    **item,
                    "applied": not dry_run,
                    "reconciled_to_status": QuerySessionStatus.FAILED.value,
                    "reconciled_error_message": error_message,
                }
            )
            if dry_run:
                continue
            effective_actor = RequestContext(
                user_id=actor.user_id,
                user_role=actor.user_role,
                auth_mode=actor.auth_mode,
                tenant_id=session.tenant_id,
            )
            session.execution_result_json = (
                self.session_result_dataset_service.store_execution_result(
                    db,
                    session,
                    ExecutionResult(
                        status="error",
                        error_type=ExecutionErrorType.UNKNOWN,
                        message=f"后台异步任务失败后回收历史状态漂移：{error_message}",
                        failed_step_id=None,
                        failed_sql=None,
                        derived_metrics={},
                        warnings=["该会话由历史异步任务失败回收脚本回写为失败态。"],
                        datasets=[],
                        elapsed_ms=0,
                    ),
                    extra_payload={"background_task_id": task.id},
                )
            )
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.FAILED,
                effective_actor,
                module="reconciliation",
                note="后台异步任务失败后回收历史状态漂移",
            )
            self.audit_service.append_session_event(
                session,
                effective_actor,
                "async_failure_reconciled",
                {
                    "background_task_id": task.id,
                    "message": error_message,
                },
            )
            self.audit_service.record(
                db,
                effective_actor,
                "query_session.async_failure_reconciled",
                AuditEntityType.QUERY_SESSION,
                session.id,
                datasource_id=session.datasource_id,
                detail={
                    "background_task_id": task.id,
                    "message": error_message,
                },
            )
        if not dry_run and reconciled_items:
            db.commit()
        return {
            "dry_run": dry_run,
            "candidate_count": len(drift_items),
            "reconciled_count": len(reconciled_items),
            "items": reconciled_items,
        }
