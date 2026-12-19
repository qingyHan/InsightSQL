"""轻量级 API 速率限制中间件。

采用 in-process token bucket 算法，按 (actor_id, path_prefix) 维度限流。
设计目标：
  - 零外部依赖（不依赖 Redis），单进程够用
  - 生产环境多实例场景下，可替换为 Redis 实现而接口不变
  - 默认策略：全局放宽，仅对 write/mutation/LLM 高成本端点限流
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


@dataclass
class TokenBucket:
    """每个 key 一个桶。"""

    capacity: float
    refill_rate_per_sec: float
    tokens: float = field(default=0.0)
    last_refill_ts: float = field(default_factory=time.monotonic)

    def try_consume(self, amount: float = 1.0) -> bool:
        now = time.monotonic()
        elapsed = now - self.last_refill_ts
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate_per_sec)
        self.last_refill_ts = now
        if self.tokens >= amount:
            self.tokens -= amount
            return True
        return False


@dataclass
class RateLimitRule:
    path_prefix: str
    capacity: float  # 桶容量（允许突发的请求数）
    refill_per_sec: float  # 每秒回填速率


# 默认规则：只对昂贵端点限流
DEFAULT_RULES: list[RateLimitRule] = [
    # LLM 查询类：每秒 2 次，允许 5 次突发
    RateLimitRule(path_prefix="/api/query-sessions", capacity=5.0, refill_per_sec=2.0),
    # 审批/执行异步任务：每秒 3 次，允许 10 次突发
    RateLimitRule(path_prefix="/api/tasks", capacity=10.0, refill_per_sec=3.0),
    # 数据源同步：每分钟 6 次（重操作）
    RateLimitRule(path_prefix="/api/datasources", capacity=6.0, refill_per_sec=0.1),
    # 训练运维刷新：每分钟 4 次
    RateLimitRule(path_prefix="/api/training-ops", capacity=4.0, refill_per_sec=0.07),
]


class RateLimitMiddleware(BaseHTTPMiddleware):
    """基于 (actor, path_prefix) 的速率限制中间件。

    actor 识别顺序：
      1) X-Actor-Id header
      2) 客户端 IP（host）
      3) "anonymous"
    """

    def __init__(
        self,
        app,
        *,
        rules: list[RateLimitRule] | None = None,
        enabled: bool = True,
    ) -> None:
        super().__init__(app)
        self.rules = rules if rules is not None else DEFAULT_RULES
        self.enabled = enabled
        self._buckets: dict[tuple[str, str], TokenBucket] = {}
        self._lock = asyncio.Lock()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable],
    ):
        if not self.enabled:
            return await call_next(request)

        # GET/OPTIONS/HEAD 读操作不限流，保持工作台流畅
        if request.method in ("GET", "OPTIONS", "HEAD"):
            return await call_next(request)

        path = request.url.path
        matched = next((r for r in self.rules if path.startswith(r.path_prefix)), None)
        if matched is None:
            return await call_next(request)

        actor = (
            request.headers.get("x-actor-id")
            or (request.client.host if request.client else None)
            or "anonymous"
        )
        bucket_key = (actor, matched.path_prefix)

        async with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is None:
                bucket = TokenBucket(
                    capacity=matched.capacity,
                    refill_rate_per_sec=matched.refill_per_sec,
                    tokens=matched.capacity,
                )
                self._buckets[bucket_key] = bucket
            allowed = bucket.try_consume()

        if not allowed:
            retry_after = max(1, int(1.0 / matched.refill_per_sec)) if matched.refill_per_sec > 0 else 60
            return JSONResponse(
                status_code=429,
                content={
                    "error": "RATE_LIMITED",
                    "message": "请求过于频繁，请稍后再试",
                    "status": 429,
                    "detail": {
                        "path_prefix": matched.path_prefix,
                        "capacity": matched.capacity,
                        "refill_per_sec": matched.refill_per_sec,
                    },
                    "path": path,
                    "method": request.method,
                },
                headers={"Retry-After": str(retry_after)},
            )

        return await call_next(request)
