from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC
from queue import Full, Queue
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings


class LocalQueueSubscription:
    def __init__(self, queue: Queue[dict[str, Any]]) -> None:
        self._queue = queue

    def get(self, block: bool = True, timeout: float | None = None) -> dict[str, Any]:
        return self._queue.get(block=block, timeout=timeout)

    def close(self) -> None:
        return None


class RedisQueueSubscription:
    def __init__(
        self,
        queue: Queue[dict[str, Any]],
        redis_client: Redis,
        channel_name: str,
        disconnect_callback: Callable[[Exception | str], None] | None = None,
    ) -> None:
        self._queue = queue
        self._pubsub = redis_client.pubsub(ignore_subscribe_messages=True)
        self._pubsub.subscribe(channel_name)
        self._disconnect_callback = disconnect_callback
        self._stop_event = Event()
        self._thread = Thread(target=self._listen, name=f"event-broker-{channel_name}", daemon=True)
        self._thread.start()

    def _listen(self) -> None:
        while not self._stop_event.is_set():
            try:
                message = self._pubsub.get_message(timeout=1.0)
            except RedisError as error:
                if self._stop_event.is_set():
                    break
                if self._disconnect_callback is not None:
                    self._disconnect_callback(error)
                break
            except Exception as error:  # noqa: BLE001
                if self._stop_event.is_set():
                    break
                if self._disconnect_callback is not None:
                    self._disconnect_callback(error)
                break
            if not message:
                continue
            data = message.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            if not isinstance(data, str):
                continue
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            try:
                self._queue.put_nowait(payload)
            except Full:
                continue

    def get(self, block: bool = True, timeout: float | None = None) -> dict[str, Any]:
        return self._queue.get(block=block, timeout=timeout)

    def close(self) -> None:
        self._stop_event.set()
        try:
            self._pubsub.close()
        except RedisError:
            pass
        self._thread.join(timeout=1.5)


class QueryEventBroker:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        redis_factory: Callable[[], Redis] | None = None,
        redis_retry_cooldown_seconds: float = 5.0,
    ) -> None:
        self.settings = settings or get_settings()
        self._redis_factory = redis_factory
        self._redis_retry_cooldown_seconds = max(float(redis_retry_cooldown_seconds), 0.0)
        self._subscriptions: dict[str, list[Queue[dict[str, Any]]]] = defaultdict(list)
        self._lock = Lock()
        self._redis_client: Redis | None = None
        self._redis_checked = False
        self._redis_available = False
        self._redis_last_probe_monotonic: float | None = None
        self._redis_failure_count = 0
        self._last_redis_error: str | None = None

    def subscribe(self, session_id: str) -> LocalQueueSubscription | RedisQueueSubscription:
        queue: Queue[dict[str, Any]] = Queue(maxsize=200)
        with self._lock:
            self._subscriptions[session_id].append(queue)
        redis_client = self._get_redis_client()
        if redis_client is not None:
            return RedisQueueSubscription(
                queue,
                redis_client,
                self._channel_name(session_id),
                disconnect_callback=self._mark_redis_unavailable,
            )
        return LocalQueueSubscription(queue)

    def unsubscribe(
        self, session_id: str, subscription: LocalQueueSubscription | RedisQueueSubscription
    ) -> None:
        subscription.close()
        with self._lock:
            subscribers = self._subscriptions.get(session_id, [])
            if subscription._queue in subscribers:
                subscribers.remove(subscription._queue)
            if not subscribers and session_id in self._subscriptions:
                del self._subscriptions[session_id]

    def publish(self, session_id: str, event: dict[str, Any]) -> None:
        redis_client = self._get_redis_client()
        if redis_client is not None:
            try:
                redis_client.publish(
                    self._channel_name(session_id), json.dumps(event, ensure_ascii=False)
                )
                return
            except RedisError as error:
                self._mark_redis_unavailable(error)
        with self._lock:
            subscribers = list(self._subscriptions.get(session_id, []))
        for queue in subscribers:
            try:
                queue.put_nowait(event)
            except Full:
                continue

    def describe_status(self, *, probe: bool = False) -> dict[str, Any]:
        if probe:
            self._get_redis_client(force_reprobe=True)

        configured_backend = self.settings.event_broker_backend
        active_backend = "memory"
        status_reason = "memory_configured"
        detail = "当前已显式配置为进程内事件总线。"

        if self.settings.app_env == "test":
            status_reason = "test_env_forces_memory"
            detail = "测试环境默认强制使用进程内事件总线，避免外部 Redis 依赖影响测试稳定性。"
        elif configured_backend == "memory":
            status_reason = "memory_configured"
            detail = "当前已显式配置为进程内事件总线。"
        elif self._redis_available and self._redis_client is not None:
            active_backend = "redis"
            status_reason = (
                "redis_active" if configured_backend == "redis" else "auto_promoted_to_redis"
            )
            detail = "Redis pub/sub 已生效，可支撑多实例下的查询事件广播。"
        elif configured_backend == "redis":
            status_reason = "redis_unavailable"
            detail = "已显式配置 Redis 事件总线，但当前 Redis 不可用，系统已回退到进程内事件分发。"
        elif configured_backend == "auto":
            status_reason = "auto_fallback_memory" if self._redis_checked else "auto_pending_probe"
            detail = (
                "当前 auto 模式尚未探测到可用 Redis，系统暂以进程内事件分发承接当前订阅。"
                if self._redis_checked
                else "当前 auto 模式尚未触发 Redis 探测，首次订阅或发布后会确定是否升级到 Redis pub/sub。"
            )

        return {
            "configured_backend": configured_backend,
            "active_backend": active_backend,
            "redis_checked": self._redis_checked,
            "redis_available": self._redis_available,
            "supports_multi_instance": active_backend == "redis",
            "failure_count": self._redis_failure_count,
            "last_error": self._last_redis_error,
            "status_reason": status_reason,
            "detail": detail,
        }

    def _channel_name(self, session_id: str) -> str:
        return f"insightsql:query-events:{session_id}"

    def _mark_redis_unavailable(self, error: Exception | str) -> None:
        self._redis_checked = True
        self._redis_available = False
        self._redis_client = None
        self._redis_last_probe_monotonic = monotonic()
        self._redis_failure_count += 1
        self._last_redis_error = str(error)

    def _should_retry_redis_probe(self, *, force_reprobe: bool) -> bool:
        if force_reprobe:
            return True
        if self._redis_available:
            return True
        if self._redis_last_probe_monotonic is None:
            return True
        return (
            monotonic() - self._redis_last_probe_monotonic
        ) >= self._redis_retry_cooldown_seconds

    def _get_redis_client(self, *, force_reprobe: bool = False) -> Redis | None:
        # 快速路径：无需加锁（memory 模式 / 已完成初始化）
        if self.settings.event_broker_backend == "memory" or self.settings.app_env == "test":
            return None
        if self._redis_checked and not self._should_retry_redis_probe(force_reprobe=force_reprobe):
            return self._redis_client if self._redis_available else None
        # 慢速路径：首次初始化，加锁防并发（double-checked locking）
        with self._lock:
            if self._redis_checked and not self._should_retry_redis_probe(
                force_reprobe=force_reprobe
            ):
                return self._redis_client if self._redis_available else None
            self._redis_checked = True
            self._redis_last_probe_monotonic = monotonic()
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
            except Exception as error:
                self._mark_redis_unavailable(error)
                return None
            if (
                self.settings.event_broker_backend == "redis"
                or self.settings.event_broker_backend == "auto"
            ):
                self._redis_available = True
                self._redis_client = client
                self._redis_last_probe_monotonic = monotonic()
                self._last_redis_error = None
                return client
            self._redis_available = False
            self._redis_client = None
            return None


query_event_broker = QueryEventBroker()


def publish_trace_event(
    session_id: str,
    *,
    stage: str,
    trace: dict[str, Any] | None,
) -> None:
    """发布 LLM 阶段追踪事件到事件总线（模块级函数，消除 service 间的重复实现）。"""
    if not isinstance(trace, dict) or not trace:
        return
    from datetime import datetime

    query_event_broker.publish(
        session_id,
        {
            "event_type": "llm_stage_trace",
            "session_id": session_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "payload": {
                "stage": stage,
                **trace,
            },
        },
    )
