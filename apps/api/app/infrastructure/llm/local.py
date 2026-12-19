from __future__ import annotations

from collections.abc import Callable
from difflib import get_close_matches
from time import perf_counter
from typing import Any

import httpx

from app.core.config import get_settings
from app.models.llm_schemas import (
    LocalLLMStatusRead,
)


class LocalLLMService:
    def __init__(
        self,
        *,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self.settings = get_settings()
        self.client_factory = client_factory or self._default_client_factory

    def get_status(self) -> LocalLLMStatusRead:
        base_url = self.settings.local_llm_base_url.rstrip("/")
        configured_model = self.settings.local_llm_model
        if not base_url or not configured_model:
            return LocalLLMStatusRead(
                configured=False,
                reachable=False,
                backend_mode=self.settings.normalized_llm_backend(),
                base_url=base_url or None,
                configured_model=configured_model or None,
                message="未配置本地 LLM 地址或模型名称",
            )

        models_url = f"{base_url}{self.settings.local_llm_models_path}"
        headers = {"Content-Type": "application/json"}
        if self.settings.local_llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.local_llm_api_key}"

        openai_result = self._fetch_models(models_url, headers)
        if openai_result["ok"]:
            available_models = self._parse_models(openai_result["payload"])
            selected_model_available = (
                configured_model in available_models if available_models else False
            )
            suggested_model = (
                None
                if selected_model_available
                else self._suggest_model(configured_model, available_models)
            )
            return LocalLLMStatusRead(
                configured=True,
                reachable=True,
                backend_mode=self.settings.normalized_llm_backend(),
                base_url=base_url,
                configured_model=configured_model,
                available_models=available_models,
                selected_model_available=selected_model_available,
                suggested_model=suggested_model,
                detected_api_style="openai",
                project_ready=True,
                supports_chat_completions=True,
                latency_ms=openai_result["latency_ms"],
                message=(
                    "本地模型服务可用，且已发现配置模型"
                    if selected_model_available
                    else (
                        f"本地模型服务可用，但未在 /models 中发现当前配置模型；建议改用 {suggested_model}"
                        if suggested_model
                        else "本地模型服务可用，但未在 /models 中发现当前配置模型"
                    )
                ),
            )

        rest_models_url = f"{self._derive_server_root(base_url)}/api/v1/models"
        rest_result = self._fetch_models(rest_models_url, headers)
        if rest_result["ok"]:
            available_models = self._parse_models(rest_result["payload"])
            suggested_model = self._suggest_model(configured_model, available_models)
            return LocalLLMStatusRead(
                configured=True,
                reachable=True,
                backend_mode=self.settings.normalized_llm_backend(),
                base_url=base_url,
                configured_model=configured_model,
                available_models=available_models,
                selected_model_available=configured_model in available_models
                if available_models
                else False,
                suggested_model=suggested_model,
                detected_api_style="lmstudio_rest_provider",
                project_ready=False,
                supports_chat_completions=False,
                latency_ms=rest_result["latency_ms"],
                message=(
                    "已检测到 LM Studio REST provider protocol，但当前项目主链使用 OpenAI-compatible 接口。"
                    " 请在 LM Studio Developer 页面切到 OpenAI-compatible 端点后再联调。"
                ),
            )

        exc = openai_result["error"] or rest_result["error"]
        return LocalLLMStatusRead(
            configured=True,
            reachable=False,
            backend_mode=self.settings.normalized_llm_backend(),
            base_url=base_url,
            configured_model=configured_model,
            available_models=[],
            selected_model_available=False,
            suggested_model=None,
            detected_api_style=None,
            project_ready=False,
            supports_chat_completions=False,
            latency_ms=None,
            message=f"本地模型服务不可达：{exc}",
        )

    def _parse_models(self, payload: dict[str, Any]) -> list[str]:
        data = payload.get("data")
        if data is None and isinstance(payload.get("models"), list):
            data = payload.get("models")
        if not isinstance(data, list):
            return []
        model_ids: list[str] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id") or item.get("model")
            if isinstance(model_id, str) and model_id and model_id not in model_ids:
                model_ids.append(model_id)
        return model_ids

    def _normalize_model_id(self, value: str) -> str:
        return "".join(char for char in value.lower() if char.isalnum())

    def _suggest_model(self, configured_model: str, available_models: list[str]) -> str | None:
        if not configured_model or not available_models:
            return None
        if len(available_models) == 1:
            return available_models[0]

        normalized_target = self._normalize_model_id(configured_model)
        normalized_lookup = {
            model_id: self._normalize_model_id(model_id) for model_id in available_models
        }

        for model_id, normalized in normalized_lookup.items():
            if normalized_target and (
                normalized_target in normalized or normalized in normalized_target
            ):
                return model_id

        matches = get_close_matches(
            normalized_target, list(normalized_lookup.values()), n=1, cutoff=0.45
        )
        if not matches:
            return None
        normalized_match = matches[0]
        for model_id, normalized in normalized_lookup.items():
            if normalized == normalized_match:
                return model_id
        return None

    def _derive_server_root(self, base_url: str) -> str:
        trimmed = base_url.rstrip("/")
        if trimmed.endswith("/v1"):
            return trimmed[:-3].rstrip("/")
        return trimmed

    def _fetch_models(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        start = perf_counter()
        try:
            with self.client_factory() as client:
                response = client.get(url, headers=headers)
                response.raise_for_status()
                payload = response.json()
            return {
                "ok": True,
                "payload": payload,
                "latency_ms": int((perf_counter() - start) * 1000),
                "error": None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "payload": None,
                "latency_ms": None,
                "error": exc,
            }

    def _default_client_factory(self) -> httpx.Client:
        # 状态探针使用独立 3s 超时；两次串行探针的等待上限保持可控。
        return httpx.Client(timeout=3, trust_env=False)
