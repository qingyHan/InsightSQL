from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.audit.service import AuditService
from app.application.llm.dependencies import (
    LocalLLMStatusProvider,
    get_llm_runtime_audit_service,
    get_local_llm_status_provider,
)
from app.application.llm.dependencies import (
    get_llm_runtime_service as get_application_llm_runtime_service,
)
from app.application.llm.runtime_config import LLMRuntimeService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import AuditEntityType, UserRole
from app.models.llm_schemas import (
    LLMRuntimeConfigRead,
    LLMRuntimeConfigUpdate,
    LocalLLMStatusRead,
)

router = APIRouter()


def get_local_llm_service() -> LocalLLMStatusProvider:
    return get_local_llm_status_provider()


def get_llm_runtime_service() -> LLMRuntimeService:
    return get_application_llm_runtime_service()


def get_audit_service() -> AuditService:
    return get_llm_runtime_audit_service()


@router.get("/status", response_model=LocalLLMStatusRead)
def get_local_llm_status(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: LocalLLMStatusProvider = Depends(get_local_llm_service),
) -> LocalLLMStatusRead:
    return service.get_status()


@router.get("/runtime-config", response_model=LLMRuntimeConfigRead)
def get_runtime_config(
    _: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)),
    service: LLMRuntimeService = Depends(get_llm_runtime_service),
) -> LLMRuntimeConfigRead:
    return service.get_runtime_config()


@router.put("/runtime-config", response_model=LLMRuntimeConfigRead)
def update_runtime_config(
    payload: LLMRuntimeConfigUpdate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: LLMRuntimeService = Depends(get_llm_runtime_service),
    audit: AuditService = Depends(get_audit_service),
) -> LLMRuntimeConfigRead:
    try:
        before = LLMRuntimeConfigRead.model_validate(service.get_runtime_config())
        after = LLMRuntimeConfigRead.model_validate(
            service.update_backend_mode(payload.backend_mode)
        )
        audit.record(
            db,
            context,
            action="llm_runtime_backend_updated",
            entity_type=AuditEntityType.SYSTEM_RUNTIME,
            entity_id="llm_runtime",
            detail={
                "previous_backend_mode": before.backend_mode,
                "next_backend_mode": after.backend_mode,
                "allowed_backends": after.allowed_backends,
            },
        )
        db.commit()
        return after
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
