"""请求上下文中间件。

职责：
  1. 为每个请求生成唯一 Request-Id（若客户端未提供）
  2. 在响应头上回写 X-Request-Id（便于前端和运维 trace）
  3. 保留客户端提供的 X-Request-Id 作为幂等追踪标识
  4. 把 ``request_id`` 绑入 ``logging_config`` 的 ContextVar，让该请求生命周期
     内的所有 logger 输出自动包含 ``request_id``，与 Prometheus metrics / 审计
     日志由同一标识串联。
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging_config import bind_request_context, reset_request_context


class RequestIdMiddleware(BaseHTTPMiddleware):
    """保证每个请求都有 X-Request-Id，并回写到响应头 + 日志 ContextVar。"""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable],
    ):
        incoming = request.headers.get("x-request-id") or request.headers.get("X-Request-Id")
        request_id = incoming or uuid.uuid4().hex
        # 把 request_id 注入 request.state 便于 handler 拿到
        request.state.request_id = request_id

        # 绑定请求上下文，让该请求中所有 logger / 审计写入自动包含 request_id。
        # tenant_id / user_id 由后续 dependencies（require_roles → RequestContext）
        # 解析后再次绑定；此处仅绑 request_id 以便最早期中间件日志可见。
        tokens = bind_request_context(request_id=request_id)
        try:
            response = await call_next(request)
        finally:
            reset_request_context(tokens)
        # 避免覆盖已有（例如下游手动设置的）
        if "x-request-id" not in {k.lower() for k in response.headers.keys()}:
            response.headers["X-Request-Id"] = request_id
        return response
