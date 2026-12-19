from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, func
from sqlalchemy.orm import Query as SQLAlchemyQuery
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.request_context import RequestContext
from app.core.ttl_cache import TTLCache
from app.domain.query.background_task_errors import normalize_background_task_error_message
from app.models.db import BackgroundTaskModel
from app.models.enums import BackgroundTaskType, UserRole
from app.models.operation_schemas import (
    TaskCenterBriefingRead,
    TaskCenterHandoffEvidenceSummaryRead,
    TaskCenterHandoffRead,
    TaskCenterSummaryRead,
)

ROLE_LABELS = {
    UserRole.ADMIN.value: "管理员",
    UserRole.ANALYST.value: "分析师",
    UserRole.AUDITOR.value: "审计员",
    UserRole.BUSINESS_USER.value: "业务用户",
}

TASK_TYPE_LABELS = {
    BackgroundTaskType.QUERY_EXECUTION.value: "查询执行",
    BackgroundTaskType.MONITOR_RULE_RUN.value: "巡检执行",
}

TASK_STATUS_LABELS = {
    "pending": "排队中",
    "running": "执行中",
    "succeeded": "已完成",
    "failed": "失败",
}

TASK_WORKSPACE_TARGETS = {
    BackgroundTaskType.QUERY_EXECUTION.value: "workbench",
    BackgroundTaskType.MONITOR_RULE_RUN.value: "alerts",
}


class TaskCenterMetricsService:
    """Owns task center summary/briefing/handoff aggregation and caching."""

    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings
        self._cache = TTLCache(
            0 if settings.app_env == "test" else settings.task_center_cache_ttl_seconds,
            settings.control_plane_cache_max_entries,
        )

    def get_summary(self, db: Session, actor: RequestContext) -> TaskCenterSummaryRead:
        cache_key = self._cache_key(actor)
        cached = self._cache.get(cache_key)
        if isinstance(cached, TaskCenterSummaryRead):
            return cached
        summary = self._build_summary(db, actor)
        self._cache.set(cache_key, summary)
        return summary

    def get_briefing(self, db: Session, actor: RequestContext) -> TaskCenterBriefingRead:
        return self.build_briefing(self.get_summary(db, actor))

    def get_handoff(self, db: Session, actor: RequestContext) -> TaskCenterHandoffRead:
        summary = self.get_summary(db, actor)
        briefing = self.build_briefing(summary)
        return self.build_handoff(summary, briefing)

    def build_briefing(self, summary: TaskCenterSummaryRead) -> TaskCenterBriefingRead:
        return self._build_briefing(summary)

    def build_handoff(
        self,
        summary: TaskCenterSummaryRead,
        briefing: TaskCenterBriefingRead,
    ) -> TaskCenterHandoffRead:
        return self._build_handoff(summary, briefing)

    def _cache_key(self, actor: RequestContext) -> str:
        return f"{actor.tenant_id}:{actor.user_role.value}:{actor.user_id}"

    def _apply_actor_scope(
        self,
        query: SQLAlchemyQuery[BackgroundTaskModel],
        actor: RequestContext,
    ) -> SQLAlchemyQuery[BackgroundTaskModel]:
        if actor.user_role == UserRole.BUSINESS_USER:
            return query.filter(BackgroundTaskModel.submitted_by_user_id == actor.user_id)
        return query

    def _task_elapsed_ms(self, task: BackgroundTaskModel) -> int | None:
        if task.started_at is None or task.finished_at is None:
            return None
        return max(int((task.finished_at - task.started_at).total_seconds() * 1000), 0)

    def _scoped_query(
        self,
        db: Session,
        actor: RequestContext,
    ) -> SQLAlchemyQuery[BackgroundTaskModel]:
        return self._apply_actor_scope(db.query(BackgroundTaskModel), actor)

    def _aggregate_overview_counts(
        self,
        db: Session,
        actor: RequestContext,
    ) -> dict[str, int]:
        scoped_query = self._scoped_query(db, actor)
        counts = scoped_query.with_entities(
            func.count(BackgroundTaskModel.id).label("visible_task_count"),
            func.sum(case((BackgroundTaskModel.status == "pending", 1), else_=0)).label(
                "pending_count"
            ),
            func.sum(case((BackgroundTaskModel.status == "running", 1), else_=0)).label(
                "running_count"
            ),
            func.sum(case((BackgroundTaskModel.status == "succeeded", 1), else_=0)).label(
                "succeeded_count"
            ),
            func.sum(case((BackgroundTaskModel.status == "failed", 1), else_=0)).label(
                "failed_count"
            ),
            func.sum(
                case(
                    (BackgroundTaskModel.task_type == BackgroundTaskType.QUERY_EXECUTION.value, 1),
                    else_=0,
                )
            ).label("query_execution_count"),
            func.sum(
                case(
                    (BackgroundTaskModel.task_type == BackgroundTaskType.MONITOR_RULE_RUN.value, 1),
                    else_=0,
                )
            ).label("monitor_rule_run_count"),
        ).one()
        return {
            "visible_task_count": int(counts.visible_task_count or 0),
            "pending_count": int(counts.pending_count or 0),
            "running_count": int(counts.running_count or 0),
            "succeeded_count": int(counts.succeeded_count or 0),
            "failed_count": int(counts.failed_count or 0),
            "query_execution_count": int(counts.query_execution_count or 0),
            "monitor_rule_run_count": int(counts.monitor_rule_run_count or 0),
        }

    def _average_elapsed_ms(
        self,
        db: Session,
        actor: RequestContext,
    ) -> int | None:
        bind = db.get_bind()
        dialect = getattr(getattr(bind, "dialect", None), "name", "")
        scoped_query = self._scoped_query(db, actor).filter(
            BackgroundTaskModel.started_at.is_not(None),
            BackgroundTaskModel.finished_at.is_not(None),
        )
        elapsed_expr: Any | None = None
        if dialect == "sqlite":
            elapsed_expr = (
                func.julianday(BackgroundTaskModel.finished_at)
                - func.julianday(BackgroundTaskModel.started_at)
            ) * 86_400_000.0
        elif dialect == "postgresql":
            elapsed_expr = (
                func.extract(
                    "epoch", BackgroundTaskModel.finished_at - BackgroundTaskModel.started_at
                )
                * 1000.0
            )
        if elapsed_expr is None:
            task_models = (
                scoped_query.order_by(BackgroundTaskModel.created_at.desc()).limit(200).all()
            )
            elapsed_values = [
                value
                for value in (self._task_elapsed_ms(task) for task in task_models)
                if isinstance(value, int)
            ]
            return int(sum(elapsed_values) / len(elapsed_values)) if elapsed_values else None
        average_value = scoped_query.with_entities(func.avg(elapsed_expr)).scalar()
        return int(average_value) if average_value is not None else None

    def _latest_task_by_status(
        self,
        db: Session,
        actor: RequestContext,
        *,
        status: str,
    ) -> BackgroundTaskModel | None:
        return (
            self._scoped_query(db, actor)
            .filter(BackgroundTaskModel.status == status)
            .order_by(BackgroundTaskModel.created_at.desc())
            .first()
        )

    def _failed_without_error_detail_count(
        self,
        db: Session,
        actor: RequestContext,
    ) -> int:
        failed_tasks = (
            self._scoped_query(db, actor)
            .filter(BackgroundTaskModel.status == "failed")
            .order_by(BackgroundTaskModel.created_at.desc())
            .all()
        )
        return sum(1 for task in failed_tasks if not self._has_raw_error_detail(task))

    def _has_raw_error_detail(self, task: BackgroundTaskModel) -> bool:
        if str(task.error_message or "").strip():
            return True
        for container in (task.result_json or {}, task.payload_json or {}):
            if not isinstance(container, dict):
                continue
            for key in ("error_message", "message", "error"):
                if str(container.get(key) or "").strip():
                    return True
        return False

    def _recent_tasks(
        self,
        db: Session,
        actor: RequestContext,
        *,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        recent_task_models = (
            self._scoped_query(db, actor)
            .order_by(BackgroundTaskModel.created_at.desc())
            .limit(limit)
            .all()
        )
        return [self._serialize_task_summary(task) for task in recent_task_models]

    def _serialize_task_summary(self, task: BackgroundTaskModel) -> dict[str, Any]:
        return {
            "id": task.id,
            "task_type": task.task_type,
            "task_type_label": TASK_TYPE_LABELS.get(task.task_type, task.task_type),
            "status": task.status,
            "status_label": TASK_STATUS_LABELS.get(task.status, task.status),
            "entity_type": task.entity_type,
            "entity_id": task.entity_id,
            "submitted_by_user_id": task.submitted_by_user_id,
            "submitted_by_role": task.submitted_by_role,
            "submitted_by_role_label": ROLE_LABELS.get(
                task.submitted_by_role, task.submitted_by_role
            ),
            "started_at": task.started_at,
            "finished_at": task.finished_at,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "error_message": normalize_background_task_error_message(task),
            "elapsed_ms": self._task_elapsed_ms(task),
            "target": TASK_WORKSPACE_TARGETS.get(task.task_type, "workbench"),
        }

    def _build_summary(self, db: Session, actor: RequestContext) -> TaskCenterSummaryRead:
        recent_tasks = self._recent_tasks(db, actor)
        overview_counts = self._aggregate_overview_counts(db, actor)
        pending_count = overview_counts["pending_count"]
        running_count = overview_counts["running_count"]
        succeeded_count = overview_counts["succeeded_count"]
        failed_count = overview_counts["failed_count"]
        query_execution_count = overview_counts["query_execution_count"]
        monitor_rule_run_count = overview_counts["monitor_rule_run_count"]
        latest_failure = self._latest_task_by_status(db, actor, status="failed")
        latest_running = self._latest_task_by_status(db, actor, status="running")
        failed_without_error_detail_count = self._failed_without_error_detail_count(db, actor)
        average_elapsed_ms = self._average_elapsed_ms(db, actor)
        last_task_created_at = (
            self._scoped_query(db, actor)
            .with_entities(func.max(BackgroundTaskModel.created_at))
            .scalar()
        )
        last_finished_task_at = (
            self._scoped_query(db, actor)
            .filter(BackgroundTaskModel.finished_at.is_not(None))
            .with_entities(func.max(BackgroundTaskModel.finished_at))
            .scalar()
        )

        overview = {
            "visible_task_count": overview_counts["visible_task_count"],
            "pending_count": pending_count,
            "running_count": running_count,
            "succeeded_count": succeeded_count,
            "failed_count": failed_count,
            "queue_count": pending_count + running_count,
            "query_execution_count": query_execution_count,
            "monitor_rule_run_count": monitor_rule_run_count,
            "avg_completion_ms": average_elapsed_ms,
            "last_task_created_at": last_task_created_at,
            "last_finished_task_at": last_finished_task_at,
            "last_failed_task_id": latest_failure.id if latest_failure else None,
            "last_failed_task_type": latest_failure.task_type if latest_failure else None,
            "last_failed_error": normalize_background_task_error_message(latest_failure)
            if latest_failure
            else None,
            "failed_without_error_detail_count": failed_without_error_detail_count,
        }

        current_actor = {
            "user_id": actor.user_id,
            "user_role": actor.user_role.value,
            "role_label": ROLE_LABELS.get(actor.user_role.value, actor.user_role.value),
            "visible_task_count": overview_counts["visible_task_count"],
            "running_count": running_count,
            "failed_count": failed_count,
            "latest_running_task_id": latest_running.id if latest_running else None,
            "scope_note": (
                "当前业务用户只能查看自己提交的后台任务。"
                if actor.user_role == UserRole.BUSINESS_USER
                else "当前角色可查看权限范围内的后台任务汇总。"
            ),
        }

        blockers: list[dict[str, str]] = []
        if failed_count > 0:
            blockers.append(
                {
                    "key": "failed_tasks",
                    "level": "high",
                    "title": "后台任务存在失败记录",
                    "description": f"当前可见范围内有 {failed_count} 个失败任务，需要优先复核错误信息和来源入口。",
                }
            )
        if failed_without_error_detail_count > 0:
            blockers.append(
                {
                    "key": "failed_task_error_detail_missing",
                    "level": "medium",
                    "title": "部分失败任务缺少原始错误详情",
                    "description": (
                        f"当前有 {failed_without_error_detail_count} 个失败任务缺少原始错误详情，"
                        "需要结合会话状态和审计日志补做复盘。"
                    ),
                }
            )
        if pending_count + running_count > 0:
            blockers.append(
                {
                    "key": "queue_pressure",
                    "level": "medium",
                    "title": "后台任务队列仍有积压",
                    "description": f"当前仍有 {pending_count} 个排队任务和 {running_count} 个执行中任务，需要继续观察完成情况。",
                }
            )
        next_actions: list[dict[str, str]] = []
        if failed_count > 0:
            failed_target = TASK_WORKSPACE_TARGETS.get(
                overview.get("last_failed_task_type") or "", "audit"
            )
            next_actions.append(
                {
                    "key": "inspect_failed_tasks",
                    "label": "先复核失败任务",
                    "target": failed_target,
                    "reason": "优先回到失败任务对应的业务入口，确认是查询执行问题还是巡检执行问题。",
                }
            )
        if query_execution_count > 0:
            next_actions.append(
                {
                    "key": "back_to_workbench",
                    "label": "回查询工作台",
                    "target": "workbench",
                    "reason": "后台查询任务最终还是要回到查询工作台确认执行结果、审批链和会话状态。",
                }
            )
        if monitor_rule_run_count > 0:
            next_actions.append(
                {
                    "key": "back_to_alerts",
                    "label": "去主动洞察",
                    "target": "alerts",
                    "reason": "巡检任务的结果和异常处置要回到主动洞察页继续跟踪。",
                }
            )
        if overview_counts["visible_task_count"] > 0:
            next_actions.append(
                {
                    "key": "check_audit_logs",
                    "label": "去审计中心",
                    "target": "audit",
                    "reason": "需要结合审计日志一起复盘是谁触发了任务、在哪个对象上执行以及是否存在失败痕迹。",
                }
            )

        return TaskCenterSummaryRead(
            exported_at=datetime.now(UTC),
            current_actor=current_actor,
            overview=overview,
            recent_tasks=recent_tasks,
            blockers=blockers,
            next_actions=next_actions,
        )

    def _build_briefing(self, summary: TaskCenterSummaryRead) -> TaskCenterBriefingRead:
        overview = summary.overview
        current_actor = summary.current_actor

        current_stage = "task_queue_ready"
        if int(overview.get("visible_task_count", 0) or 0) == 0:
            current_stage = "task_queue_warming_up"
        elif int(overview.get("failed_count", 0) or 0) > 0:
            current_stage = "task_failures_attention"
        elif int(overview.get("queue_count", 0) or 0) > 0:
            current_stage = "task_queue_busy"

        stage_summary = [
            {
                "key": "task_visibility",
                "label": "当前角色可见任务",
                "status": "ready"
                if int(overview.get("visible_task_count", 0) or 0) > 0
                else "warming_up",
                "detail": (
                    f"当前身份 {current_actor.get('role_label', current_actor.get('user_role', 'unknown'))} "
                    f"可见 {overview.get('visible_task_count', 0)} 个后台任务。"
                ),
            },
            {
                "key": "queue_health",
                "label": "任务队列健康度",
                "status": "attention" if int(overview.get("queue_count", 0) or 0) > 0 else "ready",
                "detail": (
                    f"当前排队 {overview.get('pending_count', 0)} 个、执行中 {overview.get('running_count', 0)} 个，"
                    f"已完成 {overview.get('succeeded_count', 0)} 个。"
                ),
            },
            {
                "key": "failure_pressure",
                "label": "失败任务压力",
                "status": "attention" if int(overview.get("failed_count", 0) or 0) > 0 else "ready",
                "detail": (
                    f"当前失败任务 {overview.get('failed_count', 0)} 个，"
                    f"最近失败类型 {TASK_TYPE_LABELS.get(str(overview.get('last_failed_task_type') or ''), '待记录')}。"
                ),
            },
        ]

        metrics = {
            **overview,
            "current_actor_role": current_actor.get("user_role", ""),
            "current_actor_visible_task_count": current_actor.get("visible_task_count", 0),
            "current_actor_running_count": current_actor.get("running_count", 0),
            "current_actor_failed_count": current_actor.get("failed_count", 0),
        }

        return TaskCenterBriefingRead(
            exported_at=summary.exported_at,
            current_stage=current_stage,
            stage_summary=stage_summary,
            blockers=summary.blockers,
            next_actions=summary.next_actions,
            recommended_commands=[],
            metrics=metrics,
        )

    def _build_handoff(
        self,
        summary: TaskCenterSummaryRead,
        briefing: TaskCenterBriefingRead,
    ) -> TaskCenterHandoffRead:
        overview = summary.overview
        operational_highlights: list[dict[str, str]] = []
        if int(overview.get("failed_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "failed_tasks",
                    "title": "后台任务存在失败记录",
                    "detail": (
                        f"当前可见范围内有 {overview.get('failed_count', 0)} 个失败任务，"
                        f"最近失败类型为 {TASK_TYPE_LABELS.get(str(overview.get('last_failed_task_type') or ''), '待记录')}。"
                    ),
                    "target": TASK_WORKSPACE_TARGETS.get(
                        str(overview.get("last_failed_task_type") or ""), "audit"
                    ),
                }
            )
        if int(overview.get("running_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "running_tasks",
                    "title": "当前仍有任务执行中",
                    "detail": f"当前仍有 {overview.get('running_count', 0)} 个任务执行中，需要继续跟踪完成状态。",
                    "target": "task-center",
                }
            )
        if int(overview.get("pending_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "pending_tasks",
                    "title": "任务队列仍有排队压力",
                    "detail": f"当前还有 {overview.get('pending_count', 0)} 个任务排队中，建议继续观察是否出现长期积压。",
                    "target": "task-center",
                }
            )
        if not operational_highlights:
            operational_highlights.append(
                {
                    "key": "task_center_ready",
                    "title": "后台任务中心已进入稳定态",
                    "detail": "当前没有明显失败或积压，可继续把任务中心作为查询执行和巡检执行的统一观察入口。",
                    "target": "task-center",
                }
            )

        export_targets = [
            {
                "key": "share_md",
                "label": "任务中心分享摘要",
                "path": "/api/tasks/export/share.md",
                "filename": "task-center-share-latest.md",
                "description": "适合作为任务执行阶段同步和运行复盘。",
                "recommended_for": "status_sync,handoff",
            },
            {
                "key": "briefing_md",
                "label": "任务中心简报 MD",
                "path": "/api/tasks/export/briefing.md",
                "filename": "task-center-briefing-latest.md",
                "description": "聚焦任务积压、失败和下一步动作。",
                "recommended_for": "review,operations",
            },
            {
                "key": "handoff_json",
                "label": "任务中心交接 JSON",
                "path": "/api/tasks/export/handoff",
                "filename": "task-center-handoff-latest.json",
                "description": "结构化任务中心快照，适合自动化处理。",
                "recommended_for": "integration,archive",
            },
            {
                "key": "handoff_md",
                "label": "任务中心交接 MD",
                "path": "/api/tasks/export/handoff.md",
                "filename": "task-center-handoff-latest.md",
                "description": "适合交接执行链状态、队列压力和失败任务线索。",
                "recommended_for": "handoff,review",
            },
            {
                "key": "archive_manifest",
                "label": "任务中心归档清单",
                "path": "/api/tasks/export/archive-manifest",
                "filename": "task-center-archive-manifest-latest.json",
                "description": "说明归档包内文件的用途和推荐阅读顺序。",
                "recommended_for": "archive,handoff",
            },
            {
                "key": "archive_zip",
                "label": "任务中心归档 ZIP",
                "path": "/api/tasks/export/archive.zip",
                "filename": "task-center-archive-latest.zip",
                "description": "打包分享摘要、简报、交接单和最近任务快照。",
                "recommended_for": "archive,handoff",
            },
        ]

        evidence_summary = {
            **summary.overview,
            "current_actor_role": summary.current_actor.get("user_role", ""),
            "current_actor_visible_task_count": summary.current_actor.get("visible_task_count", 0),
            "recent_task_count": len(summary.recent_tasks),
        }

        return TaskCenterHandoffRead(
            exported_at=summary.exported_at,
            briefing=briefing,
            operational_highlights=operational_highlights,
            export_targets=export_targets,
            evidence_summary=TaskCenterHandoffEvidenceSummaryRead.model_validate(
                evidence_summary
            ),
        )
