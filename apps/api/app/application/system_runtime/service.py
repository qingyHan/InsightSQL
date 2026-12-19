from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.application.monitoring.scheduler import scheduler_service
from app.application.operations.archive_package_builder import OperationalArchivePackageBuilder
from app.application.operations.export_service import OperationalExportService
from app.application.operations.training_artifact_store import TrainingArtifactStore
from app.application.query_service_registry import query_service_registry
from app.application.system_runtime.approval_queue_review import approval_queue_review_service
from app.application.system_runtime.metrics_service import SystemRuntimeMetricsService
from app.core.config import get_settings
from app.core.project_paths import resolve_project_root
from app.core.request_context import RequestContext
from app.infrastructure.events.query_event_broker import query_event_broker
from app.infrastructure.llm.local import LocalLLMService
from app.models.correction_schemas import (
    CorrectionRepositoryListRead,
)
from app.models.operation_schemas import SystemRuntimeBriefingRead, SystemRuntimeHandoffRead

ROOT = resolve_project_root(Path(__file__).resolve())
SYSTEM_RUNTIME_ARTIFACTS: dict[str, tuple[str, Path]] = {
    "startup_guide": ("项目启动指南", ROOT / "docs" / "operations" / "startup.md"),
}


class SystemRuntimeService:
    """Owns system runtime briefing, handoff, artifact export, and support views."""

    def __init__(
        self,
        *,
        metrics_service: SystemRuntimeMetricsService | None = None,
        operational_export_service: OperationalExportService | None = None,
        training_artifact_store: TrainingArtifactStore | None = None,
    ) -> None:
        self.operational_export_service = operational_export_service or OperationalExportService()
        self.archive_package_builder = OperationalArchivePackageBuilder(
            self.operational_export_service
        )
        self.training_artifact_store = training_artifact_store or TrainingArtifactStore()
        self.correction_repository_service = query_service_registry.correction_repository_service
        self.metrics_service = metrics_service or self._build_metrics_service()

    def get_briefing(
        self,
        db: Session,
        actor: RequestContext,
    ) -> SystemRuntimeBriefingRead:
        return self.metrics_service.get_briefing(db, actor)

    def get_handoff(
        self,
        db: Session,
        actor: RequestContext,
    ) -> SystemRuntimeHandoffRead:
        return self.metrics_service.get_handoff(db, actor)

    def list_correction_repository_entries(
        self,
        db: Session,
        *,
        datasource_id: str | None,
        actor: RequestContext,
        limit: int,
    ) -> CorrectionRepositoryListRead:
        return self.correction_repository_service.list_entries(
            db,
            datasource_id=datasource_id,
            actor=actor,
            limit=limit,
        )

    def render_briefing_markdown(
        self,
        db: Session,
        actor: RequestContext,
    ) -> str:
        briefing = self.get_briefing(db, actor)
        return self.operational_export_service.render_briefing_markdown(
            "system_runtime", briefing
        )

    def render_handoff_json(
        self,
        db: Session,
        actor: RequestContext,
    ) -> str:
        handoff = self.get_handoff(db, actor)
        return json.dumps(handoff.model_dump(mode="json"), ensure_ascii=False, indent=2, default=str)

    def render_handoff_markdown(
        self,
        db: Session,
        actor: RequestContext,
    ) -> str:
        handoff = self.get_handoff(db, actor)
        return self.operational_export_service.render_handoff_markdown(
            "system_runtime", handoff
        )

    def render_share_markdown(
        self,
        db: Session,
        actor: RequestContext,
    ) -> str:
        briefing = self.get_briefing(db, actor)
        handoff = self.metrics_service.build_handoff(briefing)
        return self.operational_export_service.render_share_markdown(
            "system_runtime", briefing, handoff
        )

    def render_archive_manifest_json(
        self,
        db: Session,
        actor: RequestContext,
    ) -> str:
        briefing = self.get_briefing(db, actor)
        handoff = self.metrics_service.build_handoff(briefing)
        manifest = self.operational_export_service.build_archive_manifest(
            "system_runtime", briefing, handoff
        )
        return json.dumps(manifest, ensure_ascii=False, indent=2, default=str)

    def render_startup_guide_markdown(self) -> str:
        startup_guide = self.artifact_path("startup_guide")
        if startup_guide.exists():
            return self.training_artifact_store.read_text(startup_guide)
        return "# 项目启动文档暂不可用\n"

    def build_archive(
        self,
        db: Session,
        actor: RequestContext,
    ) -> bytes:
        briefing = self.get_briefing(db, actor)
        handoff = self.metrics_service.build_handoff(briefing)
        startup_guide = self.artifact_path("startup_guide")
        extra_bytes_entries = (
            {"insightsql-startup-guide.md": self.training_artifact_store.read_bytes(startup_guide)}
            if startup_guide.exists()
            else None
        )
        return self.archive_package_builder.build_operational_archive(
            domain="system_runtime",
            filename_prefix="system-runtime",
            briefing=briefing,
            handoff=handoff,
            extra_bytes_entries=extra_bytes_entries,
        )

    def artifact_path(self, key: str) -> Path:
        resolved = self.training_artifact_store.resolve(SYSTEM_RUNTIME_ARTIFACTS, key)
        if resolved is None:
            raise KeyError(f"系统运行产物未注册: {key}")
        return resolved[1]

    def _build_metrics_service(self) -> SystemRuntimeMetricsService:
        settings = get_settings()
        local_llm_service = LocalLLMService()
        return SystemRuntimeMetricsService(
            settings=settings,
            session_diagnostics_service=query_service_registry.session_diagnostics_service,
            session_repair_attempt_service=query_service_registry.session_repair_attempt_service,
            session_state_history_service=query_service_registry.session_state_history_service,
            query_runtime_recovery_service=query_service_registry.query_runtime_recovery_service,
            approval_queue_review_service=approval_queue_review_service,
            local_llm_service=local_llm_service,
            scheduler_service=scheduler_service,
            query_event_broker=query_event_broker,
        )
