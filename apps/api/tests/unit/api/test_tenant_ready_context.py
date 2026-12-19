"""租户上下文 API dependency 测试。

覆盖请求头解析为 RequestContext 时的 tenant_id 选择和代理身份优先级。
不覆盖 application service 的租户过滤策略。
"""

from __future__ import annotations

from app.api.dependencies import build_request_context_from_headers
from app.models.enums import UserRole


def test_request_context_resolves_tenant_from_client_header() -> None:
    context = build_request_context_from_headers(
        {
            "X-User-Id": "tenant-user",
            "X-User-Role": "analyst",
            "X-Tenant-Id": "tenant-alpha",
        }
    )

    assert context.user_id == "tenant-user"
    assert context.user_role == UserRole.ANALYST
    assert context.tenant_id == "tenant-alpha"


def test_proxy_identity_uses_only_proxy_tenant_header(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class FakeSettings:
        default_tenant_id = "default"
        trusted_proxy_user_id_header = "X-InsightSQL-Proxy-User-Id"
        trusted_proxy_user_role_header = "X-InsightSQL-Proxy-User-Role"
        trusted_proxy_tenant_id_header = "X-InsightSQL-Proxy-Tenant-Id"
        trusted_proxy_auth_header = "X-InsightSQL-Proxy-Auth"
        trusted_proxy_auth_secret = "signed"

        def trust_client_user_headers_enabled(self) -> bool:
            return True

        def allow_default_actor_fallback_enabled(self) -> bool:
            return False

        def effective_auth_mode(self) -> str:
            return "proxy"

    monkeypatch.setattr("app.api.dependencies.get_settings", lambda: FakeSettings())

    context = build_request_context_from_headers(
        {
            "X-User-Id": "client-user",
            "X-User-Role": "analyst",
            "X-Tenant-Id": "client-tenant",
            "X-InsightSQL-Proxy-User-Id": "proxy-user",
            "X-InsightSQL-Proxy-User-Role": "admin",
            "X-InsightSQL-Proxy-Tenant-Id": "proxy-tenant",
            "X-InsightSQL-Proxy-Auth": "signed",
        }
    )
    assert context.user_id == "proxy-user"
    assert context.tenant_id == "proxy-tenant"

    default_tenant_context = build_request_context_from_headers(
        {
            "X-User-Id": "client-user",
            "X-User-Role": "analyst",
            "X-Tenant-Id": "client-tenant",
            "X-InsightSQL-Proxy-User-Id": "proxy-user",
            "X-InsightSQL-Proxy-User-Role": "admin",
            "X-InsightSQL-Proxy-Auth": "signed",
        }
    )
    assert default_tenant_context.tenant_id == "default"
