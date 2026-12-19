from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.application.delivery_center.paths import DeliveryCenterPaths
from app.models.db import DatasourceModel


class DeliverySummaryCache(Protocol):
    def get(self, key: str) -> Any: ...

    def set(self, key: str, value: Any) -> None: ...


class TrainingArtifactReader(Protocol):
    def read_json(self, path: Path) -> dict[str, Any]: ...

    def updated_at(self, path: Path) -> str | None: ...

    def snapshot_entry(self, key: str, label: str, path: Path, *, kind: str) -> dict[str, Any]: ...

    def read_text(self, path: Path) -> str: ...

    def read_bytes(self, path: Path) -> bytes: ...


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


@dataclass
class DeliveryCenterBuilderDependencies:
    paths: DeliveryCenterPaths
    report_paths: dict[str, tuple[str, Path]]
    documentation_paths: dict[str, tuple[str, Path]]
    summary_cache: DeliverySummaryCache
    training_artifact_store: TrainingArtifactReader
    llm_data_policy_service: LLMDataPolicySummaryBuilder
    security_baseline_service: SecurityBaselineBuilder
    operational_export_service: OperationalExportRenderer
    resolve_git_revision: Callable[[], str]
