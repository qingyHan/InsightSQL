from __future__ import annotations

from typing import Protocol

from app.application.audit.service import AuditService
from app.application.llm.runtime_config import LLMRuntimeService
from app.application.query_service_registry import query_service_registry
from app.infrastructure.llm.local import LocalLLMService
from app.models.llm_schemas import LocalLLMStatusRead


class LocalLLMStatusProvider(Protocol):
    def get_status(self) -> LocalLLMStatusRead: ...


local_llm_service = LocalLLMService()
audit_service = AuditService()
runtime_service = LLMRuntimeService(
    settings_holders=[
        local_llm_service.settings,
        *query_service_registry.llm_runtime_settings_holders,
    ],
    local_llm_service=local_llm_service,
)


def get_local_llm_status_provider() -> LocalLLMStatusProvider:
    return local_llm_service


def get_llm_runtime_service() -> LLMRuntimeService:
    return runtime_service


def get_llm_runtime_audit_service() -> AuditService:
    return audit_service
