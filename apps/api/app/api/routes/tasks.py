from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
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
from app.application.operations.archive_package_builder import OperationalArchivePackageBuilder
from app.application.operations.export_service import OperationalExportService
from app.application.tasks.background_task_service import (
    BackgroundTaskService,
    background_task_service,
)
from app.application.tasks.task_center_metrics_service import TaskCenterMetricsService
from app.core.config import get_settings
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import UserRole
from app.models.operation_schemas import (
    TaskCenterBriefingRead,
    TaskCenterHandoffRead,
    TaskCenterSummaryRead,
)
from app.models.task_schemas import (
    BackgroundTaskRead,
)

router = APIRouter()
operational_export_service = OperationalExportService()
operational_archive_package_builder = OperationalArchivePackageBuilder(operational_export_service)
settings = get_settings()
task_center_metrics_service = TaskCenterMetricsService(settings=settings)


def get_background_task_service() -> BackgroundTaskService:
    return background_task_service


def get_task_center_metrics_service() -> TaskCenterMetricsService:
    return task_center_metrics_service


def get_operational_export_service() -> OperationalExportService:
    return operational_export_service


def get_operational_archive_package_builder() -> OperationalArchivePackageBuilder:
    return operational_archive_package_builder


@router.get("", response_model=list[BackgroundTaskRead])
def list_background_tasks(
    status: str | None = Query(default=None),
    task_type: str | None = Query(default=None),
    submitted_by_role: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    task_service: BackgroundTaskService = Depends(get_background_task_service),
) -> list[BackgroundTaskRead]:
    return task_service.list(
        db,
        actor=context,
        status=status,
        task_type=task_type,
        submitted_by_role=submitted_by_role,
        limit=limit,
    )


@router.get("/summary", response_model=TaskCenterSummaryRead)
def get_task_center_summary(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
) -> TaskCenterSummaryRead:
    return metrics_service.get_summary(db, context)


@router.get("/briefing", response_model=TaskCenterBriefingRead)
def get_task_center_briefing(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
) -> TaskCenterBriefingRead:
    return metrics_service.get_briefing(db, context)


@router.get("/handoff", response_model=TaskCenterHandoffRead)
def get_task_center_handoff(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
) -> TaskCenterHandoffRead:
    return metrics_service.get_handoff(db, context)


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_task_center_briefing_markdown(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    briefing = metrics_service.get_briefing(db, context)
    return attachment_response(
        content=export_service.render_briefing_markdown("task_center", briefing),
        filename="task-center-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(TaskCenterHandoffRead),
)
def download_task_center_handoff_json(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
) -> Response:
    handoff = metrics_service.get_handoff(db, context)
    return attachment_response(
        content=json.dumps(
            handoff.model_dump(mode="json"), ensure_ascii=False, indent=2, default=str
        ),
        filename="task-center-handoff-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_task_center_handoff_markdown(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    handoff = metrics_service.get_handoff(db, context)
    return attachment_response(
        content=export_service.render_handoff_markdown("task_center", handoff),
        filename="task-center-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_task_center_share_markdown(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    handoff = metrics_service.get_handoff(db, context)
    return attachment_response(
        content=export_service.render_share_markdown(
            "task_center", handoff.briefing, handoff
        ),
        filename="task-center-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_task_center_archive_manifest(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
    export_service: OperationalExportService = Depends(get_operational_export_service),
) -> Response:
    handoff = metrics_service.get_handoff(db, context)
    manifest = export_service.build_archive_manifest(
        "task_center", handoff.briefing, handoff
    )
    return attachment_response(
        content=json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
        filename="task-center-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_task_center_archive(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    metrics_service: TaskCenterMetricsService = Depends(get_task_center_metrics_service),
    archive_builder: OperationalArchivePackageBuilder = Depends(
        get_operational_archive_package_builder
    ),
) -> Response:
    summary = metrics_service.get_summary(db, context)
    briefing = metrics_service.build_briefing(summary)
    handoff = metrics_service.build_handoff(summary, briefing)
    return attachment_response(
        content=archive_builder.build_operational_archive(
            domain="task_center",
            filename_prefix="task-center",
            briefing=briefing,
            handoff=handoff,
            extra_json_entries={"task-center-summary-latest.json": summary},
        ),
        filename="task-center-archive-latest.zip",
        media_type="application/zip",
    )


@router.get("/{task_id}", response_model=BackgroundTaskRead)
def get_background_task(
    task_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    task_service: BackgroundTaskService = Depends(get_background_task_service),
) -> BackgroundTaskRead:
    try:
        return task_service.get(db, task_id, actor=context)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
