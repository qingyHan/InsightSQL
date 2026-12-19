from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from app.core.config import Settings, get_settings
from app.infrastructure.llm.local import LocalLLMService
from app.models.llm_schemas import (
    LLMProviderAvailabilityRead,
    LLMRuntimeConfigRead,
)


@dataclass
class LLMRuntimeService:
    settings_holders: list[Settings]
    local_llm_service: LocalLLMService

    def __init__(
        self,
        *,
        settings_holders: list[Settings] | None = None,
        local_llm_service: LocalLLMService | None = None,
    ) -> None:
        self.settings_holders = settings_holders or [get_settings()]
        self.local_llm_service = local_llm_service or LocalLLMService()

    def get_runtime_config(self) -> LLMRuntimeConfigRead:
        settings = self.settings_holders[0]
        local_status = self.local_llm_service.get_status()
        remote_api = settings.resolve_remote_api_profile()
        provider_statuses = [
            LLMProviderAvailabilityRead(
                provider="local",
                configured=local_status.configured,
                reachable=local_status.reachable,
                selected_model=local_status.configured_model,
                message=local_status.message,
            ),
            LLMProviderAvailabilityRead(
                provider="api",
                configured=remote_api is not None,
                reachable=None,
                selected_model=remote_api.model if remote_api is not None else None,
                message=(
                    f"统一远程 API 已配置，当前实际读取来源为 {remote_api.source}。"
                    if remote_api is not None
                    else "尚未配置统一远程 API；可填写 INSIGHTSQL_API_*，也可读取 OpenAI / DeepSeek / compatible_api 环境变量别名。"
                ),
            ),
        ]
        return LLMRuntimeConfigRead(
            backend_mode=settings.normalized_llm_backend(),
            allowed_backends=[
                "heuristic",
                "local",
                "api",
                "local_api",
            ],
            provider_statuses=provider_statuses,
            message="运行时切换只改变当前服务进程的模型路由模式，不会修改或保存任何真实 API Key。",
        )

    def update_backend_mode(self, backend_mode: str) -> LLMRuntimeConfigRead:
        normalized_mode = cast(
            Literal["heuristic", "local", "api", "local_api"],
            {
                "openai": "api",
                "deepseek": "api",
                "compatible_api": "api",
                "hybrid": "api",
                "local_hybrid_api": "local_api",
            }.get(backend_mode, backend_mode),
        )
        config = self.get_runtime_config()
        if normalized_mode not in config.allowed_backends:
            raise ValueError(f"不支持的后端模式: {backend_mode}")
        for holder in self.settings_holders:
            holder.llm_backend = normalized_mode
        updated = self.get_runtime_config()
        updated.message = f"当前运行时模型模式已切换为 {normalized_mode}。此变更仅对当前服务进程生效，不会写入 .env 或保存真实密钥。"
        return updated
