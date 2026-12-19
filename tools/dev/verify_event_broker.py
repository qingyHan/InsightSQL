"""验证 QueryEventBroker 在 memory 或 Redis 后端下的跨实例投递。"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from queue import Empty
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
for path in (ROOT_DIR, API_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.core.config import Settings  # noqa: E402
from app.infrastructure.events.query_event_broker import QueryEventBroker  # noqa: E402


def build_report(
    *,
    configured_backend: str,
    publisher_status: dict[str, Any],
    subscriber_status: dict[str, Any],
    event_received: dict[str, Any] | None,
    elapsed_ms: float | None,
    timeout_ms: int,
    session_id: str,
) -> dict[str, Any]:
    publisher_active_backend = str(publisher_status.get("active_backend") or "memory")
    subscriber_active_backend = str(subscriber_status.get("active_backend") or "memory")
    cross_instance_ready = publisher_active_backend == "redis" and subscriber_active_backend == "redis"
    delivery_ok = isinstance(event_received, dict) and event_received.get("payload", {}).get("session_probe") == session_id

    if delivery_ok:
        summary = "跨 broker 事件投递验证通过，Redis pub/sub 已能承接多实例广播。"
    elif cross_instance_ready:
        summary = "Redis 模式已激活，但跨 broker 事件未在超时时间内送达，需继续排查 Redis 发布/订阅链。"
    else:
        summary = (
            f"当前配置为 {configured_backend}，但 publisher/subscriber 实际生效为 "
            f"{publisher_active_backend}/{subscriber_active_backend}，跨实例广播尚未真正激活。"
        )

    return {
        "ok": delivery_ok,
        "summary": summary,
        "session_id": session_id,
        "configured_backend": configured_backend,
        "timeout_ms": timeout_ms,
        "delivery_elapsed_ms": round(elapsed_ms, 2) if isinstance(elapsed_ms, (int, float)) else None,
        "publisher": publisher_status,
        "subscriber": subscriber_status,
        "event_received": event_received,
        "cross_instance_ready": cross_instance_ready,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify InsightSQL event broker cross-instance delivery.")
    parser.add_argument(
        "--backend",
        choices=("auto", "memory", "redis"),
        default="auto",
        help="Event broker backend used for this verification run.",
    )
    parser.add_argument(
        "--redis-url",
        default=None,
        help="Optional Redis URL override. Defaults to INSIGHTSQL_REDIS_URL or project default.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=3000,
        help="How long to wait for the cross-broker event delivery.",
    )
    args = parser.parse_args()

    base_settings = Settings()
    settings = Settings(
        app_env="development",
        event_broker_backend=args.backend,
        redis_url=args.redis_url or base_settings.redis_url,
    )

    publisher = QueryEventBroker(settings=settings)
    subscriber = QueryEventBroker(settings=settings)
    session_id = f"event-broker-check-{uuid.uuid4().hex[:10]}"
    payload = {
        "event_type": "event_broker_probe",
        "payload": {
            "session_probe": session_id,
            "issued_at": time.time(),
        },
    }

    subscription = subscriber.subscribe(session_id)
    started_at = time.perf_counter()
    received_event: dict[str, Any] | None = None

    try:
        publisher.publish(session_id, payload)
        try:
            received_event = subscription.get(timeout=args.timeout_ms / 1000)
        except Empty:
            received_event = None
    finally:
        subscriber.unsubscribe(session_id, subscription)

    elapsed_ms = (time.perf_counter() - started_at) * 1000
    publisher_status = publisher.describe_status()
    subscriber_status = subscriber.describe_status()
    report = build_report(
        configured_backend=args.backend,
        publisher_status=publisher_status,
        subscriber_status=subscriber_status,
        event_received=received_event,
        elapsed_ms=elapsed_ms,
        timeout_ms=args.timeout_ms,
        session_id=session_id,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
