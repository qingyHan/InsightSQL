from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.application.training_ops.paths import TrainingOpsPaths


class TrainingArtifactReader(Protocol):
    def read_json(self, path: Path) -> dict[str, Any]: ...

    def read_summary(self, path: Path) -> dict[str, Any]: ...

    def snapshot_entry(
        self,
        key: str,
        label: str,
        path: Path,
        *,
        kind: str,
        download_prefix: str | None = None,
        include_markdown_download: bool = False,
    ) -> dict[str, Any]: ...

    def resolve_markdown_path(self, path: Path) -> Path: ...

    def read_bytes(self, path: Path) -> bytes: ...


class OperationalExportRenderer(Protocol):
    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str: ...

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]: ...

    def render_archive_readme(self, manifest: dict[str, Any]) -> str: ...

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str: ...

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str: ...


class LLMDataPolicySummaryBuilder(Protocol):
    def build_access_summary(self, logs: list[Any]) -> dict[str, Any]: ...


@dataclass(frozen=True)
class TrainingOpsBuilderDependencies:
    paths: TrainingOpsPaths
    report_paths: dict[str, tuple[str, Path]]
    training_artifact_store: TrainingArtifactReader
    operational_export_service: OperationalExportRenderer
    llm_data_policy_service: LLMDataPolicySummaryBuilder
