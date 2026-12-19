from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.models.enums import UserRole


class APIResponse(BaseModel):
    ok: bool = True
    message: str = "success"


class HealthResponse(BaseModel):
    app: str
    env: str
    now: datetime


class RequestActor(BaseModel):
    user_id: str
    user_role: UserRole
