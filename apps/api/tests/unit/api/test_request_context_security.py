"""请求上下文安全测试。

覆盖身份头、演示会话、受信代理和默认身份回退的 RequestContext 解析规则。
不覆盖外部认证系统本身的签发流程。
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.api.dependencies import build_request_context
from app.application.auth import auth_session_service
from app.core.config import get_settings
from app.models.enums import UserRole


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_build_request_context_requires_complete_identity_headers() -> None:
    context = build_request_context("analyst-user", "analyst")

    assert context.user_id == "analyst-user"
    assert context.user_role is UserRole.ANALYST
    assert context.auth_mode == "trusted_headers"

    with pytest.raises(HTTPException) as excinfo:
        build_request_context("analyst-user", None)

    assert excinfo.value.status_code == 400


def test_build_request_context_rejects_client_headers_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_TRUST_CLIENT_USER_HEADERS", "false")

    with pytest.raises(HTTPException) as excinfo:
        build_request_context("admin-user", "admin")

    assert excinfo.value.status_code == 401


def test_build_request_context_accepts_trusted_proxy_headers_with_shared_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INSIGHTSQL_AUTH_MODE", "proxy")
    monkeypatch.setenv("INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET", "proxy-shared-secret")

    context = build_request_context(
        None,
        None,
        proxy_user_id="proxy-admin",
        proxy_user_role="admin",
        proxy_auth_token="proxy-shared-secret",
    )

    assert context.user_id == "proxy-admin"
    assert context.user_role is UserRole.ADMIN
    assert context.auth_mode == "trusted_proxy_headers"


def test_build_request_context_rejects_client_headers_in_proxy_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_AUTH_MODE", "proxy")
    monkeypatch.setenv("INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET", "proxy-shared-secret")

    with pytest.raises(HTTPException) as excinfo:
        build_request_context("admin-user", "admin")

    assert excinfo.value.status_code == 401
    assert "仅接受受信代理" in str(excinfo.value.detail)


def test_build_request_context_rejects_demo_session_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_AUTH_MODE", "proxy")
    monkeypatch.setenv("INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET", "proxy-shared-secret")
    token = auth_session_service.issue_session("auditor-demo", UserRole.AUDITOR)

    with pytest.raises(HTTPException) as excinfo:
        build_request_context(None, None, session_token=token)

    assert excinfo.value.status_code == 401
    assert "不接受演示会话" in str(excinfo.value.detail)


def test_build_request_context_accepts_signed_demo_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_TRUST_CLIENT_USER_HEADERS", "false")
    token = auth_session_service.issue_session("auditor-demo", UserRole.AUDITOR)

    context = build_request_context(None, None, session_token=token)

    assert context.user_id == "auditor-demo"
    assert context.user_role is UserRole.AUDITOR
    assert context.auth_mode == "demo_session"
