from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.project_paths import resolve_project_root


@dataclass
class DeliveryCenterPaths:
    root: Path
    project_readiness_report: Path
    training_ops_refresh_report: Path
    full_verify_report: Path
    readme_doc: Path
    startup_guide_doc: Path

    @property
    def report_paths(self) -> dict[str, tuple[str, Path]]:
        return {
            "project_readiness_report": ("项目就绪报告", self.project_readiness_report),
            "training_ops_refresh_report": (
                "训练运营刷新快照",
                self.training_ops_refresh_report,
            ),
            "release_scorecard_report": (
                "发布评分卡报告",
                self.release_scorecard_report,
            ),
            "runtime_feedback_result_quality_gap_csv": (
                "运行反馈结果质量复核 CSV",
                self.runtime_feedback_result_quality_gap_csv,
            ),
            "runtime_feedback_trusted_observability_gap_csv": (
                "运行反馈可信观测缺口 CSV",
                self.runtime_feedback_trusted_observability_gap_csv,
            ),
            "full_verify_report": ("全链验收报告", self.full_verify_report),
        }

    @property
    def runtime_feedback_trusted_observability_gap_csv(self) -> Path:
        return self.training_ops_refresh_report.with_name(
            "runtime-feedback-gap-report-latest.trusted-observability.csv"
        )

    @property
    def runtime_feedback_result_quality_gap_csv(self) -> Path:
        return self.training_ops_refresh_report.with_name(
            "runtime-feedback-gap-report-latest.result-quality.csv"
        )

    @property
    def release_scorecard_report(self) -> Path:
        return self.training_ops_refresh_report.with_name("release-scorecard-latest.json")

    @property
    def documentation_paths(self) -> dict[str, tuple[str, Path]]:
        return {
            "project_readme": ("项目 README", self.readme_doc),
            "startup_guide": ("启动与运行指南", self.startup_guide_doc),
        }


def build_delivery_center_paths(current_file: Path) -> DeliveryCenterPaths:
    root = resolve_project_root(current_file)
    reports = root / "modeling" / "reports"
    return DeliveryCenterPaths(
        root=root,
        project_readiness_report=reports / "project-readiness-report-latest.json",
        training_ops_refresh_report=reports / "training-ops-refresh-latest.json",
        full_verify_report=root / "evaluation" / "reports" / "full-verify-latest.json",
        readme_doc=root / "README.md",
        startup_guide_doc=root / "docs" / "operations" / "startup.md",
    )


DELIVERY_CENTER_PATHS = build_delivery_center_paths(Path(__file__).resolve())
REPORT_PATHS = DELIVERY_CENTER_PATHS.report_paths
DOCUMENTATION_PATHS = DELIVERY_CENTER_PATHS.documentation_paths
