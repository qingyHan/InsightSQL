from __future__ import annotations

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
from app.application.delivery_center import DeliveryCenterService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import UserRole
from app.models.operation_schemas import (
    DeliveryCenterBriefingRead,
    DeliveryCenterHandoffRead,
    DeliveryCenterSummaryRead,
)

router = APIRouter()
delivery_center_service = DeliveryCenterService()


def get_delivery_center_service() -> DeliveryCenterService:
    return delivery_center_service


@router.get("/summary", response_model=DeliveryCenterSummaryRead)
def get_delivery_center_summary(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> DeliveryCenterSummaryRead:
    return service.get_summary(db, context)


@router.post("/refresh-runs", response_model=DeliveryCenterSummaryRead)
def create_delivery_center_refresh_run(
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> DeliveryCenterSummaryRead:
    return service.refresh(db, context)


@router.get("/briefing", response_model=DeliveryCenterBriefingRead)
def get_delivery_center_briefing(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> DeliveryCenterBriefingRead:
    return service.get_briefing(db, context)


@router.get("/handoff", response_model=DeliveryCenterHandoffRead)
def get_delivery_center_handoff(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> DeliveryCenterHandoffRead:
    return service.get_handoff(db, context)


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_delivery_center_briefing_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.render_briefing_markdown(db, context),
        filename="delivery-center-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(DeliveryCenterHandoffRead),
)
def download_delivery_center_handoff_json(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_json(db, context),
        filename="delivery-center-handoff-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_delivery_center_handoff_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_markdown(db, context),
        filename="delivery-center-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_delivery_center_share_markdown(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.render_share_markdown(db, context),
        filename="delivery-center-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_delivery_center_archive_manifest(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.render_archive_manifest_json(db, context),
        filename="delivery-center-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_delivery_center_archive(
    db: Session = Depends(get_db),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    service: DeliveryCenterService = Depends(get_delivery_center_service),
) -> Response:
    return attachment_response(
        content=service.build_archive(db, context),
        filename="delivery-center-archive-latest.zip",
        media_type="application/zip",
    )
