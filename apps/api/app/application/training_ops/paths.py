from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.project_paths import resolve_project_root


@dataclass(frozen=True)
class TrainingOpsPaths:
    root: Path
    training_data_report: Path
    training_readiness_report: Path
    project_readiness_report: Path
    training_ops_refresh_report: Path
    runtime_feedback_dashboard: Path
    runtime_feedback_gap_report: Path
    runtime_feedback_training_pack: Path
    runtime_feedback_collection_workbook_manifest: Path
    data_governance_report: Path
    holdout_review_dashboard: Path
    holdout_gap_report: Path
    training_execution_report: Path
    release_scorecard_report: Path
    insight_evidence_calibration_report: Path
    model_route_calibration_report: Path

    @property
    def report_paths(self) -> dict[str, tuple[str, Path]]:
        return {
            "training_data_report": ("训练数据报告", self.training_data_report),
            "training_readiness_report": ("训练就绪报告", self.training_readiness_report),
            "project_readiness_report": ("项目就绪报告", self.project_readiness_report),
            "runtime_feedback_dashboard": ("运行反馈看板", self.runtime_feedback_dashboard),
            "runtime_feedback_gap_report": ("运行反馈缺口报告", self.runtime_feedback_gap_report),
            "runtime_feedback_result_quality_gap_csv": (
                "运行反馈结果质量复核 CSV",
                self.runtime_feedback_result_quality_gap_csv,
            ),
            "runtime_feedback_trusted_observability_gap_csv": (
                "运行反馈可信观测缺口 CSV",
                self.runtime_feedback_trusted_observability_gap_csv,
            ),
            "runtime_feedback_training_pack": (
                "运行反馈训练包",
                self.runtime_feedback_training_pack,
            ),
            "runtime_feedback_collection_workbook_manifest": (
                "运行反馈采集工作簿",
                self.runtime_feedback_collection_workbook_manifest,
            ),
            "data_governance_report": ("数据治理报告", self.data_governance_report),
            "holdout_review_dashboard": ("留出集审核看板", self.holdout_review_dashboard),
            "holdout_gap_report": ("留出集缺口报告", self.holdout_gap_report),
            "training_execution_report": ("训练执行报告", self.training_execution_report),
            "release_scorecard_report": ("发布评分卡", self.release_scorecard_report),
            "insight_evidence_calibration_report": (
                "洞察证据校准报告",
                self.insight_evidence_calibration_report,
            ),
            "model_route_calibration_report": (
                "模型路由校准报告",
                self.model_route_calibration_report,
            ),
        }

    @property
    def runtime_feedback_trusted_observability_gap_csv(self) -> Path:
        return self.runtime_feedback_gap_report.with_name(
            f"{self.runtime_feedback_gap_report.stem}.trusted-observability.csv"
        )

    @property
    def runtime_feedback_result_quality_gap_csv(self) -> Path:
        return self.runtime_feedback_gap_report.with_name(
            f"{self.runtime_feedback_gap_report.stem}.result-quality.csv"
        )


def build_training_ops_paths(current_file: Path) -> TrainingOpsPaths:
    root = resolve_project_root(current_file)
    reports = root / "modeling" / "reports"
    return TrainingOpsPaths(
        root=root,
        training_data_report=reports / "training-data-report-latest.json",
        training_readiness_report=reports / "training-readiness-bundle-latest.json",
        project_readiness_report=reports / "project-readiness-report-latest.json",
        training_ops_refresh_report=reports / "training-ops-refresh-latest.json",
        runtime_feedback_dashboard=reports / "runtime-feedback-dashboard-latest.json",
        runtime_feedback_gap_report=reports / "runtime-feedback-gap-report-latest.json",
        runtime_feedback_training_pack=reports / "runtime-feedback-training-pack-latest.json",
        runtime_feedback_collection_workbook_manifest=(
            root
            / "datasets"
            / "labels"
            / "runtime_feedback"
            / "runtime_feedback_collection_workbook_manifest.json"
        ),
        data_governance_report=reports / "data-governance-report-latest.json",
        holdout_review_dashboard=reports / "holdout-review-dashboard-latest.json",
        holdout_gap_report=reports / "holdout-gap-report-latest.json",
        training_execution_report=reports / "combined-training-execution-report-latest.json",
        release_scorecard_report=reports / "release-scorecard-latest.json",
        insight_evidence_calibration_report=reports / "insight-evidence-calibration-latest.json",
        model_route_calibration_report=reports / "model-route-calibration-latest.json",
    )


TRAINING_OPS_PATHS = build_training_ops_paths(Path(__file__).resolve())
REPORT_PATHS = TRAINING_OPS_PATHS.report_paths
