from __future__ import annotations

import socket
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.database import session_scope
from app.core.request_context import RequestContext
from app.domain.query.background_task_errors import normalize_background_task_error_message
from app.models.db import BackgroundTaskModel
from app.models.enums import AuditEntityType, BackgroundTaskStatus, BackgroundTaskType
from app.models.task_schemas import (
    BackgroundTaskRead,
)

TaskCallable = Callable[[str], dict[str, Any] | None]


class BackgroundTaskService:
    def __init__(self) -> None:
        self._executor: ThreadPoolExecutor | None = None
        self._lock = Lock()  # 保护线程池懒初始化，避免并发创建多个实例
        self._owner_id = f"{socket.gethostname()}-{uuid4().hex[:8]}"

    def _ensure_executor(self) -> ThreadPoolExecutor:
        """使用 double-checked locking 防止并发创建多个线程池实例。

        与 ``query_event_service.py`` 的 Redis 懒初始化结构一致：快路径不加锁，
        慢路径加锁后再检测一次避免重复初始化。
        """
        # 快速路径：无需加锁（已初始化）
        if self._executor is not None:
            return self._executor
        # 慢速路径：首次初始化，加锁防并发
        with self._lock:
            # 二次检查：可能另一线程已完成初始化
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=4, thread_name_prefix="insightsql-task"
                )
            return self._executor

    def submit(
        self,
        db: Session,
        *,
        task_type: BackgroundTaskType,
        entity_type: AuditEntityType,
        entity_id: str,
        actor: RequestContext,
        payload: dict[str, Any],
        job: TaskCallable,
        idempotency_key: str | None = None,
    ) -> BackgroundTaskRead:
        effective_idempotency_key = idempotency_key or str(payload.get("idempotency_key") or "")
        if effective_idempotency_key:
            existing_task = self._find_active_idempotent_task(
                db,
                task_type=task_type,
                entity_type=entity_type,
                entity_id=entity_id,
                tenant_id=actor.tenant_id,
                idempotency_key=effective_idempotency_key,
            )
            if existing_task is not None:
                return self._serialize(existing_task)
        submitted_at = datetime.now(UTC).isoformat()
        task = BackgroundTaskModel(
            tenant_id=actor.tenant_id,
            task_type=task_type.value,
            entity_type=entity_type.value,
            entity_id=entity_id,
            status=BackgroundTaskStatus.PENDING.value,
            idempotency_key=effective_idempotency_key or None,
            owner_id=self._owner_id,
            submitted_by_user_id=actor.user_id,
            submitted_by_role=actor.user_role.value,
            payload_json={
                **payload,
                "idempotency_key": effective_idempotency_key or None,
                "submitted_at": submitted_at,
                "submitter_owner_id": self._owner_id,
                "state_transitions": [
                    {
                        "from": None,
                        "to": BackgroundTaskStatus.PENDING.value,
                        "at": submitted_at,
                        "owner_id": self._owner_id,
                    }
                ],
            },
            result_json={},
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        self._ensure_executor().submit(self._run_task, task.id, job)
        return self._serialize(task)

    def get(
        self, db: Session, task_id: str, *, actor: RequestContext | None = None
    ) -> BackgroundTaskRead:
        task = db.get(BackgroundTaskModel, task_id)
        if not task:
            raise LookupError("后台任务不存在")
        self._ensure_task_access(task, actor)
        return self._serialize(task)

    def list(
        self,
        db: Session,
        *,
        actor: RequestContext | None = None,
        status: str | None = None,
        task_type: str | None = None,
        submitted_by_role: str | None = None,
        limit: int = 100,
    ) -> list[BackgroundTaskRead]:
        query = db.query(BackgroundTaskModel)
        if actor is not None:
            query = query.filter(BackgroundTaskModel.tenant_id == actor.tenant_id)
        if actor is not None and actor.user_role.value == "business_user":
            query = query.filter(BackgroundTaskModel.submitted_by_user_id == actor.user_id)
        if status:
            query = query.filter(BackgroundTaskModel.status == status)
        if task_type:
            query = query.filter(BackgroundTaskModel.task_type == task_type)
        if submitted_by_role:
            query = query.filter(BackgroundTaskModel.submitted_by_role == submitted_by_role)
        records = (
            query.order_by(BackgroundTaskModel.created_at.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        return [self._serialize(item) for item in records]

    def shutdown(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=False)
            self._executor = None

    def _run_task(self, task_id: str, job: TaskCallable) -> None:
        with session_scope() as db:
            try:
                task = db.get(BackgroundTaskModel, task_id)
                if not task:
                    return
                if task.status != BackgroundTaskStatus.PENDING.value:
                    return
                task.payload_json = self._append_state_transition(
                    task.payload_json or {},
                    from_status=task.status,
                    to_status=BackgroundTaskStatus.RUNNING.value,
                )
                task.status = BackgroundTaskStatus.RUNNING.value
                task.started_at = datetime.now(UTC)
                db.commit()

                result = job(task_id) or {}

                task = db.get(BackgroundTaskModel, task_id)
                if not task:
                    return
                task.payload_json = self._append_state_transition(
                    task.payload_json or {},
                    from_status=task.status,
                    to_status=BackgroundTaskStatus.SUCCEEDED.value,
                )
                task.status = BackgroundTaskStatus.SUCCEEDED.value
                task.result_json = {
                    **result,
                    "owner_id": self._owner_id,
                    "finished_at": datetime.now(UTC).isoformat(),
                }
                task.error_message = None
                task.finished_at = datetime.now(UTC)
                db.commit()
            except Exception as exc:  # noqa: BLE001
                import logging
                import traceback as tb

                logging.getLogger(__name__).error(
                    "Background task %s failed: %s\n%s",
                    task_id,
                    repr(exc),
                    tb.format_exc(),
                )
                task = db.get(BackgroundTaskModel, task_id)
                if task:
                    task.payload_json = self._append_state_transition(
                        task.payload_json or {},
                        from_status=task.status,
                        to_status=BackgroundTaskStatus.FAILED.value,
                    )
                    task.status = BackgroundTaskStatus.FAILED.value
                    # str(exc) 为空时（如 bare Exception()）fallback 到 repr(exc)
                    error_text = str(exc).strip() or repr(exc)
                    task.error_message = f"[{type(exc).__name__}] {error_text}"
                    task.finished_at = datetime.now(UTC)
                    db.commit()

    def _serialize(self, task: BackgroundTaskModel) -> BackgroundTaskRead:
        return BackgroundTaskRead(
            id=task.id,
            tenant_id=task.tenant_id,
            task_type=BackgroundTaskType(task.task_type),
            entity_type=AuditEntityType(task.entity_type),
            entity_id=task.entity_id,
            status=BackgroundTaskStatus(task.status),
            submitted_by_user_id=task.submitted_by_user_id,
            submitted_by_role=task.submitted_by_role,
            payload=task.payload_json or {},
            result=task.result_json or {},
            error_message=normalize_background_task_error_message(task),
            started_at=task.started_at,
            finished_at=task.finished_at,
            created_at=task.created_at,
            updated_at=task.updated_at,
        )

    def _find_active_idempotent_task(
        self,
        db: Session,
        *,
        task_type: BackgroundTaskType,
        entity_type: AuditEntityType,
        entity_id: str,
        tenant_id: str,
        idempotency_key: str,
    ) -> BackgroundTaskModel | None:
        candidates = (
            db.query(BackgroundTaskModel)
            .filter(BackgroundTaskModel.tenant_id == tenant_id)
            .filter(BackgroundTaskModel.task_type == task_type.value)
            .filter(BackgroundTaskModel.entity_type == entity_type.value)
            .filter(BackgroundTaskModel.entity_id == entity_id)
            .filter(BackgroundTaskModel.idempotency_key == idempotency_key)
            .filter(
                BackgroundTaskModel.status.in_(
                    [BackgroundTaskStatus.PENDING.value, BackgroundTaskStatus.RUNNING.value]
                )
            )
            .order_by(BackgroundTaskModel.created_at.desc())
            .limit(1)
            .all()
        )
        for candidate in candidates:
            return candidate

        payload_idempotency_candidates = (
            db.query(BackgroundTaskModel)
            .filter(BackgroundTaskModel.tenant_id == tenant_id)
            .filter(BackgroundTaskModel.task_type == task_type.value)
            .filter(BackgroundTaskModel.entity_type == entity_type.value)
            .filter(BackgroundTaskModel.entity_id == entity_id)
            .filter(BackgroundTaskModel.idempotency_key.is_(None))
            .filter(
                BackgroundTaskModel.status.in_(
                    [BackgroundTaskStatus.PENDING.value, BackgroundTaskStatus.RUNNING.value]
                )
            )
            .order_by(BackgroundTaskModel.created_at.desc())
            .limit(20)
            .all()
        )
        for candidate in payload_idempotency_candidates:
            if str((candidate.payload_json or {}).get("idempotency_key") or "") == idempotency_key:
                candidate.idempotency_key = idempotency_key
                candidate.tenant_id = tenant_id
                candidate.owner_id = candidate.owner_id or self._owner_id
                db.commit()
                db.refresh(candidate)
                return candidate
        return None

    def _append_state_transition(
        self,
        payload: dict[str, Any],
        *,
        from_status: str | None,
        to_status: str,
    ) -> dict[str, Any]:
        transitions = list(payload.get("state_transitions", []) or [])
        transitions.append(
            {
                "from": from_status,
                "to": to_status,
                "at": datetime.now(UTC).isoformat(),
                "owner_id": self._owner_id,
            }
        )
        return {
            **payload,
            "worker_owner_id": self._owner_id,
            "state_transitions": transitions,
        }

    def _ensure_task_access(self, task: BackgroundTaskModel, actor: RequestContext | None) -> None:
        if actor is None:
            return
        if task.tenant_id != actor.tenant_id:
            raise PermissionError("当前租户无权访问该后台任务")
        if actor.user_role.value == "business_user" and task.submitted_by_user_id != actor.user_id:
            raise PermissionError("当前业务用户无权访问该后台任务")


background_task_service = BackgroundTaskService()
