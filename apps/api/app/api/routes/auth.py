from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.dependencies import resolve_actor_identity_from_headers
from app.application.auth import InvalidAuthSessionError, auth_session_service
from app.core.config import get_settings
from app.models.auth_schemas import (
    AuthSessionCreate,
    AuthSessionRead,
)
from app.models.enums import UserRole

router = APIRouter()


def _build_auth_session_response(
    *,
    authenticated: bool,
    user_id: str | None = None,
    user_role: UserRole | None = None,
    auth_mode: str = "unauthenticated",
    tenant_id: str | None = None,
) -> AuthSessionRead:
    settings = get_settings()
    return AuthSessionRead(
        authenticated=authenticated,
        user_id=user_id,
        user_role=user_role,
        auth_mode=auth_mode,
        tenant_id=tenant_id,
        configured_auth_mode=settings.effective_auth_mode(),
        demo_session_available=settings.allow_default_actor_fallback_enabled(),
        client_header_auth_enabled=settings.trust_client_user_headers_enabled(),
        default_actor_fallback_enabled=settings.allow_default_actor_fallback_enabled(),
    )


def _set_auth_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.auth_session_cookie_name,
        value=token,
        max_age=max(settings.auth_session_ttl_seconds, 1),
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        path="/",
    )


def _clear_auth_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.auth_session_cookie_name,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        path="/",
    )


@router.get("/session", response_model=AuthSessionRead)
def get_auth_session(request: Request) -> AuthSessionRead:
    settings = get_settings()
    resolved = resolve_actor_identity_from_headers(
        request.headers,
        session_token=request.cookies.get(settings.auth_session_cookie_name),
        allow_unauthenticated=True,
    )
    if resolved is None:
        return _build_auth_session_response(authenticated=False)
    return _build_auth_session_response(
        authenticated=True,
        user_id=resolved.user_id,
        user_role=resolved.user_role,
        auth_mode=resolved.auth_mode,
        tenant_id=resolved.tenant_id,
    )


@router.post("/demo-sessions", response_model=AuthSessionRead)
def create_demo_session(payload: AuthSessionCreate, response: Response) -> AuthSessionRead:
    settings = get_settings()
    if not settings.allow_default_actor_fallback_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前环境不允许建立演示身份会话",
        )

    user_id = (payload.user_id or settings.default_user_id).strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="演示身份 user_id 不能为空"
        )
    if payload.user_role is not None:
        user_role = payload.user_role
    else:
        try:
            user_role = UserRole(settings.default_user_role)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="默认演示角色配置无效"
            ) from exc
    try:
        token = auth_session_service.issue_session(user_id, user_role)
    except InvalidAuthSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=exc.detail,
        ) from exc
    _set_auth_cookie(response, token)
    return _build_auth_session_response(
        authenticated=True,
        user_id=user_id,
        user_role=user_role,
        auth_mode="demo_session",
        tenant_id=settings.default_tenant_id,
    )


@router.delete("/session", response_model=AuthSessionRead)
def clear_auth_session(response: Response) -> AuthSessionRead:
    _clear_auth_cookie(response)
    return _build_auth_session_response(authenticated=False)
