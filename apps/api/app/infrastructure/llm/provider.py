from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import get_settings
from app.infrastructure.llm.routing import ModelRoutingDecision


@dataclass
class LLMProviderResponse:
    provider: str
    model: str
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str | None = None
    response_id: str | None = None
    raw_response: dict[str, Any] | None = None


# 模块级 lazy singleton：避免为每次 LLM 调用重建 TCP 连接池
_remote_client: httpx.AsyncClient | None = None
_local_client: httpx.AsyncClient | None = None


def _build_shared_client(timeout: float) -> httpx.AsyncClient:
    """构建具备连接池的共享 AsyncClient。

    httpx 默认限制：10 个 keepalive 连接、100 个总连接。
    我们调高以适应评测/压测场景，同时提供 30s keepalive 过期。
    """
    limits = httpx.Limits(
        max_keepalive_connections=20,
        max_connections=100,
        keepalive_expiry=30.0,
    )
    return httpx.AsyncClient(
        timeout=timeout,
        trust_env=False,
        limits=limits,
        http2=False,
    )


async def shutdown_llm_clients() -> None:
    """在应用关闭时调用，优雅关闭 HTTP 客户端释放连接。"""
    global _remote_client, _local_client
    if _remote_client is not None:
        try:
            await _remote_client.aclose()
        except Exception:  # noqa: BLE001 - 关闭失败不影响主流程
            pass
        _remote_client = None
    if _local_client is not None:
        try:
            await _local_client.aclose()
        except Exception:  # noqa: BLE001
            pass
        _local_client = None


class LLMProviderService:
    def __init__(
        self,
        *,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self.settings = get_settings()
        # 测试场景需要为每次调用新建客户端（便于 patch），走 factory-per-call 路径。
        # 生产/默认场景走共享 client，复用连接池。
        self._custom_client_factory = client_factory
        if client_factory is not None:
            self.client_factory = client_factory
            self.local_client_factory = client_factory
        else:
            self.client_factory = self._default_client_factory
            self.local_client_factory = self._default_local_client_factory

    async def generate(
        self,
        decision: ModelRoutingDecision,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> LLMProviderResponse:
        if decision.provider == "heuristic":
            raise RuntimeError("启发式模式不应调用远程 LLM provider")

        url, headers = self._resolve_provider_endpoint(decision.provider)
        payload = {
            "model": decision.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.settings.llm_temperature,
            "max_tokens": self.settings.llm_max_tokens,
        }

        async with self._acquire_client(decision.provider) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()

        usage = body.get("usage", {}) or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        choice = (body.get("choices") or [{}])[0]
        message = choice.get("message", {}) or {}
        content = self._normalize_content(message.get("content"))
        return LLMProviderResponse(
            provider=decision.provider,
            model=decision.model,
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            finish_reason=choice.get("finish_reason"),
            response_id=body.get("id"),
            raw_response=body,
        )

    def _resolve_provider_endpoint(self, provider: str) -> tuple[str, dict[str, str]]:
        if provider == "api":
            remote_api = self.settings.resolve_remote_api_profile()
            if remote_api is None:
                raise RuntimeError(
                    "未配置统一远程 API（请检查 INSIGHTSQL_API_* 或 provider-specific 环境变量别名）"
                )
            base_url = remote_api.base_url
            path = remote_api.chat_path
            api_key = remote_api.api_key
        elif provider in {"deepseek", "openai", "compatible_api"}:
            # 支持已归一 provider 字符串；统一走当前远程 API 解析逻辑。
            remote_api = self.settings.resolve_remote_api_profile()
            if remote_api is None:
                raise RuntimeError(f"未配置远程 API，无法继续使用已归一 provider: {provider}")
            base_url = remote_api.base_url
            path = remote_api.chat_path
            api_key = remote_api.api_key
        elif provider == "local":
            base_url = self.settings.local_llm_base_url.rstrip("/")
            path = self.settings.local_llm_chat_path
            api_key = self.settings.local_llm_api_key
        else:
            raise RuntimeError(f"不支持的 LLM provider: {provider}")

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return f"{base_url}{path}", headers

    def _normalize_content(self, content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            chunks: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") == "text" and item.get("text"):
                        chunks.append(str(item["text"]))
                    elif item.get("type") == "output_text" and item.get("text"):
                        chunks.append(str(item["text"]))
                elif isinstance(item, str):
                    chunks.append(item)
            return "\n".join(chunk for chunk in chunks if chunk)
        if isinstance(content, dict):
            for key in ("text", "content", "output_text"):
                if content.get(key):
                    return str(content[key])
        return ""

    def _default_client_factory(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds, trust_env=False)

    def _default_local_client_factory(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds, trust_env=False)

    @asynccontextmanager
    async def _acquire_client(self, provider: str):
        """优先复用模块级共享客户端；若注入了自定义 factory，则按调用创建隔离客户端。"""
        if self._custom_client_factory is not None:
            async with self._custom_client_factory() as client:
                yield client
            return

        global _remote_client, _local_client
        timeout = self.settings.llm_timeout_seconds
        if provider == "local":
            if _local_client is None or _local_client.is_closed:
                _local_client = _build_shared_client(timeout)
            yield _local_client
        else:
            if _remote_client is None or _remote_client.is_closed:
                _remote_client = _build_shared_client(timeout)
            yield _remote_client
