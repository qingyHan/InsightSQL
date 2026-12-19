from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.core.encryption import decrypt_secret, encrypt_secret
from app.models.enums import UserRole


class InvalidAuthSessionError(ValueError):
    def __init__(self, detail: str = "认证会话无效，请重新登录或重新建立演示会话") -> None:
        super().__init__(detail)
        self.detail = detail


def _invalid_session(
    detail: str = "认证会话无效，请重新登录或重新建立演示会话",
) -> InvalidAuthSessionError:
    return InvalidAuthSessionError(detail)


@dataclass(frozen=True, slots=True)
class AuthSessionActor:
    user_id: str
    user_role: UserRole
    expires_at: datetime


class AuthSessionService:
    def issue_session(self, user_id: str, user_role: UserRole) -> str:
        settings = get_settings()
        issued_at = datetime.now(UTC)
        expires_at = issued_at + timedelta(seconds=max(settings.auth_session_ttl_seconds, 1))
        payload = {
            "user_id": user_id.strip(),
            "user_role": user_role.value,
            "issued_at": issued_at.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
        token = encrypt_secret(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        if not token:
            raise _invalid_session()
        return token

    def read_session(self, token: str | None) -> AuthSessionActor:
        normalized = token.strip() if isinstance(token, str) else ""
        if not normalized:
            raise _invalid_session()
        try:
            decrypted = decrypt_secret(normalized)
        except Exception as exc:  # noqa: BLE001
            raise _invalid_session() from exc
        if not decrypted:
            raise _invalid_session()
        try:
            payload = json.loads(decrypted)
        except json.JSONDecodeError as exc:
            raise _invalid_session() from exc

        user_id = str(payload.get("user_id", "")).strip()
        role_value = str(payload.get("user_role", "")).strip()
        expires_raw = payload.get("expires_at")
        if not user_id or not role_value or not isinstance(expires_raw, str):
            raise _invalid_session()

        try:
            user_role = UserRole(role_value)
        except ValueError as exc:
            raise _invalid_session("认证会话角色无效，请重新建立会话") from exc

        try:
            expires_at = datetime.fromisoformat(expires_raw)
        except ValueError as exc:
            raise _invalid_session() from exc
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise _invalid_session("认证会话已过期，请重新建立演示会话")

        return AuthSessionActor(user_id=user_id, user_role=user_role, expires_at=expires_at)


auth_session_service = AuthSessionService()
