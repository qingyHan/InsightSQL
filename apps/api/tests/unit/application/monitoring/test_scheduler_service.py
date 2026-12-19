"""monitoring application 调度服务测试。

覆盖到期规则调度、APScheduler/thread fallback、单规则失败隔离和 Redis tick lock。
不覆盖真实长时间后台调度进程。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError

from app.application.monitoring.scheduler import SchedulerService
from app.core.config import Settings


@dataclass
class FakeRule:
    id: str
    schedule_minutes: int
    last_run_at: datetime | None = None
    updated_at: datetime | None = None


class FakeQuery:
    def __init__(self, rules: list[FakeRule]) -> None:
        self.rules = rules

    def filter(self, *_args, **_kwargs) -> FakeQuery:
        return self

    def order_by(self, *_args, **_kwargs) -> FakeQuery:
        return self

    def all(self) -> list[FakeRule]:
        return self.rules


class FakeSession:
    def __init__(self, rules: list[FakeRule]) -> None:
        self.rules = rules
        self.closed = False

    def query(self, *_args, **_kwargs) -> FakeQuery:
        return FakeQuery(self.rules)

    def close(self) -> None:
        self.closed = True


class RecordingMonitorService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def run_rule(self, _db, rule_id: str, *, actor, trigger_source: str) -> None:  # type: ignore[no-untyped-def]
        self.calls.append((rule_id, trigger_source))
        assert actor.user_id == "system-scheduler"


class FlakyMonitorService(RecordingMonitorService):
    def __init__(self, failing_rule_id: str) -> None:
        super().__init__()
        self.failing_rule_id = failing_rule_id

    def run_rule(self, _db, rule_id: str, *, actor, trigger_source: str) -> None:  # type: ignore[no-untyped-def]
        if rule_id == self.failing_rule_id:
            raise RuntimeError(f"rule failed: {rule_id}")
        super().run_rule(_db, rule_id, actor=actor, trigger_source=trigger_source)


class FakeRedisLock:
    def __init__(self, state: dict[str, bool], name: str) -> None:
        self._state = state
        self._name = name

    def acquire(self, blocking: bool = False, **_kwargs) -> bool:
        if self._state.get(self._name):
            return False
        self._state[self._name] = True
        return True

    def release(self) -> None:
        if not self._state.get(self._name):
            raise RedisError("lock not held")
        self._state[self._name] = False


class FakeRedisClient:
    def __init__(self) -> None:
        self._state: dict[str, bool] = {}

    def ping(self) -> bool:
        return True

    def lock(self, name: str, **_kwargs) -> FakeRedisLock:
        return FakeRedisLock(self._state, name)


class UnavailableRedisClient(FakeRedisClient):
    def ping(self) -> bool:
        raise RedisError("redis offline")


def test_scheduler_service_runs_due_rules_only() -> None:
    now = datetime.now(UTC)
    due_rule = FakeRule(id="due-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=120))
    fresh_rule = FakeRule(id="fresh-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=10))
    never_run_rule = FakeRule(id="never-run", schedule_minutes=60, last_run_at=None)

    sessions: list[FakeSession] = []

    def session_factory() -> FakeSession:
        session = FakeSession([due_rule, fresh_rule, never_run_rule])
        sessions.append(session)
        return session

    monitor_service = RecordingMonitorService()
    settings = Settings(
        _env_file=None,
        app_env="development",
        scheduler_enabled=True,
        scheduler_mode="thread",
        scheduler_poll_seconds=1,
    )
    scheduler = SchedulerService(
        settings=settings,
        monitor_service=monitor_service,
        session_factory=session_factory,
    )

    scheduler._run_due_rules()

    assert monitor_service.calls == [("due-rule", "scheduler"), ("never-run", "scheduler")]
    assert sessions and sessions[0].closed is True


def test_scheduler_service_prefers_apscheduler_when_available() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        scheduler_enabled=True,
        scheduler_mode="apscheduler",
        scheduler_poll_seconds=1,
    )
    scheduler = SchedulerService(settings=settings)
    scheduler._run_due_rules = lambda: None  # type: ignore[method-assign]

    scheduler.start()
    try:
        assert scheduler.active_backend == "apscheduler"
    finally:
        scheduler.stop()


def test_scheduler_service_can_fall_back_to_thread_loop() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        scheduler_enabled=True,
        scheduler_mode="thread",
        scheduler_poll_seconds=1,
    )
    scheduler = SchedulerService(settings=settings)
    ticks: list[str] = []
    scheduler._run_due_rules = lambda: ticks.append("tick")  # type: ignore[method-assign]

    scheduler.start()
    try:
        time.sleep(0.05)
        assert scheduler.active_backend == "thread"
    finally:
        scheduler.stop()


def test_scheduler_service_continues_other_rules_when_one_rule_fails() -> None:
    now = datetime.now(UTC)
    bad_rule = FakeRule(id="bad-rule", schedule_minutes=60, last_run_at=None)
    good_rule = FakeRule(id="good-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=120))

    def session_factory() -> FakeSession:
        return FakeSession([bad_rule, good_rule])

    monitor_service = FlakyMonitorService("bad-rule")
    scheduler = SchedulerService(
        settings=Settings(_env_file=None, app_env="development", scheduler_enabled=True, scheduler_mode="thread", scheduler_poll_seconds=1),
        monitor_service=monitor_service,
        session_factory=session_factory,
    )

    scheduler._run_due_rules()
    status = scheduler.describe_status()

    assert monitor_service.calls == [("good-rule", "scheduler")]
    assert status["total_tick_count"] == 1
    assert status["total_dispatch_count"] == 1
    assert status["total_failure_count"] == 1
    assert status["last_failure_count"] == 1
    assert status["last_failed_rule_id"] == "bad-rule"
    assert "bad-rule" in str(status["last_error"])


def test_scheduler_service_uses_redis_tick_lock_when_available() -> None:
    now = datetime.now(UTC)
    due_rule = FakeRule(id="due-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=120))
    fake_redis = FakeRedisClient()
    monitor_service = RecordingMonitorService()

    def session_factory() -> FakeSession:
        return FakeSession([due_rule])

    scheduler = SchedulerService(
        settings=Settings(
            _env_file=None,
            app_env="development",
            scheduler_enabled=True,
            scheduler_mode="thread",
            scheduler_lock_backend="redis",
            scheduler_poll_seconds=1,
        ),
        monitor_service=monitor_service,
        session_factory=session_factory,
        redis_factory=lambda: fake_redis,
    )

    scheduler._run_due_rules()
    status = scheduler.describe_status()

    assert monitor_service.calls == [("due-rule", "scheduler")]
    assert status["lock_backend"] == "redis"
    assert status["redis_available"] is True
    assert status["last_lock_status_reason"] == "redis_lock_acquired"


def test_scheduler_service_skips_tick_when_redis_lock_is_already_held() -> None:
    now = datetime.now(UTC)
    due_rule = FakeRule(id="due-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=120))
    fake_redis = FakeRedisClient()
    fake_redis.lock("insightsql:scheduler:due-rules").acquire(blocking=False)
    monitor_service = RecordingMonitorService()

    def session_factory() -> FakeSession:
        return FakeSession([due_rule])

    scheduler = SchedulerService(
        settings=Settings(
            _env_file=None,
            app_env="development",
            scheduler_enabled=True,
            scheduler_mode="thread",
            scheduler_lock_backend="redis",
            scheduler_poll_seconds=1,
        ),
        monitor_service=monitor_service,
        session_factory=session_factory,
        redis_factory=lambda: fake_redis,
    )

    scheduler._run_due_rules()
    status = scheduler.describe_status()

    assert monitor_service.calls == []
    assert status["lock_backend"] == "redis"
    assert status["lock_skip_count"] == 1
    assert status["last_lock_status_reason"] == "redis_lock_held"


def test_scheduler_service_falls_back_to_thread_lock_when_redis_is_unavailable() -> None:
    now = datetime.now(UTC)
    due_rule = FakeRule(id="due-rule", schedule_minutes=60, last_run_at=now - timedelta(minutes=120))
    fake_redis = UnavailableRedisClient()
    monitor_service = RecordingMonitorService()

    def session_factory() -> FakeSession:
        return FakeSession([due_rule])

    scheduler = SchedulerService(
        settings=Settings(
            _env_file=None,
            app_env="development",
            scheduler_enabled=True,
            scheduler_mode="thread",
            scheduler_lock_backend="auto",
            scheduler_poll_seconds=1,
        ),
        monitor_service=monitor_service,
        session_factory=session_factory,
        redis_factory=lambda: fake_redis,
    )

    scheduler._run_due_rules()
    status = scheduler.describe_status()

    assert monitor_service.calls == [("due-rule", "scheduler")]
    assert status["lock_backend"] == "thread"
    assert status["redis_available"] is False
    assert status["redis_failure_count"] >= 1
    assert status["last_lock_status_reason"] == "thread_fallback_after_redis_failure"
    assert "redis offline" in str(status["last_lock_error"])
