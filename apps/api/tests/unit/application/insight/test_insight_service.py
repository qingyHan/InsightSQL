"""insight application 洞察服务测试。

覆盖 LLM candidate 融合、数据外发策略阻断、timeout fallback 和证据支撑降级。
不覆盖最终自然语言文案质量的人工评测。
"""

import asyncio

from app.application.insight.service import InsightService
from app.models.enums import EvidenceLevel, IntentType
from app.models.schemas import ExecutionDataset, ExecutionResult, StructuredQueryRequest


class FakeInsightLLMService:
    def __init__(self, candidate: dict) -> None:
        self.candidate = candidate

    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "gpt-4.1-mini", "provider": "openai"})(),
            1,
            type("ProviderResponse", (), {"content": __import__("json").dumps(self.candidate, ensure_ascii=False)})(),
        )
        return payload, {
            "stage": stage,
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "attempts": 1,
            "prompt_tokens": 120,
            "completion_tokens": 60,
            "total_tokens": 180,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test",
        }


class FailingInsightLLMService:
    async def run_stage(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("LLM should not be called when data policy blocks the payload")


class BlockingInsightDataPolicyService:
    def evaluate_stage_variables(self, stage: str, variables: dict):  # type: ignore[no-untyped-def]
        return {
            "policy_version": "test",
            "stage": stage,
            "allowed": False,
            "policy_action": "block",
            "blocked": True,
            "warned": False,
            "prohibited_paths": ["result_summary.rows"],
            "unexpected_top_level_keys": [],
            "notes": [],
        }


class SlowInsightLLMService:
    async def run_stage(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        del args, kwargs
        await asyncio.sleep(0.05)
        raise AssertionError("timeout should cancel the slow insight LLM call")


def test_insight_service_fuses_llm_candidate_with_evidence_whitelist() -> None:
    service = InsightService()
    service.llm_service = FakeInsightLLMService(
        {
            "summary": "海淀店是本期营收最高的门店，可作为重点复盘对象。",
            "reasons": [
                {
                    "level": "A",
                    "statement": "海淀店在主查询中排名第一。",
                    "evidence_refs": ["dataset:main:row:0", "illegal:ref"],
                    "confidence": 0.87,
                    "actionability": True,
                }
            ],
            "suggestions": [
                {
                    "level": "B",
                    "statement": "建议继续按品类下钻海淀店，确认高营收来源。",
                    "evidence_refs": ["dataset:main"],
                    "confidence": 0.72,
                    "actionability": True,
                }
            ],
        }
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "营收"],
                rows=[{"门店": "海淀店", "营收": 31900.0}, {"门店": "朝阳店", "营收": 29300.0}],
                row_count=2,
            )
        ],
        derived_metrics={},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    report, trace = asyncio.run(service.build(result, request))

    assert report.summary == "海淀店是本期营收最高的门店，可作为重点复盘对象。"
    assert any(item.statement == "海淀店在主查询中排名第一。" for item in report.reasons)
    reason_item = next(item for item in report.reasons if item.statement == "海淀店在主查询中排名第一。")
    assert reason_item.level == EvidenceLevel.A
    assert reason_item.evidence_refs == ["dataset:main:row:0"]
    assert any(item.statement == "建议继续按品类下钻海淀店，确认高营收来源。" for item in report.suggestions)
    assert trace["provider"] == "openai"
    assert trace["llm_fusion_applied"] is True


def test_insight_service_blocks_llm_call_when_data_policy_blocks_payload() -> None:
    service = InsightService()
    service.llm_service = FailingInsightLLMService()
    service.data_policy_service = BlockingInsightDataPolicyService()
    result = ExecutionResult(status="success", datasets=[], derived_metrics={})
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=[])

    _report, trace = asyncio.run(service.build(result, request))

    assert trace["provider"] == "policy_guard"
    assert trace["llm_fusion_applied"] is False
    assert trace["data_policy_audit"]["policy_action"] == "block"


def test_insight_service_times_out_llm_candidate_and_keeps_heuristic_report() -> None:
    service = InsightService()
    service.settings.insight_llm_timeout_seconds = 0.01
    service.llm_service = SlowInsightLLMService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "营收"],
                rows=[{"门店": "海淀店", "营收": 31900.0}],
                row_count=1,
            )
        ],
        derived_metrics={},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )

    report, trace = asyncio.run(service.build(result, request))

    assert report.summary == "系统已基于查询结果生成结构化洞察。"
    assert report.current_state
    assert trace["provider"] == "fallback"
    assert trace["timeout"] is True
    assert trace["llm_fusion_applied"] is False


def test_insight_service_mentions_auto_derived_metric_signal() -> None:
    service = InsightService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "营收", "毛利", "毛利率"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "毛利率": 0.2633},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "毛利率": 0.2491},
                ],
                row_count=2,
            )
        ],
        derived_metrics={"auto_derived_columns": {"main": ["毛利率"]}},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收", "毛利"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    report, _ = asyncio.run(service.build(result, request))

    assert any("毛利率最高" in item.statement for item in report.reasons)


def test_insight_service_mentions_structural_signals() -> None:
    service = InsightService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="当前主查询",
                columns=["门店", "营收", "毛利", "订单数", "毛利率", "客单价"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "订单数": 4, "毛利率": 0.2491, "客单价": 7325.0},
                ],
                row_count=1,
            ),
            ExecutionDataset(
                step_id="comparison",
                title="对比基线",
                columns=["门店", "营收", "毛利", "订单数", "毛利率", "客单价"],
                rows=[
                    {"门店": "朝阳店", "营收": 20800.0, "毛利": 6000.0, "订单数": 2, "毛利率": 0.2885, "客单价": 10400.0},
                ],
                row_count=1,
            ),
        ],
        derived_metrics={
            "structural_signals": [
                {
                    "signal_type": "增收不增利",
                    "dimension_name": "门店",
                    "dimension_value": "朝阳店",
                    "current_row_index": 0,
                    "baseline_row_index": 0,
                    "deltas": {"营收": 8500.0, "毛利率": -0.0394},
                },
                {
                    "signal_type": "订单涨但客单价跌",
                    "dimension_name": "门店",
                    "dimension_value": "朝阳店",
                    "current_row_index": 0,
                    "baseline_row_index": 0,
                    "deltas": {"订单数": 2, "客单价": -3075.0},
                },
            ],
            "structural_signal_summary": {"增收不增利": 1, "订单涨但客单价跌": 1},
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="previous_period",
    )

    report, _ = asyncio.run(service.build(result, request))

    assert any("结构性变化分析识别出" in item.statement for item in report.comparison)
    assert any("增收不增利" in item.statement for item in report.reasons)
    assert any("订单涨但客单价跌" in item.statement for item in report.reasons)
    assert any("折扣策略" in item.statement for item in report.suggestions)


def test_insight_service_downgrades_statement_without_evidence_support() -> None:
    service = InsightService()
    service.llm_service = FakeInsightLLMService(
        {
            "reasons": [
                {
                    "level": "A",
                    "statement": "北京店在主查询中排名第一。",
                    "evidence_refs": ["dataset:main:row:0"],
                    "confidence": 0.93,
                    "actionability": True,
                }
            ]
        }
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "营收"],
                rows=[{"门店": "海淀店", "营收": 31900.0}, {"门店": "朝阳店", "营收": 29300.0}],
                row_count=2,
            )
        ],
        derived_metrics={},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )

    report, trace = asyncio.run(service.build(result, request))

    reason_item = next(item for item in report.reasons if item.statement == "北京店在主查询中排名第一。")
    assert reason_item.level == EvidenceLevel.C
    assert reason_item.confidence <= 0.55
    assert reason_item.evidence_refs == []
    assert reason_item.actionability is False
    assert trace["evidence_validation"]["downgraded_item_count"] >= 1
    assert "reasons" in trace["evidence_validation"]["weak_sections"]


def test_insight_service_handles_non_numeric_and_null_boundaries() -> None:
    service = InsightService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "状态"],
                rows=[{"门店": None, "状态": "正常"}, {"门店": "朝阳店", "状态": "观察"}],
                row_count=2,
            )
        ],
        derived_metrics={
            "comparison_metric_deltas": {"营收": "not-a-number", "毛利": None, "订单数": 0},
            "structural_signals": [
                {
                    "signal_type": "增收不增利",
                    "dimension_value": None,
                    "current_row_index": 0,
                    "baseline_row_index": 0,
                    "current_step_id": "main",
                    "baseline_step_id": "baseline",
                    "deltas": {"营收": 1000.0, "毛利率": -0.02},
                }
            ],
            "structural_signal_summary": {"增收不增利": 2, "订单涨但客单价跌": "bad"},
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )

    report, trace = asyncio.run(service.build(result, request))

    assert not any("None 在" in item.statement for item in report.anomalies)
    assert any("该对象呈现“增收不增利”信号" in item.statement for item in report.reasons)
    assert trace["evidence_validation"]["total_item_count"] >= 1
