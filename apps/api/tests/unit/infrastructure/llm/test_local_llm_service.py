"""本地 LLM 服务探测测试。

覆盖本地模型服务可达/不可达状态、模型名近似建议和 LM Studio REST 模型端点接入状态判断。
不覆盖真实本地模型进程、推理响应质量或前端状态展示。
"""

from __future__ import annotations

import httpx

from app.infrastructure.llm.local import LocalLLMService


def test_local_llm_service_reports_reachable_status() -> None:
    def client_factory() -> httpx.Client:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "xiyan_sql_qwencoder_7b"},
                        {"id": "qwen2.5-coder-7b"},
                    ]
                },
            )
        )
        return httpx.Client(transport=transport)

    service = LocalLLMService(client_factory=client_factory)
    original_base_url = service.settings.local_llm_base_url
    original_model = service.settings.local_llm_model
    original_backend = service.settings.llm_backend
    try:
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.llm_backend = "local"
        status = service.get_status()
    finally:
        service.settings.local_llm_base_url = original_base_url
        service.settings.local_llm_model = original_model
        service.settings.llm_backend = original_backend

    assert status.configured is True
    assert status.reachable is True
    assert status.project_ready is True
    assert status.selected_model_available is True
    assert "xiyan_sql_qwencoder_7b" in status.available_models


def test_local_llm_service_reports_unreachable_status() -> None:
    def client_factory() -> httpx.Client:
        transport = httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "unavailable"}))
        return httpx.Client(transport=transport)

    service = LocalLLMService(client_factory=client_factory)
    original_base_url = service.settings.local_llm_base_url
    original_model = service.settings.local_llm_model
    original_backend = service.settings.llm_backend
    try:
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.llm_backend = "local_hybrid_api"
        status = service.get_status()
    finally:
        service.settings.local_llm_base_url = original_base_url
        service.settings.local_llm_model = original_model
        service.settings.llm_backend = original_backend

    assert status.configured is True
    assert status.reachable is False
    assert status.supports_chat_completions is False


def test_local_llm_service_suggests_closest_model_when_identifier_mismatches() -> None:
    def client_factory() -> httpx.Client:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "xiyan-sql-qwencoder-7b-q4_k_m"},
                        {"id": "qwen2.5-coder-7b-instruct"},
                    ]
                },
            )
        )
        return httpx.Client(transport=transport)

    service = LocalLLMService(client_factory=client_factory)
    original_base_url = service.settings.local_llm_base_url
    original_model = service.settings.local_llm_model
    original_backend = service.settings.llm_backend
    try:
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.llm_backend = "local_hybrid_api"
        status = service.get_status()
    finally:
        service.settings.local_llm_base_url = original_base_url
        service.settings.local_llm_model = original_model
        service.settings.llm_backend = original_backend

    assert status.reachable is True
    assert status.selected_model_available is False
    assert status.suggested_model == "xiyan-sql-qwencoder-7b-q4_k_m"


def test_local_llm_service_detects_lmstudio_rest_provider_but_marks_not_project_ready() -> None:
    requested_urls: list[str] = []

    def client_factory() -> httpx.Client:
        def handler(request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            if str(request.url).endswith("/api/v1/models"):
                return httpx.Response(200, json={"data": [{"id": "xiyansql-qwencoder-7b-2504"}]})
            if str(request.url).endswith("/v1/models"):
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(500, json={"error": "unexpected"})

        return httpx.Client(transport=httpx.MockTransport(handler))

    service = LocalLLMService(client_factory=client_factory)
    original_base_url = service.settings.local_llm_base_url
    original_model = service.settings.local_llm_model
    original_backend = service.settings.llm_backend
    try:
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.llm_backend = "local_hybrid_api"
        status = service.get_status()
    finally:
        service.settings.local_llm_base_url = original_base_url
        service.settings.local_llm_model = original_model
        service.settings.llm_backend = original_backend

    assert any(url.endswith("/v1/models") for url in requested_urls)
    assert any(url.endswith("/api/v1/models") for url in requested_urls)
    assert status.reachable is True
    assert status.detected_api_style == "lmstudio_rest_provider"
    assert status.project_ready is False
    assert status.suggested_model == "xiyansql-qwencoder-7b-2504"
