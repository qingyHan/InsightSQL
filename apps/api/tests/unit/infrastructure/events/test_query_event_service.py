"""查询事件 broker 基础设施测试。

覆盖内存后端、Redis pub/sub 发布订阅、自动降级、发布失败保护和临时故障恢复。
不覆盖真实 Redis 服务、SSE/WebSocket HTTP 边界或查询业务事件内容。
"""

from __future__ import annotations

from queue import Empty, Queue
from time import sleep

from redis.exceptions import RedisError

from app.core.config import Settings
from app.infrastructure.events.query_event_broker import (
    LocalQueueSubscription,
    QueryEventBroker,
    RedisQueueSubscription,
)


class FakeRedisPubSub:
    def __init__(self, redis_client: FakeRedisClient) -> None:
        self.redis_client = redis_client
        self.queue: Queue[str] = Queue()
        self.channel_name: str | None = None
        self.closed = False

    def subscribe(self, channel_name: str) -> None:
        self.channel_name = channel_name
        self.redis_client.subscriptions.setdefault(channel_name, []).append(self)

    def get_message(self, timeout: float = 1.0, **_kwargs) -> dict[str, str] | None:
        try:
            payload = self.queue.get(timeout=timeout)
        except Empty:
            return None
        if self.closed and payload == "__closed__":
            raise RedisError("pubsub closed")
        return {"type": "message", "data": payload}

    def close(self) -> None:
        self.closed = True
        self.queue.put("__closed__")
        if self.channel_name and self in self.redis_client.subscriptions.get(self.channel_name, []):
            self.redis_client.subscriptions[self.channel_name].remove(self)


class FakeRedisClient:
    def __init__(self) -> None:
        self.subscriptions: dict[str, list[FakeRedisPubSub]] = {}

    def ping(self) -> bool:
        return True

    def pubsub(self, **_kwargs) -> FakeRedisPubSub:
        return FakeRedisPubSub(self)

    def publish(self, channel_name: str, payload: str) -> int:
        subscribers = self.subscriptions.get(channel_name, [])
        for subscriber in subscribers:
            subscriber.queue.put(payload)
        return len(subscribers)


class UnavailableRedisClient(FakeRedisClient):
    def ping(self) -> bool:
        raise RedisError("redis offline")


class PublishFailingRedisClient(FakeRedisClient):
    def publish(self, channel_name: str, payload: str) -> int:
        raise RedisError("publish failed")


class FlakyRedisFactory:
    def __init__(self) -> None:
        self.call_count = 0
        self.stable_client = FakeRedisClient()

    def __call__(self) -> FakeRedisClient:
        self.call_count += 1
        if self.call_count == 1:
            return UnavailableRedisClient()
        return self.stable_client


class AttributeErrorOnClosePubSub(FakeRedisPubSub):
    def get_message(self, timeout: float = 1.0, **_kwargs) -> dict[str, str] | None:
        try:
            payload = self.queue.get(timeout=timeout)
        except Empty:
            return None
        if self.closed and payload == "__closed__":
            raise AttributeError("'NoneType' object has no attribute 'recv_into'")
        return {"type": "message", "data": payload}


class AttributeErrorOnCloseRedisClient(FakeRedisClient):
    def pubsub(self, **_kwargs) -> AttributeErrorOnClosePubSub:
        return AttributeErrorOnClosePubSub(self)


def test_query_event_broker_uses_memory_backend_when_requested() -> None:
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="memory", app_env="development"),
    )
    subscription = broker.subscribe("session-1")
    assert isinstance(subscription, LocalQueueSubscription)

    broker.publish("session-1", {"event_type": "state_transition"})
    event = subscription.get(timeout=0.2)
    assert event["event_type"] == "state_transition"
    broker.unsubscribe("session-1", subscription)


def test_query_event_broker_can_publish_via_redis_subscription() -> None:
    fake_redis = FakeRedisClient()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscription = broker.subscribe("session-2")
    assert isinstance(subscription, RedisQueueSubscription)

    broker.publish("session-2", {"event_type": "llm_stage_trace", "payload": {"stage": "understanding"}})
    sleep(0.05)
    event = subscription.get(timeout=0.5)
    assert event["event_type"] == "llm_stage_trace"
    assert event["payload"]["stage"] == "understanding"
    broker.unsubscribe("session-2", subscription)


def test_query_event_broker_can_deliver_events_across_two_brokers_via_redis() -> None:
    fake_redis = FakeRedisClient()
    publisher = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscriber = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )

    subscription = subscriber.subscribe("session-cross")
    assert isinstance(subscription, RedisQueueSubscription)

    publisher.publish("session-cross", {"event_type": "state_transition", "payload": {"stage": "completed"}})
    sleep(0.05)
    event = subscription.get(timeout=0.5)
    assert event["event_type"] == "state_transition"
    assert event["payload"]["stage"] == "completed"
    assert publisher.describe_status()["supports_multi_instance"] is True
    assert subscriber.describe_status()["supports_multi_instance"] is True
    subscriber.unsubscribe("session-cross", subscription)


def test_query_event_broker_auto_backend_falls_back_to_memory_when_redis_is_unavailable() -> None:
    fake_redis = UnavailableRedisClient()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="auto", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscription = broker.subscribe("session-3")
    assert isinstance(subscription, LocalQueueSubscription)

    broker.publish("session-3", {"event_type": "state_transition"})
    event = subscription.get(timeout=0.2)
    assert event["event_type"] == "state_transition"

    status = broker.describe_status()
    assert status["configured_backend"] == "auto"
    assert status["active_backend"] == "memory"
    assert status["redis_available"] is False
    assert status["failure_count"] >= 1
    assert status["status_reason"] == "auto_fallback_memory"
    assert "redis offline" in str(status["last_error"])
    broker.unsubscribe("session-3", subscription)


def test_query_event_broker_keeps_in_process_subscribers_alive_when_redis_publish_fails() -> None:
    fake_redis = PublishFailingRedisClient()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscription = broker.subscribe("session-4")
    assert isinstance(subscription, RedisQueueSubscription)

    broker.publish("session-4", {"event_type": "llm_stage_trace", "payload": {"stage": "execution"}})
    event = subscription.get(timeout=0.5)
    assert event["event_type"] == "llm_stage_trace"
    assert event["payload"]["stage"] == "execution"

    status = broker.describe_status()
    assert status["configured_backend"] == "redis"
    assert status["active_backend"] == "memory"
    assert status["supports_multi_instance"] is False
    assert status["failure_count"] >= 1
    assert "publish failed" in str(status["last_error"])
    broker.unsubscribe("session-4", subscription)


def test_query_event_broker_does_not_mark_redis_unavailable_on_normal_subscription_close() -> None:
    fake_redis = FakeRedisClient()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscription = broker.subscribe("session-close")
    assert isinstance(subscription, RedisQueueSubscription)

    broker.publish("session-close", {"event_type": "state_transition"})
    _ = subscription.get(timeout=0.5)
    broker.unsubscribe("session-close", subscription)
    sleep(0.05)

    status = broker.describe_status()
    assert status["active_backend"] == "redis"
    assert status["redis_available"] is True
    assert status["failure_count"] == 0
    assert status["last_error"] is None


def test_query_event_broker_can_reprobe_after_temporary_redis_failure() -> None:
    flaky_factory = FlakyRedisFactory()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="auto", app_env="development"),
        redis_factory=flaky_factory,
        redis_retry_cooldown_seconds=0.0,
    )

    first_subscription = broker.subscribe("session-reprobe-1")
    assert isinstance(first_subscription, LocalQueueSubscription)
    broker.unsubscribe("session-reprobe-1", first_subscription)

    reprobed_status = broker.describe_status(probe=True)
    assert reprobed_status["active_backend"] == "redis"
    assert reprobed_status["redis_available"] is True

    second_subscription = broker.subscribe("session-reprobe-2")
    assert isinstance(second_subscription, RedisQueueSubscription)
    broker.unsubscribe("session-reprobe-2", second_subscription)


def test_query_event_broker_ignores_close_time_attribute_error() -> None:
    fake_redis = AttributeErrorOnCloseRedisClient()
    broker = QueryEventBroker(
        settings=Settings(_env_file=None, event_broker_backend="redis", app_env="development"),
        redis_factory=lambda: fake_redis,
    )
    subscription = broker.subscribe("session-close-attr")
    assert isinstance(subscription, RedisQueueSubscription)

    broker.publish("session-close-attr", {"event_type": "state_transition"})
    _ = subscription.get(timeout=0.5)
    broker.unsubscribe("session-close-attr", subscription)
    sleep(0.05)

    status = broker.describe_status()
    assert status["active_backend"] == "redis"
    assert status["redis_available"] is True
    assert status["failure_count"] == 0
    assert status["last_error"] is None
