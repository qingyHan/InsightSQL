"""测试工具：提供本地 LLM 假服务，覆盖 query/evaluation 链路验证。"""

from __future__ import annotations

import json


class FakeLocalUnderstandingLLMService:
    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "xiyan_sql_qwencoder_7b", "provider": "local"})(),
            1,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "intent": "comparison",
                            "business_object": "sales_orders",
                            "metrics": ["销售额"],
                            "dimensions": ["店铺"],
                            "filters": [{"dimension_name": "店铺", "operator": "=", "value": "朝阳店"}],
                            "confidence": 0.84,
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "xiyan_sql_qwencoder_7b",
            "attempts": 1,
            "prompt_tokens": 120,
            "completion_tokens": 36,
            "total_tokens": 156,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-local-understanding",
        }


class FakeFallbackUnderstandingLLMService:
    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "gpt-4.1-mini", "provider": "openai"})(),
            2,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "intent": "comparison",
                            "business_object": "sales_orders",
                            "metrics": ["销售额"],
                            "dimensions": ["门店"],
                            "confidence": 0.79,
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "attempts": 2,
            "prompt_tokens": 150,
            "completion_tokens": 42,
            "total_tokens": 192,
            "estimated_cost": 0.0,
            "used_fallback": True,
            "reason": "local-unavailable-fallback-openai",
        }


class FakeLocalPlanningLLMService:
    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "planner_qwen", "provider": "local"})(),
            1,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "strategy": "multi_step",
                            "steps": [
                                {
                                    "step_id": "main",
                                    "name": "主查询",
                                    "goal": "返回门店营收概况",
                                    "step_type": "main",
                                    "depends_on": [],
                                    "binding_dimensions": [],
                                    "target_dimension": None,
                                },
                                {
                                    "step_id": "drilldown_1",
                                    "name": "品类下钻",
                                    "goal": "继续按品类拆解门店营收",
                                    "step_type": "drilldown",
                                    "depends_on": ["main"],
                                    "binding_dimensions": ["门店"],
                                    "target_dimension": "品类",
                                },
                            ],
                            "notes": ["test planning candidate"],
                            "confidence": 0.88,
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "planner_qwen",
            "attempts": 1,
            "prompt_tokens": 96,
            "completion_tokens": 44,
            "total_tokens": 140,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-local-planning",
        }


class FakeBenchmarkInsightLLMService:
    def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "benchmark-local-insight", "provider": "local"})(),
            1,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "summary": "基于本地测试模型生成的洞察摘要。",
                            "suggestions": [
                                {
                                    "level": "B",
                                    "statement": "建议继续按品类下钻验证本地模型链路。",
                                    "evidence_refs": ["dataset:main"],
                                    "confidence": 0.72,
                                    "actionability": True,
                                }
                            ],
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "benchmark-local-insight",
            "attempts": 1,
            "prompt_tokens": 96,
            "completion_tokens": 44,
            "total_tokens": 140,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "benchmark-fake-local-insight",
        }
