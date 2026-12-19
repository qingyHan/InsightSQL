"""local-llm API 测试。

覆盖本地 LLM 状态读取和运行配置切换端点的公开响应。
不覆盖具体 provider 的网络连通性和模型推理质量。
"""

from __future__ import annotations

from app.api.routes import local_llm
from app.main import app
from tests.utils.client import TestClient


def test_local_llm_status_route_returns_service_status() -> None:
    class FakeLocalLLMService:
        def get_status(self):  # type: ignore[no-untyped-def]
            return {
                "configured": True,
                "reachable": True,
                "backend_mode": "local",
                "base_url": "http://127.0.0.1:8001/v1",
                "configured_model": "xiyan_sql_qwencoder_7b",
                "available_models": ["xiyan_sql_qwencoder_7b"],
                "selected_model_available": True,
                "project_ready": True,
                "supports_chat_completions": True,
                "latency_ms": 42,
                "message": "ok",
            }

    app.dependency_overrides[local_llm.get_local_llm_service] = FakeLocalLLMService
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/local-llm/status",
                headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
            )
    finally:
        app.dependency_overrides.pop(local_llm.get_local_llm_service, None)

    response.raise_for_status()
    payload = response.json()
    assert set(payload) == {
        "configured",
        "reachable",
        "backend_mode",
        "base_url",
        "configured_model",
        "available_models",
        "selected_model_available",
        "suggested_model",
        "detected_api_style",
        "project_ready",
        "supports_chat_completions",
        "latency_ms",
        "message",
    }
    assert payload["reachable"] is True
    assert payload["project_ready"] is True
    assert payload["configured_model"] == "xiyan_sql_qwencoder_7b"


def test_local_llm_runtime_config_can_be_switched_by_admin() -> None:
    class FakeRuntimeService:
        def __init__(self) -> None:
            self.backend_mode = "local_hybrid_api"

        def get_runtime_config(self):  # type: ignore[no-untyped-def]
            return {
                "backend_mode": self.backend_mode,
                "allowed_backends": ["heuristic", "local", "compatible_api", "local_hybrid_api"],
                "provider_statuses": [],
                "message": "ok",
            }

        def update_backend_mode(self, backend_mode: str):  # type: ignore[no-untyped-def]
            self.backend_mode = backend_mode
            return self.get_runtime_config()

    app.dependency_overrides[local_llm.get_llm_runtime_service] = FakeRuntimeService
    try:
        with TestClient(app) as client:
            response = client.put(
                "/api/local-llm/runtime-config",
                json={"backend_mode": "compatible_api"},
                headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
            )
    finally:
        app.dependency_overrides.pop(local_llm.get_llm_runtime_service, None)

    response.raise_for_status()
    payload = response.json()
    assert payload["backend_mode"] == "compatible_api"


def test_local_llm_runtime_config_switch_is_audited() -> None:
    class FakeRuntimeService:
        def __init__(self) -> None:
            self.backend_mode = "local_hybrid_api"

        def get_runtime_config(self):  # type: ignore[no-untyped-def]
            return {
                "backend_mode": self.backend_mode,
                "allowed_backends": ["heuristic", "local", "compatible_api", "local_hybrid_api"],
                "provider_statuses": [],
                "message": "ok",
            }

        def update_backend_mode(self, backend_mode: str):  # type: ignore[no-untyped-def]
            self.backend_mode = backend_mode
            return self.get_runtime_config()

    app.dependency_overrides[local_llm.get_llm_runtime_service] = FakeRuntimeService
    try:
        with TestClient(app) as client:
            update_response = client.put(
                "/api/local-llm/runtime-config",
                json={"backend_mode": "compatible_api"},
                headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
            )
            audit_response = client.get(
                "/api/audit/logs?entity_type=system_runtime",
                headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
            )
    finally:
        app.dependency_overrides.pop(local_llm.get_llm_runtime_service, None)

    update_response.raise_for_status()
    audit_response.raise_for_status()
    logs = audit_response.json()
    assert any(
        log["action"] == "llm_runtime_backend_updated"
        and log["detail"]["next_backend_mode"] == "compatible_api"
        for log in logs
    )
