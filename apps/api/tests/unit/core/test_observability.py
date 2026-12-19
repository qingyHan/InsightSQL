"""观测性最小起点回归测试。

覆盖：
- ``/metrics`` 端点可访问、返回 Prometheus 文本格式、含 RED 三件套核心指标。
- 结构化日志（JSON 模式）含 ``request_id`` 字段（来自 RequestIdMiddleware）。
- ``X-Request-Id`` 响应头回写。
- ``configure_logging`` 幂等（多次调用不产生重复 handler）。
- structlog wrapper 与 stdlib logger 输出共用一套 handler。
"""

from __future__ import annotations

import io
import json
import logging

import structlog

from app.core.logging_config import (
    StructuredJSONFormatter,
    bind_request_context,
    configure_logging,
    current_request_id,
    reset_request_context,
)
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from tests.utils.client import TestClient

# ── /metrics 端点 ──────────────────────────────────────────────────────────


def test_metrics_endpoint_returns_prometheus_format() -> None:
    """``/metrics`` 应返回 Prometheus 文本格式 200 + 含 ``http_requests_total`` 计数器。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)

        # 触发一次 /health 调用产生一些指标
        client.get("/health")

        response = client.get("/metrics")
        assert response.status_code == 200
        body = response.text
        # prometheus-fastapi-instrumentator 默认指标
        assert "http_requests_total" in body or "http_request_duration" in body, (
            "Prometheus 指标中应包含 http_requests / duration"
        )
        # 应包含至少一个 HELP 注释（Prometheus 文本格式特征）
        assert "# HELP" in body, "Prometheus 输出应含 # HELP 行"
        assert "# TYPE" in body, "Prometheus 输出应含 # TYPE 行"


def test_metrics_endpoint_excluded_handlers_not_counted() -> None:
    """``/metrics`` 与 ``/health`` 自身不计入指标，避免自我递归 inflate。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        client.get("/metrics")
        client.get("/health")
        # 第二次拉指标，不应看到 handler="/metrics" 或 handler="/health" 的统计
        body = client.get("/metrics").text
        assert 'handler="/metrics"' not in body, "/metrics 自身不应计入指标"
        assert 'handler="/health"' not in body, "/health 探活不应计入指标"


# ── X-Request-Id 中间件 ────────────────────────────────────────────────────


def test_request_id_header_returned() -> None:
    """每个响应必须含 ``X-Request-Id`` 头（全链路 trace 的凭证）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        response = client.get("/health")
        assert response.status_code == 200
        rid = response.headers.get("X-Request-Id") or response.headers.get("x-request-id")
        assert rid, "X-Request-Id 应在响应头存在"
        # request_id 应为 32 位 hex（uuid4().hex）或客户端提供的任意非空字符串
        assert len(rid) >= 8


def test_client_provided_request_id_preserved() -> None:
    """客户端提供 X-Request-Id 时，服务器应原样回写（用于全链路 trace 串联）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        provided = "client-trace-id-12345"
        response = client.get("/health", headers={"X-Request-Id": provided})
        assert response.status_code == 200
        echoed = response.headers.get("X-Request-Id") or response.headers.get("x-request-id")
        assert echoed == provided


# ── ContextVar 注入 ────────────────────────────────────────────────────────


def test_bind_request_context_propagates_to_logger_record() -> None:
    """``bind_request_context`` 应让后续 ``logger.info(...)`` 输出自动包含 request_id。"""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(StructuredJSONFormatter())

    # 重要：configure_logging 内部已加 RequestContextFilter，但本测试直接构造
    # 一个 handler 来 capture，需要手动加 filter 才能复现产线行为。
    from app.core.logging_config import RequestContextFilter

    handler.addFilter(RequestContextFilter())

    logger = logging.getLogger("test_observability_bind")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    tokens = bind_request_context(
        request_id="rid-abc-1234", tenant_id="tenant-x", user_id="user-y"
    )
    try:
        logger.info("ctxvar test event")
        assert current_request_id() == "rid-abc-1234"
    finally:
        reset_request_context(tokens)
        assert current_request_id() is None  # 已 reset

    output = buffer.getvalue().strip()
    payload = json.loads(output)
    assert payload["message"] == "ctxvar test event"
    assert payload["request_id"] == "rid-abc-1234"
    assert payload["tenant_id"] == "tenant-x"
    assert payload["user_id"] == "user-y"


def test_logger_without_bound_context_omits_request_id() -> None:
    """未绑定 ContextVar 时，log 输出不应包含 request_id 字段（避免 None 混淆）。"""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(StructuredJSONFormatter())

    from app.core.logging_config import RequestContextFilter

    handler.addFilter(RequestContextFilter())

    logger = logging.getLogger("test_observability_noctx")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    logger.info("no ctx event")

    payload = json.loads(buffer.getvalue().strip())
    assert payload["message"] == "no ctx event"
    assert "request_id" not in payload


# ── configure_logging 幂等 ─────────────────────────────────────────────────


def test_configure_logging_is_idempotent() -> None:
    """多次调用 ``configure_logging`` 不应叠加 handler，避免日志重复输出。"""
    configure_logging(json_mode=True)
    handlers_first = list(logging.getLogger().handlers)
    configure_logging(json_mode=True)
    handlers_second = list(logging.getLogger().handlers)
    # handler 数量应保持稳定；不应每次 +1
    assert len(handlers_second) == len(handlers_first)
    # 还原默认便于其它测试使用 ReadableFormatter
    configure_logging(json_mode=False)


# ── structlog 桥接 ────────────────────────────────────────────────────────


def test_structlog_logger_outputs_request_id_when_bound(capsys) -> None:
    """structlog wrapper 与 stdlib 共用 handler，绑定 ContextVar 后输出含 request_id。"""
    configure_logging(json_mode=True)
    log = structlog.get_logger("test_observability_structlog")

    tokens = bind_request_context(request_id="rid-structlog-9999")
    try:
        log.info("structlog event", extra_kv="hello")
    finally:
        reset_request_context(tokens)

    captured = capsys.readouterr()
    output = captured.out + captured.err
    # 至少应有一行 JSON 含 request_id；structlog 输出可能与 stdlib 共用一行
    assert "rid-structlog-9999" in output, (
        "structlog 输出应包含 ContextVar 注入的 request_id"
    )
    # 还原默认便于其它测试使用 ReadableFormatter
    configure_logging(json_mode=False)


# ── /metrics 内容质量 ──────────────────────────────────────────────────────


def test_metrics_includes_red_indicators() -> None:
    """``/metrics`` 应含 RED 三件套核心指标行（含至少 method 或 handler 标签）。

    prometheus-fastapi-instrumentator 7.x 默认 cardinality 友好：
    - ``http_requests_total{method="GET", handler="/some-path", status="2xx"}``
    - ``http_request_duration_seconds_bucket{...}``
    设置了 ``should_ignore_untemplated=True``，因此必须触发**有 route template**
    的 endpoint（如 ``/openapi.json``）才会被计数。
    """
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        # 多次访问 FastAPI 自带的 /openapi.json（templated endpoint）
        for _ in range(3):
            response = client.get("/openapi.json")
            assert response.status_code == 200
        body = client.get("/metrics").text
        # 至少应有一条带 method 或 handler 标签的指标行（非 # 注释）
        sample_lines = [
            line for line in body.splitlines()
            if line and not line.startswith("#") and ("method=" in line or "handler=" in line)
        ]
        assert sample_lines, (
            f"/metrics 应至少包含一条带 method/handler 标签的指标行；实际首 30 行:\n"
            f"{chr(10).join(body.splitlines()[:30])}"
        )
