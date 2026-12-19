"""Adapters from runtime-feedback application ports to offline builders."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from evaluation.feedback.refresh_runtime_feedback_assets import (
    refresh_runtime_feedback_assets_from_db,
)
from evaluation.feedback.runtime_feedback_dashboard import RuntimeFeedbackDashboardBuilder
from modeling.training.package_runtime_feedback_training_pack import (
    RuntimeFeedbackTrainingPackBuilder,
)
from sqlalchemy.orm import Session


class EvaluationRuntimeFeedbackRefreshRunner:
    def __call__(self, db: Session) -> dict[str, object]:
        return cast(dict[str, object], refresh_runtime_feedback_assets_from_db(db))


class EvaluationRuntimeFeedbackDashboardPayloadBuilder:
    def __init__(self, builder: RuntimeFeedbackDashboardBuilder | None = None) -> None:
        self.builder = builder or RuntimeFeedbackDashboardBuilder()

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
    ) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self.builder.build(
                feedback_path=feedback_path,
                feedback_manifest_path=feedback_manifest_path,
                preference_path=preference_path,
                preference_manifest_path=preference_manifest_path,
                revision_manifest_path=revision_manifest_path,
                collection_workbook_manifest_path=collection_workbook_manifest_path,
                output_path=output_path,
            ),
        )


class ModelingRuntimeFeedbackTrainingPackPayloadBuilder:
    def __init__(self, builder: RuntimeFeedbackTrainingPackBuilder | None = None) -> None:
        self.builder = builder or RuntimeFeedbackTrainingPackBuilder()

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
    ) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self.builder.build(
                feedback_manifest_path=feedback_manifest_path,
                preference_dataset_path=preference_dataset_path,
                preference_manifest_path=preference_manifest_path,
                revision_dataset_path=revision_dataset_path,
                revision_manifest_path=revision_manifest_path,
                runtime_dashboard_path=runtime_dashboard_path,
                output_path=output_path,
            ),
        )
