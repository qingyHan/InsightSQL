from __future__ import annotations

from pydantic import BaseModel, Field


class LocalLLMStatusRead(BaseModel):
    configured: bool = False
    reachable: bool = False
    backend_mode: str
    base_url: str | None = None
    configured_model: str | None = None
    available_models: list[str] = Field(default_factory=list)
    selected_model_available: bool = False
    suggested_model: str | None = None
    detected_api_style: str | None = None
    project_ready: bool = False
    supports_chat_completions: bool = False
    latency_ms: int | None = None
    message: str = ""


class LLMProviderAvailabilityRead(BaseModel):
    provider: str
    configured: bool = False
    reachable: bool | None = None
    selected_model: str | None = None
    message: str = ""


class LLMRuntimeConfigRead(BaseModel):
    backend_mode: str
    allowed_backends: list[str] = Field(default_factory=list)
    provider_statuses: list[LLMProviderAvailabilityRead] = Field(default_factory=list)
    message: str = ""


class LLMRuntimeConfigUpdate(BaseModel):
    backend_mode: str
