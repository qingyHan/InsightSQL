from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.api.export_responses import (
    OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
    OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
    OPERATIONAL_MARKDOWN_RESPONSE,
    attachment_response,
    operational_json_response,
)
from app.application.system_runtime import SystemRuntimeService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.correction_schemas import (
    CorrectionRepositoryListRead,
)
from app.models.enums import UserRole
from app.models.operation_schemas import SystemRuntimeBriefingRead, SystemRuntimeHandoffRead

router = APIRouter()
system_runtime_service = SystemRuntimeService()


def get_system_runtime_service() -> SystemRuntimeService:
    return system_runtime_service


@router.get("/briefing", response_model=SystemRuntimeBriefingRead)
def get_system_runtime_briefing(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> SystemRuntimeBriefingRead:
    return service.get_briefing(db, context)


@router.get("/correction-repository", response_model=CorrectionRepositoryListRead)
def get_correction_repository(
    datasource_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> CorrectionRepositoryListRead:
    return service.list_correction_repository_entries(
        db,
        datasource_id=datasource_id,
        actor=context,
        limit=limit,
    )


@router.get("/handoff", response_model=SystemRuntimeHandoffRead)
def get_system_runtime_handoff(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> SystemRuntimeHandoffRead:
    return service.get_handoff(db, context)


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_system_runtime_briefing_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_briefing_markdown(db, context),
        filename="system-runtime-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(SystemRuntimeHandoffRead),
)
def download_system_runtime_handoff_json(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_json(db, context),
        filename="system-runtime-handoff-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_system_runtime_handoff_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_markdown(db, context),
        filename="system-runtime-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_system_runtime_share_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_share_markdown(db, context),
        filename="system-runtime-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_system_runtime_archive_manifest(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_archive_manifest_json(db, context),
        filename="system-runtime-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/startup-guide.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_startup_guide_markdown(
    _: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.render_startup_guide_markdown(),
        filename="insightsql-startup-guide.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_system_runtime_archive(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: SystemRuntimeService = Depends(get_system_runtime_service),
) -> Response:
    return attachment_response(
        content=service.build_archive(db, context),
        filename="system-runtime-archive-latest.zip",
        media_type="application/zip",
    )
