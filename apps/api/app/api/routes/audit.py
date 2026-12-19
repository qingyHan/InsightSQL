from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.audit.service import AuditService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.audit_schemas import (
    AuditLogRead,
)
from app.models.enums import AuditEntityType, UserRole

router = APIRouter()
audit_service = AuditService()


def get_audit_service() -> AuditService:
    return audit_service


@router.get("/logs", response_model=list[AuditLogRead])
def list_audit_logs(
    datasource_id: str | None = Query(default=None),
    entity_type: AuditEntityType | None = Query(default=None),
    actor_role: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    context: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.AUDITOR)),
    db: Session = Depends(get_db),
    service: AuditService = Depends(get_audit_service),
) -> list[AuditLogRead]:
    return service.list_logs(
        db,
        actor=context,
        datasource_id=datasource_id,
        entity_type=entity_type,
        actor_role=actor_role,
        limit=limit,
    )
