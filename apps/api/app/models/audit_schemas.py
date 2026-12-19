from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AuditEntityType, UserRole


class AuditLogRead(BaseModel):
    id: str
    tenant_id: str = "default"
    datasource_id: str | None = None
    actor_user_id: str
    actor_role: UserRole
    action: str
    entity_type: AuditEntityType
    entity_id: str
    detail: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
