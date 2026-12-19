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
from app.application.runtime_feedback import RuntimeFeedbackService
from app.application.runtime_feedback.builder import (
    RuntimeFeedbackArtifactFileMissingError,
    RuntimeFeedbackArtifactNotFoundError,
)
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import UserRole
from app.models.operation_schemas import (
    RuntimeFeedbackBriefingRead,
    RuntimeFeedbackDashboardRead,
    RuntimeFeedbackHandoffRead,
    RuntimeFeedbackTrainingPackRead,
)

router = APIRouter()
runtime_feedback_service = RuntimeFeedbackService()


def _artifact_media_type(filename: str) -> str:
    if filename.endswith(".csv"):
        return "text/csv; charset=utf-8"
    if filename.endswith(".json"):
        return "application/json"
    if filename.endswith(".md"):
        return "text/markdown; charset=utf-8"
    return "application/octet-stream"


def get_runtime_feedback_service() -> RuntimeFeedbackService:
    return runtime_feedback_service


@router.get("/dashboard", response_model=RuntimeFeedbackDashboardRead)
def get_runtime_feedback_dashboard(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> RuntimeFeedbackDashboardRead:
    return service.get_dashboard()


@router.get("/training-pack", response_model=RuntimeFeedbackTrainingPackRead)
def get_runtime_feedback_training_pack(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> RuntimeFeedbackTrainingPackRead:
    return service.get_training_pack()


@router.get("/briefing", response_model=RuntimeFeedbackBriefingRead)
def get_runtime_feedback_briefing(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> RuntimeFeedbackBriefingRead:
    return service.get_briefing()


@router.get("/handoff", response_model=RuntimeFeedbackHandoffRead)
def get_runtime_feedback_handoff(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> RuntimeFeedbackHandoffRead:
    return service.get_handoff()


@router.get(
    "/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_runtime_feedback_briefing_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.render_briefing_markdown(),
        filename="runtime-feedback-briefing-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/handoff",
    response_class=Response,
    responses=operational_json_response(RuntimeFeedbackHandoffRead),
)
def download_runtime_feedback_handoff_json(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_json(),
        filename="runtime-feedback-handoff-latest.json",
        media_type="application/json",
    )


@router.get(
    "/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_runtime_feedback_handoff_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.render_handoff_markdown(),
        filename="runtime-feedback-handoff-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def download_runtime_feedback_share_markdown(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.render_share_markdown(),
        filename="runtime-feedback-share-latest.md",
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/export/archive-manifest",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE,
)
def download_runtime_feedback_archive_manifest(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.render_archive_manifest_json(),
        filename="runtime-feedback-archive-manifest-latest.json",
        media_type="application/json; charset=utf-8",
    )


@router.get(
    "/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def download_runtime_feedback_archive(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    return attachment_response(
        content=service.build_archive(),
        filename="runtime-feedback-latest.zip",
        media_type="application/zip",
    )


@router.get(
    "/export/{artifact_key}",
    response_class=Response,
    responses=OPERATIONAL_DYNAMIC_ARTIFACT_RESPONSE,
)
def download_runtime_feedback_artifact(
    artifact_key: str,
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> Response:
    try:
        content, filename = service.read_artifact(artifact_key)
    except RuntimeFeedbackArtifactNotFoundError as exc:
        raise HTTPException(status_code=404, detail="运行反馈产物不存在") from exc
    except RuntimeFeedbackArtifactFileMissingError as exc:
        raise HTTPException(status_code=404, detail="运行反馈产物尚未生成") from exc
    return attachment_response(
        content=content,
        filename=filename,
        media_type=_artifact_media_type(filename),
    )


@router.post("/refresh-runs", response_model=RuntimeFeedbackDashboardRead)
def create_runtime_feedback_refresh_run(
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: RuntimeFeedbackService = Depends(get_runtime_feedback_service),
) -> RuntimeFeedbackDashboardRead:
    return service.refresh(db, context)
