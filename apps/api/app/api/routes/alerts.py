from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.monitoring import MonitorService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.enums import AlertStatus, UserRole
from app.models.monitoring_schemas import (
    AlertRecordRead,
    AlertStatusUpdateRequest,
)

router = APIRouter()
monitor_service = MonitorService()


def get_monitor_service() -> MonitorService:
    return monitor_service


@router.get("", response_model=list[AlertRecordRead])
def list_alerts(
    datasource_id: str | None = Query(default=None),
    status: AlertStatus | None = Query(default=None),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> list[AlertRecordRead]:
    return service.list_alerts(db, datasource_id, status, actor=context)


@router.put("/{alert_id}/status", response_model=AlertRecordRead)
def update_alert_status(
    alert_id: str,
    payload: AlertStatusUpdateRequest,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> AlertRecordRead:
    return service.update_alert_status(
        db,
        alert_id,
        context,
        AlertStatus(payload.status),
        note=payload.note,
    )
