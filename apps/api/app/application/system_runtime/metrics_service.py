from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.operations.export_formatters import format_elapsed_metric
from app.core.config import Settings
from app.core.request_context import RequestContext
from app.core.ttl_cache import TTLCache
from app.models.constants import REPAIR_CATEGORY_LABELS
from app.models.db import AlertRecordModel, DatasourceModel, QuerySessionModel
from app.models.enums import QuerySessionStatus, UserRole
from app.models.operation_schemas import (
    SystemRuntimeBriefingRead,
    SystemRuntimeHandoffEvidenceSummaryRead,
    SystemRuntimeHandoffRead,
)

if TYPE_CHECKING:
    from app.application.query.session_diagnostics import SessionDiagnosticsService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.query.session_state_history import SessionStateHistoryService

REPAIR_RECOVERED_SESSION_STATUSES = {
    QuerySessionStatus.SQL_DRAFT_READY.value,
    QuerySessionStatus.APPROVAL_PENDING.value,
    QuerySessionStatus.EXECUTING.value,
    QuerySessionStatus.POST_PROCESSING.value,
    QuerySessionStatus.VISUALIZING.value,
    QuerySessionStatus.INSIGHT_GENERATING.value,
    QuerySessionStatus.COMPLETED.value,
}


class SystemRuntimeMetricsService:
    """Owns runtime briefing/handoff aggregation, actor scoping and caching."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_diagnostics_service: SessionDiagnosticsService,
        session_repair_attempt_service: SessionRepairAttemptService,
        session_state_history_service: SessionStateHistoryService,
        query_runtime_recovery_service: Any,
        approval_queue_review_service: Any,
        local_llm_service: Any,
        scheduler_service: Any,
        query_event_broker: Any,
    ) -> None:
        self.settings = settings
        self.session_diagnostics_service = session_diagnostics_service
        self.session_repair_attempt_service = session_repair_attempt_service
        self.session_state_history_service = session_state_history_service
        self.query_runtime_recovery_service = query_runtime_recovery_service
        self.approval_queue_review_service = approval_queue_review_service
        self.local_llm_service = local_llm_service
        self.scheduler_service = scheduler_service
        self.query_event_broker = query_event_broker
        self._cache = TTLCache(
            0 if settings.app_env == "test" else settings.runtime_briefing_cache_ttl_seconds,
            settings.control_plane_cache_max_entries,
        )

    def get_briefing(self, db: Session, actor: RequestContext) -> SystemRuntimeBriefingRead:
        cache_key = self._cache_key(actor)
        cached = self._cache.get(cache_key)
        if isinstance(cached, SystemRuntimeBriefingRead):
            return cached
        briefing = self._build_runtime_briefing(db, actor=actor)
        self._cache.set(cache_key, briefing)
        return briefing

    def get_handoff(self, db: Session, actor: RequestContext) -> SystemRuntimeHandoffRead:
        return self.build_handoff(self.get_briefing(db, actor))

    def build_handoff(self, briefing: SystemRuntimeBriefingRead) -> SystemRuntimeHandoffRead:
        return self._build_runtime_handoff(briefing)

    def _cache_key(self, actor: RequestContext) -> str:
        return f"{actor.tenant_id}:{actor.user_role.value}:{actor.user_id}"

    def _average_metric(self, values: list[int]) -> int | None:
        if not values:
            return None
        return int(sum(values) / len(values))

    def _percentage(self, success_count: int, sample_count: int) -> float | None:
        if sample_count <= 0:
            return None
        return round((success_count / sample_count) * 100, 1)

    def _repair_category_label(self, category: Any) -> str:
        if not isinstance(category, str) or not category:
            return "待识别"
        return REPAIR_CATEGORY_LABELS.get(category, category)

    def _classify_repair_categories(self, strategy: Any) -> set[str]:
        if not isinstance(strategy, str) or not strategy.strip():
            return set()

        categories: set[str] = set()
        if any(
            keyword in strategy for keyword in ("关联路径", "关联维度的事实表", "可执行的事实表")
        ):
            categories.add("join_path")
        if any(
            keyword in strategy
            for keyword in ("运行时绑定", "绑定字段", "前置步骤", "绑定占位符", "执行链闭环")
        ):
            categories.add("runtime_binding")
        if any(keyword in strategy for keyword in ("映射为", "映射到")):
            categories.add("missing_column")
        if "可用表" in strategy:
            categories.add("missing_table")
        if any(keyword in strategy for keyword in ("过滤条件", "追问过滤条件", "维度字段")):
            categories.add("filter_relaxation")
        if "扩大时间窗口" in strategy:
            categories.add("time_range_expand")
        if "保守的 SQL" in strategy:
            categories.add("conservative_regeneration")

        if not categories:
            categories.add("other")
        return categories

    def _increment_counter(self, target: dict[str, int], key: str) -> None:
        target[key] = target.get(key, 0) + 1

    def _top_counter_key(self, values: dict[str, int]) -> str | None:
        if not values:
            return None
        return max(values.items(), key=lambda item: (item[1], item[0]))[0]

    def _session_execution_succeeded(self, session: QuerySessionModel) -> bool:
        payload = session.execution_result_json or {}
        return self._execution_payload_succeeded(payload)

    def _execution_payload_succeeded(self, payload: Any) -> bool:
        return isinstance(payload, dict) and payload.get("status") == "success"

    def _summarize_session_repair_outcome(
        self,
        session: QuerySessionModel,
        repair_attempts: list[dict[str, Any]],
    ) -> dict[str, bool]:
        repair_attempts = [
            attempt
            for attempt in repair_attempts
            if isinstance(attempt, dict) and attempt.get("status") != "skipped"
        ]
        if not repair_attempts:
            return {
                "repair_activated": False,
                "preflight_activated": False,
                "runtime_activated": False,
                "recovered": False,
                "preflight_recovered": False,
                "runtime_recovered": False,
                "pending_follow_up": False,
            }

        preflight_activated = any(
            attempt.get("trigger") == "preflight" for attempt in repair_attempts
        )
        runtime_activated = any(
            attempt.get("trigger") != "preflight" for attempt in repair_attempts
        )
        preflight_succeeded = any(
            attempt.get("trigger") == "preflight" and attempt.get("status") == "succeeded"
            for attempt in repair_attempts
        )
        runtime_succeeded = any(
            attempt.get("trigger") != "preflight" and attempt.get("status") == "succeeded"
            for attempt in repair_attempts
        )
        execution_succeeded = self._session_execution_succeeded(session)
        active_status_recovered = session.status in REPAIR_RECOVERED_SESSION_STATUSES
        preflight_recovered = (
            preflight_succeeded
            and active_status_recovered
            and (not runtime_activated or execution_succeeded)
        )
        runtime_recovered = runtime_succeeded and execution_succeeded
        recovered = preflight_recovered or runtime_recovered
        pending_follow_up = (
            not recovered and session.status == QuerySessionStatus.CLARIFY_PENDING.value
        )
        return {
            "repair_activated": True,
            "preflight_activated": preflight_activated,
            "runtime_activated": runtime_activated,
            "recovered": recovered,
            "preflight_recovered": preflight_recovered,
            "runtime_recovered": runtime_recovered,
            "pending_follow_up": pending_follow_up,
        }

    def _apply_session_scope(self, query: Any, actor: RequestContext) -> Any:
        scoped = query.filter(QuerySessionModel.tenant_id == actor.tenant_id)
        if actor.user_role == UserRole.BUSINESS_USER:
            scoped = scoped.filter(QuerySessionModel.user_id == actor.user_id)
        return scoped

    def _build_query_runtime_metrics(self, db: Session, *, actor: RequestContext) -> dict[str, Any]:
        recent_sessions = (
            self._apply_session_scope(db.query(QuerySessionModel), actor)
            .order_by(QuerySessionModel.updated_at.desc())
            .limit(50)
            .all()
        )
        tracked_rows = (
            self._apply_session_scope(db.query(QuerySessionModel), actor)
            .with_entities(
                QuerySessionModel.id,
                QuerySessionModel.status,
                QuerySessionModel.created_at,
                QuerySessionModel.updated_at,
                QuerySessionModel.sql_draft_json,
                QuerySessionModel.execution_result_json,
                QuerySessionModel.repair_attempts_json,
                QuerySessionModel.state_history_json,
            )
            .all()
        )
        tracked_session_ids = [row.id for row in tracked_rows]
        repair_attempt_map = self.session_repair_attempt_service.load_attempt_map(
            db, tracked_session_ids
        )
        state_history_map = self.session_state_history_service.load_timeline_map(
            db, tracked_session_ids
        )
        stale_async_failure_items = (
            self.query_runtime_recovery_service.collect_async_failure_state_drift(
                db,
                tenant_id=actor.tenant_id,
                user_id=actor.user_id if actor.user_role == UserRole.BUSINESS_USER else None,
            )
        )
        sql_draft_samples: list[int] = []
        first_result_samples: list[int] = []
        completion_samples: list[int] = []
        execution_samples: list[int] = []
        repair_activation_session_count = 0
        repair_recovered_session_count = 0
        repair_pending_followup_session_count = 0
        preflight_repair_activation_session_count = 0
        preflight_repair_recovered_session_count = 0
        runtime_repair_activation_session_count = 0
        runtime_repair_recovered_session_count = 0
        preflight_repair_session_count = 0
        runtime_repair_session_count = 0
        failed_session_count = 0
        approval_pending_session_count = 0
        approval_review_required_session_count = 0
        approval_high_risk_session_count = 0
        approval_high_scan_session_count = 0
        approval_sensitive_session_count = 0
        approval_runtime_binding_session_count = 0
        approval_join_path_risk_session_count = 0
        slow_completion_session_count = 0
        long_approval_wait_session_count = 0
        repair_category_counts: dict[str, int] = {}
        preflight_repair_category_counts: dict[str, int] = {}
        runtime_repair_category_counts: dict[str, int] = {}
        sql_draft_sla_success_count = 0
        first_result_sla_success_count = 0
        completion_sla_success_count = 0
        recent_session_ids = {session.id for session in recent_sessions}

        for session in tracked_rows:
            repair_attempts = repair_attempt_map.get(session.id, session.repair_attempts_json or [])
            state_history = state_history_map.get(session.id, session.state_history_json or [])
            execution_payload = session.execution_result_json or None
            execution_elapsed = (
                execution_payload.get("elapsed_ms") if isinstance(execution_payload, dict) else None
            )
            timing_summary = self.session_diagnostics_service.build_timing_summary_from_values(
                created_at=session.created_at,
                updated_at=session.updated_at,
                state_history=state_history,
                execution_elapsed_ms=execution_elapsed
                if isinstance(execution_elapsed, int) and execution_elapsed > 0
                else None,
            )
            diagnostics = (
                self.session_diagnostics_service.build_approval_diagnostics_from_sql_draft_payload(
                    session.sql_draft_json
                )
            )
            repair_outcome = self._summarize_session_repair_outcome(session, repair_attempts)
            preflight_attempt_count = sum(
                1
                for attempt in repair_attempts
                if isinstance(attempt, dict)
                and attempt.get("trigger") == "preflight"
                and attempt.get("status") != "skipped"
            )
            if preflight_attempt_count > 0:
                diagnostics["approval_review_required"] = True
                if diagnostics.get("approval_attention_level") in {"normal", "low"}:
                    diagnostics["approval_attention_level"] = "medium"

            if repair_outcome["repair_activated"]:
                repair_activation_session_count += 1
            if repair_outcome["recovered"]:
                repair_recovered_session_count += 1
            if repair_outcome["pending_follow_up"]:
                repair_pending_followup_session_count += 1
            if repair_outcome["preflight_activated"]:
                preflight_repair_activation_session_count += 1
            if repair_outcome["preflight_recovered"]:
                preflight_repair_recovered_session_count += 1
            if repair_outcome["runtime_activated"]:
                runtime_repair_activation_session_count += 1
            if repair_outcome["runtime_recovered"]:
                runtime_repair_recovered_session_count += 1

            if any(
                attempt.get("trigger") == "preflight" and attempt.get("status") == "succeeded"
                for attempt in repair_attempts
            ):
                preflight_repair_session_count += 1
            if any(
                attempt.get("trigger") != "preflight" and attempt.get("status") == "succeeded"
                for attempt in repair_attempts
            ):
                runtime_repair_session_count += 1
            for attempt in repair_attempts:
                if attempt.get("status") == "skipped":
                    continue
                categories = self._classify_repair_categories(attempt.get("strategy"))
                bucket = (
                    preflight_repair_category_counts
                    if attempt.get("trigger") == "preflight"
                    else runtime_repair_category_counts
                )
                for category in categories:
                    self._increment_counter(repair_category_counts, category)
                    self._increment_counter(bucket, category)

            if session.status == QuerySessionStatus.FAILED.value:
                failed_session_count += 1
            if session.status == QuerySessionStatus.APPROVAL_PENDING.value:
                approval_pending_session_count += 1
                if diagnostics.get("approval_review_required"):
                    approval_review_required_session_count += 1
                if int(diagnostics.get("approval_high_risk_step_count", 0) or 0) > 0:
                    approval_high_risk_session_count += 1
                if int(diagnostics.get("approval_high_scan_step_count", 0) or 0) > 0:
                    approval_high_scan_session_count += 1
                if int(diagnostics.get("approval_sensitive_field_count", 0) or 0) > 0:
                    approval_sensitive_session_count += 1
                if int(diagnostics.get("approval_runtime_binding_count", 0) or 0) > 0:
                    approval_runtime_binding_session_count += 1
                if int(diagnostics.get("approval_join_path_risk_step_count", 0) or 0) > 0:
                    approval_join_path_risk_session_count += 1

            completion_elapsed = timing_summary.get("time_to_completion_ms")
            if isinstance(completion_elapsed, int) and completion_elapsed > 25_000:
                slow_completion_session_count += 1

            approval_wait_elapsed = timing_summary.get("approval_wait_ms")
            if isinstance(approval_wait_elapsed, int) and approval_wait_elapsed > 5_000:
                long_approval_wait_session_count += 1

            if session.id not in recent_session_ids:
                continue

            sql_draft_elapsed = timing_summary.get("time_to_sql_draft_ms")
            if isinstance(sql_draft_elapsed, int):
                sql_draft_samples.append(sql_draft_elapsed)
                if sql_draft_elapsed <= 5_000:
                    sql_draft_sla_success_count += 1

            first_result_elapsed = timing_summary.get("time_to_first_result_ms")
            if isinstance(first_result_elapsed, int):
                first_result_samples.append(first_result_elapsed)
                if first_result_elapsed <= 10_000:
                    first_result_sla_success_count += 1

            if isinstance(completion_elapsed, int):
                completion_samples.append(completion_elapsed)
                if completion_elapsed <= 25_000:
                    completion_sla_success_count += 1

            execution_elapsed = timing_summary.get("execution_elapsed_ms")
            if isinstance(execution_elapsed, int):
                execution_samples.append(execution_elapsed)

        tracked_session_count = len(tracked_rows)
        return {
            "recent_timing_sample_count": len(recent_sessions),
            "timed_sql_draft_sample_count": len(sql_draft_samples),
            "timed_first_result_sample_count": len(first_result_samples),
            "timed_completion_sample_count": len(completion_samples),
            "avg_time_to_sql_draft_ms": self._average_metric(sql_draft_samples),
            "avg_time_to_first_result_ms": self._average_metric(first_result_samples),
            "avg_time_to_completion_ms": self._average_metric(completion_samples),
            "avg_execution_elapsed_ms": self._average_metric(execution_samples),
            "sql_draft_sla_rate_pct": self._percentage(
                sql_draft_sla_success_count, len(sql_draft_samples)
            ),
            "first_result_sla_rate_pct": self._percentage(
                first_result_sla_success_count, len(first_result_samples)
            ),
            "completion_sla_rate_pct": self._percentage(
                completion_sla_success_count, len(completion_samples)
            ),
            "repair_activation_session_count": repair_activation_session_count,
            "repair_activation_rate_pct": self._percentage(
                repair_activation_session_count, tracked_session_count
            ),
            "repair_recovered_session_count": repair_recovered_session_count,
            "repair_recovery_rate_pct": self._percentage(
                repair_recovered_session_count, repair_activation_session_count
            ),
            "repair_pending_followup_session_count": repair_pending_followup_session_count,
            "preflight_repair_activation_session_count": preflight_repair_activation_session_count,
            "preflight_repair_recovered_session_count": preflight_repair_recovered_session_count,
            "preflight_repair_recovery_rate_pct": self._percentage(
                preflight_repair_recovered_session_count,
                preflight_repair_activation_session_count,
            ),
            "runtime_repair_activation_session_count": runtime_repair_activation_session_count,
            "runtime_repair_recovered_session_count": runtime_repair_recovered_session_count,
            "runtime_repair_recovery_rate_pct": self._percentage(
                runtime_repair_recovered_session_count,
                runtime_repair_activation_session_count,
            ),
            "preflight_repair_session_count": preflight_repair_session_count,
            "runtime_repair_session_count": runtime_repair_session_count,
            "failed_session_count": failed_session_count,
            "stale_async_failed_session_count": len(stale_async_failure_items),
            "stale_async_failed_session_ids": [
                item["session_id"] for item in stale_async_failure_items
            ],
            "approval_pending_session_count": approval_pending_session_count,
            "approval_review_required_session_count": approval_review_required_session_count,
            "approval_high_risk_session_count": approval_high_risk_session_count,
            "approval_high_scan_session_count": approval_high_scan_session_count,
            "approval_sensitive_session_count": approval_sensitive_session_count,
            "approval_runtime_binding_session_count": approval_runtime_binding_session_count,
            "approval_join_path_risk_session_count": approval_join_path_risk_session_count,
            "slow_completion_session_count": slow_completion_session_count,
            "long_approval_wait_session_count": long_approval_wait_session_count,
            "repair_category_counts": repair_category_counts,
            "preflight_repair_category_counts": preflight_repair_category_counts,
            "runtime_repair_category_counts": runtime_repair_category_counts,
            "top_repair_category": self._top_counter_key(repair_category_counts),
            "top_runtime_repair_category": self._top_counter_key(runtime_repair_category_counts),
        }

    def _build_runtime_briefing(
        self, db: Session, *, actor: RequestContext
    ) -> SystemRuntimeBriefingRead:
        datasource_count = (
            db.query(DatasourceModel).filter(DatasourceModel.tenant_id == actor.tenant_id).count()
        )
        active_datasource_count = (
            db.query(DatasourceModel)
            .filter(DatasourceModel.tenant_id == actor.tenant_id)
            .filter(DatasourceModel.status == "active")
            .count()
        )
        session_count = self._apply_session_scope(db.query(QuerySessionModel), actor).count()
        completed_session_count = self._apply_session_scope(
            db.query(QuerySessionModel).filter(QuerySessionModel.status == "completed"),
            actor,
        ).count()
        open_alert_count = (
            db.query(AlertRecordModel)
            .filter(AlertRecordModel.tenant_id == actor.tenant_id)
            .filter(AlertRecordModel.status == "open")
            .count()
        )
        llm_status = self.local_llm_service.get_status()
        query_runtime_metrics = self._build_query_runtime_metrics(db, actor=actor)
        approval_queue_summary = self.approval_queue_review_service.build_summary(
            db,
            tenant_id=actor.tenant_id,
            user_id=actor.user_id if actor.user_role == UserRole.BUSINESS_USER else None,
        )
        event_broker_status = self.query_event_broker.describe_status(probe=True)
        scheduler_status = self.scheduler_service.describe_status()
        completion_sla_rate_pct = query_runtime_metrics.get("completion_sla_rate_pct")
        failed_session_count = int(query_runtime_metrics.get("failed_session_count", 0) or 0)
        runtime_repair_session_count = int(
            query_runtime_metrics.get("runtime_repair_session_count", 0) or 0
        )
        repair_activation_session_count = int(
            query_runtime_metrics.get("repair_activation_session_count", 0) or 0
        )
        repair_pending_followup_session_count = int(
            query_runtime_metrics.get("repair_pending_followup_session_count", 0) or 0
        )
        repair_recovery_rate_pct = query_runtime_metrics.get("repair_recovery_rate_pct")
        runtime_repair_recovery_rate_pct = query_runtime_metrics.get(
            "runtime_repair_recovery_rate_pct"
        )
        approval_pending_session_count = int(
            query_runtime_metrics.get("approval_pending_session_count", 0) or 0
        )
        stale_async_failed_session_count = int(
            query_runtime_metrics.get("stale_async_failed_session_count", 0) or 0
        )
        approval_review_required_session_count = int(
            query_runtime_metrics.get("approval_review_required_session_count", 0) or 0
        )
        approval_high_risk_session_count = int(
            query_runtime_metrics.get("approval_high_risk_session_count", 0) or 0
        )
        approval_sensitive_session_count = int(
            query_runtime_metrics.get("approval_sensitive_session_count", 0) or 0
        )
        approval_runtime_binding_session_count = int(
            query_runtime_metrics.get("approval_runtime_binding_session_count", 0) or 0
        )
        approval_duplicate_session_count = int(
            approval_queue_summary.get("approval_duplicate_session_count", 0) or 0
        )
        approval_duplicate_question_cluster_count = int(
            approval_queue_summary.get("approval_duplicate_question_cluster_count", 0) or 0
        )
        approval_semantic_misaligned_session_count = int(
            approval_queue_summary.get("approval_semantic_misaligned_session_count", 0) or 0
        )
        approval_default_metric_fallback_session_count = int(
            approval_queue_summary.get("approval_default_metric_fallback_session_count", 0) or 0
        )
        approval_raw_business_object_session_count = int(
            approval_queue_summary.get("approval_raw_business_object_session_count", 0) or 0
        )
        approval_recommended_reject_session_count = int(
            approval_queue_summary.get("approval_recommended_reject_session_count", 0) or 0
        )
        clarify_pending_session_count = int(
            approval_queue_summary.get("clarify_pending_session_count", 0) or 0
        )
        clarify_stale_session_count = int(
            approval_queue_summary.get("clarify_stale_session_count", 0) or 0
        )
        top_repair_category_label = self._repair_category_label(
            query_runtime_metrics.get("top_runtime_repair_category")
            or query_runtime_metrics.get("top_repair_category")
        )
        event_broker_configured_backend = str(
            event_broker_status.get("configured_backend") or "memory"
        )
        event_broker_active_backend = str(event_broker_status.get("active_backend") or "memory")
        event_broker_supports_multi_instance = bool(
            event_broker_status.get("supports_multi_instance", False)
        )
        event_broker_failure_count = int(event_broker_status.get("failure_count", 0) or 0)
        event_broker_last_error = event_broker_status.get("last_error")
        scheduler_enabled = bool(scheduler_status.get("enabled", False))
        scheduler_running = bool(scheduler_status.get("running", False))
        scheduler_configured_backend = str(scheduler_status.get("configured_backend") or "auto")
        scheduler_active_backend = str(scheduler_status.get("active_backend") or "disabled")
        scheduler_total_failure_count = int(scheduler_status.get("total_failure_count", 0) or 0)
        scheduler_last_error = scheduler_status.get("last_error")

        current_stage = "ready_for_query"
        if active_datasource_count == 0:
            current_stage = "datasource_bootstrap_required"
        elif scheduler_enabled and not scheduler_running:
            current_stage = "runtime_attention"
        elif llm_status.backend_mode in {"local", "local_api"} and not llm_status.reachable:
            current_stage = "local_model_attention"
        elif stale_async_failed_session_count > 0:
            current_stage = "runtime_attention"
        elif completed_session_count == 0 and failed_session_count > 0:
            current_stage = "runtime_attention"
        elif completed_session_count == 0:
            current_stage = "warming_up"
        elif isinstance(completion_sla_rate_pct, (int, float)) and completion_sla_rate_pct < 80:
            current_stage = "performance_tuning"
        elif failed_session_count > 0:
            current_stage = "runtime_attention"

        stage_summary = [
            {
                "key": "api",
                "label": "后端 API",
                "status": "ready",
                "detail": f"后端当前运行在 {self.settings.app_env} 环境，API 前缀为 {self.settings.api_prefix}。",
            },
            {
                "key": "datasource",
                "label": "数据源",
                "status": "ready" if active_datasource_count > 0 else "attention",
                "detail": f"当前共有 {datasource_count} 个数据源，其中 {active_datasource_count} 个处于 active 状态。",
            },
            {
                "key": "event_broker",
                "label": "事件总线",
                "status": (
                    "ready"
                    if self.settings.app_env == "test"
                    or event_broker_configured_backend == "memory"
                    or event_broker_supports_multi_instance
                    else "attention"
                ),
                "detail": (
                    f"配置模式 {event_broker_configured_backend}，当前生效 {event_broker_active_backend}。"
                    f"{event_broker_status.get('detail', '')}"
                    + (
                        f" 最近 Redis 回退 {event_broker_failure_count} 次。"
                        if event_broker_failure_count > 0
                        else ""
                    )
                    + (
                        f" 最近错误：{event_broker_last_error}。"
                        if isinstance(event_broker_last_error, str) and event_broker_last_error
                        else ""
                    )
                ),
            },
            {
                "key": "scheduler",
                "label": "调度器",
                "status": "ready" if scheduler_running or not scheduler_enabled else "attention",
                "detail": (
                    f"当前配置 {scheduler_configured_backend}，实际使用 {scheduler_active_backend}。"
                    + (
                        f" 最近累计失败 {scheduler_total_failure_count} 次。"
                        if scheduler_total_failure_count > 0
                        else ""
                    )
                    + (
                        f" 最近错误：{scheduler_last_error}。"
                        if isinstance(scheduler_last_error, str) and scheduler_last_error
                        else ""
                    )
                ),
            },
            {
                "key": "local_llm",
                "label": "本地模型",
                "status": "ready" if llm_status.reachable else "attention",
                "detail": llm_status.message,
            },
            {
                "key": "query_chain",
                "label": "查询主链",
                "status": (
                    "attention"
                    if failed_session_count > 0 or stale_async_failed_session_count > 0
                    else "ready"
                    if completed_session_count > 0
                    else "warming_up"
                ),
                "detail": (
                    f"当前共有 {session_count} 条会话，其中 {completed_session_count} 条已完成，"
                    f"{failed_session_count} 条失败，{approval_pending_session_count} 条仍待审批，"
                    f"{clarify_pending_session_count} 条待澄清，另有 {stale_async_failed_session_count} 条历史异步失败状态漂移。"
                ),
            },
            {
                "key": "approval",
                "label": "审批稳定性",
                "status": "attention" if approval_review_required_session_count > 0 else "ready",
                "detail": (
                    f"当前有 {approval_pending_session_count} 条待审批会话，其中 {approval_review_required_session_count} 条需要重点复核，"
                    f"包含 {approval_high_risk_session_count} 条高风险、{approval_sensitive_session_count} 条敏感字段命中、"
                    f"{approval_runtime_binding_session_count} 条运行时绑定草案；"
                    f"其中 {approval_semantic_misaligned_session_count} 条已识别为语义错位、"
                    f"{approval_duplicate_session_count} 条属于重复题。"
                    if approval_pending_session_count > 0
                    else "最近没有待审批会话堆积，审批前风险暂时可控。"
                ),
            },
            {
                "key": "performance",
                "label": "运行性能",
                "status": "attention"
                if isinstance(completion_sla_rate_pct, (int, float))
                and completion_sla_rate_pct < 80
                else "ready",
                "detail": (
                    f"最近 {int(query_runtime_metrics.get('recent_timing_sample_count', 0) or 0)} 条会话中，"
                    f"平均完整完成耗时 {format_elapsed_metric(query_runtime_metrics.get('avg_time_to_completion_ms'))}，"
                    f"25s 达标率 {completion_sla_rate_pct if isinstance(completion_sla_rate_pct, (int, float)) else '待积累'}%。"
                ),
            },
            {
                "key": "repair",
                "label": "修复稳定性",
                "status": "attention"
                if runtime_repair_session_count > 0 or repair_pending_followup_session_count > 0
                else "ready",
                "detail": (
                    f"最近有 {repair_activation_session_count} 条会话触发修复，"
                    f"恢复率 {repair_recovery_rate_pct if isinstance(repair_recovery_rate_pct, (int, float)) else '待积累'}%，"
                    f"其中待继续跟进 {repair_pending_followup_session_count} 条。"
                    if not query_runtime_metrics.get("top_repair_category")
                    else (
                        f"最近有 {repair_activation_session_count} 条会话触发修复，"
                        f"恢复率 {repair_recovery_rate_pct if isinstance(repair_recovery_rate_pct, (int, float)) else '待积累'}%，"
                        f"执行期恢复率 {runtime_repair_recovery_rate_pct if isinstance(runtime_repair_recovery_rate_pct, (int, float)) else '待积累'}%，"
                        f"当前热点 {top_repair_category_label}。"
                    )
                ),
            },
        ]

        blockers: list[dict[str, str]] = []
        if active_datasource_count == 0:
            blockers.append(
                {
                    "key": "no_active_datasource",
                    "title": "没有 active 数据源",
                    "level": "high",
                    "description": "当前尚未有可直接查询的数据源，建议优先初始化演示 MySQL 数据源或同步已有连接。",
                }
            )
        if (
            self.settings.app_env != "test"
            and event_broker_configured_backend in {"auto", "redis"}
            and not event_broker_supports_multi_instance
        ):
            blockers.append(
                {
                    "key": "event_broker_multi_instance_not_active",
                    "title": "多实例事件总线尚未激活",
                    "level": "medium" if event_broker_configured_backend == "redis" else "low",
                    "description": (
                        f"当前事件总线配置为 {event_broker_configured_backend}，但实际仍在使用 {event_broker_active_backend}。"
                        "这意味着当前查询事件只能稳定覆盖本进程，暂不适合作为多实例广播的最终验证结论。"
                        + (
                            f" 最近错误：{event_broker_last_error}。"
                            if isinstance(event_broker_last_error, str) and event_broker_last_error
                            else ""
                        )
                    ),
                }
            )
        if scheduler_enabled and not scheduler_running:
            blockers.append(
                {
                    "key": "scheduler_not_running",
                    "title": "调度器当前未处于运行态",
                    "level": "medium",
                    "description": (
                        f"当前调度器配置为 {scheduler_configured_backend}，但实际生效为 {scheduler_active_backend}。"
                        "这会影响定时巡检、告警自动触发和高频轮询稳定性。"
                        + (
                            f" 最近错误：{scheduler_last_error}。"
                            if isinstance(scheduler_last_error, str) and scheduler_last_error
                            else ""
                        )
                    ),
                }
            )
        elif (
            scheduler_configured_backend == "apscheduler"
            and scheduler_active_backend != "apscheduler"
        ):
            blockers.append(
                {
                    "key": "scheduler_apscheduler_fallback",
                    "title": "调度器未进入 APScheduler 主路径",
                    "level": "low",
                    "description": (
                        f"当前调度器配置为 {scheduler_configured_backend}，但实际仍在使用 {scheduler_active_backend}。"
                        "虽然线程轮询仍可工作，但生产化稳定性和持久化演进空间会受限。"
                    ),
                }
            )
        if scheduler_total_failure_count > 0:
            blockers.append(
                {
                    "key": "scheduler_recent_failures",
                    "title": "调度器最近出现执行失败",
                    "level": "low" if scheduler_total_failure_count < 3 else "medium",
                    "description": (
                        f"调度器累计记录到 {scheduler_total_failure_count} 次规则执行失败，"
                        "虽然单条失败已不会中断整轮扫描，但仍建议复盘失败规则和异常原因。"
                    ),
                }
            )
        if llm_status.backend_mode in {"local", "local_api"} and not llm_status.reachable:
            blockers.append(
                {
                    "key": "local_llm_unreachable",
                    "title": "本地模型未连通",
                    "level": "medium",
                    "description": "当前运行模式依赖本地模型，但本地 OpenAI-compatible 服务未正常连通。",
                }
            )
        if failed_session_count > 0:
            blockers.append(
                {
                    "key": "failed_sessions_exist",
                    "title": "近期仍有失败会话",
                    "level": "medium",
                    "description": (
                        f"最近会话窗口中仍有 {failed_session_count} 条失败记录，"
                        "建议优先回查询工作台或审计中心复盘失败类型与修复链。"
                    ),
                }
            )
        if stale_async_failed_session_count > 0:
            blockers.append(
                {
                    "key": "async_failure_state_drift",
                    "title": "存在历史异步失败状态漂移",
                    "level": "medium",
                    "description": (
                        f"当前检测到 {stale_async_failed_session_count} 条会话仍停在 executing/post_processing 等运行态，"
                        "但对应后台任务已经失败。需要先做状态回收，再继续评估失败率和 SLA。"
                    ),
                }
            )
        if approval_semantic_misaligned_session_count > 0:
            blockers.append(
                {
                    "key": "approval_semantic_misalignment",
                    "title": "待审批队列存在语义错位草案",
                    "level": "medium",
                    "description": (
                        f"当前有 {approval_semantic_misaligned_session_count} 条待审批会话把业务指标问题降级成 record_count，"
                        f"其中 {approval_raw_business_object_session_count} 条还落在 raw_* 原始表对象上，建议先驳回再重新生成。"
                    ),
                }
            )
        if approval_duplicate_session_count > 0:
            blockers.append(
                {
                    "key": "approval_duplicate_queue",
                    "title": "待审批队列存在重复题",
                    "level": "low",
                    "description": (
                        f"当前有 {approval_duplicate_session_count} 条待审批会话属于重复问题，"
                        f"覆盖 {approval_duplicate_question_cluster_count} 个重复簇，建议先清理重复项再继续审批。"
                    ),
                }
            )
        if clarify_stale_session_count > 0:
            blockers.append(
                {
                    "key": "clarify_queue_stale",
                    "title": "存在长期未处理的待澄清会话",
                    "level": "low",
                    "description": (
                        f"当前有 {clarify_stale_session_count} 条待澄清会话停留超过 24 小时，"
                        "建议补齐关键槽位或明确关闭，避免长期占用运行态口径。"
                    ),
                }
            )
        if approval_review_required_session_count > 0:
            blockers.append(
                {
                    "key": "approval_review_pressure",
                    "title": "待审批会话仍有重点复核压力",
                    "level": "medium" if approval_review_required_session_count >= 3 else "low",
                    "description": (
                        f"当前有 {approval_review_required_session_count} 条待审批会话需要重点复核，"
                        f"其中 {approval_high_risk_session_count} 条包含高风险步骤，"
                        f"{approval_sensitive_session_count} 条命中敏感字段，"
                        f"{approval_runtime_binding_session_count} 条依赖运行时绑定。"
                    ),
                }
            )
        if repair_pending_followup_session_count > 0:
            blockers.append(
                {
                    "key": "repair_pending_followup",
                    "title": "部分修复会话仍需人工跟进",
                    "level": "medium" if repair_pending_followup_session_count >= 2 else "low",
                    "description": (
                        f"最近有 {repair_pending_followup_session_count} 条触发修复的会话仍停留在澄清或后续跟进状态，"
                        "说明自动修复还没有完全闭环到可执行或可完成结果。"
                    ),
                }
            )
        if runtime_repair_session_count > 0:
            blockers.append(
                {
                    "key": "runtime_repair_pressure",
                    "title": "执行期修复仍有依赖",
                    "level": (
                        "medium"
                        if runtime_repair_session_count >= 3
                        or (
                            isinstance(runtime_repair_recovery_rate_pct, (int, float))
                            and runtime_repair_recovery_rate_pct < 80
                        )
                        else "low"
                    ),
                    "description": (
                        f"最近有 {runtime_repair_session_count} 条会话依赖执行期自动修复，"
                        f"恢复率 {runtime_repair_recovery_rate_pct if isinstance(runtime_repair_recovery_rate_pct, (int, float)) else '待积累'}%，"
                        f"热点集中在 {top_repair_category_label}，建议继续前移到审批前消化。"
                    ),
                }
            )
        if isinstance(completion_sla_rate_pct, (int, float)) and completion_sla_rate_pct < 80:
            blockers.append(
                {
                    "key": "completion_sla_low",
                    "title": "完整完成 SLA 仍偏低",
                    "level": "medium",
                    "description": (
                        f"最近完整完成 25s 达标率为 {completion_sla_rate_pct}%，"
                        "说明系统级响应稳定性仍需继续压缩理解、审批等待或执行阶段耗时。"
                    ),
                }
            )
        if int(query_runtime_metrics.get("long_approval_wait_session_count", 0) or 0) > 0:
            blockers.append(
                {
                    "key": "approval_wait_long",
                    "title": "部分会话审批等待偏长",
                    "level": "low",
                    "description": (
                        f"最近有 {int(query_runtime_metrics.get('long_approval_wait_session_count', 0) or 0)} 条会话审批等待超过 5s，"
                        "建议继续减少人工等待对整体完成时延的影响。"
                    ),
                }
            )

        next_actions = []
        if active_datasource_count == 0:
            next_actions.append(
                {
                    "key": "bootstrap_demo",
                    "label": "初始化演示数据源",
                    "target": "datasource",
                    "reason": "先把演示 MySQL 数据源拉起来，再去查询工作台验证整条 NL->SQL 主链。",
                }
            )
        elif scheduler_enabled and not scheduler_running:
            next_actions.append(
                {
                    "key": "verify_scheduler_runtime",
                    "label": "先恢复调度器运行态",
                    "target": "alerts",
                    "reason": "主动洞察依赖调度器持续扫描规则，当前应先确认调度 backend、运行状态和最近失败原因。",
                }
            )
        elif approval_review_required_session_count > 0:
            next_actions.append(
                {
                    "key": "review_pending_approvals",
                    "label": "先消化待审批高关注会话",
                    "target": "workbench",
                    "reason": (
                        f"当前有 {approval_review_required_session_count} 条待审批会话仍需重点复核，"
                        f"其中 {approval_recommended_reject_session_count} 条建议直接驳回重生、"
                        f"{approval_duplicate_session_count} 条属于重复题，应先清理再继续扩大会话覆盖。"
                    ),
                }
            )
        elif stale_async_failed_session_count > 0:
            next_actions.append(
                {
                    "key": "reconcile_async_failures",
                    "label": "先回收历史异步失败状态",
                    "target": "workbench",
                    "reason": (
                        f"当前检测到 {stale_async_failed_session_count} 条历史异步失败状态漂移，"
                        "应先统一回写失败态，再继续复盘失败链路和 SLA。"
                    ),
                }
            )
        elif failed_session_count > 0:
            next_actions.append(
                {
                    "key": "review_failed_sessions",
                    "label": "优先复盘失败会话",
                    "target": "workbench",
                    "reason": "近期失败会话会直接拖慢项目完成度，优先把失败类型、修复策略和慢点位看清楚。",
                }
            )
        elif runtime_repair_session_count > 0:
            next_actions.append(
                {
                    "key": "reduce_runtime_repair_dependency",
                    "label": "继续压缩执行期修复依赖",
                    "target": "workbench",
                    "reason": (
                        f"最近已有 {runtime_repair_session_count} 条会话在执行期才完成修复，"
                        f"下一步应优先把 {top_repair_category_label} 问题前移到审批前解决。"
                    ),
                }
            )
        elif repair_pending_followup_session_count > 0:
            next_actions.append(
                {
                    "key": "review_pending_repairs",
                    "label": "优先复盘未恢复的修复会话",
                    "target": "workbench",
                    "reason": (
                        f"最近有 {repair_pending_followup_session_count} 条触发修复的会话还没有稳定恢复，"
                        "建议优先看修复尝试、澄清问题和失败上下文。"
                    ),
                }
            )
        elif isinstance(completion_sla_rate_pct, (int, float)) and completion_sla_rate_pct < 80:
            next_actions.append(
                {
                    "key": "tune_runtime_performance",
                    "label": "继续压缩完整完成耗时",
                    "target": "workbench",
                    "reason": "当前系统级 25s 达标率仍偏低，下一步应优先复盘慢会话和审批等待环节。",
                }
            )
        else:
            next_actions.append(
                {
                    "key": "open_workbench",
                    "label": "去查询工作台验证主链",
                    "target": "workbench",
                    "reason": "数据源已就绪，下一步应验证自然语言理解、SQL 执行、图表和洞察输出。",
                }
            )

        if llm_status.reachable:
            next_actions.append(
                {
                    "key": "collect_feedback",
                    "label": "继续沉淀运行反馈",
                    "target": "runtime-feedback",
                    "reason": "本地模型在线后，优先积累真实反馈、图表偏好和修订意见。",
                }
            )
        else:
            next_actions.append(
                {
                    "key": "check_local_llm",
                    "label": "先检查本地模型服务",
                    "target": "local-llm",
                    "reason": "如果你希望走本地 7B 或 local_api 路径，应先恢复本地模型连通性。",
                }
            )
        if clarify_stale_session_count > 0:
            next_actions.append(
                {
                    "key": "resolve_stale_clarifications",
                    "label": "处理长期待澄清会话",
                    "target": "workbench",
                    "reason": f"当前有 {clarify_stale_session_count} 条待澄清会话长期停留，建议补槽或关闭，避免继续污染运行态口径。",
                }
            )

        recommended_commands = [
            {
                "label": "启动本地运行栈",
                "command": ".\\tools\\dev\\start_local_stack.ps1",
                "reason": "一键拉起 PostgreSQL、Redis、MySQL、后端和前端，并尝试自动初始化演示数据源。",
            },
            {
                "label": "验证运行栈",
                "command": "python tools/dev/verify_runtime_stack.py",
                "reason": "确认前端、后端、查询接口和本地模型状态接口都在线。",
            },
            {
                "label": "验证事件总线",
                "command": "python tools/dev/verify_event_broker.py --backend auto",
                "reason": "直接检查 Redis pub/sub 是否已经真正承接跨 broker 事件广播，而不是只停留在配置态。",
            },
            {
                "label": "验证调度器",
                "command": "python tools/dev/verify_scheduler_runtime.py",
                "reason": "直接检查当前后端进程里的调度器是否已进入运行态、运行在哪个 backend，以及最近是否出现规则失败。",
            },
            {
                "label": "本地整链探针",
                "command": "cd apps/api && uv run python scripts/probe_local_full_query.py --backend local_api",
                "reason": "直接验证自然语言理解、SQL、执行、图表和洞察整条链是否贯通。",
            },
            {
                "label": "生成审批积压审查报告",
                "command": "cd apps/api && uv run python scripts/build_approval_queue_review_report.py",
                "reason": "结构化识别待审批/待澄清队列中的重复题、语义错位和陈旧澄清项。",
            },
            {
                "label": "回收历史异步失败状态",
                "command": "cd apps/api && uv run python scripts/reconcile_async_query_failures.py --apply",
                "reason": "把后台任务已失败、会话仍停在运行态的历史问题统一回写为 failed。",
            },
        ]

        metrics = {
            "datasource_count": datasource_count,
            "active_datasource_count": active_datasource_count,
            "session_count": session_count,
            "completed_session_count": completed_session_count,
            "open_alert_count": open_alert_count,
            "backend_mode": llm_status.backend_mode,
            "local_llm_reachable": llm_status.reachable,
            "event_broker_configured_backend": event_broker_configured_backend,
            "event_broker_active_backend": event_broker_active_backend,
            "event_broker_status_reason": event_broker_status.get("status_reason", ""),
            "event_broker_supports_multi_instance": event_broker_supports_multi_instance,
            "event_broker_redis_checked": bool(event_broker_status.get("redis_checked", False)),
            "event_broker_redis_available": bool(event_broker_status.get("redis_available", False)),
            "event_broker_failure_count": event_broker_failure_count,
            "event_broker_last_error": event_broker_last_error,
            "scheduler_enabled": scheduler_enabled,
            "scheduler_configured_backend": scheduler_configured_backend,
            "scheduler_active_backend": scheduler_active_backend,
            "scheduler_running": scheduler_running,
            "scheduler_apscheduler_available": bool(
                scheduler_status.get("apscheduler_available", False)
            ),
            "scheduler_apscheduler_running": bool(
                scheduler_status.get("apscheduler_running", False)
            ),
            "scheduler_thread_alive": bool(scheduler_status.get("thread_alive", False)),
            "scheduler_poll_seconds": int(
                scheduler_status.get("poll_seconds", self.settings.scheduler_poll_seconds)
                or self.settings.scheduler_poll_seconds
            ),
            "scheduler_total_tick_count": int(scheduler_status.get("total_tick_count", 0) or 0),
            "scheduler_total_dispatch_count": int(
                scheduler_status.get("total_dispatch_count", 0) or 0
            ),
            "scheduler_total_failure_count": scheduler_total_failure_count,
            "scheduler_last_tick_started_at": scheduler_status.get("last_tick_started_at"),
            "scheduler_last_tick_finished_at": scheduler_status.get("last_tick_finished_at"),
            "scheduler_last_tick_duration_ms": scheduler_status.get("last_tick_duration_ms"),
            "scheduler_last_rule_scan_count": int(
                scheduler_status.get("last_rule_scan_count", 0) or 0
            ),
            "scheduler_last_dispatch_rule_count": int(
                scheduler_status.get("last_dispatch_rule_count", 0) or 0
            ),
            "scheduler_last_failure_count": int(scheduler_status.get("last_failure_count", 0) or 0),
            "scheduler_last_failed_rule_id": scheduler_status.get("last_failed_rule_id"),
            "scheduler_owner_id": scheduler_status.get("owner_id"),
            "scheduler_last_tick_owner_id": scheduler_status.get("last_tick_owner_id"),
            "scheduler_lock_skip_count": int(scheduler_status.get("lock_skip_count", 0) or 0),
            "scheduler_status_reason": scheduler_status.get("status_reason", ""),
            "scheduler_last_error": scheduler_last_error,
            "scheduler_last_error_at": scheduler_status.get("last_error_at"),
            **scheduler_status,
            **query_runtime_metrics,
            "approval_duplicate_question_cluster_count": approval_duplicate_question_cluster_count,
            "approval_duplicate_session_count": approval_duplicate_session_count,
            "approval_semantic_misaligned_session_count": approval_semantic_misaligned_session_count,
            "approval_default_metric_fallback_session_count": approval_default_metric_fallback_session_count,
            "approval_raw_business_object_session_count": approval_raw_business_object_session_count,
            "approval_recommended_reject_session_count": approval_recommended_reject_session_count,
            "clarify_pending_session_count": clarify_pending_session_count,
            "clarify_stale_session_count": clarify_stale_session_count,
        }

        return SystemRuntimeBriefingRead(
            exported_at=datetime.now(UTC),
            current_stage=current_stage,
            stage_summary=stage_summary,
            blockers=blockers,
            next_actions=next_actions,
            recommended_commands=recommended_commands,
            metrics=metrics,
        )

    def _build_runtime_handoff(
        self, briefing: SystemRuntimeBriefingRead
    ) -> SystemRuntimeHandoffRead:
        metrics = briefing.metrics
        completion_sla_rate_pct = metrics.get("completion_sla_rate_pct")
        operational_highlights: list[dict[str, str]] = []
        if not bool(metrics.get("local_llm_reachable", False)):
            operational_highlights.append(
                {
                    "key": "local_llm",
                    "title": "本地模型当前不可用",
                    "detail": "当前运行模式仍依赖远端或 fallback 路径，若要验证本地 7B 链路，需要先恢复本地模型服务。",
                    "target": "local-llm",
                }
            )
        if isinstance(completion_sla_rate_pct, (int, float)) and completion_sla_rate_pct < 80:
            operational_highlights.append(
                {
                    "key": "performance",
                    "title": "系统级完成 SLA",
                    "detail": (
                        f"最近完整完成 25s 达标率为 {completion_sla_rate_pct}%，"
                        f"平均完整完成耗时 {format_elapsed_metric(metrics.get('avg_time_to_completion_ms'))}。"
                    ),
                    "target": "workbench",
                }
            )
        if int(metrics.get("approval_review_required_session_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "approval_review",
                    "title": "待审批会话需重点复核",
                    "detail": (
                        f"当前有 {int(metrics.get('approval_review_required_session_count', 0) or 0)} 条待审批会话需要重点复核，"
                        f"其中高风险 {int(metrics.get('approval_high_risk_session_count', 0) or 0)} 条、"
                        f"敏感字段 {int(metrics.get('approval_sensitive_session_count', 0) or 0)} 条、"
                        f"运行时绑定 {int(metrics.get('approval_runtime_binding_session_count', 0) or 0)} 条。"
                    ),
                    "target": "workbench",
                }
            )
        if int(metrics.get("approval_semantic_misaligned_session_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "approval_semantic_misalignment",
                    "title": "待审批队列存在语义错位草案",
                    "detail": (
                        f"当前有 {int(metrics.get('approval_semantic_misaligned_session_count', 0) or 0)} 条待审批会话"
                        "把业务指标问题降级成 record_count，建议先驳回再重新生成。"
                    ),
                    "target": "workbench",
                }
            )
        if int(metrics.get("clarify_stale_session_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "clarify_queue_stale",
                    "title": "仍有长期待澄清会话",
                    "detail": (
                        f"当前有 {int(metrics.get('clarify_stale_session_count', 0) or 0)} 条待澄清会话超过 24 小时未处理，"
                        "建议补齐关键槽位或明确关闭。"
                    ),
                    "target": "workbench",
                }
            )
        if int(metrics.get("stale_async_failed_session_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "async_failure_state_drift",
                    "title": "存在历史异步失败状态漂移",
                    "detail": (
                        f"当前仍有 {int(metrics.get('stale_async_failed_session_count', 0) or 0)} 条会话停在运行态，"
                        "但对应后台任务已失败。建议先做状态回收，再复核真实失败会话与 SLA。"
                    ),
                    "target": "workbench",
                }
            )
        if int(metrics.get("runtime_repair_session_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "repair_pressure",
                    "title": "执行期修复仍有压力",
                    "detail": (
                        f"最近有 {int(metrics.get('runtime_repair_session_count', 0) or 0)} 条会话依赖执行期自动修复，"
                        f"热点集中在 {self._repair_category_label(metrics.get('top_runtime_repair_category') or metrics.get('top_repair_category'))}，"
                        "说明还有部分问题没有在审批前被完全消化。"
                    ),
                    "target": "workbench",
                }
            )

        export_targets = [
            {
                "key": "share_md",
                "label": "系统运行分享摘要",
                "path": "/api/system-runtime/export/share.md",
                "filename": "system-runtime-share-latest.md",
                "description": "适合作为运行同步、群内汇报或阶段答辩的一页摘要。",
                "recommended_for": "status_sync,handoff",
            },
            {
                "key": "briefing_md",
                "label": "系统运行简报 MD",
                "path": "/api/system-runtime/export/briefing.md",
                "filename": "system-runtime-briefing-latest.md",
                "description": "聚焦阶段摘要、阻塞项、下一步动作和推荐命令。",
                "recommended_for": "operations,review",
            },
            {
                "key": "handoff_json",
                "label": "系统运行交接 JSON",
                "path": "/api/system-runtime/export/handoff",
                "filename": "system-runtime-handoff-latest.json",
                "description": "结构化运行交接数据，适合自动化工具或二次加工。",
                "recommended_for": "integration,archive",
            },
            {
                "key": "handoff_md",
                "label": "系统运行交接 MD",
                "path": "/api/system-runtime/export/handoff.md",
                "filename": "system-runtime-handoff-latest.md",
                "description": "适合运行交接、值班同步和联调复盘。",
                "recommended_for": "handoff,operations",
            },
            {
                "key": "startup_guide",
                "label": "项目启动文档",
                "path": "/api/system-runtime/export/startup-guide.md",
                "filename": "insightsql-startup-guide.md",
                "description": "适合新环境初始化、本地联调和启动排障。",
                "recommended_for": "startup,onboarding",
            },
            {
                "key": "archive_manifest",
                "label": "系统运行归档清单",
                "path": "/api/system-runtime/export/archive-manifest",
                "filename": "system-runtime-archive-manifest-latest.json",
                "description": "说明归档包里每个文件的用途与推荐阅读顺序。",
                "recommended_for": "handoff,archive",
            },
            {
                "key": "archive_zip",
                "label": "系统运行归档 ZIP",
                "path": "/api/system-runtime/export/archive.zip",
                "filename": "system-runtime-archive-latest.zip",
                "description": "打包分享摘要、简报、交接单、启动文档与归档清单。",
                "recommended_for": "archive,handoff",
            },
        ]
        evidence_summary = {
            "current_stage": briefing.current_stage,
            "datasource_count": metrics.get("datasource_count", 0),
            "active_datasource_count": metrics.get("active_datasource_count", 0),
            "session_count": metrics.get("session_count", 0),
            "completed_session_count": metrics.get("completed_session_count", 0),
            "open_alert_count": metrics.get("open_alert_count", 0),
            "backend_mode": metrics.get("backend_mode", ""),
            "local_llm_reachable": metrics.get("local_llm_reachable", False),
            "event_broker_configured_backend": metrics.get(
                "event_broker_configured_backend", "memory"
            ),
            "event_broker_active_backend": metrics.get("event_broker_active_backend", "memory"),
            "event_broker_supports_multi_instance": metrics.get(
                "event_broker_supports_multi_instance", False
            ),
            "event_broker_failure_count": metrics.get("event_broker_failure_count", 0),
            "event_broker_last_error": metrics.get("event_broker_last_error"),
            "scheduler_enabled": metrics.get("scheduler_enabled", False),
            "scheduler_configured_backend": metrics.get("scheduler_configured_backend", "auto"),
            "scheduler_active_backend": metrics.get("scheduler_active_backend", "disabled"),
            "scheduler_running": metrics.get("scheduler_running", False),
            "scheduler_poll_seconds": metrics.get("scheduler_poll_seconds"),
            "scheduler_total_tick_count": metrics.get("scheduler_total_tick_count", 0),
            "scheduler_total_dispatch_count": metrics.get("scheduler_total_dispatch_count", 0),
            "scheduler_total_failure_count": metrics.get("scheduler_total_failure_count", 0),
            "scheduler_last_tick_duration_ms": metrics.get("scheduler_last_tick_duration_ms"),
            "scheduler_last_rule_scan_count": metrics.get("scheduler_last_rule_scan_count", 0),
            "scheduler_last_dispatch_rule_count": metrics.get(
                "scheduler_last_dispatch_rule_count", 0
            ),
            "scheduler_last_failure_count": metrics.get("scheduler_last_failure_count", 0),
            "scheduler_last_failed_rule_id": metrics.get("scheduler_last_failed_rule_id"),
            "scheduler_owner_id": metrics.get("scheduler_owner_id"),
            "scheduler_last_tick_owner_id": metrics.get("scheduler_last_tick_owner_id"),
            "scheduler_lock_skip_count": metrics.get("scheduler_lock_skip_count", 0),
            "scheduler_last_error": metrics.get("scheduler_last_error"),
            "avg_time_to_completion_ms": metrics.get("avg_time_to_completion_ms"),
            "completion_sla_rate_pct": metrics.get("completion_sla_rate_pct"),
            "repair_activation_session_count": metrics.get("repair_activation_session_count", 0),
            "repair_activation_rate_pct": metrics.get("repair_activation_rate_pct"),
            "repair_recovered_session_count": metrics.get("repair_recovered_session_count", 0),
            "repair_recovery_rate_pct": metrics.get("repair_recovery_rate_pct"),
            "repair_pending_followup_session_count": metrics.get(
                "repair_pending_followup_session_count", 0
            ),
            "preflight_repair_activation_session_count": metrics.get(
                "preflight_repair_activation_session_count", 0
            ),
            "preflight_repair_recovered_session_count": metrics.get(
                "preflight_repair_recovered_session_count", 0
            ),
            "preflight_repair_recovery_rate_pct": metrics.get("preflight_repair_recovery_rate_pct"),
            "runtime_repair_activation_session_count": metrics.get(
                "runtime_repair_activation_session_count", 0
            ),
            "runtime_repair_recovered_session_count": metrics.get(
                "runtime_repair_recovered_session_count", 0
            ),
            "runtime_repair_recovery_rate_pct": metrics.get("runtime_repair_recovery_rate_pct"),
            "preflight_repair_session_count": metrics.get("preflight_repair_session_count", 0),
            "runtime_repair_session_count": metrics.get("runtime_repair_session_count", 0),
            "top_repair_category": metrics.get("top_repair_category"),
            "top_runtime_repair_category": metrics.get("top_runtime_repair_category"),
            "repair_category_counts": metrics.get("repair_category_counts", {}),
            "failed_session_count": metrics.get("failed_session_count", 0),
            "stale_async_failed_session_count": metrics.get("stale_async_failed_session_count", 0),
            "approval_pending_session_count": metrics.get("approval_pending_session_count", 0),
            "approval_review_required_session_count": metrics.get(
                "approval_review_required_session_count", 0
            ),
            "approval_high_risk_session_count": metrics.get("approval_high_risk_session_count", 0),
            "approval_high_scan_session_count": metrics.get("approval_high_scan_session_count", 0),
            "approval_sensitive_session_count": metrics.get("approval_sensitive_session_count", 0),
            "approval_runtime_binding_session_count": metrics.get(
                "approval_runtime_binding_session_count", 0
            ),
            "approval_join_path_risk_session_count": metrics.get(
                "approval_join_path_risk_session_count", 0
            ),
            "approval_duplicate_question_cluster_count": metrics.get(
                "approval_duplicate_question_cluster_count", 0
            ),
            "approval_duplicate_session_count": metrics.get("approval_duplicate_session_count", 0),
            "approval_semantic_misaligned_session_count": metrics.get(
                "approval_semantic_misaligned_session_count", 0
            ),
            "approval_default_metric_fallback_session_count": metrics.get(
                "approval_default_metric_fallback_session_count", 0
            ),
            "approval_raw_business_object_session_count": metrics.get(
                "approval_raw_business_object_session_count", 0
            ),
            "approval_recommended_reject_session_count": metrics.get(
                "approval_recommended_reject_session_count", 0
            ),
            "clarify_pending_session_count": metrics.get("clarify_pending_session_count", 0),
            "clarify_stale_session_count": metrics.get("clarify_stale_session_count", 0),
        }
        return SystemRuntimeHandoffRead(
            exported_at=datetime.now(UTC),
            briefing=briefing,
            operational_highlights=operational_highlights,
            export_targets=export_targets,
            evidence_summary=SystemRuntimeHandoffEvidenceSummaryRead.model_validate(
                evidence_summary
            ),
        )
