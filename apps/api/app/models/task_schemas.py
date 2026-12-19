from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AuditEntityType, BackgroundTaskStatus, BackgroundTaskType
from app.models.query_session_schemas import QuerySessionRead


class BackgroundTaskRead(BaseModel):
    id: str
    tenant_id: str = "default"
    task_type: BackgroundTaskType
    entity_type: AuditEntityType
    entity_id: str
    status: BackgroundTaskStatus
    submitted_by_user_id: str
    submitted_by_role: str
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class QuerySessionApprovalTaskResponse(BaseModel):
    task: BackgroundTaskRead
    session: QuerySessionRead


class MonitorRunTaskResponse(BaseModel):
    task: BackgroundTaskRead
