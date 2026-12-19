from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy.orm import Session

from app.domain.query.background_task_errors import normalize_background_task_error_message
from app.models.db import AuditLogModel, BackgroundTaskModel, QuerySessionModel
from app.models.enums import AuditEntityType, BackgroundTaskStatus, BackgroundTaskType


class BackgroundTaskForensicsService:
    def build_failed_query_execution_forensics(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        task_ids: list[str] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        query = (
            db.query(BackgroundTaskModel)
            .filter(BackgroundTaskModel.task_type == BackgroundTaskType.QUERY_EXECUTION.value)
            .filter(BackgroundTaskModel.status == BackgroundTaskStatus.FAILED.value)
        )
        if tenant_id:
            query = query.filter(BackgroundTaskModel.tenant_id == tenant_id)
        if task_ids:
            query = query.filter(BackgroundTaskModel.id.in_(task_ids))

        task_models = (
            query.order_by(BackgroundTaskModel.created_at.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        session_ids = [
            task.entity_id
            for task in task_models
            if task.entity_type == AuditEntityType.QUERY_SESSION.value
        ]
        session_map = {
            session.id: session
            for session in db.query(QuerySessionModel)
            .filter(QuerySessionModel.id.in_(session_ids))
            .all()
        }

        audit_logs = (
            db.query(AuditLogModel)
            .filter(AuditLogModel.entity_type == AuditEntityType.QUERY_SESSION.value)
            .filter(AuditLogModel.entity_id.in_(session_ids))
            .order_by(AuditLogModel.created_at.asc())
            .all()
        )
        audit_map: dict[str, list[AuditLogModel]] = defaultdict(list)
        for log in audit_logs:
            audit_map[log.entity_id].append(log)

        items = [
            self._build_failed_query_task_item(
                task, session_map.get(task.entity_id), audit_map.get(task.entity_id, [])
            )
            for task in task_models
        ]
        hypothesis_counts = Counter(item["failure_hypothesis"] for item in items)
        submitted_role_counts = Counter(
            item["submitted_by_role"] for item in items if item.get("submitted_by_role")
        )

        return {
            "summary": {
                "failed_query_task_count": len(items),
                "missing_original_error_count": sum(
                    1 for item in items if item["missing_original_error_detail"]
                ),
                "reconciled_session_count": sum(1 for item in items if item["session_reconciled"]),
                "approved_before_failure_count": sum(
                    1 for item in items if item["approved_before_failure"]
                ),
                "sql_draft_ready_before_failure_count": sum(
                    1 for item in items if item["sql_draft_ready_before_failure"]
                ),
                "immediate_failure_count": sum(1 for item in items if item["failed_immediately"]),
                "manual_follow_up_count": sum(
                    1 for item in items if item["requires_manual_follow_up"]
                ),
                "hypothesis_counts": dict(hypothesis_counts),
                "submitted_by_role_counts": dict(submitted_role_counts),
            },
            "items": items,
        }

    def _build_failed_query_task_item(
        self,
        task: BackgroundTaskModel,
        session: QuerySessionModel | None,
        audit_logs: list[AuditLogModel],
    ) -> dict[str, Any]:
        normalized_error = normalize_background_task_error_message(task)
        task_result = task.result_json or {}
        session_result = session.execution_result_json if session else {}
        approved_before_failure = any(
            log.action == "query_session.approved" and log.created_at <= task.created_at
            for log in audit_logs
        )
        sql_draft_ready_before_failure = any(
            log.action == "query_session.sql_draft_ready" and log.created_at <= task.created_at
            for log in audit_logs
        )
        understanding_logged = any(
            log.action == "query_session.llm_understanding" for log in audit_logs
        )
        session_reconciled = any(
            log.action == "query_session.async_failure_reconciled" for log in audit_logs
        )
        elapsed_ms = self._task_elapsed_ms(task)
        failed_immediately = elapsed_ms is not None and elapsed_ms < 1000
        missing_original_error_detail = not str(task.error_message or "").strip()
        understanding_trace = self._extract_understanding_trace(audit_logs)
        failure_hypothesis, recommended_follow_up = self._classify_failure(
            missing_original_error_detail=missing_original_error_detail,
            session_reconciled=session_reconciled,
            approved_before_failure=approved_before_failure,
            sql_draft_ready_before_failure=sql_draft_ready_before_failure,
            failed_immediately=failed_immediately,
            session_result=session_result,
        )

        return {
            "task_id": task.id,
            "tenant_id": task.tenant_id,
            "session_id": task.entity_id,
            "submitted_by_user_id": task.submitted_by_user_id,
            "submitted_by_role": task.submitted_by_role,
            "task_created_at": task.created_at.isoformat() if task.created_at else None,
            "task_started_at": task.started_at.isoformat() if task.started_at else None,
            "task_finished_at": task.finished_at.isoformat() if task.finished_at else None,
            "task_elapsed_ms": self._task_elapsed_ms(task),
            "missing_original_error_detail": missing_original_error_detail,
            "normalized_error_message": normalized_error,
            "failure_hypothesis": failure_hypothesis,
            "recommended_follow_up": recommended_follow_up,
            "requires_manual_follow_up": missing_original_error_detail,
            "approved_before_failure": approved_before_failure,
            "sql_draft_ready_before_failure": sql_draft_ready_before_failure,
            "understanding_logged": understanding_logged,
            "failed_immediately": failed_immediately,
            "session_reconciled": session_reconciled,
            "session_status": session.status if session else None,
            "session_approval_status": session.approval_status if session else None,
            "session_question": session.raw_question if session else None,
            "session_current_error_type": session_result.get("error_type")
            if isinstance(session_result, dict)
            else None,
            "session_current_error_message": session_result.get("message")
            if isinstance(session_result, dict)
            else None,
            "understanding_trace": understanding_trace,
            "task_payload": task.payload_json or {},
            "task_result": task_result,
            "audit_action_sequence": [log.action for log in audit_logs],
        }

    def _classify_failure(
        self,
        *,
        missing_original_error_detail: bool,
        session_reconciled: bool,
        approved_before_failure: bool,
        sql_draft_ready_before_failure: bool,
        failed_immediately: bool,
        session_result: dict[str, Any],
    ) -> tuple[str, str]:
        message = str(session_result.get("message") or "")
        if (
            missing_original_error_detail
            and session_reconciled
            and approved_before_failure
            and sql_draft_ready_before_failure
            and failed_immediately
            and "状态" in message
            and "漂移" in message
        ):
            return (
                "archived_async_failure_after_approval_without_original_error",
                "归档为异步执行状态漂移失败；当前代码已补失败回写与状态回收，后续重点是保留复盘结论而不是继续重试该任务。",
            )
        if missing_original_error_detail and session_reconciled:
            return (
                "reconciled_async_failure_without_original_error",
                "该任务已被后续状态回收流程处理，但原始错误详情缺失，建议结合外部日志或审计补记录失败类型。",
            )
        if missing_original_error_detail:
            return (
                "failed_task_missing_original_error_detail",
                "当前任务缺少原始错误详情，建议优先补错误分类与运行审计，避免继续只留统一兜底文案。",
            )
        return (
            "failed_task_with_recorded_error_detail",
            "任务自身已经保留错误详情，建议按现有错误信息继续常规复盘。",
        )

    def _extract_understanding_trace(self, audit_logs: list[AuditLogModel]) -> dict[str, Any]:
        for log in reversed(audit_logs):
            if log.action != "query_session.llm_understanding":
                continue
            detail = log.detail_json or {}
            return {
                "backend": detail.get("backend"),
                "provider": detail.get("provider"),
                "model": detail.get("model"),
                "used_fallback": detail.get("used_fallback"),
                "route_score": detail.get("route_score"),
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
        return {}

    def _task_elapsed_ms(self, task: BackgroundTaskModel) -> int | None:
        if task.started_at is None or task.finished_at is None:
            return None
        return max(int((task.finished_at - task.started_at).total_seconds() * 1000), 0)


background_task_forensics_service = BackgroundTaskForensicsService()
