from __future__ import annotations

import json

from fastapi import APIRouter, Depends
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
from app.application.access_control.builder import (
    build_access_control_archive,
    build_access_control_briefing,
    build_access_control_handoff,
    get_cached_access_control_summary,
)
from app.application.access_control.dependencies import (
    AccessControlBuilderDependencies,
    get_access_control_builder_dependencies,
    get_access_control_operational_export_service,
)
from app.application.operations.export_service import OperationalExportService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import UserRole
from app.models.operation_schemas import (
    AccessControlBriefingRead,
    AccessControlHandoffRead,
    AccessControlSummaryRead,
)

router = APIRouter()


def get_access_control_dependencies() -> AccessControlBuilderDependencies:
    return get_access_control_builder_dependencies()


def get_operational_export_service() -> OperationalExportService:
    return get_access_control_operational_export_service()


@router.get("/summary", response_model=AccessControlSummaryRead)
def get_access_control_summary(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
) -> AccessControlSummaryRead:
    return get_cached_access_control_summary(dependencies, db, context)


@router.get("/briefing", response_model=AccessControlBriefingRead)
def get_access_control_briefing(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
) -> AccessControlBriefingRead:
    summary = get_cached_access_control_summary(dependencies, db, context)
    return build_access_control_briefing(summary)


@router.get("/handoff", response_model=AccessControlHandoffRead)
def get_access_control_handoff(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
) -> AccessControlHandoffRead:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    return build_access_control_handoff(summary, briefing)


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_access_control_briefing_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    return attachment_response(
        content=export_service.render_briefing_markdown("access_control", briefing),
        filename="access-control-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(AccessControlHandoffRead),
)
def download_access_control_handoff_json(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    handoff = build_access_control_handoff(summary, briefing)
    return attachment_response(
        content=json.dumps(
            handoff.model_dump(mode="json"), ensure_ascii=False, indent=2, default=str
        ),
        filename="access-control-handoff-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_access_control_handoff_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    handoff = build_access_control_handoff(summary, briefing)
    return attachment_response(
        content=export_service.render_handoff_markdown("access_control", handoff),
        filename="access-control-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_access_control_share_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    handoff = build_access_control_handoff(summary, briefing)
    return attachment_response(
        content=export_service.render_share_markdown(
            "access_control", briefing, handoff
        ),
        filename="access-control-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_access_control_archive_manifest(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    handoff = build_access_control_handoff(summary, briefing)
    manifest = export_service.build_archive_manifest(
        "access_control", briefing, handoff
    )
    return attachment_response(
        content=json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
        filename="access-control-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_access_control_archive(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    dependencies: AccessControlBuilderDependencies = Depends(get_access_control_dependencies),
) -> Response:
    summary = get_cached_access_control_summary(dependencies, db, context)
    briefing = build_access_control_briefing(summary)
    handoff = build_access_control_handoff(summary, briefing)
    return attachment_response(
        content=build_access_control_archive(dependencies, summary, briefing, handoff),
        filename="access-control-archive-latest.zip",
        media_type="application/zip",
    )
