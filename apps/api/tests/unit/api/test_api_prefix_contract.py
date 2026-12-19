"""API 前缀契约测试。

覆盖：
  1. 应用 API 统一暴露在 /api 下，禁止并行版本前缀
  2. OpenAPI schema 暴露了正确的 tags
  3. /health 保持稳定（非 /api 前缀）
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint_stable_outside_api_prefix() -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["app"] == "InsightSQL"
    assert body["env"] in ("development", "test", "production")


def test_api_routes_use_stable_single_prefix() -> None:
    """验证应用 API 只暴露统一 /api 前缀。"""
    r = client.get("/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    paths = set(schema.get("paths", {}).keys())
    api_paths = {p for p in paths if p.startswith("/api/")}
    application_version_prefix_paths = {p for p in paths if p.startswith("/api/v")}
    assert len(api_paths) > 50, f"/api 前缀路径数偏少（{len(api_paths)}），路由未完整挂载"
    assert not application_version_prefix_paths, (
        f"应用 API 不应暴露并行版本前缀：{sorted(application_version_prefix_paths)[:5]}"
    )


def test_datasources_endpoint_reachable_via_single_prefix() -> None:
    """验证 /api/datasources 挂到路由层，且没有并行版本别名。"""
    r = client.get("/openapi.json")
    schema = r.json()
    paths = schema.get("paths", {})
    assert "/api/datasources" in paths, "/api/datasources 未注册"
    assert "/api/health" not in paths, "健康检查只应保留根级 /health"
    assert all(not path.startswith("/api/v") for path in paths)


def test_openapi_schema_contains_expected_tags() -> None:
    r = client.get("/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    tags = {t["name"] for t in schema.get("tags", [])}
    required = {
        "auth",
        "datasources",
        "semantic",
        "query-sessions",
        "tasks",
        "access-control",
        "delivery-center",
        "training-ops",
    }
    missing = required - tags
    assert not missing, f"OpenAPI tags 缺失: {missing}"


def test_openapi_description_mentions_single_api_contract() -> None:
    r = client.get("/openapi.json")
    schema = r.json()
    info = schema.get("info", {})
    description = info.get("description", "")
    assert "统一维护 `/api/*`" in description
    assert "/api/v" not in description


def test_app_version_exposed() -> None:
    r = client.get("/openapi.json")
    schema = r.json()
    assert schema["info"]["version"] == "0.2.0"
