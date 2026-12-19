import os
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from pydantic_settings.sources import EnvSettingsSource
from pydantic_settings.sources.providers.dotenv import DotEnvSettingsSource


class _CommaListMixin:
    """对 list[str] 字段同时支持逗号分隔格式和 JSON 数组格式。"""

    def decode_complex_value(self, field_name: str, field: object, value: str) -> object:
        annotation = getattr(field, "annotation", None)
        if annotation is list[str] or annotation == list[str]:
            value = value.strip()
            if not value.startswith("["):
                return [s.strip() for s in value.split(",") if s.strip()]
        return super().decode_complex_value(field_name, field, value)  # type: ignore[misc]


class _CommaListEnvSource(_CommaListMixin, EnvSettingsSource):
    pass


class _CommaListDotEnvSource(_CommaListMixin, DotEnvSettingsSource):
    pass

DEFAULT_APP_SECRET_KEY = "insightsql-dev-secret-key"
DEFAULT_USER_ID = "demo-admin"
DEFAULT_USER_ROLE = "admin"
DEFAULT_TENANT_ID = "default"


def _resolve_project_root(backend_dir: Path, *, configured_root: str | None) -> Path:
    if configured_root and configured_root.strip():
        configured_text = configured_root.strip()
        configured_path = Path(configured_text).expanduser()
        # A container path such as /workspace is absolute in the target Linux
        # runtime even when configuration is inspected from a Windows host.
        if configured_path.is_absolute() or PurePosixPath(configured_text).is_absolute():
            return configured_path
        return configured_path.resolve()
    if len(backend_dir.parents) > 1:
        return backend_dir.parents[1]
    return backend_dir


BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = _resolve_project_root(
    BACKEND_DIR,
    configured_root=os.getenv("INSIGHTSQL_PROJECT_ROOT"),
)


@dataclass(frozen=True)
class RemoteAPIProfile:
    source: str
    base_url: str
    chat_path: str
    model: str
    api_key: str | None = None
    input_cost_per_million_tokens: float = 0.0
    output_cost_per_million_tokens: float = 0.0


class Settings(BaseSettings):
    # ── 应用基础 ──────────────────────────────────────────
    app_name: str = "InsightSQL"
    app_env: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api"
    system_database_url: str = (
        "postgresql+psycopg://insightsql:insightsql@localhost:5432/insightsql"
    )
    # ── DB connection pool（生产长闲置连接保护）──────────────────
    # 仅对非 SQLite 后端生效。SQLite 在 core/database.py 中走 NullPool。
    # pool_pre_ping=True：每次借连接先发 SELECT 1，避免 MySQL "server has gone
    # away" / Postgres "connection has been closed unexpectedly" 间歇 500。
    # pool_recycle=3600：主动重建 > wait_timeout 的连接（默认 MySQL 8h、PG 0=不限）。
    db_pool_pre_ping: bool = True
    db_pool_recycle_seconds: int = 3600
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout_seconds: int = 10
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
        ]
    )
    app_secret_key: str = DEFAULT_APP_SECRET_KEY
    default_user_id: str = DEFAULT_USER_ID
    default_user_role: str = DEFAULT_USER_ROLE
    default_tenant_id: str = DEFAULT_TENANT_ID
    reference_date: date | None = None

    # ── 认证与授权 ────────────────────────────────────────
    auth_mode: Literal["demo", "proxy", "hybrid"] | None = None
    trust_client_user_headers: bool | None = None
    allow_default_actor_fallback: bool | None = None
    trusted_proxy_user_id_header: str = "X-InsightSQL-Proxy-User-Id"
    trusted_proxy_user_role_header: str = "X-InsightSQL-Proxy-User-Role"
    trusted_proxy_tenant_id_header: str = "X-InsightSQL-Proxy-Tenant-Id"
    trusted_proxy_auth_header: str = "X-InsightSQL-Proxy-Auth"
    trusted_proxy_auth_secret: str | None = None
    auth_session_cookie_name: str = "insightsql_session"
    auth_session_ttl_seconds: int = 43200
    delivery_report_max_age_hours: int = 72
    max_rows: int = 500
    default_query_timeout_seconds: int = 30
    analysis_timeout_seconds: int = 300

    # ── 速率限制（API rate limit） ───────────────────────
    rate_limit_enabled: bool = True
    rate_limit_query_capacity: float = 5.0
    rate_limit_query_refill_per_sec: float = 2.0
    rate_limit_task_capacity: float = 10.0
    rate_limit_task_refill_per_sec: float = 3.0

    # ── LLM 引擎 ─────────────────────────────────────────
    sql_llm_enabled: bool = True
    sql_llm_min_band: Literal["L1", "L2", "L3"] = "L1"
    llm_backend: Literal[
        "heuristic",
        "local",
        "api",
        "local_api",
        # Provider-specific aliases are normalized to the current backend names.
        "deepseek",
        "openai",
        "compatible_api",
        "hybrid",
        "local_hybrid_api",
    ] = "heuristic"
    llm_max_retries: int = 2
    llm_timeout_seconds: int = 45
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1200
    insight_llm_timeout_seconds: float = 20.0
    # understanding/planning 阶段使用独立超时策略，避免单次远程 LLM
    # 调用拖住整条查询链路；超时后按当前降级策略回到 heuristic 路径。
    # 0 或负值表示禁用该阶段级超时。
    understanding_llm_timeout_seconds: float = 30.0
    planning_llm_timeout_seconds: float = 30.0
    local_llm_base_url: str = "http://127.0.0.1:8001/v1"
    local_llm_models_path: str = "/models"
    local_llm_chat_path: str = "/chat/completions"
    local_llm_model: str = "xiyan_sql_qwencoder_7b"
    local_llm_understanding_model: str | None = None
    local_llm_insight_model: str | None = None
    local_llm_api_key: str | None = None
    local_llm_route_score_max: int = 2
    api_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_BASE_URL",
            "INSIGHTSQL_COMPATIBLE_API_BASE_URL",
            "INSIGHTSQL_DEEPSEEK_BASE_URL",
            "INSIGHTSQL_OPENAI_BASE_URL",
        ),
    )
    api_chat_path: str = Field(
        default="/chat/completions",
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_CHAT_PATH",
            "INSIGHTSQL_COMPATIBLE_API_CHAT_PATH",
            "INSIGHTSQL_DEEPSEEK_CHAT_PATH",
            "INSIGHTSQL_OPENAI_CHAT_PATH",
        ),
    )
    api_model: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_MODEL",
            "INSIGHTSQL_COMPATIBLE_API_MODEL",
            "INSIGHTSQL_DEEPSEEK_MODEL",
            "INSIGHTSQL_OPENAI_MODEL",
        ),
    )
    api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_KEY",
            "INSIGHTSQL_COMPATIBLE_API_KEY",
            "INSIGHTSQL_DEEPSEEK_API_KEY",
            "INSIGHTSQL_OPENAI_API_KEY",
        ),
    )
    api_input_cost_per_million_tokens: float = Field(
        default=0.0,
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_INPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_COMPATIBLE_API_INPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_DEEPSEEK_INPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_OPENAI_INPUT_COST_PER_MILLION_TOKENS",
        ),
    )
    api_output_cost_per_million_tokens: float = Field(
        default=0.0,
        validation_alias=AliasChoices(
            "INSIGHTSQL_API_OUTPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_COMPATIBLE_API_OUTPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_DEEPSEEK_OUTPUT_COST_PER_MILLION_TOKENS",
            "INSIGHTSQL_OPENAI_OUTPUT_COST_PER_MILLION_TOKENS",
        ),
    )
    route_calibration_artifact_enabled: bool = True
    route_calibration_artifact_path: str | None = None
    local_llm_input_cost_per_million_tokens: float = 0.0
    local_llm_output_cost_per_million_tokens: float = 0.0
    enable_evaluation_few_shot_examples: bool = False

    # ── LLM provider-specific 环境变量别名 ─────────────────────
    # 这些字段用于读取 OpenAI / DeepSeek / compatible_api provider-specific 别名，再统一映射到 api_*。
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_chat_path: str = "/chat/completions"
    deepseek_model: str = "deepseek-v3"
    deepseek_input_cost_per_million_tokens: float = 0.0
    deepseek_output_cost_per_million_tokens: float = 0.0
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_chat_path: str = "/chat/completions"
    openai_model: str = "gpt-4.1-mini"
    openai_input_cost_per_million_tokens: float = 0.0
    openai_output_cost_per_million_tokens: float = 0.0
    compatible_api_key: str | None = None
    compatible_api_base_url: str | None = None
    compatible_api_chat_path: str = "/chat/completions"
    compatible_api_model: str | None = None
    compatible_api_input_cost_per_million_tokens: float = 0.0
    compatible_api_output_cost_per_million_tokens: float = 0.0

    # ── 演示环境 / MySQL ──────────────────────────────────
    demo_mysql_host: str = "127.0.0.1"
    demo_mysql_port: int = 3306
    demo_mysql_root_user: str = "root"
    demo_mysql_root_password: str = "root_password"
    demo_mysql_readonly_user: str = "readonly_user"
    demo_mysql_readonly_password: str = "readonly_password"
    demo_mysql_analytics_database: str = "demo_enterprise_analytics"
    demo_mysql_raw_database: str = "demo_enterprise_raw"

    # ── 调度器 ────────────────────────────────────────────
    scheduler_enabled: bool = True
    scheduler_poll_seconds: int = 30
    scheduler_mode: Literal["auto", "thread", "apscheduler"] = "auto"
    scheduler_lock_backend: Literal["auto", "thread", "redis"] = "auto"
    scheduler_lock_key: str = "insightsql:scheduler:due-rules"
    scheduler_lock_ttl_seconds: int = 300
    event_broker_backend: Literal["auto", "memory", "redis"] = "auto"

    # ── 缓存与会话存储 ────────────────────────────────────
    runtime_briefing_cache_ttl_seconds: int = 15
    task_center_cache_ttl_seconds: int = 15
    approval_queue_review_cache_ttl_seconds: int = 15
    access_control_summary_cache_ttl_seconds: int = 15
    delivery_center_summary_cache_ttl_seconds: int = 15
    control_plane_cache_max_entries: int = 256
    external_engine_cache_max_entries: int = 64
    external_engine_cache_idle_ttl_seconds: int = 900
    session_result_dataset_storage_enabled: bool = True
    session_result_prefer_storage_read: bool = True
    session_result_allow_session_row_fallback: bool = True
    session_result_session_row_payload_mode: Literal["full", "summary"] = "summary"
    session_result_backfill_batch_size: int = 100
    session_state_history_embedded_tail_limit: int = 20
    session_repair_attempt_embedded_tail_limit: int = 12
    session_audit_log_embedded_tail_limit: int = 20

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", ROOT_DIR / ".env"),
        env_prefix="INSIGHTSQL_",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        del env_settings
        env_file = getattr(dotenv_settings, "env_file", None) or (
            BACKEND_DIR / ".env",
            ROOT_DIR / ".env",
        )
        custom_env = _CommaListEnvSource(settings_cls, env_prefix="INSIGHTSQL_")
        custom_dotenv = _CommaListDotEnvSource(
            settings_cls,
            env_file=env_file,
            env_file_encoding=getattr(dotenv_settings, "env_file_encoding", None),
            env_prefix="INSIGHTSQL_",
        )
        return (init_settings, custom_env, custom_dotenv, file_secret_settings)

    def normalized_llm_backend(self) -> Literal["heuristic", "local", "api", "local_api"]:
        mapping: dict[str, Literal["heuristic", "local", "api", "local_api"]] = {
            "heuristic": "heuristic",
            "local": "local",
            "api": "api",
            "local_api": "local_api",
            "openai": "api",
            "deepseek": "api",
            "compatible_api": "api",
            "hybrid": "api",
            "local_hybrid_api": "local_api",
        }
        return mapping.get(self.llm_backend, "heuristic")

    def resolve_remote_api_profile(self) -> RemoteAPIProfile | None:
        # 统一 API 入口：直接使用 api_* 字段（AliasChoices 已将 provider-specific 别名映射到此）。
        if not self.api_base_url or not self.api_model:
            return None
        return RemoteAPIProfile(
            source="api",
            base_url=self.api_base_url.rstrip("/"),
            chat_path=self.api_chat_path,
            model=self.api_model,
            api_key=self.api_key,
            input_cost_per_million_tokens=self.api_input_cost_per_million_tokens,
            output_cost_per_million_tokens=self.api_output_cost_per_million_tokens,
        )

    def remote_api_configured(self) -> bool:
        return self.resolve_remote_api_profile() is not None

    def effective_auth_mode(self) -> Literal["demo", "proxy", "hybrid"]:
        if self.auth_mode is not None:
            return self.auth_mode
        if self.trust_client_user_headers is True and self.allow_default_actor_fallback is True:
            return "hybrid"
        if self.trust_client_user_headers is True:
            return "proxy"
        if self.allow_default_actor_fallback is True:
            return "demo"
        if self.app_env == "production":
            return "proxy"
        return "hybrid"

    def trust_client_user_headers_enabled(self) -> bool:
        if self.trust_client_user_headers is False:
            return False
        if self.auth_mode is not None:
            return self.auth_mode in {"proxy", "hybrid"}
        if self.trust_client_user_headers is not None:
            return self.trust_client_user_headers
        return self.app_env != "production"

    def allow_default_actor_fallback_enabled(self) -> bool:
        if self.allow_default_actor_fallback is False:
            return False
        if self.auth_mode is not None:
            return self.auth_mode in {"demo", "hybrid"}
        if self.allow_default_actor_fallback is not None:
            return self.allow_default_actor_fallback
        return self.app_env != "production"

    def validate_runtime(self) -> None:
        if self.app_env != "production":
            return

        errors: list[str] = []
        if self.app_secret_key == DEFAULT_APP_SECRET_KEY:
            errors.append("INSIGHTSQL_APP_SECRET_KEY 仍使用默认值，生产环境不得继续启动。")
        effective_auth_mode = self.effective_auth_mode()
        if effective_auth_mode != "proxy":
            errors.append(
                "生产环境要求 INSIGHTSQL_AUTH_MODE=proxy，禁止继续使用 demo / hybrid 认证模式。"
            )
        if effective_auth_mode == "proxy" and not self.trusted_proxy_auth_secret:
            errors.append(
                "生产环境启用 proxy 认证模式时，必须设置 INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET。"
            )
        if self.trust_client_user_headers_enabled() and effective_auth_mode != "proxy":
            errors.append(
                "生产环境禁止直接信任客户端传入的身份请求头，请关闭 INSIGHTSQL_TRUST_CLIENT_USER_HEADERS。"
            )
        if self.allow_default_actor_fallback_enabled():
            errors.append(
                "生产环境禁止回退到默认演示身份，请关闭 INSIGHTSQL_ALLOW_DEFAULT_ACTOR_FALLBACK。"
            )
        if errors:
            raise ValueError("InsightSQL 生产环境配置校验失败:\n- " + "\n- ".join(errors))


@lru_cache
def get_settings() -> Settings:
    return Settings()
