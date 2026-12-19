from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from importlib.metadata import version as _pkg_version
from pathlib import Path

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.routing import APIRoute

CURRENT_FILE = Path(__file__).resolve()
API_ROOT = CURRENT_FILE.parents[1]
PROJECT_ROOT = API_ROOT
for candidate in (CURRENT_FILE.parent, *CURRENT_FILE.parents):
    if (candidate / "apps" / "api" / "app").exists() and (candidate / "evaluation").exists():
        PROJECT_ROOT = candidate
        break
    if (candidate / "app").exists() and (candidate / "evaluation").exists():
        PROJECT_ROOT = candidate
        break

for path in (PROJECT_ROOT, API_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

try:
    _APP_VERSION = _pkg_version("insightsql-backend")
except Exception:
    _APP_VERSION = "0.0.0-dev"

from app.api.router import (  # noqa: E402 - environment setup required before project imports
    api_router,  # noqa: E402 - environment setup required before project imports
)
from app.application.monitoring.scheduler import (  # noqa: E402 - environment setup required before project imports
    scheduler_service,  # noqa: E402 - environment setup required before project imports
)
from app.application.tasks.background_task_service import (  # noqa: E402 - environment setup required before project imports
    background_task_service,  # noqa: E402 - environment setup required before project imports
)
from app.core.config import (  # noqa: E402 - environment setup required before project imports
    get_settings,  # noqa: E402 - environment setup required before project imports
)
from app.core.database import (  # noqa: E402 - environment setup required before project imports
    Base,
    engine,
)
from app.core.logging_config import (  # noqa: E402 - environment setup required before project imports
    configure_logging,  # noqa: E402 - environment setup required before project imports
)
from app.core.system_schema import (  # noqa: E402 - environment setup required before project imports
    ensure_system_schema_integrity,  # noqa: E402 - environment setup required before project imports
)
from app.infrastructure.llm.provider import (  # noqa: E402 - environment setup required before project imports
    shutdown_llm_clients,
)
from app.models.common_schemas import (  # noqa: E402 - environment setup required before project imports
    HealthResponse,  # noqa: E402 - environment setup required before project imports
)

settings = get_settings()
settings.validate_runtime()
configure_logging(json_mode=settings.app_env == "production")


def stable_operation_id(route: APIRoute) -> str:
    """Use route function names as stable OpenAPI operation ids."""

    return route.name


@asynccontextmanager
async def lifespan(_: FastAPI):
    # SQLite 始终 auto create_all（开发/测试场景）；
    # 非 SQLite 在 development 且 alembic_version 表不存在时也 create_all——
    # 这覆盖"全新 PG 但还没跑 alembic"的本地起栈场景，避免基础表缺失导致
    # ensure_system_schema_integrity 的完整性校验在空 schema 上失败。
    # production 环境绝不在 lifespan 自动建表，必须走 alembic SOP。
    if settings.system_database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    elif settings.app_env != "production":
        from sqlalchemy import inspect as _sa_inspect

        if not _sa_inspect(engine).has_table("alembic_version"):
            Base.metadata.create_all(bind=engine)
    ensure_system_schema_integrity(db_engine=engine, settings=settings)
    scheduler_service.start()
    try:
        yield
    finally:
        scheduler_service.stop()
        background_task_service.shutdown()
        await shutdown_llm_clients()


app = FastAPI(
    title=settings.app_name,
    version=_APP_VERSION,
    lifespan=lifespan,
    generate_unique_id_function=stable_operation_id,
    description=(
        "InsightSQL 是面向中小企业经营决策的对话式 Text-to-SQL 数据洞察与可视化平台。\n\n"
        "**核心能力：**\n"
        "- 自然语言理解：启发式 + LLM 融合管线（IR 协议）\n"
        "- 编译器式查询规划：支持多步分解、下钻、对比、归因\n"
        "- 多层 SQL 安全防护：DDL/DML 黑名单、AST 校验、字段白名单、敏感字段策略\n"
        "- LLM 数据最小外发策略：按阶段白名单控制发送到 LLM 的数据\n"
        "- 多租户 RBAC：admin / analyst / auditor / business_user\n\n"
        "**API 策略：** 统一维护 `/api/*`，不引入并行版本前缀。"
        "接口契约以 OpenAPI 与前后端类型生成为准。"
    ),
    openapi_tags=[
        {"name": "auth", "description": "认证与身份会话"},
        {"name": "datasources", "description": "数据源接入、Schema 同步、字段画像"},
        {"name": "semantic", "description": "语义层配置、修订、Bootstrap、Diff"},
        {"name": "query-sessions", "description": "查询会话全生命周期：创建、理解、审批、执行、导出"},
        {"name": "tasks", "description": "后台异步任务：查询执行、巡检执行、刷新操作"},
        {"name": "alerts", "description": "主动洞察告警与规则"},
        {"name": "monitor-rules", "description": "监控规则配置"},
        {"name": "audit", "description": "审计日志查询"},
        {"name": "access-control", "description": "权限中心：角色矩阵、语义层策略、敏感字段治理"},
        {"name": "delivery-center", "description": "交付中心：项目验收、快照、归档"},
        {"name": "training-ops", "description": "训练运维：数据治理、Holdout 审核、训练就绪度"},
        {"name": "runtime-feedback", "description": "运行时反馈采集与分析"},
        {"name": "system-runtime", "description": "系统运行态：事件总线、调度器、健康检查"},
        {"name": "local-llm", "description": "本地 LLM 服务状态与切换"},
    ],
    contact={
        "name": "InsightSQL Team",
    },
    license_info={
        "name": "Internal",
    },
)
# 响应压缩：对 >=1KB 的响应启用 gzip（JSON/HTML 导出场景收益明显）
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)

# Request-Id 中间件：为每个请求注入或保留 X-Request-Id，便于全链路 trace
from app.core.request_context_middleware import (  # noqa: E402
    RequestIdMiddleware,
)

app.add_middleware(RequestIdMiddleware)

# Prometheus 指标 instrumentator + /metrics 端点。
# 暴露 RED 三件套（rate / errors / duration），含 method / handler / status 维度，
# 用于 Prometheus 抓取与 Grafana 看板。生产环境如需限制访问可在反向代理层加
# IP 白名单；目前 /metrics 默认对所有客户端开放。
from prometheus_fastapi_instrumentator import (  # noqa: E402
    Instrumentator,
)

# `instrument(app)` 会装中间件统计每个 request 的 latency / status。
# `expose(app)` 在 /metrics 暴露 Prometheus 文本格式。should_gzip=True 减少传输体积。
_observability_instrumentator = Instrumentator(
    should_group_status_codes=True,  # 4xx 5xx 聚合为 4xx / 5xx，避免 cardinality 爆炸
    should_ignore_untemplated=True,  # 忽略没有路由模板的请求（如 404 探测）
    excluded_handlers=["/metrics", "/health"],  # 自身指标不计 + health 探活不计
).instrument(app)
_observability_instrumentator.expose(
    app, endpoint="/metrics", include_in_schema=False, should_gzip=True
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Requested-With",
        "X-Actor-Id",
        "X-Actor-Role",
        "X-Actor-Tenant",
        "X-Request-Id",
        "X-Proxy-Auth-Key",
    ],
    expose_headers=["X-Request-Id"],
    max_age=600,
)

# 速率限制（按 actor_id × path_prefix 维度），仅在 production / 显式开启时生效
if settings.rate_limit_enabled and settings.app_env != "test":
    from app.core.rate_limit import (  # noqa: E402
        DEFAULT_RULES,
        RateLimitMiddleware,
        RateLimitRule,
    )

    custom_rules = [
        RateLimitRule(
            path_prefix="/api/query-sessions",
            capacity=settings.rate_limit_query_capacity,
            refill_per_sec=settings.rate_limit_query_refill_per_sec,
        ),
        RateLimitRule(
            path_prefix="/api/tasks",
            capacity=settings.rate_limit_task_capacity,
            refill_per_sec=settings.rate_limit_task_refill_per_sec,
        ),
        # 其余规则继承默认（数据源同步 / 训练运维刷新）
        *[r for r in DEFAULT_RULES if r.path_prefix not in {"/api/query-sessions", "/api/tasks"}],
    ]
    app.add_middleware(RateLimitMiddleware, rules=custom_rules, enabled=True)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(app=settings.app_name, env=settings.app_env, now=datetime.now(UTC))


from fastapi import (  # noqa: E402 - environment setup required before project imports
    HTTPException,
    Request,
)
from fastapi.exceptions import (  # noqa: E402 - environment setup required before project imports
    RequestValidationError,
)
from fastapi.responses import (  # noqa: E402 - environment setup required before project imports
    JSONResponse,  # noqa: E402 - environment setup required before project imports
)
from starlette.exceptions import (  # noqa: E402 - environment setup required before project imports
    HTTPException as StarletteHTTPException,
)

from app.core.errors import (  # noqa: E402 - environment setup required before project imports
    DomainError,  # noqa: E402 - environment setup required before project imports
)


def _build_error_envelope(
    *,
    code: str,
    message: str,
    status_code: int,
    detail: object = None,
    request: Request | None = None,
) -> dict:
    payload: dict = {
        "error": code,
        "message": message,
        "status": status_code,
    }
    if detail is not None:
        payload["detail"] = detail
    if request is not None:
        payload["path"] = str(request.url.path)
        payload["method"] = request.method
        request_id = request.headers.get("x-request-id")
        if request_id:
            payload["request_id"] = request_id
    return payload


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    # 当前错误 envelope 要求可用 detail；领域错误未提供结构化 detail 时回填 message。
    detail: object = exc.detail if exc.detail else exc.message
    return JSONResponse(
        status_code=exc.status_code,
        content=_build_error_envelope(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            detail=detail,
            request=request,
        ),
    )


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """包装 FastAPI HTTPException 为与 DomainError 一致的格式。

    当前 API 错误 envelope 保留原始 detail 字段（字符串/字典/列表）。
    """
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
        429: "RATE_LIMITED",
        500: "INTERNAL_ERROR",
        502: "BAD_GATEWAY",
        503: "SERVICE_UNAVAILABLE",
    }
    default_message = {
        401: "未认证",
        403: "权限不足",
        404: "资源不存在",
        409: "资源冲突",
        422: "请求参数无效",
        500: "服务内部错误",
    }
    code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
    raw_detail = exc.detail
    if isinstance(raw_detail, str):
        message = raw_detail
    elif isinstance(raw_detail, dict) and "message" in raw_detail:
        message = str(raw_detail.get("message", ""))
    else:
        message = default_message.get(exc.status_code, "请求失败")

    # envelope 始终包含 detail，保留 HTTPException 的原始错误上下文。
    envelope = _build_error_envelope(
        code=code,
        message=message,
        status_code=exc.status_code,
        detail=raw_detail,
        request=request,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope,
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=_build_error_envelope(
            code="VALIDATION_ERROR",
            message="请求参数校验失败",
            status_code=422,
            detail={"errors": jsonable_encoder(exc.errors())},
            request=request,
        ),
    )


app.include_router(api_router, prefix=settings.api_prefix)
