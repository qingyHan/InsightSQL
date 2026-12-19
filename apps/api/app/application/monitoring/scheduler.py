from __future__ import annotations

import socket
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Event, Lock, Thread
from time import perf_counter
from typing import Any
from uuid import uuid4

from redis import Redis
from redis.exceptions import LockError, RedisError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.application.monitoring.service import MonitorService
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.request_context import RequestContext
from app.models.db import MonitorRuleModel
from app.models.enums import MonitorRuleStatus, UserRole

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.interval import IntervalTrigger
except ImportError:  # pragma: no cover - optional dependency path
    BackgroundScheduler = None
    IntervalTrigger = None


class SchedulerService:
    def __init__(
        self,
        *,
        settings=None,
        monitor_service: MonitorService | None = None,
        session_factory: Callable[[], Session] | None = None,
        redis_factory: Callable[[], Redis] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.monitor_service = monitor_service or MonitorService()
        self.session_factory = session_factory or SessionLocal
        self._redis_factory = redis_factory
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._lock = Lock()
        self._redis_state_lock = Lock()
        self._owner_id = f"{socket.gethostname()}-{uuid4().hex[:8]}"
        self._apscheduler: BackgroundScheduler | None = None
        self._active_backend = "disabled"
        self._lock_backend = "thread"
        self._total_tick_count = 0
        self._total_dispatch_count = 0
        self._total_failure_count = 0
        self._last_tick_started_at: datetime | None = None
        self._last_tick_finished_at: datetime | None = None
        self._last_tick_duration_ms: int | None = None
        self._last_rule_scan_count = 0
        self._last_dispatch_rule_count = 0
        self._last_failure_count = 0
        self._lock_skip_count = 0
        self._last_tick_owner_id: str | None = None
        self._last_error: str | None = None
        self._last_error_at: datetime | None = None
        self._last_failed_rule_id: str | None = None
        self._redis_checked = False
        self._redis_available = False
        self._redis_client: Redis | None = None
        self._redis_failure_count = 0
        self._last_lock_status_reason = "thread_lock_default"
        self._last_lock_error: str | None = None
        self._last_lock_error_at: datetime | None = None

    def start(self) -> None:
        if not self.settings.scheduler_enabled or self.settings.app_env == "test":
            self._active_backend = "disabled"
            return
        if (
            self._active_backend == "apscheduler"
            and self._apscheduler
            and self._apscheduler.running
        ):
            return
        if self._active_backend == "thread" and self._thread and self._thread.is_alive():
            return
        if self._should_use_apscheduler():
            self._start_apscheduler()
            return
        self._start_thread_loop()

    def stop(self) -> None:
        if self._apscheduler:
            self._apscheduler.shutdown(wait=False)
            self._apscheduler = None
        if self._thread:
            self._stop_event.set()
            self._thread.join(timeout=2)
            self._thread = None
        self._active_backend = "stopped"

    @property
    def active_backend(self) -> str:
        return self._active_backend

    def describe_status(self) -> dict[str, Any]:
        apscheduler_available = BackgroundScheduler is not None and IntervalTrigger is not None
        apscheduler_running = bool(self._apscheduler and self._apscheduler.running)
        thread_alive = bool(self._thread and self._thread.is_alive())
        running = (
            self.settings.scheduler_enabled
            and self.settings.app_env != "test"
            and (apscheduler_running or thread_alive)
        )

        detail = "调度器当前未启用。"
        status_reason = "disabled"
        if self.settings.app_env == "test":
            detail = "测试环境默认关闭调度线程，避免异步轮询影响测试稳定性。"
            status_reason = "test_env_forces_disabled"
        elif not self.settings.scheduler_enabled:
            detail = "当前已通过配置关闭调度器。"
            status_reason = "scheduler_disabled_by_config"
        elif self._active_backend == "apscheduler" and apscheduler_running:
            detail = "APScheduler 已生效，当前正在后台按固定间隔轮询巡检规则。"
            status_reason = "apscheduler_active"
        elif self._active_backend == "thread" and thread_alive:
            detail = "当前已回退到线程轮询模式，仍可持续扫描到期巡检规则。"
            status_reason = "thread_loop_active"
        elif self.settings.scheduler_mode == "apscheduler" and not apscheduler_available:
            detail = "已配置 APScheduler，但当前环境未安装相关依赖，系统只能回退到线程轮询。"
            status_reason = "apscheduler_dependency_missing"
        elif self._active_backend in {"stopped", "disabled"}:
            detail = "调度器当前未处于运行态。"
            status_reason = "scheduler_not_running"

        return {
            "enabled": self.settings.scheduler_enabled and self.settings.app_env != "test",
            "configured_backend": self.settings.scheduler_mode,
            "active_backend": self._active_backend,
            "running": running,
            "apscheduler_available": apscheduler_available,
            "apscheduler_running": apscheduler_running,
            "thread_alive": thread_alive,
            "poll_seconds": self.settings.scheduler_poll_seconds,
            "configured_lock_backend": self.settings.scheduler_lock_backend,
            "lock_backend": self._lock_backend,
            "redis_checked": self._redis_checked,
            "redis_available": self._redis_available,
            "redis_failure_count": self._redis_failure_count,
            "total_tick_count": self._total_tick_count,
            "total_dispatch_count": self._total_dispatch_count,
            "total_failure_count": self._total_failure_count,
            "last_tick_started_at": self._last_tick_started_at.isoformat()
            if self._last_tick_started_at
            else None,
            "last_tick_finished_at": self._last_tick_finished_at.isoformat()
            if self._last_tick_finished_at
            else None,
            "last_tick_duration_ms": self._last_tick_duration_ms,
            "last_rule_scan_count": self._last_rule_scan_count,
            "last_dispatch_rule_count": self._last_dispatch_rule_count,
            "last_failure_count": self._last_failure_count,
            "owner_id": self._owner_id,
            "last_tick_owner_id": self._last_tick_owner_id,
            "lock_skip_count": self._lock_skip_count,
            "last_error": self._last_error,
            "last_error_at": self._last_error_at.isoformat() if self._last_error_at else None,
            "last_failed_rule_id": self._last_failed_rule_id,
            "last_lock_status_reason": self._last_lock_status_reason,
            "last_lock_error": self._last_lock_error,
            "last_lock_error_at": self._last_lock_error_at.isoformat()
            if self._last_lock_error_at
            else None,
            "status_reason": status_reason,
            "detail": detail,
        }

    def _should_use_apscheduler(self) -> bool:
        if self.settings.scheduler_mode == "thread":
            return False
        if self.settings.scheduler_mode == "apscheduler":
            return BackgroundScheduler is not None
        return BackgroundScheduler is not None

    def _start_thread_loop(self) -> None:
        self._stop_event.clear()
        self._thread = Thread(target=self._run_loop, name="insightsql-scheduler", daemon=True)
        self._thread.start()
        self._active_backend = "thread"

    def _start_apscheduler(self) -> None:
        if BackgroundScheduler is None or IntervalTrigger is None:
            self._start_thread_loop()
            return
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            self._run_due_rules,
            IntervalTrigger(seconds=self.settings.scheduler_poll_seconds),
            id="monitor-rule-dispatch",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=max(self.settings.scheduler_poll_seconds, 30),
        )
        scheduler.start()
        self._apscheduler = scheduler
        self._active_backend = "apscheduler"

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._run_due_rules()
            self._stop_event.wait(self.settings.scheduler_poll_seconds)

    def _run_due_rules(self) -> None:
        tick_lease = self._acquire_tick_lease()
        if tick_lease is None:
            self._lock_skip_count += 1
            return
        started_at = datetime.now(UTC)
        started_at_perf = perf_counter()
        dispatch_count = 0
        failure_count = 0
        scanned_count = 0
        self._last_tick_started_at = started_at
        self._last_tick_owner_id = self._owner_id
        db: Session = self.session_factory()
        try:
            now = datetime.now(UTC)
            # DB 做预过滤
            poll_minutes = max(self.settings.scheduler_poll_seconds / 60, 1)
            db_cutoff = now - timedelta(minutes=poll_minutes)
            rules = (
                db.query(MonitorRuleModel)
                .filter(
                    MonitorRuleModel.status == MonitorRuleStatus.ACTIVE.value,
                    or_(
                        MonitorRuleModel.last_run_at.is_(None),
                        MonitorRuleModel.last_run_at < db_cutoff,
                    ),
                )
                .order_by(MonitorRuleModel.last_run_at.asc().nullsfirst())
                .all()
            )
            scanned_count = len(rules)
            scheduler_actor = RequestContext(user_id="system-scheduler", user_role=UserRole.ADMIN)
            for rule in rules:
                minutes = max(rule.schedule_minutes, 5)
                if rule.last_run_at and rule.last_run_at > now - timedelta(minutes=minutes):
                    continue
                try:
                    self.monitor_service.run_rule(
                        db,
                        rule.id,
                        actor=scheduler_actor,
                        trigger_source="scheduler",
                    )
                    dispatch_count += 1
                except Exception as error:  # noqa: BLE001
                    failure_count += 1
                    self._last_error = str(error)
                    self._last_error_at = datetime.now(UTC)
                    self._last_failed_rule_id = rule.id
        finally:
            finished_at = datetime.now(UTC)
            self._last_tick_finished_at = finished_at
            self._last_tick_duration_ms = max(int((perf_counter() - started_at_perf) * 1000), 0)
            self._last_rule_scan_count = scanned_count
            self._last_dispatch_rule_count = dispatch_count
            self._last_failure_count = failure_count
            self._total_tick_count += 1
            self._total_dispatch_count += dispatch_count
            self._total_failure_count += failure_count
            db.close()
            tick_lease.release()

    def _acquire_tick_lease(self) -> _SchedulerTickLease | None:
        redis_client = self._get_redis_client()
        if redis_client is not None:
            try:
                redis_lock = redis_client.lock(
                    self.settings.scheduler_lock_key,
                    timeout=max(int(self.settings.scheduler_lock_ttl_seconds or 0), 1),
                    blocking_timeout=0,
                    thread_local=False,
                )
                acquired = bool(redis_lock.acquire(blocking=False))
            except RedisError as error:
                self._mark_redis_unavailable(error)
                self._last_lock_status_reason = "redis_failure_fallback_thread"
            except Exception as error:  # noqa: BLE001
                self._mark_redis_unavailable(error)
                self._last_lock_status_reason = "redis_failure_fallback_thread"
            else:
                self._lock_backend = "redis"
                if not acquired:
                    self._last_lock_status_reason = "redis_lock_held"
                    return None
                self._last_lock_status_reason = "redis_lock_acquired"
                self._last_lock_error = None
                return _SchedulerTickLease("redis", lambda: self._release_redis_lock(redis_lock))

        self._lock_backend = "thread"
        if not self._lock.acquire(blocking=False):
            self._last_lock_status_reason = "thread_lock_held"
            return None
        if (
            self.settings.scheduler_lock_backend != "thread"
            and self._redis_checked
            and not self._redis_available
        ):
            self._last_lock_status_reason = "thread_fallback_after_redis_failure"
        else:
            self._last_lock_status_reason = "thread_lock_acquired"
        return _SchedulerTickLease("thread", self._lock.release)

    def _release_redis_lock(self, redis_lock: Any) -> None:
        try:
            redis_lock.release()
        except (RedisError, LockError) as error:
            self._remember_lock_error(error)
        except Exception as error:  # noqa: BLE001
            self._remember_lock_error(error)

    def _remember_lock_error(self, error: Exception | str) -> None:
        self._last_lock_error = str(error)
        self._last_lock_error_at = datetime.now(UTC)

    def _mark_redis_unavailable(self, error: Exception | str) -> None:
        self._redis_checked = True
        self._redis_available = False
        self._redis_client = None
        self._redis_failure_count += 1
        self._remember_lock_error(error)

    def _get_redis_client(self) -> Redis | None:
        if self.settings.scheduler_lock_backend == "thread" or self.settings.app_env == "test":
            self._lock_backend = "thread"
            return None
        if self._redis_checked:
            return self._redis_client if self._redis_available else None
        with self._redis_state_lock:
            if self._redis_checked:
                return self._redis_client if self._redis_available else None
            self._redis_checked = True
            try:
                client = (
                    self._redis_factory()
                    if self._redis_factory
                    else Redis.from_url(
                        self.settings.redis_url,
                        decode_responses=True,
                        socket_connect_timeout=0.2,
                        socket_timeout=0.5,
                    )
                )
                client.ping()
            except RedisError as error:
                self._mark_redis_unavailable(error)
                return None
            except Exception as error:  # noqa: BLE001
                self._mark_redis_unavailable(error)
                return None
            self._redis_available = True
            self._redis_client = client
            self._last_lock_error = None
            return client


class _SchedulerTickLease:
    def __init__(self, backend: str, release: Callable[[], None]) -> None:
        self.backend = backend
        self._release = release

    def release(self) -> None:
        self._release()


scheduler_service = SchedulerService()
