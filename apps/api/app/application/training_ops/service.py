from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.application.audit.service import AuditService
from app.application.operations.export_service import OperationalExportService
from app.application.operations.training_artifact_store import TrainingArtifactStore
from app.application.training_ops.builder import (
    build_briefing,
    build_handoff,
    build_payload,
    build_reports_archive,
    persist_training_ops_refresh,
)
from app.application.training_ops.dependencies import TrainingOpsBuilderDependencies
from app.application.training_ops.paths import REPORT_PATHS, TRAINING_OPS_PATHS
from app.core.request_context import RequestContext
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.models.enums import AuditEntityType
from app.models.operation_schemas import (
    TrainingOpsBriefingRead,
    TrainingOpsHandoffRead,
    TrainingOpsSummaryRead,
)

TrainingOpsRefreshRunner = Callable[[], dict[str, Any]]


class TrainingOpsReportNotFoundError(Exception):
    pass


class TrainingOpsReportMarkdownMissingError(Exception):
    pass


class TrainingOpsReportFileMissingError(Exception):
    pass


class TrainingOpsService:
    """Application use-case facade for training-ops payloads, refresh, and exports."""

    def __init__(
        self,
        *,
        refresh_runner: TrainingOpsRefreshRunner | None = None,
        audit_service: AuditService | None = None,
        operational_export_service: OperationalExportService | None = None,
        training_artifact_store: TrainingArtifactStore | None = None,
        llm_data_policy_service: LLMDataPolicyService | None = None,
    ) -> None:
        if refresh_runner is None:
            from app.infrastructure.training_ops.adapters import EvaluationTrainingOpsRefreshRunner

            refresh_runner = EvaluationTrainingOpsRefreshRunner()

        self.refresh_runner = refresh_runner
        self.audit_service = audit_service or AuditService()
        self.operational_export_service = operational_export_service or OperationalExportService()
        self.training_artifact_store = training_artifact_store or TrainingArtifactStore()
        self.llm_data_policy_service = llm_data_policy_service or LLMDataPolicyService()
        self.dependencies = TrainingOpsBuilderDependencies(
            paths=TRAINING_OPS_PATHS,
            report_paths=REPORT_PATHS,
            training_artifact_store=self.training_artifact_store,
            operational_export_service=self.operational_export_service,
            llm_data_policy_service=self.llm_data_policy_service,
        )

    def get_summary(self, db: Session | None = None) -> TrainingOpsSummaryRead:
        return TrainingOpsSummaryRead.model_validate(build_payload(self.dependencies, db))

    def get_briefing(self, db: Session | None = None) -> TrainingOpsBriefingRead:
        return build_briefing(build_payload(self.dependencies, db))

    def get_handoff(self, db: Session | None = None) -> TrainingOpsHandoffRead:
        payload = build_payload(self.dependencies, db)
        briefing = build_briefing(payload)
        return build_handoff(payload, briefing)

    def refresh(self, db: Session, context: RequestContext) -> TrainingOpsSummaryRead:
        refresh_payload = self.refresh_runner()
        persist_training_ops_refresh(self.dependencies, refresh_payload)
        payload = build_payload(self.dependencies, db)
        paths = self.dependencies.paths
        self.audit_service.record(
            db,
            context,
            action="training_ops_refreshed",
            entity_type=AuditEntityType.SYSTEM_RUNTIME,
            entity_id="training_ops",
            detail={
                "training_data_report": str(paths.training_data_report),
                "training_readiness_report": str(paths.training_readiness_report),
                "project_readiness_report": str(paths.project_readiness_report),
                "runtime_feedback_dashboard": str(paths.runtime_feedback_dashboard),
                "runtime_feedback_gap_report": str(paths.runtime_feedback_gap_report),
                "runtime_feedback_result_quality_gap_csv": str(
                    paths.runtime_feedback_result_quality_gap_csv
                ),
                "runtime_feedback_trusted_observability_gap_csv": str(
                    paths.runtime_feedback_trusted_observability_gap_csv
                ),
                "runtime_feedback_training_pack": str(paths.runtime_feedback_training_pack),
                "data_governance_report": str(paths.data_governance_report),
                "holdout_review_dashboard": str(paths.holdout_review_dashboard),
                "training_execution_report": str(paths.training_execution_report),
                "insight_evidence_calibration_report": str(paths.insight_evidence_calibration_report),
                "model_route_calibration_report": str(paths.model_route_calibration_report),
                "refresh_payload": refresh_payload,
                "summary": payload.get("summary", {}),
            },
        )
        db.commit()
        return TrainingOpsSummaryRead.model_validate(payload)

    def refresh_offline(self) -> TrainingOpsSummaryRead:
        refresh_payload = self.refresh_runner()
        persist_training_ops_refresh(self.dependencies, refresh_payload)
        return self.get_summary()

    def render_briefing_markdown(self, db: Session | None = None) -> str:
        return self.operational_export_service.render_briefing_markdown(
            "training_ops", self.get_briefing(db)
        )

    def render_handoff_json(self, db: Session | None = None) -> str:
        return self.get_handoff(db).model_dump_json(indent=2)

    def render_handoff_markdown(self, db: Session | None = None) -> str:
        return self.operational_export_service.render_handoff_markdown(
            "training_ops", self.get_handoff(db)
        )

    def render_share_markdown(self, db: Session | None = None) -> str:
        payload = build_payload(self.dependencies, db)
        briefing = build_briefing(payload)
        handoff = build_handoff(payload, briefing)
        return self.operational_export_service.render_share_markdown(
            "training_ops", briefing, handoff
        )

    def render_archive_manifest_json(self, db: Session | None = None) -> str:
        payload = build_payload(self.dependencies, db)
        briefing = build_briefing(payload)
        handoff = build_handoff(payload, briefing)
        manifest = self.operational_export_service.build_archive_manifest(
            "training_ops", briefing, handoff
        )
        return json.dumps(manifest, ensure_ascii=False, indent=2, default=str)

    def build_archive(self, db: Session | None = None) -> bytes:
        return build_reports_archive(self.dependencies, db)

    def read_report_markdown(self, report_key: str) -> tuple[str, str]:
        report_meta = self.training_artifact_store.resolve(
            self.dependencies.report_paths,
            report_key,
        )
        if report_meta is None:
            raise TrainingOpsReportNotFoundError(report_key)
        _label, path = report_meta
        markdown_path = self.training_artifact_store.resolve_markdown_path(path)
        if not markdown_path.exists():
            raise TrainingOpsReportMarkdownMissingError(report_key)
        return self.training_artifact_store.read_text(markdown_path), markdown_path.name

    def read_report(self, report_key: str) -> tuple[bytes, str]:
        report_meta = self.training_artifact_store.resolve(
            self.dependencies.report_paths,
            report_key,
        )
        if report_meta is None:
            raise TrainingOpsReportNotFoundError(report_key)
        _label, path = report_meta
        if not path.exists():
            raise TrainingOpsReportFileMissingError(report_key)
        return self.training_artifact_store.read_bytes(path), path.name
