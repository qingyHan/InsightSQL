"""understanding / planning 阶段 LLM 超时降级回归测试。

背景：API 评测中 ``anomaly_010`` / ``comparison_003`` 两个 case 卡满 180s
case-level timeout。根因：远程 LLM API 单次调用响应时间长尾，``llm_timeout_seconds=45``
× ``max_retries=2`` = 单 stage 最坏 135s，叠加 understanding+planning 容易撑爆。

修复：在 ``UnderstandingService._build_llm_candidate`` 和
``PlanningQueryPlanWorkflow.build_llm_candidate_async`` 用 ``asyncio.wait_for`` 包裹
LLM 调用。timeout 后 fallback 到 heuristic / rule-based 路径。

这些测试**不依赖** SemanticConfig / snapshot / 远程 LLM provider，
覆盖 stage timeout 包装行为是否正确触发 fallback。
"""

from __future__ import annotations

import asyncio


class _AsyncSleepingLLMService:
    """run_stage 模拟远程 LLM API 慢响应（睡眠超过 timeout）。"""

    def __init__(self, sleep_seconds: float) -> None:
        self.sleep_seconds = sleep_seconds
        self.calls = 0

    async def run_stage(self, *_args, **_kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        await asyncio.sleep(self.sleep_seconds)
        return {"candidate": {"intent_type": "OVERVIEW"}}, {
            "stage": "test",
            "provider": "remote",
            "model": "slow",
            "attempts": 1,
            "used_fallback": False,
        }


# ────────────────────────────────────────────────────────────────────
# Understanding stage
# ────────────────────────────────────────────────────────────────────


def test_understanding_llm_timeout_falls_back_to_heuristic() -> None:
    """当 understanding LLM 调用超过 ``understanding_llm_timeout_seconds``，
    必须 fallback 返回空 candidate + trace 标记 used_fallback/timeout。"""
    from app.application.understanding.service import UnderstandingService

    service = UnderstandingService()
    # 超时阈值压到 0.05s，让 fake LLM 的 0.5s sleep 一定触发 timeout
    service.settings = service.settings.model_copy(
        update={"understanding_llm_timeout_seconds": 0.05}
    )
    fake = _AsyncSleepingLLMService(sleep_seconds=0.5)
    service.llm_service = fake  # type: ignore[assignment]
    service.data_policy_service = _StubPolicyService()  # type: ignore[assignment]

    candidate, trace = asyncio.run(
        service._build_llm_candidate(
            question="最近30天营收怎么样？",
            semantic=_minimal_semantic_config(),
            snapshot={"tables": []},
            structured_request=_minimal_structured_request(),
        )
    )

    assert candidate == {}, "timeout 后必须返回空 candidate（不污染下游）"
    assert trace["used_fallback"] is True
    assert trace["timeout"] is True
    assert trace["timeout_seconds"] == 0.05
    assert trace["provider"] == "fallback"
    assert trace["model"] == "heuristic"
    assert fake.calls == 1


def test_understanding_llm_no_timeout_when_disabled() -> None:
    """``understanding_llm_timeout_seconds=0`` 时禁用包装，慢调用不应 fallback。"""
    from app.application.understanding.service import UnderstandingService

    service = UnderstandingService()
    service.settings = service.settings.model_copy(
        update={"understanding_llm_timeout_seconds": 0.0}
    )
    fake = _AsyncSleepingLLMService(sleep_seconds=0.05)
    service.llm_service = fake  # type: ignore[assignment]
    service.data_policy_service = _StubPolicyService()  # type: ignore[assignment]

    candidate, trace = asyncio.run(
        service._build_llm_candidate(
            question="最近30天营收怎么样？",
            semantic=_minimal_semantic_config(),
            snapshot={"tables": []},
            structured_request=_minimal_structured_request(),
        )
    )

    # 0.05s 没超 default 30s（被禁用），LLM 正常返回
    assert candidate == {"intent_type": "OVERVIEW"}
    assert trace.get("timeout") is not True
    assert trace.get("used_fallback") is False


# ────────────────────────────────────────────────────────────────────
# Planning stage
# ────────────────────────────────────────────────────────────────────


def test_planning_llm_timeout_falls_back_to_rule_based() -> None:
    """planning LLM timeout 必须 fallback 到 rule-based 路径，trace 标记 timeout。"""
    from app.application.planning.service import PlanningService
    from app.models.schemas import QueryPlan

    service = PlanningService()
    service.settings = service.settings.model_copy(
        update={"planning_llm_timeout_seconds": 0.05}
    )
    fake = _AsyncSleepingLLMService(sleep_seconds=0.5)
    service.llm_service = fake  # type: ignore[assignment]

    baseline_plan = QueryPlan(strategy="single_sql", steps=[], route_score=1, decomposition_score=1)
    candidate, trace = asyncio.run(
        service.query_plan_workflow.build_llm_candidate_async(
            question="最近30天营收怎么样？",
            request=_minimal_structured_request(),
            grounded_context={"required_tables": [], "required_fields": {}, "join_path_candidates": [], "grounding_candidates": []},
            semantic=_minimal_semantic_config(),
            baseline_plan=baseline_plan,
        )
    )

    assert candidate == {}, "timeout 后必须返回空 plan candidate"
    assert trace["used_fallback"] is True
    assert trace["timeout"] is True
    assert trace["timeout_seconds"] == 0.05
    assert trace["provider"] == "fallback"
    assert trace["model"] == "rule-based"
    assert fake.calls == 1


# ────────────────────────────────────────────────────────────────────
# 测试支撑桩
# ────────────────────────────────────────────────────────────────────


class _StubPolicyService:
    """data_policy_service 的最小桩，让 evaluate_stage_variables 永远 allow。"""

    def evaluate_stage_variables(self, _stage: str, _variables: dict) -> dict:
        return {"policy_action": "allow"}


def _minimal_semantic_config():
    from app.models.schemas import (
        SemanticConfig,
        SemanticDimensionDefinition,
        SemanticMetricDefinition,
    )

    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(amount)",
                source_table="t",
                display_name="营收",
                synonyms=[],
                default_time_column="d",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="t",
                column="store",
                display_name="门店",
                synonyms=[],
            )
        ],
        time_rules=[],
        default_entity_table="t",
    )


def _minimal_structured_request():
    from app.models.enums import IntentType
    from app.models.schemas import StructuredQueryRequest

    return StructuredQueryRequest(
        source_question="最近30天营收怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=[],
        time_range={"start": "2026-04-01", "end": "2026-04-30"},
        filters=[],
        metric_filters=[],
        comparison=None,
    )
