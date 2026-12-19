from __future__ import annotations

import json
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.application.access_control.security_baseline import SecurityBaselineService
from app.application.audit.service import AuditService
from app.application.delivery_center.builder import (
    build_delivery_archive,
    build_delivery_briefing,
    build_delivery_handoff,
    get_cached_delivery_summary,
)
from app.application.delivery_center.dependencies import DeliveryCenterBuilderDependencies
from app.application.delivery_center.paths import DELIVERY_CENTER_PATHS, DeliveryCenterPaths
from app.application.operations.export_service import OperationalExportService
from app.application.operations.training_artifact_store import TrainingArtifactStore
from app.core.config import get_settings
from app.core.request_context import RequestContext
from app.core.ttl_cache import TTLCache
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.infrastructure.vcs.git_revision import resolve_git_revision
from app.models.enums import AuditEntityType
from app.models.operation_schemas import (
    DeliveryCenterBriefingRead,
    DeliveryCenterHandoffRead,
    DeliveryCenterSummaryRead,
)

DeliveryCenterRefreshRunner = Callable[[Session], dict[str, object]]


def _resolve_delivery_git_revision() -> str:
    return resolve_git_revision() or "unknown"


class DeliveryCenterService:
    """Application use-case facade for delivery-center summaries, refresh, and exports."""

    def __init__(
        self,
        *,
        refresh_runner: DeliveryCenterRefreshRunner | None = None,
        audit_service: AuditService | None = None,
        operational_export_service: OperationalExportService | None = None,
        training_artifact_store: TrainingArtifactStore | None = None,
        llm_data_policy_service: LLMDataPolicyService | None = None,
        security_baseline_service: SecurityBaselineService | None = None,
        paths: DeliveryCenterPaths | None = None,
        resolve_git_revision_fn: Callable[[], str] | None = None,
    ) -> None:
        settings = get_settings()
        paths = paths or DELIVERY_CENTER_PATHS
        resolve_git_revision_fn = resolve_git_revision_fn or _resolve_delivery_git_revision
        if refresh_runner is None:
            from app.infrastructure.runtime_feedback.adapters import (
                EvaluationRuntimeFeedbackRefreshRunner,
            )

            refresh_runner = EvaluationRuntimeFeedbackRefreshRunner()

        self.refresh_runner = refresh_runner
        self.audit_service = audit_service or AuditService()
        self.operational_export_service = operational_export_service or OperationalExportService()
        self.training_artifact_store = training_artifact_store or TrainingArtifactStore()
        self.llm_data_policy_service = llm_data_policy_service or LLMDataPolicyService()
        self.security_baseline_service = security_baseline_service or SecurityBaselineService()
        self.paths = paths
        self.summary_cache = TTLCache(
            0 if settings.app_env == "test" else settings.delivery_center_summary_cache_ttl_seconds,
            settings.control_plane_cache_max_entries,
        )
        self.dependencies = DeliveryCenterBuilderDependencies(
            paths=paths,
            report_paths=paths.report_paths,
            documentation_paths=paths.documentation_paths,
            summary_cache=self.summary_cache,
            training_artifact_store=self.training_artifact_store,
            llm_data_policy_service=self.llm_data_policy_service,
            security_baseline_service=self.security_baseline_service,
            operational_export_service=self.operational_export_service,
            resolve_git_revision=resolve_git_revision_fn,
        )

    def get_summary(self, db: Session, context: RequestContext) -> DeliveryCenterSummaryRead:
        return get_cached_delivery_summary(self.dependencies, db, context)

    def refresh(self, db: Session, context: RequestContext) -> DeliveryCenterSummaryRead:
        refresh_payload = self.refresh_runner(db)
        self.summary_cache.clear()
        summary = self.get_summary(db, context)
        self.audit_service.record(
            db,
            context,
            action="delivery_center_refreshed",
            entity_type=AuditEntityType.SYSTEM_RUNTIME,
            entity_id="delivery_center",
            detail={
                "refresh_payload": refresh_payload,
                "project_readiness_report": str(self.paths.project_readiness_report),
                "training_ops_refresh_report": str(self.paths.training_ops_refresh_report),
                "runtime_feedback_result_quality_gap_csv": str(
                    self.paths.runtime_feedback_result_quality_gap_csv
                ),
                "runtime_feedback_trusted_observability_gap_csv": str(
                    self.paths.runtime_feedback_trusted_observability_gap_csv
                ),
                "full_verify_report": str(self.paths.full_verify_report),
                "summary": summary.model_dump(mode="json"),
            },
        )
        db.commit()
        return summary

    def get_briefing(self, db: Session, context: RequestContext) -> DeliveryCenterBriefingRead:
        return build_delivery_briefing(self.get_summary(db, context))

    def get_handoff(self, db: Session, context: RequestContext) -> DeliveryCenterHandoffRead:
        summary = self.get_summary(db, context)
        briefing = build_delivery_briefing(summary)
        return build_delivery_handoff(summary, briefing)

    def render_briefing_markdown(self, db: Session, context: RequestContext) -> str:
        return self.operational_export_service.render_briefing_markdown(
            "delivery_center", self.get_briefing(db, context)
        )

    def render_handoff_json(self, db: Session, context: RequestContext) -> str:
        return json.dumps(
            self.get_handoff(db, context).model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    def render_handoff_markdown(self, db: Session, context: RequestContext) -> str:
        return self.operational_export_service.render_handoff_markdown(
            "delivery_center", self.get_handoff(db, context)
        )

    def render_share_markdown(self, db: Session, context: RequestContext) -> str:
        summary = self.get_summary(db, context)
        briefing = build_delivery_briefing(summary)
        handoff = build_delivery_handoff(summary, briefing)
        return self.operational_export_service.render_share_markdown(
            "delivery_center", briefing, handoff
        )

    def render_archive_manifest_json(self, db: Session, context: RequestContext) -> str:
        summary = self.get_summary(db, context)
        briefing = build_delivery_briefing(summary)
        handoff = build_delivery_handoff(summary, briefing)
        manifest = self.operational_export_service.build_archive_manifest(
            "delivery_center", briefing, handoff
        )
        return json.dumps(manifest, ensure_ascii=False, indent=2, default=str)

    def build_archive(self, db: Session, context: RequestContext) -> bytes:
        summary = self.get_summary(db, context)
        briefing = build_delivery_briefing(summary)
        handoff = build_delivery_handoff(summary, briefing)
        return build_delivery_archive(self.dependencies, summary, briefing, handoff)
