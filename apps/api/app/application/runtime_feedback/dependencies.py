"""Runtime-feedback application ports."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy.orm import Session

RuntimeFeedbackArtifactRegistry = Mapping[str, tuple[str, Path]]
RuntimeFeedbackRefreshRunner = Callable[[Session], dict[str, object]]


class RuntimeFeedbackDashboardPayloadBuilder(Protocol):
    def build(
        self,
        *,
        feedback_path: Path,
        feedback_manifest_path: Path,
        preference_path: Path,
        preference_manifest_path: Path,
        revision_manifest_path: Path,
        collection_workbook_manifest_path: Path | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]: ...


class RuntimeFeedbackTrainingPackPayloadBuilder(Protocol):
    def build(
        self,
        *,
        feedback_manifest_path: Path,
        preference_dataset_path: Path,
        preference_manifest_path: Path,
        revision_dataset_path: Path,
        revision_manifest_path: Path,
        runtime_dashboard_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]: ...
