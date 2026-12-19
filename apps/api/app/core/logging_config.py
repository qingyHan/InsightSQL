"""结构化日志工具 — 为后端提供 JSON 格式化与 structlog 桥接。

设计要点：
1. **stdlib + structlog 共用一套 handler**：现有 ``logger = logging.getLogger(__name__)``
   调用代码不需要改动，新代码可以用 ``structlog.get_logger(__name__)`` 拿到一致输出。
2. **ContextVar 注入**：`X-Request-Id` / `tenant_id` / `user_id` 通过 contextvar
   ``request_context_vars`` 写入，所有 logger 输出自动包含这些字段。
3. **JSON 模式**（生产）vs **可读模式**（开发）：由 ``configure_logging(json_mode=...)`` 选择。

用法：
    from app.core.logging_config import configure_logging, bind_request_context
    configure_logging(json_mode=True)  # main.py 启动时调用
    # middleware 中：
    token = bind_request_context(request_id="abc", tenant_id="t1", user_id="u1")
    try:
        ...  # downstream
    finally:
        reset_request_context(token)
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from collections.abc import MutableMapping
from datetime import UTC, datetime
from typing import Any

import structlog

# ── ContextVar：每请求一份，所有 logger 输出自动注入 ─────────────────────────
_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "insightsql_request_id", default=None
)
_tenant_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "insightsql_tenant_id", default=None
)
_user_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "insightsql_user_id", default=None
)


def bind_request_context(
    *,
    request_id: str | None = None,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> tuple[contextvars.Token[str | None], contextvars.Token[str | None], contextvars.Token[str | None]]:
    """在当前异步上下文绑定 request 三元组，返回 token 用于 ``reset``。"""
    return (
        _request_id_var.set(request_id),
        _tenant_id_var.set(tenant_id),
        _user_id_var.set(user_id),
    )


def reset_request_context(
    tokens: tuple[
        contextvars.Token[str | None],
        contextvars.Token[str | None],
        contextvars.Token[str | None],
    ],
) -> None:
    """与 ``bind_request_context`` 配对使用，恢复上一层 ContextVar。"""
    rid_token, tid_token, uid_token = tokens
    _request_id_var.reset(rid_token)
    _tenant_id_var.reset(tid_token)
    _user_id_var.reset(uid_token)


def current_request_id() -> str | None:
    """获取当前异步上下文的 request_id（供 handler / response header 使用）。"""
    return _request_id_var.get()


# ── stdlib filter：把 ContextVar 写入 LogRecord，支持常规 logger.info(...) ──
class RequestContextFilter(logging.Filter):
    """注入 request_id / tenant_id / user_id 到所有 LogRecord（若未在 extra 中显式提供）。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id") or getattr(record, "request_id", None) is None:
            record.request_id = _request_id_var.get()
        if not hasattr(record, "tenant_id") or getattr(record, "tenant_id", None) is None:
            record.tenant_id = _tenant_id_var.get()
        if not hasattr(record, "user_id") or getattr(record, "user_id", None) is None:
            record.user_id = _user_id_var.get()
        return True


# ── stdlib formatter ──────────────────────────────────────────────────────
class StructuredJSONFormatter(logging.Formatter):
    """单行 JSON 输出，便于 ELK / CloudWatch / Loki 等日志系统采集。"""

    # 这些字段从 LogRecord 读出（含 RequestContextFilter 注入的 + extra= 传入的）
    _CONTEXT_FIELDS = (
        "request_id",
        "tenant_id",
        "user_id",
        "session_id",
        "datasource_id",
        "stage",
        "duration_ms",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        for key in self._CONTEXT_FIELDS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False, default=str)


class ReadableFormatter(logging.Formatter):
    """开发友好的彩色文本格式（含 request_id 短截位便于本地 trace）。"""

    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[35m",
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        timestamp = datetime.fromtimestamp(record.created, tz=UTC).strftime("%H:%M:%S")
        rid = getattr(record, "request_id", None)
        rid_part = f" [{rid[:8]}]" if isinstance(rid, str) and rid else ""
        prefix = f"{color}{timestamp} [{record.levelname:>7}]{rid_part}{self.RESET}"
        message = record.getMessage()
        formatted = f"{prefix} {record.name}: {message}"
        if record.exc_info and record.exc_info[1] is not None:
            formatted += "\n" + self.formatException(record.exc_info)
        return formatted


# ── structlog 配置：复用 stdlib handler ────────────────────────────────────
def _structlog_context_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """把 ContextVar 注入 structlog event_dict（与 stdlib filter 等效）。"""
    rid = _request_id_var.get()
    tid = _tenant_id_var.get()
    uid = _user_id_var.get()
    if rid is not None and "request_id" not in event_dict:
        event_dict["request_id"] = rid
    if tid is not None and "tenant_id" not in event_dict:
        event_dict["tenant_id"] = tid
    if uid is not None and "user_id" not in event_dict:
        event_dict["user_id"] = uid
    return event_dict


def _configure_structlog(*, json_mode: bool) -> None:
    """让 structlog 输出与 stdlib JSON formatter 一致的字段集。"""
    renderer: Any = (
        structlog.processors.JSONRenderer(serializer=lambda obj, **_: json.dumps(obj, ensure_ascii=False, default=str))
        if json_mode
        else structlog.dev.ConsoleRenderer(colors=True)
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _structlog_context_processor,
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


# ── 公共入口 ───────────────────────────────────────────────────────────────
def configure_logging(*, json_mode: bool = False, level: str = "INFO") -> None:
    """配置全局日志：stdlib handler + RequestContextFilter + structlog。

    Args:
        json_mode: True 时使用 JSON 格式（生产环境），False 时使用可读文本格式。
        level: 日志级别，默认 INFO。
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # 移除已有 handler 避免重复（pytest 多次调用 / lifespan reload）
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredJSONFormatter() if json_mode else ReadableFormatter())
    handler.addFilter(RequestContextFilter())
    root_logger.addHandler(handler)

    # 降低第三方库的日志级别（避免噪声）
    for noisy_logger in ("httpx", "httpcore", "urllib3", "sqlalchemy.engine"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    _configure_structlog(json_mode=json_mode)
