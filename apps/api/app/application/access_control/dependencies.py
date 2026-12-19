from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.application.access_control.security_baseline import SecurityBaselineService
from app.application.operations.export_service import OperationalExportService
from app.core.config import get_settings
from app.core.ttl_cache import TTLCache
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.models.db import DatasourceModel


class AccessControlSummaryCache(Protocol):
    def get(self, key: str) -> Any: ...

    def set(self, key: str, value: Any) -> None: ...


class LLMDataPolicySummaryBuilder(Protocol):
    def build_access_summary(self, logs: list[Any]) -> dict[str, Any]: ...


class SecurityBaselineBuilder(Protocol):
    def build(
        self,
        *,
        datasources: list[DatasourceModel],
        access_audit_log_count: int,
        llm_policy_summary: dict[str, Any],
    ) -> dict[str, Any]: ...


class OperationalExportRenderer(Protocol):
    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str: ...

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]: ...

    def render_archive_readme(self, manifest: dict[str, Any]) -> str: ...

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str: ...

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str: ...


@dataclass(frozen=True)
class AccessControlBuilderDependencies:
    summary_cache: AccessControlSummaryCache
    llm_data_policy_service: LLMDataPolicySummaryBuilder
    security_baseline_service: SecurityBaselineBuilder
    operational_export_service: OperationalExportRenderer


def build_access_control_builder_dependencies() -> AccessControlBuilderDependencies:
    settings = get_settings()
    return AccessControlBuilderDependencies(
        summary_cache=TTLCache(
            0 if settings.app_env == "test" else settings.access_control_summary_cache_ttl_seconds,
            settings.control_plane_cache_max_entries,
        ),
        llm_data_policy_service=LLMDataPolicyService(),
        security_baseline_service=SecurityBaselineService(),
        operational_export_service=operational_export_service,
    )


operational_export_service = OperationalExportService()
access_control_dependencies = build_access_control_builder_dependencies()


def get_access_control_builder_dependencies() -> AccessControlBuilderDependencies:
    return access_control_dependencies


def get_access_control_operational_export_service() -> OperationalExportService:
    return operational_export_service
