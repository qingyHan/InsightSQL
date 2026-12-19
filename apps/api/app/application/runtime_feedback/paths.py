"""Runtime-feedback artifact paths owned by the application layer."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.project_paths import resolve_project_root

ROOT = resolve_project_root(Path(__file__).resolve())


@dataclass(frozen=True)
class RuntimeFeedbackPaths:
    feedback_output: Path
    preference_output: Path
    revision_output: Path
    dashboard_output: Path
    training_pack_output: Path
    gap_report: Path
    gap_queue_csv: Path
    result_quality_gap_csv: Path
    trusted_observability_gap_csv: Path
    collection_workbook_csv: Path
    collection_workbook_manifest: Path

    def artifact_registry(self) -> dict[str, tuple[str, Path]]:
        return {
            "feedback_output": ("运行反馈主数据集", self.feedback_output),
            "preference_output": ("运行反馈偏好数据集", self.preference_output),
            "revision_output": ("运行反馈修订数据集", self.revision_output),
            "dashboard_output": ("运行反馈 dashboard", self.dashboard_output),
            "training_pack_output": ("运行反馈训练包", self.training_pack_output),
            "runtime_feedback_gap_report": (
                "运行反馈缺口报告",
                self.gap_report,
            ),
            "runtime_feedback_gap_queue_csv": (
                "运行反馈采集队列 CSV",
                self.gap_queue_csv,
            ),
            "runtime_feedback_result_quality_gap_csv": (
                "运行反馈结果质量复核 CSV",
                self.result_quality_gap_csv,
            ),
            "runtime_feedback_trusted_observability_gap_csv": (
                "运行反馈可信观测缺口 CSV",
                self.trusted_observability_gap_csv,
            ),
            "runtime_feedback_collection_workbook_csv": (
                "运行反馈采集 workbook CSV",
                self.collection_workbook_csv,
            ),
            "runtime_feedback_collection_workbook_manifest": (
                "运行反馈采集 workbook manifest",
                self.collection_workbook_manifest,
            ),
        }


RUNTIME_FEEDBACK_PATHS = RuntimeFeedbackPaths(
    feedback_output=ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl",
    preference_output=ROOT
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "runtime_feedback_preference.jsonl",
    revision_output=ROOT
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "runtime_feedback_revision.jsonl",
    dashboard_output=ROOT / "modeling" / "reports" / "runtime-feedback-dashboard-latest.json",
    training_pack_output=ROOT
    / "modeling"
    / "reports"
    / "runtime-feedback-training-pack-latest.json",
    gap_report=ROOT / "modeling" / "reports" / "runtime-feedback-gap-report-latest.json",
    gap_queue_csv=ROOT
    / "modeling"
    / "reports"
    / "runtime-feedback-gap-report-latest.queue.csv",
    result_quality_gap_csv=ROOT
    / "modeling"
    / "reports"
    / "runtime-feedback-gap-report-latest.result-quality.csv",
    trusted_observability_gap_csv=ROOT
    / "modeling"
    / "reports"
    / "runtime-feedback-gap-report-latest.trusted-observability.csv",
    collection_workbook_csv=ROOT
    / "datasets"
    / "labels"
    / "runtime_feedback"
    / "runtime_feedback_collection_workbook.csv",
    collection_workbook_manifest=ROOT
    / "datasets"
    / "labels"
    / "runtime_feedback"
    / "runtime_feedback_collection_workbook_manifest.json",
)
RUNTIME_FEEDBACK_ARTIFACTS = RUNTIME_FEEDBACK_PATHS.artifact_registry()
