"""auth API 测试。

覆盖演示会话创建、当前会话读取和会话删除端点的身份 cookie 行为。
不覆盖真实外部认证代理接入流程。
"""

from __future__ import annotations

import pytest

from app.main import app
from tests.utils.client import TestClient

PROXY_HEADERS = {
    "X-InsightSQL-Proxy-User-Id": "proxy-admin",
    "X-InsightSQL-Proxy-User-Role": "admin",
    "X-InsightSQL-Proxy-Auth": "proxy-shared-secret",
}


@pytest.fixture(autouse=True)
def clear_settings_cache():
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_auth_session_defaults_to_demo_fallback_in_test_env() -> None:
    with TestClient(app) as client:
        response = client.get("/api/auth/session")

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["user_id"] == "demo-admin"
    assert payload["user_role"] == "admin"
    assert payload["auth_mode"] == "default_actor_fallback"
    assert payload["configured_auth_mode"] == "hybrid"
    assert payload["demo_session_available"] is True


def test_demo_session_cookie_overrides_default_actor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_TRUST_CLIENT_USER_HEADERS", "false")

    with TestClient(app) as client:
        create_response = client.post(
            "/api/auth/demo-sessions",
            json={"user_id": "auditor-demo", "user_role": "auditor"},
        )
        assert create_response.status_code == 200
        payload = create_response.json()
        assert payload["authenticated"] is True
        assert payload["auth_mode"] == "demo_session"

        session_response = client.get("/api/auth/session")
        assert session_response.status_code == 200
        session_payload = session_response.json()
        assert session_payload["user_id"] == "auditor-demo"
        assert session_payload["user_role"] == "auditor"
        assert session_payload["auth_mode"] == "demo_session"

        access_response = client.get("/api/access-control/summary")
        assert access_response.status_code == 200
        assert access_response.json()["current_actor"]["auth_mode"] == "demo_session"


def test_auth_session_delete_clears_demo_cookie_and_retires_logout_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INSIGHTSQL_TRUST_CLIENT_USER_HEADERS", "false")

    from app.core.config import get_settings

    cookie_name = get_settings().auth_session_cookie_name

    with TestClient(app) as client:
        create_response = client.post(
            "/api/auth/demo-sessions",
            json={"user_id": "auditor-demo", "user_role": "auditor"},
        )
        assert create_response.status_code == 200
        assert client.cookies.get(cookie_name) is not None

        clear_response = client.delete("/api/auth/session")
        assert clear_response.status_code == 200
        assert clear_response.json()["authenticated"] is False
        assert client.cookies.get(cookie_name) is None

        openapi_response = client.get("/openapi.json")
        assert openapi_response.status_code == 200
        paths = openapi_response.json()["paths"]
        assert paths["/api/auth/session"]["delete"]
        assert "/api/auth/logout" not in paths
        assert "/api/auth/demo-session" not in paths
        assert paths["/api/auth/demo-sessions"]["post"]


def test_demo_session_endpoint_rejects_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_ALLOW_DEFAULT_ACTOR_FALLBACK", "false")

    with TestClient(app) as client:
        create_response = client.post("/api/auth/demo-sessions", json={})
        assert create_response.status_code == 403

        session_response = client.get("/api/auth/session")
        assert session_response.status_code == 200
        payload = session_response.json()
        assert payload["authenticated"] is False
        assert payload["demo_session_available"] is False


def test_auth_session_accepts_trusted_proxy_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_AUTH_MODE", "proxy")
    monkeypatch.setenv("INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET", "proxy-shared-secret")

    with TestClient(app) as client:
        response = client.get("/api/auth/session", headers=PROXY_HEADERS)

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["user_id"] == "proxy-admin"
    assert payload["user_role"] == "admin"
    assert payload["auth_mode"] == "trusted_proxy_headers"
    assert payload["configured_auth_mode"] == "proxy"
    assert payload["demo_session_available"] is False


def test_proxy_mode_rejects_demo_session_and_client_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_AUTH_MODE", "proxy")
    monkeypatch.setenv("INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET", "proxy-shared-secret")

    with TestClient(app) as client:
        create_response = client.post("/api/auth/demo-sessions", json={})
        assert create_response.status_code == 403

        session_response = client.get(
            "/api/auth/session",
            headers={"X-User-Id": "client-admin", "X-User-Role": "admin"},
        )
        assert session_response.status_code == 401
