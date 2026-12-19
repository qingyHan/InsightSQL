from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.api.export_responses import (
    OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
    OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
    OPERATIONAL_DYNAMIC_ARTIFACT_RESPONSE,
    OPERATIONAL_MARKDOWN_RESPONSE,
    attachment_response,
    operational_json_response,
)
from app.application.training_ops import (
    TrainingOpsReportFileMissingError,
    TrainingOpsReportMarkdownMissingError,
    TrainingOpsReportNotFoundError,
    TrainingOpsService,
)
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import UserRole
from app.models.operation_schemas import (
    TrainingOpsBriefingRead,
    TrainingOpsHandoffRead,
    TrainingOpsSummaryRead,
)

router = APIRouter()
training_ops_service = TrainingOpsService()


def _report_media_type(filename: str) -> str:
    if filename.endswith(".csv"):
        return "text/csv; charset=utf-8"
    if filename.endswith(".md"):
        return "text/markdown; charset=utf-8"
    if filename.endswith(".json"):
        return "application/json"
    return "application/octet-stream"


def get_training_ops_service() -> TrainingOpsService:
    return training_ops_service


@router.get("/summary", response_model=TrainingOpsSummaryRead)
def get_training_ops_summary(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> TrainingOpsSummaryRead:
    return service.get_summary(db)


@router.get("/briefing", response_model=TrainingOpsBriefingRead)
def get_training_ops_briefing(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> TrainingOpsBriefingRead:
    return service.get_briefing(db)


@router.get("/handoff", response_model=TrainingOpsHandoffRead)
def get_training_ops_handoff(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> TrainingOpsHandoffRead:
    return service.get_handoff(db)


@router.post("/refresh-runs", response_model=TrainingOpsSummaryRead)
def create_training_ops_refresh_run(
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> TrainingOpsSummaryRead:
    return service.refresh(db, context)


@router.post("/offline-refresh-runs", response_model=TrainingOpsSummaryRead)
def create_training_ops_offline_refresh_run(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> TrainingOpsSummaryRead:
    return service.refresh_offline()


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_training_ops_briefing_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.render_briefing_markdown(db),
        filename="training-ops-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_training_ops_handoff_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_markdown(db),
        filename="training-ops-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(TrainingOpsHandoffRead),
)
def download_training_ops_handoff_json(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_json(db),
        filename="training-ops-handoff-latest.json",
        media_type="application/json",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_training_ops_share_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.render_share_markdown(db),
        filename="training-ops-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_training_ops_archive_manifest(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.render_archive_manifest_json(db),
        filename="training-ops-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_training_ops_export_archive(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    return attachment_response(
        content=service.build_archive(db),
        filename="training-ops-reports-latest.zip",
        media_type="application/zip",
    )


@router.get(
    "/export/{report_key}.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_training_ops_report_markdown(
    report_key: str,
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    try:
        content, filename = service.read_report_markdown(report_key)
    except TrainingOpsReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail="报告不存在") from exc
    except TrainingOpsReportMarkdownMissingError as exc:
        raise HTTPException(status_code=404, detail="该报告暂无 Markdown 导出") from exc
    return attachment_response(
        content=content,
        filename=filename,
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/{report_key}",
    response_class=Response,
    responses=OPERATIONAL_DYNAMIC_ARTIFACT_RESPONSE,
)
def download_training_ops_report(
    report_key: str,
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: TrainingOpsService = Depends(get_training_ops_service),
) -> Response:
    try:
        content, filename = service.read_report(report_key)
    except TrainingOpsReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail="报告不存在") from exc
    except TrainingOpsReportFileMissingError as exc:
        raise HTTPException(status_code=404, detail="报告文件尚未生成") from exc
    return attachment_response(
        content=content,
        filename=filename,
        media_type=_report_media_type(filename),
    )
