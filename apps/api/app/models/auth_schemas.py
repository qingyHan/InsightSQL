from __future__ import annotations

from pydantic import BaseModel

from app.models.enums import UserRole


class AuthSessionCreate(BaseModel):
    user_id: str | None = None
    user_role: UserRole | None = None


class AuthSessionRead(BaseModel):
    authenticated: bool = False
    user_id: str | None = None
    user_role: UserRole | None = None
    auth_mode: str = "unauthenticated"
    tenant_id: str | None = None
    configured_auth_mode: str = "hybrid"
    demo_session_available: bool = False
    client_header_auth_enabled: bool = False
    default_actor_fallback_enabled: bool = False
