from __future__ import annotations

from dataclasses import dataclass

from app.models.enums import UserRole


@dataclass(frozen=True, slots=True)
class RequestContext:
    user_id: str
    user_role: UserRole
    auth_mode: str = "trusted_headers"
    tenant_id: str = "default"
