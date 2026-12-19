from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.query.reads import QueryReadUseCases
from app.core.request_context import RequestContext
from app.models.query_session_schemas import (
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
)

if TYPE_CHECKING:
    from app.application.query.report_export import ReportExportService


@dataclass(frozen=True)
class QuerySessionArchivePackage:
    content: bytes
    filename: str


@dataclass(frozen=True)
class QueryExportUseCases:
    read_use_cases: QueryReadUseCases
    report_export_service: ReportExportService

    def get_session(self, db: Session, session_id: str, actor: RequestContext) -> QuerySessionRead:
        return self.read_use_cases.get_session(db, session_id, actor)

    def get_session_briefing(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionBriefingRead:
        return self.read_use_cases.get_session_briefing(db, session_id, actor)

    def get_session_handoff(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionHandoffRead:
        return self.read_use_cases.get_session_handoff(db, session_id, actor)

    def export_evidence_pack(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionEvidencePackRead:
        return self.read_use_cases.export_evidence_pack(db, session_id, actor)

    def render_session_html(
        self,
        session: QuerySessionRead,
        *,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        return self.report_export_service.render_session_html(
            session, briefing=briefing, handoff=handoff
        )

    def render_session_pdf(
        self,
        session: QuerySessionRead,
        *,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> bytes:
        return self.report_export_service.render_session_pdf(
            session, briefing=briefing, handoff=handoff
        )

    def render_session_briefing_markdown(self, briefing: QuerySessionBriefingRead) -> str:
        return self.report_export_service.render_session_briefing_markdown(briefing)

    def render_session_handoff_markdown(self, handoff: QuerySessionHandoffRead) -> str:
        return self.report_export_service.render_session_handoff_markdown(handoff)

    def render_session_share_markdown(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        return self.report_export_service.render_session_share_markdown(
            session, briefing, handoff
        )

    def build_session_archive_manifest(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> dict[str, object]:
        return self.report_export_service.build_session_archive_manifest(
            session, briefing, handoff
        )

    def render_session_archive_readme(self, archive_manifest: dict[str, object]) -> str:
        return self.report_export_service.render_session_archive_readme(archive_manifest)

    def redact_session_export_text(self, value: Any) -> str:
        return self.report_export_service.redact_session_export_text(value)

    def redact_session_export_payload(self, value: Any) -> Any:
        return self.report_export_service.redact_session_export_payload(value)

    def render_session_export_json(
        self,
        value: Any,
        *,
        indent: int | None = None,
        compact: bool = False,
    ) -> str:
        return self.report_export_service.render_session_export_json(
            value,
            indent=indent,
            compact=compact,
        )

    def build_session_archive(
        self, db: Session, session_id: str, actor: RequestContext
    ) -> QuerySessionArchivePackage:
        session = self.get_session(db, session_id, actor)
        evidence_pack = self.export_evidence_pack(db, session_id, actor)
        briefing = self.get_session_briefing(db, session_id, actor)
        handoff = self.get_session_handoff(db, session_id, actor)
        return QuerySessionArchivePackage(
            content=self.report_export_service.build_session_archive(
                session,
                evidence_pack,
                briefing,
                handoff,
            ),
            filename=f"insightsql-archive-{session.id[:8]}.zip",
        )
