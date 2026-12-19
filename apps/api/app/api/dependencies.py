from __future__ import annotations

import hmac
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

from app.application.auth import InvalidAuthSessionError, auth_session_service
from app.core.config import get_settings
from app.core.request_context import RequestContext
from app.models.enums import UserRole


@dataclass(frozen=True, slots=True)
class ResolvedActorIdentity:
    user_id: str
    user_role: UserRole
    auth_mode: str
    tenant_id: str


@dataclass(frozen=True, slots=True)
class ExtractedIdentityHeaders:
    client_header_user_id: str | None = None
    client_header_user_role: str | None = None
    client_header_tenant_id: str | None = None
    proxy_user_id: str | None = None
    proxy_user_role: str | None = None
    proxy_tenant_id: str | None = None
    proxy_auth_token: str | None = None


def _normalize_identity_value(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def _require_complete_identity(
    user_id: str | None,
    user_role: str | None,
    *,
    source_label: str,
) -> bool:
    has_user_id = user_id is not None
    has_user_role = user_role is not None
    if has_user_id != has_user_role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{source_label}需要同时提供用户标识和角色",
        )
    return has_user_id and has_user_role


def extract_identity_headers(headers: Mapping[str, str]) -> ExtractedIdentityHeaders:
    settings = get_settings()
    return ExtractedIdentityHeaders(
        client_header_user_id=_normalize_identity_value(headers.get("X-User-Id")),
        client_header_user_role=_normalize_identity_value(headers.get("X-User-Role")),
        client_header_tenant_id=_normalize_identity_value(headers.get("X-Tenant-Id")),
        proxy_user_id=_normalize_identity_value(headers.get(settings.trusted_proxy_user_id_header)),
        proxy_user_role=_normalize_identity_value(
            headers.get(settings.trusted_proxy_user_role_header)
        ),
        proxy_tenant_id=_normalize_identity_value(
            headers.get(settings.trusted_proxy_tenant_id_header)
        ),
        proxy_auth_token=_normalize_identity_value(headers.get(settings.trusted_proxy_auth_header)),
    )


def resolve_actor_identity(
    raw_user_id: str | None,
    raw_user_role: str | None,
    *,
    session_token: str | None = None,
    allow_unauthenticated: bool = False,
    tenant_id: str | None = None,
    proxy_user_id: str | None = None,
    proxy_user_role: str | None = None,
    proxy_tenant_id: str | None = None,
    proxy_auth_token: str | None = None,
) -> ResolvedActorIdentity | None:
    settings = get_settings()
    normalized_user_id = _normalize_identity_value(raw_user_id)
    normalized_user_role = _normalize_identity_value(raw_user_role)
    normalized_proxy_user_id = _normalize_identity_value(proxy_user_id)
    normalized_proxy_user_role = _normalize_identity_value(proxy_user_role)
    normalized_tenant_id = _normalize_identity_value(tenant_id)
    normalized_proxy_tenant_id = _normalize_identity_value(proxy_tenant_id)
    normalized_proxy_auth_token = _normalize_identity_value(proxy_auth_token)
    normalized_session_token = _normalize_identity_value(session_token)
    default_tenant_id = _normalize_identity_value(settings.default_tenant_id) or "default"

    has_proxy_identity = _require_complete_identity(
        normalized_proxy_user_id,
        normalized_proxy_user_role,
        source_label="受信代理身份头",
    )
    has_client_header_identity = _require_complete_identity(
        normalized_user_id,
        normalized_user_role,
        source_label="客户端身份头",
    )

    resolved_user_id: str
    resolved_role: str
    resolved_tenant_id: str
    auth_mode: str
    if has_proxy_identity:
        assert normalized_proxy_user_id is not None
        assert normalized_proxy_user_role is not None
        if not settings.trust_client_user_headers_enabled():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="当前环境不接受受信代理身份头，请检查认证模式配置",
            )
        expected_proxy_auth_secret = _normalize_identity_value(settings.trusted_proxy_auth_secret)
        if not expected_proxy_auth_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="当前环境尚未完成受信代理共享密钥配置",
            )
        # 使用 hmac.compare_digest 进行常数时间比较，防止时序攻击
        if not normalized_proxy_auth_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="受信代理身份校验失败，缺少认证令牌",
            )
        if not hmac.compare_digest(normalized_proxy_auth_token, expected_proxy_auth_secret):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="受信代理身份校验失败，请确认代理共享密钥配置",
            )
        resolved_user_id = normalized_proxy_user_id
        resolved_role = normalized_proxy_user_role
        auth_mode = "trusted_proxy_headers"
        resolved_tenant_id = normalized_proxy_tenant_id or default_tenant_id
    elif normalized_session_token and settings.allow_default_actor_fallback_enabled():
        try:
            session_actor = auth_session_service.read_session(normalized_session_token)
        except InvalidAuthSessionError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=exc.detail,
            ) from exc
        return ResolvedActorIdentity(
            user_id=session_actor.user_id,
            user_role=session_actor.user_role,
            auth_mode="demo_session",
            tenant_id=normalized_tenant_id or default_tenant_id,
        )
    elif has_client_header_identity:
        assert normalized_user_id is not None
        assert normalized_user_role is not None
        if settings.effective_auth_mode() == "proxy":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="当前环境仅接受受信代理注入的身份头",
            )
        if not settings.trust_client_user_headers_enabled():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="当前环境不接受客户端直传身份，请接入受信认证代理",
            )
        resolved_user_id = normalized_user_id
        resolved_role = normalized_user_role
        auth_mode = "trusted_headers"
        resolved_tenant_id = normalized_tenant_id or default_tenant_id
    elif normalized_session_token:
        if allow_unauthenticated:
            return None
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="当前环境不接受演示会话，请接入受信认证代理",
        )
    elif settings.allow_default_actor_fallback_enabled():
        resolved_user_id = settings.default_user_id
        resolved_role = settings.default_user_role
        auth_mode = "default_actor_fallback"
        resolved_tenant_id = normalized_tenant_id or default_tenant_id
    elif allow_unauthenticated:
        return None
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="当前环境不允许回退到默认演示身份",
        )
    try:
        role = UserRole(resolved_role)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="无效的用户角色"
        ) from exc
    return ResolvedActorIdentity(
        user_id=resolved_user_id, user_role=role, auth_mode=auth_mode, tenant_id=resolved_tenant_id
    )


def resolve_actor_identity_from_headers(
    headers: Mapping[str, str],
    *,
    session_token: str | None = None,
    allow_unauthenticated: bool = False,
) -> ResolvedActorIdentity | None:
    extracted = extract_identity_headers(headers)
    return resolve_actor_identity(
        extracted.client_header_user_id,
        extracted.client_header_user_role,
        session_token=session_token,
        allow_unauthenticated=allow_unauthenticated,
        tenant_id=extracted.client_header_tenant_id,
        proxy_user_id=extracted.proxy_user_id,
        proxy_user_role=extracted.proxy_user_role,
        proxy_tenant_id=extracted.proxy_tenant_id,
        proxy_auth_token=extracted.proxy_auth_token,
    )


def build_request_context(
    raw_user_id: str | None,
    raw_user_role: str | None,
    *,
    session_token: str | None = None,
    tenant_id: str | None = None,
    proxy_user_id: str | None = None,
    proxy_user_role: str | None = None,
    proxy_tenant_id: str | None = None,
    proxy_auth_token: str | None = None,
) -> RequestContext:
    resolved = resolve_actor_identity(
        raw_user_id,
        raw_user_role,
        session_token=session_token,
        tenant_id=tenant_id,
        proxy_user_id=proxy_user_id,
        proxy_user_role=proxy_user_role,
        proxy_tenant_id=proxy_tenant_id,
        proxy_auth_token=proxy_auth_token,
    )
    if resolved is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="当前请求缺少有效身份")
    return RequestContext(
        user_id=resolved.user_id,
        user_role=resolved.user_role,
        auth_mode=resolved.auth_mode,
        tenant_id=resolved.tenant_id,
    )


def build_request_context_from_headers(
    headers: Mapping[str, str],
    *,
    session_token: str | None = None,
) -> RequestContext:
    resolved = resolve_actor_identity_from_headers(headers, session_token=session_token)
    if resolved is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="当前请求缺少有效身份")
    return RequestContext(
        user_id=resolved.user_id,
        user_role=resolved.user_role,
        auth_mode=resolved.auth_mode,
        tenant_id=resolved.tenant_id,
    )


def get_request_context(request: Request) -> RequestContext:
    session_token = request.cookies.get(get_settings().auth_session_cookie_name)
    return build_request_context_from_headers(request.headers, session_token=session_token)


def require_roles(*allowed_roles: UserRole) -> Callable[[RequestContext], RequestContext]:
    def dependency(context: RequestContext = Depends(get_request_context)) -> RequestContext:
        if context.user_role not in allowed_roles:
            allowed = ", ".join(role.value for role in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"当前角色无权执行该操作，需要角色: {allowed}",
            )
        return context

    return dependency
