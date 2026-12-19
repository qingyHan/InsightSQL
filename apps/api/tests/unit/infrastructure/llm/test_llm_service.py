"""LLM prompt、路由和运行时测试。

覆盖 prompt 模板渲染、模型路由策略、本地/远程 provider fallback、校准阈值和 stage trace 包装。
不覆盖真实模型请求、网络重试实现或业务阶段的完整解析质量。
"""

import asyncio
import json
from pathlib import Path

from app.infrastructure.llm.prompts import PromptService
from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingService
from app.infrastructure.llm.runtime import LLMService


def test_prompt_service_renders_template_from_configs() -> None:
    service = PromptService()
    rendered = service.render(
        "understanding",
        "user",
        {
            "semantic_metrics": [{"name": "营收", "description": "默认经营规模指标", "priority": 10}],
            "semantic_dimensions": [{"name": "门店"}],
            "schema_summary": [{"table": "sales_orders", "columns": ["order_amount"]}],
            "raw_question": "上个月各门店营收怎么样",
        },
    )
    assert "营收" in rendered
    assert "默认经营规模指标" in rendered
    assert "sales_orders" in rendered
    assert "上个月各门店营收怎么样" in rendered
    assert "intent_type" in rendered
    assert "source_question" in rendered
    assert "requires_clarification" in rendered
    assert "当前 IR JSON" in rendered


class SuccessProviderService:
    async def generate(self, decision, *, system_prompt: str, user_prompt: str) -> LLMProviderResponse:
        return LLMProviderResponse(
            provider=decision.provider,
            model=decision.model,
            content='{"summary":"ok"}',
            prompt_tokens=120,
            completion_tokens=30,
            total_tokens=150,
            finish_reason="stop",
            response_id="resp-1",
            raw_response={"id": "resp-1"},
        )


class LocalThenApiProviderService:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def generate(self, decision, *, system_prompt: str, user_prompt: str) -> LLMProviderResponse:
        self.calls.append(decision.provider)
        if decision.provider == "local":
            raise RuntimeError("local lm studio unavailable")
        return LLMProviderResponse(
            provider=decision.provider,
            model=decision.model,
            content='{"intent":"comparison","metrics":["营收"],"dimensions":["门店"]}',
            prompt_tokens=100,
            completion_tokens=40,
            total_tokens=140,
            finish_reason="stop",
            response_id="resp-local-api",
            raw_response={"id": "resp-local-api"},
        )


def test_model_router_uses_remote_api_in_api_mode() -> None:
    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    try:
        service.settings.llm_backend = "api"
        service.settings.api_base_url = "https://llm.example.com/v1"
        service.settings.api_model = "vendor-chat-32k"
        decision = service.choose("understanding", route_score=4)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model

    assert decision.backend == "api"
    assert decision.provider == "api"
    assert decision.model == "vendor-chat-32k"


def test_model_router_supports_local_backend() -> None:
    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_local_model = service.settings.local_llm_model
    original_local_base_url = service.settings.local_llm_base_url
    try:
        service.settings.llm_backend = "local"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        decision = service.choose("understanding", route_score=1)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.local_llm_model = original_local_model
        service.settings.local_llm_base_url = original_local_base_url

    assert decision.backend == "local"
    assert decision.provider == "local"
    assert decision.model == "xiyan_sql_qwencoder_7b"


def test_model_router_prefers_local_then_api_in_local_api_mode() -> None:
    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_local_model = service.settings.local_llm_model
    original_local_base_url = service.settings.local_llm_base_url
    original_local_route_limit = service.settings.local_llm_route_score_max
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    try:
        service.settings.llm_backend = "local_api"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.local_llm_route_score_max = 2
        service.settings.api_base_url = "https://llm.example.com/v1"
        service.settings.api_model = "vendor-chat-32k"
        local_decision = service.choose("understanding", route_score=1)
        api_decision = service.choose("understanding", route_score=4)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.local_llm_model = original_local_model
        service.settings.local_llm_base_url = original_local_base_url
        service.settings.local_llm_route_score_max = original_local_route_limit
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model

    assert local_decision.provider == "local"
    assert api_decision.provider == "api"
    assert api_decision.model == "vendor-chat-32k"
    assert api_decision.used_fallback is True


def test_model_router_uses_unified_api_fields_as_remote_api_profile() -> None:
    """验证 API 简化后 router 能从统一 api_* 字段解析远程模型配置。"""
    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    try:
        service.settings.llm_backend = "api"
        service.settings.api_base_url = "https://llm.example.com/v1"
        service.settings.api_model = "provider-compatible-model"
        decision = service.choose("understanding", route_score=3)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model

    assert decision.provider == "api"
    assert decision.model == "provider-compatible-model"


def test_model_router_supports_stage_specific_local_models() -> None:
    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_local_model = service.settings.local_llm_model
    original_local_understanding_model = service.settings.local_llm_understanding_model
    original_local_insight_model = service.settings.local_llm_insight_model
    original_local_base_url = service.settings.local_llm_base_url
    try:
        service.settings.llm_backend = "local_api"
        service.settings.local_llm_model = "base-local-model"
        service.settings.local_llm_understanding_model = "finetuned-nl-ir-model"
        service.settings.local_llm_insight_model = "base-local-insight-model"
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        understanding_decision = service.choose("understanding", route_score=1)
        insight_decision = service.choose("insight", route_score=1)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.local_llm_model = original_local_model
        service.settings.local_llm_understanding_model = original_local_understanding_model
        service.settings.local_llm_insight_model = original_local_insight_model
        service.settings.local_llm_base_url = original_local_base_url

    assert understanding_decision.provider == "local"
    assert understanding_decision.model == "finetuned-nl-ir-model"
    assert insight_decision.provider == "local"
    assert insight_decision.model == "base-local-insight-model"


def test_model_router_uses_calibration_artifact_local_thresholds(tmp_path: Path) -> None:
    report_path = tmp_path / "model-route-calibration.json"
    report_path.write_text(
        json.dumps(
            {
                "suggested_thresholds": {
                    "local_llm_route_score_max": 1,
                    "hybrid_strong_model_threshold": 5,
                    "local_hybrid_strong_model_threshold": 6,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    service = ModelRoutingService()
    original_backend = service.settings.llm_backend
    original_local_model = service.settings.local_llm_model
    original_local_base_url = service.settings.local_llm_base_url
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    original_artifact_path = service.settings.route_calibration_artifact_path
    original_artifact_enabled = service.settings.route_calibration_artifact_enabled
    try:
        service.settings.llm_backend = "local_api"
        service.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        service.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        service.settings.api_base_url = "https://llm.example.com/v1"
        service.settings.api_model = "vendor-chat-32k"
        service.settings.route_calibration_artifact_enabled = True
        service.settings.route_calibration_artifact_path = str(report_path)

        local_case = service.choose("understanding", route_score=1)
        api_case = service.choose("understanding", route_score=2)
    finally:
        service.settings.llm_backend = original_backend
        service.settings.local_llm_model = original_local_model
        service.settings.local_llm_base_url = original_local_base_url
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model
        service.settings.route_calibration_artifact_path = original_artifact_path
        service.settings.route_calibration_artifact_enabled = original_artifact_enabled

    assert local_case.provider == "local"
    assert api_case.provider == "api"


def test_llm_service_wraps_stage_execution_with_trace() -> None:
    service = LLMService(provider_service=SuccessProviderService())
    original_backend = service.settings.llm_backend
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    try:
        service.settings.llm_backend = "api"
        service.settings.api_base_url = "https://llm.example.com/v1"
        service.settings.api_model = "vendor-chat-32k"
        service.model_router.settings = service.settings
        payload, trace = asyncio.run(
            service.run_stage(
                "understanding",
                route_score=4,
                variables={
                    "semantic_metrics": [{"name": "营收"}],
                    "semantic_dimensions": [{"name": "门店"}],
                    "schema_summary": [{"table": "sales_orders", "columns": ["order_amount"]}],
                    "raw_question": "上个月各门店营收怎么样",
                },
                executor=lambda system_prompt, user_prompt, decision, attempt_no, provider_response: {
                    "attempt": attempt_no,
                    "model": decision.model,
                    "system_prompt_preview": system_prompt[:32],
                    "user_prompt_preview": user_prompt[:32],
                },
            )
        )
    finally:
        service.settings.llm_backend = original_backend
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model

    assert payload["model"] == "vendor-chat-32k"
    assert trace["stage"] == "understanding"
    assert trace["backend"] == "api"
    assert trace["provider"] == "api"
    assert trace["total_tokens"] >= trace["prompt_tokens"]
    assert trace["attempts"] == 1


def test_llm_service_falls_back_from_local_to_api_in_local_api_mode() -> None:
    provider = LocalThenApiProviderService()
    router = ModelRoutingService()
    original_backend = router.settings.llm_backend
    original_local_model = router.settings.local_llm_model
    original_local_base_url = router.settings.local_llm_base_url
    original_local_route_limit = router.settings.local_llm_route_score_max
    original_api_base_url = router.settings.api_base_url
    original_api_model = router.settings.api_model
    try:
        router.settings.llm_backend = "local_api"
        router.settings.local_llm_model = "xiyan_sql_qwencoder_7b"
        router.settings.local_llm_base_url = "http://127.0.0.1:8001/v1"
        router.settings.local_llm_route_score_max = 2
        router.settings.api_base_url = "https://llm.example.com/v1"
        router.settings.api_model = "vendor-chat-32k"
        service = LLMService(model_router=router, provider_service=provider)
        payload, trace = asyncio.run(
            service.run_stage(
                "understanding",
                route_score=1,
                variables={
                    "semantic_metrics": [{"name": "营收"}],
                    "semantic_dimensions": [{"name": "门店"}],
                    "schema_summary": [{"table": "sales_orders", "columns": ["order_amount"]}],
                    "raw_question": "上个月各门店营收怎么样",
                },
                executor=lambda system_prompt, user_prompt, decision, attempt_no, provider_response: {
                    "attempt": attempt_no,
                    "provider": decision.provider,
                    "content": provider_response.content if provider_response else "",
                },
            )
        )
    finally:
        router.settings.llm_backend = original_backend
        router.settings.local_llm_model = original_local_model
        router.settings.local_llm_base_url = original_local_base_url
        router.settings.local_llm_route_score_max = original_local_route_limit
        router.settings.api_base_url = original_api_base_url
        router.settings.api_model = original_api_model

    assert provider.calls == ["local", "api"]
    assert payload["provider"] == "api"
    assert trace["provider"] == "api"
    assert trace["used_fallback"] is True
    assert trace["attempts"] == 2
