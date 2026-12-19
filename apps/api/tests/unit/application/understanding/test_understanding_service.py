"""understanding application 主服务测试。

覆盖维度匹配、意图识别、时间/指标澄清、LLM candidate merge 和业务问题理解规则。
职责边界：验证 UnderstandingService 对领域理解规则、语义配置和 LLM candidate 的应用层编排。
不覆盖规划、SQL 生成和执行阶段。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.application.understanding.service import UnderstandingService
from app.core.config import get_settings
from app.models.enums import IntentType
from app.models.schemas import (
    BusinessTermDefinition,
    ClarificationQuestion,
    FilterCondition,
    MetricFilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
    TimeRuleDefinition,
)


def _build_demo_enterprise_semantic() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(item_net_sales_amount)",
                source_table="vw_sales_order_item_enriched",
                display_name="营收",
                synonyms=["销售额", "营业额", "净销售额", "GMV"],
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="订单数",
                expression="COUNT(DISTINCT order_id)",
                source_table="vw_sales_order_enriched",
                display_name="订单数",
                synonyms=["订单量"],
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="门店费用",
                expression="SUM(expense_amount)",
                source_table="vw_store_expense_enriched",
                display_name="门店费用",
                synonyms=["费用", "经营费用"],
                default_time_column="expense_month",
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="区域",
                source_table="dim_region",
                column="region_name",
                display_name="区域",
                synonyms=["大区"],
            ),
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="一级品类",
                source_table="dim_category",
                column="category_level_1",
                display_name="一级品类",
                synonyms=["品类", "大类"],
            ),
            SemanticDimensionDefinition(
                name="二级品类",
                source_table="dim_category",
                column="category_level_2",
                display_name="二级品类",
                synonyms=["子品类"],
            ),
            SemanticDimensionDefinition(
                name="活动",
                source_table="dim_campaign",
                column="campaign_name",
                display_name="活动",
                synonyms=["营销活动", "促销活动"],
            ),
        ],
        time_rules=[
            TimeRuleDefinition(phrase="昨天", mode="yesterday"),
        ],
        default_entity_table="vw_sales_order_item_enriched",
    )


class _FakeConflictingUnderstandingLLMService:
    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "test-model", "provider": "local"})(),
            1,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "intent": "comparison",
                            "business_object": "vw_sales_order_item_enriched",
                            "metrics": ["营收"],
                            "dimensions": ["一级品类"],
                            "confidence": 0.6,
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "test-model",
            "attempts": 1,
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "total_tokens": 20,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-conflict",
        }


class _FakeRecordingUnderstandingLLMService:
    def __init__(self, candidate: dict | None = None) -> None:
        self.candidate = candidate or {}
        self.last_variables: dict | None = None
        self.calls = 0

    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        self.calls += 1
        self.last_variables = variables
        return {
            "candidate": self.candidate,
        }, {
            "stage": stage,
            "provider": "local",
            "model": "test-model",
            "attempts": 1,
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "total_tokens": 20,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-recording",
        }


def test_match_dimensions_skips_dimension_embedded_in_metric_phrase() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    metric_bundle = service._build_metric_signal_bundle("上个月哪个区域门店费用最高？", semantic)
    dimension_bundle = service._build_dimension_signal_bundle(
        "上个月哪个区域门店费用最高？",
        semantic,
        excluded_spans=metric_bundle["metric_spans"],
    )

    assert metric_bundle["match_metrics"] == ["门店费用"]
    assert dimension_bundle["dimensions"] == ["区域"]


def test_match_dimensions_prefers_specific_dimension_over_generic_synonym() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    metric_bundle = service._build_metric_signal_bundle("最近30天各二级品类营收情况怎么样？", semantic)
    dimension_bundle = service._build_dimension_signal_bundle(
        "最近30天各二级品类营收情况怎么样？",
        semantic,
        excluded_spans=metric_bundle["metric_spans"],
    )

    assert metric_bundle["match_metrics"] == ["营收"]
    assert dimension_bundle["dimensions"] == ["二级品类"]


def test_match_dimensions_keeps_synonym_hint_with_direct_dimension() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    metric_bundle = service._build_metric_signal_bundle(
        "上个月各门店营收差异主要由哪些品类贡献？",
        semantic,
    )
    dimension_bundle = service._build_dimension_signal_bundle(
        "上个月各门店营收差异主要由哪些品类贡献？",
        semantic,
        excluded_spans=metric_bundle["metric_spans"],
    )

    assert metric_bundle["match_metrics"] == ["营收"]
    assert dimension_bundle["dimensions"] == ["门店", "一级品类"]
    assert dimension_bundle["dimension_candidate_source"] == "direct+synonym"


def test_analyze_detects_previous_period_comparison_basis() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("上个月营收和上上个月比怎么样？", semantic, snapshot={})
    )

    assert clarification_questions == []
    assert request.intent_type == IntentType.COMPARISON
    assert request.comparison_basis == "period_over_period"
    assert trace["heuristic_evidence"]["intent_detected_candidate"] == "comparison"


def test_analyze_keeps_why_change_question_as_reason_not_comparison() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="毛利",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="毛利",
            synonyms=["利润"],
            description="默认利润类分析指标。用户说利润时，如未明确说净利润，优先理解为毛利。",
            default_time_column="order_date",
            priority=20,
        )
    )
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="净利润",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="净利润",
            synonyms=["净赚", "净收益"],
            description="只有在用户明确提到净利润、净赚、净收益时才优先选择。",
            default_time_column="order_date",
            priority=30,
        )
    )

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("利润为什么下降了？", semantic, snapshot={})
    )

    assert request.intent_type == IntentType.REASON
    assert request.metrics == ["毛利"]
    assert any(question.key == "time_range" for question in clarification_questions)
    assert trace["heuristic_evidence"]["intent_detected_candidate"] == "reason"


def test_analyze_does_not_clarify_metric_when_synonym_is_inside_direct_metric_name() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics[1].synonyms.append("单数")
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="工单数",
            expression="COUNT(DISTINCT ticket_id)",
            source_table="support_tickets",
            display_name="工单数",
            synonyms=["单数", "投诉单数"],
            default_time_column="created_at",
        )
    )
    semantic.dimensions.append(
        SemanticDimensionDefinition(
            name="渠道",
            source_table="dim_channel",
            column="channel_name",
            display_name="渠道",
            synonyms=["销售渠道"],
        )
    )

    request, _summary, clarification_questions, _trace = asyncio.run(
        service.analyze("上个月各渠道订单数和上上个月比哪个增长了？", semantic, snapshot={})
    )

    assert request.intent_type == IntentType.COMPARISON
    assert request.metrics == ["订单数"]
    assert request.dimensions == ["渠道"]
    assert request.comparison_basis == "period_over_period"
    assert all(question.key != "metric" for question in clarification_questions)


def test_reason_change_question_without_time_context_requests_time_clarification() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("营收为什么下降了？", semantic, snapshot={})
    )

    assert request.requires_clarification is True
    assert trace["provider"] == "heuristic_fast_path"
    assert trace["reason"] == "deterministic_ambiguous_reason_fast_path"
    assert any(question.key == "time_range" for question in clarification_questions)
    assert any(
        item["slot"] == "time_range" and item["reason_code"] == "time_required_for_change_analysis"
        for item in trace["clarification_reasons"]
    )


def test_analyze_detects_decline_question_as_period_comparison_filter() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("上个月哪个区域营收下滑最明显？", semantic, snapshot={})
    )

    assert clarification_questions == []
    assert request.comparison_basis == "period_over_period"
    assert request.result_limit == 1
    assert [item.model_dump(mode="json") for item in request.metric_filters] == [
        {"metric_name": "营收", "operator": "<", "value": "previous_period"}
    ]
    assert trace["heuristic_evidence"]["comparison_basis_candidate"] == "period_over_period"


def test_analyze_binds_period_change_direction_to_each_metric() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="库存量",
            expression="SUM(stock_qty)",
            source_table="inventory_snapshots",
            display_name="库存量",
            synonyms=["库存"],
            default_time_column="snapshot_date",
        )
    )

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("哪些品类上个月营收下降了但库存增加了？", semantic, snapshot={})
    )

    assert clarification_questions == []
    assert request.comparison_basis == "period_over_period"
    assert [item.model_dump(mode="json") for item in request.metric_filters] == [
        {"metric_name": "营收", "operator": "<", "value": "previous_period"},
        {"metric_name": "库存量", "operator": ">", "value": "previous_period"},
    ]
    assert trace["heuristic_evidence"]["comparison_basis_candidate"] == "period_over_period"


def test_resolve_intent_promotes_unknown_multi_metric_question_to_comparison() -> None:
    service = UnderstandingService()

    intent = service._resolve_intent(
        "最近30天各活动营收和订单数表现如何？",
        ["营收", "订单数"],
        IntentType.UNKNOWN,
    )

    assert intent == IntentType.COMPARISON


def test_analyze_treats_single_dimension_multi_metric_contrast_as_comparison() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.extend(
        [
            SemanticMetricDefinition(
                name="毛利",
                expression="SUM(gross_profit)",
                source_table="vw_sales_order_item_enriched",
                display_name="毛利",
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="客单价",
                expression="SUM(order_amount) / COUNT(DISTINCT order_id)",
                source_table="vw_sales_order_enriched",
                display_name="客单价",
                default_time_column="order_date",
            ),
        ]
    )

    cases = [
        ("上个月各门店营收和毛利对比如何？", ["营收", "毛利"], ["门店"]),
        ("最近30天各区域订单数和客单价对比如何？", ["订单数", "客单价"], ["区域"]),
    ]
    for question, expected_metrics, expected_dimensions in cases:
        request, _summary, clarification_questions, trace = asyncio.run(
            service.analyze(question, semantic, snapshot={})
        )

        assert clarification_questions == []
        assert request.intent_type == IntentType.COMPARISON
        assert request.comparison_basis is None
        assert request.metrics == expected_metrics
        assert request.dimensions == expected_dimensions
        assert any(
            item["intent"] == "comparison"
            and item["reason_code"] == "multi_metric_contrast_without_baseline"
            for item in trace["heuristic_evidence"]["intent_candidate_details"]
        )


def test_analyze_keeps_multi_dimension_metric_contrast_as_overview() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="库存量",
            expression="SUM(stock_qty)",
            source_table="inventory_snapshots",
            display_name="库存量",
            synonyms=["库存"],
            default_time_column="snapshot_date",
        )
    )

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze("各门店各品类的营收和库存量对比", semantic, snapshot={})
    )

    assert request.intent_type == IntentType.OVERVIEW
    assert request.metrics == ["营收", "库存量"]
    assert request.dimensions == ["门店", "一级品类"]
    assert trace["heuristic_evidence"]["intent_detected_candidate"] == "overview"


def test_supported_cross_table_multi_metric_request_does_not_force_metric_clarification() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="vw_sales_order_item_enriched",
        metrics=["营收", "订单数"],
        dimensions=["活动"],
        time_range={"start": "2026-03-12", "end": "2026-04-12"},
    )

    clarification_questions = service.finalizer.build_clarification_questions(
        request,
        semantic,
        snapshot={},
        question="最近30天各活动营收和订单数表现如何？",
    )

    assert all(question.key != "metric" for question in clarification_questions)


def test_build_structured_clarification_reasons_drive_questions_from_reason_payload() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        source_question="帮我分析一下",
        intent_type=IntentType.OVERVIEW,
        metrics=[],
        dimensions=[],
        time_range=None,
        business_object=None,
    )
    slot_arbitration = service.slot_arbitration_view_service.build_views(
        {},
        None,
        request,
        {},
        {},
        {},
        [],
    )
    slot_confidence = service.confidence_service.build_slot_confidence_map(
        slot_arbitration,
        [],
        [],
        {},
    )

    reasons = service.clarification_policy.build_structured_clarification_reasons(
        request,
        semantic,
        snapshot={},
        question="帮我分析一下",
        slot_arbitration=slot_arbitration,
        slot_confidence=slot_confidence,
        uncertainty_reasons=[],
        grounding_issues=[],
    )
    questions = service.clarification_policy.clarification_questions_from_reasons(reasons)

    reason_codes = {item["slot"]: item["reason_code"] for item in reasons}
    question_keys = {item.key for item in questions}
    assert reason_codes["metric"] == "metric_missing_no_candidate"
    assert reason_codes["business_object"] == "business_object_not_grounded"
    assert question_keys == {"metric", "business_object"}


def test_analyze_uses_semantic_time_rules_for_time_range(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("INSIGHTSQL_REFERENCE_DATE", "2026-04-16")
    get_settings.cache_clear()
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    try:
        request, _summary, clarification_questions, _trace = asyncio.run(
            service.analyze(
                "昨天各门店销售额怎么样？",
                semantic,
                snapshot={},
            )
        )
        assert request.time_range == {
            "start": "2026-04-15",
            "end": "2026-04-16",
        }
        assert all(item.key != "time_range" for item in clarification_questions)
    finally:
        get_settings.cache_clear()


def test_analyze_prefers_deterministic_parser_time_range_over_llm_off_by_one(
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("INSIGHTSQL_REFERENCE_DATE", "2026-04-13")
    get_settings.cache_clear()
    recorder = _FakeRecordingUnderstandingLLMService(
        {
            "intent_type": "overview",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "time_range": {"start": "2026-03-14", "end": "2026-04-13"},
            "confidence": 0.92,
        }
    )
    service = UnderstandingService()
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()

    try:
        request, _summary, clarification_questions, trace = asyncio.run(
            service.analyze("最近30天门店营收概览", semantic, snapshot={})
        )

        assert request.time_range == {"start": "2026-03-14", "end": "2026-04-14"}
        assert all(question.key != "time_range" for question in clarification_questions)
        assert trace["slot_candidates"]["time_range"]["heuristic_candidate"] == {
            "start": "2026-03-14",
            "end": "2026-04-14",
        }
        assert trace["slot_candidates"]["time_range"]["llm_materialized_candidate"] == {
            "start": "2026-03-14",
            "end": "2026-04-13",
        }
        assert trace["slot_candidates"]["time_range"]["final_value"] == {
            "start": "2026-03-14",
            "end": "2026-04-14",
        }
    finally:
        get_settings.cache_clear()


def test_analyze_rejects_llm_dimensions_for_ambiguous_reason_question() -> None:
    recorder = _FakeRecordingUnderstandingLLMService(
        {
            "intent_type": "reason",
            "metrics": ["毛利"],
            "dimensions": ["门店"],
            "confidence": 0.93,
        }
    )
    service = UnderstandingService()
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="毛利",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="毛利",
            synonyms=["利润"],
            description="默认利润类分析指标。用户说利润时，如未明确说净利润，优先理解为毛利。",
            default_time_column="order_date",
            priority=20,
        )
    )
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="净利润",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="净利润",
            synonyms=["净赚", "净收益"],
            description="只有在用户明确提到净利润、净赚、净收益时才优先选择。",
            default_time_column="order_date",
            priority=30,
        )
    )

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("利润为什么下降了？", semantic, snapshot={})
    )

    assert request.intent_type == IntentType.REASON
    assert request.metrics == ["毛利"]
    assert request.dimensions == []
    assert recorder.calls == 0
    assert trace["provider"] == "heuristic_fast_path"
    assert trace["reason"] == "deterministic_ambiguous_reason_fast_path"
    assert any(question.key == "time_range" for question in clarification_questions)
    assert trace["slot_candidates"]["dimensions"]["llm_materialized_candidate"] in (None, [])
    assert trace["slot_candidates"]["dimensions"]["final_value"] == []


def test_analyze_extracts_explicit_date_range_and_store_value_filter_for_reason_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="毛利",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="毛利",
            synonyms=["利润"],
            description="默认利润类分析指标。用户说利润时，如未明确说净利润，优先理解为毛利。",
            default_time_column="order_date",
            priority=20,
        )
    )
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="净利润",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="净利润",
            synonyms=["净赚", "净收益"],
            description="只有在用户明确提到净利润、净赚、净收益时才优先选择。",
            default_time_column="order_date",
            priority=30,
        )
    )

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("2026-02-01到2026-03-01朝阳店利润为什么下降了？", semantic, snapshot={})
    )

    assert clarification_questions == []
    assert request.intent_type == IntentType.REASON
    assert request.metrics == ["毛利"]
    assert request.dimensions == ["门店"]
    assert request.time_range == {"start": "2026-02-01", "end": "2026-03-01"}
    assert request.comparison_basis is None
    assert [item.model_dump(mode="json") for item in request.filters] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]
    assert trace["heuristic_evidence"]["filters_candidate"] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]
    assert trace["slot_candidates"]["filters"]["final_value"] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]


def test_analyze_keeps_metric_clarification_for_unscoped_profit_reason_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="毛利",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="毛利",
            synonyms=["利润"],
            description="默认利润类分析指标。用户说利润时，如未明确说净利润，优先理解为毛利。",
            default_time_column="order_date",
            priority=20,
        )
    )
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="净利润",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="净利润",
            synonyms=["净赚", "净收益"],
            description="只有在用户明确提到净利润、净赚、净收益时才优先选择。",
            default_time_column="order_date",
            priority=30,
        )
    )

    request, _summary, clarification_questions, _trace = asyncio.run(
        service.analyze("利润为什么下降了？", semantic, snapshot={})
    )

    assert request.requires_clarification is True
    assert request.metrics == ["毛利"]
    assert any(question.key == "metric" for question in clarification_questions)
    assert any(question.key == "time_range" for question in clarification_questions)


def test_analyze_stabilizes_contribution_question_as_share_of_total() -> None:
    recorder = _FakeRecordingUnderstandingLLMService(
        {
            "intent_type": "reason",
            "metrics": ["毛利"],
            "dimensions": ["门店", "一级品类"],
            "time_range": {"start": "2026-03-14", "end": "2026-04-14"},
            "result_limit": 1,
            "ranking_order": "desc",
            "ranking_window_function": "row_number",
            "drilldown_target": "一级品类",
            "aggregation_mode": "ranking",
            "confidence": 0.94,
        }
    )
    service = UnderstandingService()
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="毛利",
            expression="SUM(gross_profit)",
            source_table="vw_sales_order_item_enriched",
            display_name="毛利",
            synonyms=["利润"],
            default_time_column="order_date",
        )
    )
    for dimension in semantic.dimensions:
        if dimension.name in {"门店", "一级品类"}:
            dimension.source_table = "vw_sales_order_item_enriched"

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("最近30天各门店毛利构成里哪些品类贡献最大", semantic, snapshot={})
    )

    assert clarification_questions == []
    assert recorder.calls == 0
    assert trace["provider"] == "heuristic_fast_path"
    assert trace["reason"] == "deterministic_share_of_total_fast_path"
    assert any(
        item.get("decision_source") == "deterministic_share_of_total_fast_path"
        for item in trace["analysis_stage_trace"]
    )
    assert request.intent_type == IntentType.REASON
    assert request.dimensions == ["门店", "一级品类"]
    assert request.aggregation_mode == "share_of_total"
    assert request.result_limit is None
    assert request.ranking_window_function is None
    assert request.drilldown_target is None


def test_analyze_skips_llm_for_deterministic_ranking_display() -> None:
    recorder = _FakeRecordingUnderstandingLLMService(
        {
            "intent_type": "overview",
            "metrics": [],
            "dimensions": [],
            "confidence": 0.99,
        }
    )
    service = UnderstandingService()
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()
    semantic.metrics.append(
        SemanticMetricDefinition(
            name="库存量",
            expression="SUM(stock_qty)",
            source_table="inventory_snapshots",
            display_name="库存量",
            synonyms=["库存"],
            default_time_column="snapshot_date",
        )
    )

    request, _summary, clarification_questions, trace = asyncio.run(
        service.analyze("各门店按营收排名并显示对应库存量", semantic, snapshot={})
    )

    assert recorder.calls == 0
    assert clarification_questions == []
    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收", "库存量"]
    assert request.dimensions == ["门店"]
    assert request.ranking_order == "desc"
    assert trace["provider"] == "heuristic_fast_path"
    assert trace["reason"] == "deterministic_ranking_display_fast_path"


def test_normalize_time_range_accepts_textual_and_mode_payloads() -> None:
    service = UnderstandingService()

    assert service._normalize_time_range("上个月") is not None
    assert service._normalize_time_range({"mode": "recent_days", "value": 30}) is not None
    assert service._normalize_time_range(
        {"start": "2026-03-01T00:00:00+08:00", "end": "2026-04-01T00:00:00+08:00"}
    ) == {
        "start": "2026-03-01",
        "end": "2026-04-01",
    }


def test_analyze_uses_context_only_llm_seed_request_and_keeps_heuristic_as_fallback() -> None:
    recorder = _FakeRecordingUnderstandingLLMService()
    service = UnderstandingService()
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "最近30天各门店销售额怎么样？",
            semantic,
            snapshot={},
        )
    )

    assert request.metrics == ["营收"]
    assert trace["context_request"]["metrics"] == []
    assert trace["context_request"]["dimensions"] == []
    assert trace["heuristic_signals"]["metrics"] == []
    assert trace["heuristic_signals"]["metric_candidate_source"] == "synonym_hint_only"
    assert trace["heuristic_signals"]["metric_synonym_hints"] == ["营收"]
    assert trace["heuristic_signals"]["dimensions"] == ["门店"]
    assert trace["heuristic_projection"]["metrics"] == []
    assert trace["heuristic_projection"]["fallback_metrics"] == ["营收"]
    assert trace["heuristic_projection"]["dimensions"] == ["门店"]
    assert trace["heuristic_fallback_request"]["metrics"] == ["营收"]
    assert trace["heuristic_fallback_request"]["dimensions"] == ["门店"]
    assert trace["llm_seed_request"]["metrics"] == []
    assert trace["llm_seed_request"]["dimensions"] == []
    assert trace["llm_seed_request"]["filters"] == []
    assert trace["llm_seed_request"]["metric_filters"] == []
    assert recorder.last_variables is not None
    assert recorder.last_variables["current_request"]["metrics"] == []
    assert recorder.last_variables["current_request"]["dimensions"] == []
    assert recorder.last_variables["current_request"]["filters"] == []
    assert recorder.last_variables["current_request"]["metric_filters"] == []
    assert recorder.last_variables["heuristic_evidence"]["metric_matches"]
    assert recorder.last_variables["heuristic_evidence"]["dimension_matches"]
    assert recorder.last_variables["heuristic_evidence"]["metric_candidates"] == []
    assert recorder.last_variables["heuristic_evidence"]["metric_candidate_source"] == "synonym_hint_only"
    assert recorder.last_variables["heuristic_evidence"]["dimension_candidates"] == ["门店"]
    assert recorder.last_variables["heuristic_evidence"]["intent_detected_candidate"] == "overview"
    assert recorder.last_variables["clarification_candidates"] == []
    assert trace["field_level_trace"]["metrics"]["heuristic_matches"] == trace["heuristic_evidence"]["metric_matches"]
    assert trace["field_level_trace"]["dimensions"]["heuristic_matches"] == trace["heuristic_evidence"]["dimension_matches"]
    assert trace["slot_candidates"]["metrics"]["heuristic_matches"] == trace["heuristic_evidence"]["metric_matches"]
    assert trace["slot_candidates"]["dimensions"]["heuristic_matches"] == trace["heuristic_evidence"]["dimension_matches"]
    assert trace["validated_llm_candidate"] == {}
    assert trace["preliminary_clarification_questions"] == []
    assert [item["stage"] for item in trace["analysis_stage_trace"]] == [
        "prepare_context_and_evidence",
        "build_llm_candidate",
        "validate_normalize_llm_candidate",
        "heuristic_fallback_guardrail",
        "final_arbitration",
        "clarification_and_confidence",
    ]
    assert trace["analysis_stage_trace"][2] == {
        "stage": "validate_normalize_llm_candidate",
        "status": "skipped",
        "reason": "llm_candidate_missing",
    }
    assert trace["analysis_stage_trace"][3] == {
        "stage": "heuristic_fallback_guardrail",
        "status": "applied",
        "reason": "llm_candidate_missing",
    }
    assert trace["analysis_stage_trace"][4]["decision_source"] == "heuristic_fallback"


def test_heuristic_projection_and_fallback_reapply_context() -> None:
    service = UnderstandingService()
    projector = service.heuristic_projector
    semantic = _build_demo_enterprise_semantic()
    parent_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="vw_sales_order_item_enriched",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-03-31"},
    )

    context_request = projector.build_context_request(
        "继续按品类展开",
        semantic,
        snapshot={},
        overrides={},
        parent_request=parent_request,
        follow_up_context={},
    )
    heuristic_projection = projector.build_projection_payload(
        "继续按品类展开",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals=service._collect_heuristic_signals("继续按品类展开", semantic),
    )
    heuristic_fallback_request = projector.compose_fallback_request_from_projection(
        "继续按品类展开",
        context_request,
        heuristic_projection,
    )

    assert context_request.metrics == ["营收"]
    assert context_request.dimensions == ["门店"]
    assert heuristic_projection["metrics"] == []
    assert heuristic_projection["dimensions"] == []
    assert heuristic_projection["fallback_dimensions"] == ["一级品类"]
    assert heuristic_fallback_request.metrics == ["营收"]
    assert heuristic_fallback_request.dimensions == ["一级品类"]
    assert heuristic_fallback_request.time_range == {"start": "2026-03-01", "end": "2026-03-31"}


def test_compose_heuristic_fallback_request_from_projection_reuses_context_without_materializing_request() -> None:
    service = UnderstandingService()
    projector = service.heuristic_projector
    context_request = StructuredQueryRequest(
        source_question="继续按品类展开",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-03-31"},
        assumptions=["追问沿用上一次会话的核心指标"],
    )

    fallback_request = projector.compose_fallback_request_from_projection(
        "继续按品类展开",
        context_request,
        {
            "intent_type": IntentType.OVERVIEW,
            "business_object": "vw_sales_order_item_enriched",
            "metrics": [],
            "dimensions": ["一级品类"],
            "time_range": None,
            "metric_filters": [],
            "result_limit": None,
            "partition_dimensions": [],
            "ranking_order": None,
            "ranking_window_function": None,
            "comparison_basis": None,
            "drilldown_target": "一级品类",
            "aggregation_mode": "overview",
            "evidence_expectation": "summary",
            "assumptions": ["追问按预设规则下钻到 一级品类"],
        },
    )

    assert fallback_request.metrics == ["营收"]
    assert fallback_request.dimensions == ["一级品类"]
    assert fallback_request.time_range == {"start": "2026-03-01", "end": "2026-03-31"}
    assert "追问按预设规则下钻到 一级品类" in fallback_request.assumptions


def test_build_heuristic_evidence_uses_projection_payload_without_rebuilding_structured_request(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = UnderstandingService()
    projector = service.heuristic_projector
    semantic = _build_demo_enterprise_semantic()
    context_request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.UNKNOWN,
        drilldown_target="门店",
    )

    monkeypatch.setattr(
        projector,
        "_semantic_match_trace",
        lambda *args, **kwargs: pytest.fail("heuristic_evidence should reuse heuristic signal traces before LLM"),
    )

    evidence = projector.build_evidence(
        "最近30天各门店销售额怎么样？",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals={
            "metrics": ["营收"],
            "metric_match_trace": [
                {
                    "slot_type": "metric",
                    "canonical_name": "营收",
                    "matched_term": "销售额",
                    "match_source": "synonym",
                    "start_index": 10,
                    "end_index": 13,
                    "term_length": 3,
                }
            ],
            "dimensions": ["门店"],
            "dimension_match_trace": [
                {
                    "slot_type": "dimension",
                    "canonical_name": "门店",
                    "matched_term": "门店",
                    "match_source": "name",
                    "start_index": 6,
                    "end_index": 8,
                    "term_length": 2,
                }
            ],
            "metric_filters": [],
            "result_limit": None,
            "intent": IntentType.OVERVIEW,
            "detected_intent": IntentType.OVERVIEW,
            "intent_candidate_details": [
                {
                    "intent": "overview",
                    "reason_code": "keyword_score",
                    "matched_keywords": ["怎么样"],
                    "score": 1,
                    "selected": True,
                }
            ],
            "ranking_order": None,
            "ranking_window_function": None,
            "partition_dimensions": [],
            "time_range": {"start": "2026-03-01", "end": "2026-03-31"},
            "comparison_basis": None,
        },
    )

    assert evidence["metric_candidates"] == ["营收"]
    assert evidence["metric_business_term_hints"] == []
    assert evidence["dimension_candidates"] == ["门店"]
    assert evidence["dimension_business_term_hints"] == []
    assert evidence["metric_matches"][0]["matched_term"] == "销售额"
    assert evidence["dimension_matches"][0]["canonical_name"] == "门店"
    assert evidence["intent_candidate_details"][0]["reason_code"] == "keyword_score"
    assert evidence["intent_candidate"] == "overview"
    assert evidence["time_range_candidate"] == {"start": "2026-03-01", "end": "2026-03-31"}


def test_collect_heuristic_signals_emits_candidate_details_for_intent_and_semantic_matches() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    signals = service._collect_heuristic_signals("上个月营收和订单数按门店", semantic)

    assert signals["metrics"] == ["营收", "订单数"]
    assert any(item["canonical_name"] == "营收" for item in signals["metric_match_trace"])
    assert any(item["canonical_name"] == "门店" for item in signals["dimension_match_trace"])
    assert any(
        item["intent"] == "comparison" and item["reason_code"] == "intent_resolution"
        for item in signals["intent_candidate_details"]
    )


def test_metric_and_dimension_signal_bundles_capture_candidates() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    metric_bundle = service._build_metric_signal_bundle("最近30天各二级品类销售额怎么样？", semantic)
    dimension_bundle = service._build_dimension_signal_bundle(
        "最近30天各二级品类销售额怎么样？",
        semantic,
        excluded_spans=metric_bundle["metric_spans"],
    )

    assert metric_bundle["match_metrics"] == []
    assert metric_bundle["metrics"] == []
    assert metric_bundle["metric_candidate_source"] == "synonym_hint_only"
    assert metric_bundle["metric_synonym_hints"] == ["营收"]
    assert dimension_bundle["dimensions"] == ["二级品类"]
    assert dimension_bundle["dimension_candidate_source"] == "direct"


def test_synonym_matches_only_contribute_hint_trace_not_projection_candidates() -> None:
    service = UnderstandingService()
    projector = service.heuristic_projector
    semantic = _build_demo_enterprise_semantic()

    signals = service._collect_heuristic_signals("最近30天各店铺销售额怎么样？", semantic)
    context_request = StructuredQueryRequest(
        source_question="最近30天各店铺销售额怎么样？",
        intent_type=IntentType.UNKNOWN,
    )
    heuristic_projection = projector.build_projection_payload(
        "最近30天各店铺销售额怎么样？",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals=signals,
    )
    evidence = projector.build_evidence(
        "最近30天各店铺销售额怎么样？",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals=signals,
        heuristic_projection=heuristic_projection,
    )

    assert signals["metrics"] == []
    assert signals["metric_candidate_source"] == "synonym_hint_only"
    assert signals["metric_synonym_hints"] == ["营收"]
    assert signals["dimensions"] == []
    assert signals["dimension_candidate_source"] == "synonym_hint_only"
    assert signals["dimension_synonym_hints"] == ["门店"]
    assert heuristic_projection["metrics"] == []
    assert heuristic_projection["dimensions"] == []
    assert evidence["metric_candidate_source"] == "synonym_hint_only"
    assert evidence["metric_synonym_hints"] == ["营收"]
    assert evidence["dimension_candidate_source"] == "synonym_hint_only"
    assert evidence["dimension_synonym_hints"] == ["门店"]


def test_business_terms_only_contribute_hints_not_direct_projection_candidates() -> None:
    service = UnderstandingService()
    projector = service.heuristic_projector
    semantic = SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                display_name="营收",
                synonyms=[],
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
                synonyms=[],
            )
        ],
        business_terms=[
            BusinessTermDefinition(term="成交表现", target_type="metric", target_name="营收"),
            BusinessTermDefinition(term="终端网点", target_type="dimension", target_name="门店"),
        ],
        default_entity_table="sales_orders",
    )

    signals = service._collect_heuristic_signals("最近30天各终端网点成交表现如何？", semantic)
    context_request = StructuredQueryRequest(
        source_question="最近30天各终端网点成交表现如何？",
        intent_type=IntentType.UNKNOWN,
    )
    heuristic_projection = projector.build_projection_payload(
        "最近30天各终端网点成交表现如何？",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals=signals,
    )
    evidence = projector.build_evidence(
        "最近30天各终端网点成交表现如何？",
        semantic,
        snapshot={},
        context_request=context_request,
        heuristic_signals=signals,
        heuristic_projection=heuristic_projection,
    )

    assert signals["metrics"] == []
    assert signals["dimensions"] == []
    assert signals["metric_business_term_hints"] == ["营收"]
    assert signals["dimension_business_term_hints"] == ["门店"]
    assert heuristic_projection["metrics"] == []
    assert heuristic_projection["dimensions"] == []
    assert evidence["metric_business_term_hints"] == ["营收"]
    assert evidence["dimension_business_term_hints"] == ["门店"]
    assert any(item["match_source"] == "business_term" for item in signals["metric_match_trace"])
    assert any(item["match_source"] == "business_term" for item in signals["dimension_match_trace"])


def test_analyze_records_grounding_issues_for_invalid_llm_candidate() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "overview",
            "business_object": "not_allowed_table",
            "metrics": ["不存在的指标"],
            "dimensions": ["未知维度"],
            "time_range": {"start": "2026-04-16", "end": "2026-04-15"},
            "filters": [{"dimension_name": "未知维度", "operator": "BETWEEN", "value": "foo"}],
            "confidence": 0.92,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "最近30天各门店销售额怎么样？",
            semantic,
            snapshot={},
        )
    )

    issue_codes = {item["issue_code"] for item in trace["grounding_issues"]}
    assert request.metrics == ["营收"]
    assert "metric_not_grounded" in issue_codes
    assert "dimension_not_grounded" in issue_codes
    assert "business_object_not_allowed" in issue_codes
    assert "time_range_invalid" in issue_codes
    assert "filter_not_grounded" in issue_codes
    components = trace["understanding_confidence_breakdown"]["components"]
    assert components["grounding_issue_count"] >= 5
    assert components["grounding_issue_penalty"] > 0


def test_analyze_confidence_breakdown_records_active_feedback_signal_penalty() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    def feedback_signal_builder(
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
    ) -> dict[str, Any]:
        return {
            "scope": {"question_type": "unit_test"},
            "signals": [
                {
                    "signal_type": "semantic_object_mismatch",
                    "active": True,
                    "match_rate": 0.9,
                }
            ],
            "summary": {
                "signal_count": 1,
                "active_signal_count": 1,
                "negative_feedback_sample_count": 0,
                "clarification_session_sample_count": 0,
            },
        }

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "最近30天各门店销售额怎么样？",
            semantic,
            snapshot={},
            feedback_signal_builder=feedback_signal_builder,
        )
    )

    components = trace["understanding_confidence_breakdown"]["components"]
    assert request.assumptions
    assert components["active_feedback_signal_count"] == 1
    assert components["active_feedback_signal_penalty"] > 0


def test_analyze_feedback_signal_can_rerank_business_object_candidate() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "overview",
            "business_object": "vw_store_expense_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "confidence": 0.88,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    def feedback_signal_builder(
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
    ) -> dict[str, Any]:
        return {
            "scope": {"question_type": "unit_test"},
            "signals": [
                {
                    "signal_type": "semantic_object_mismatch",
                    "active": True,
                    "match_rate": 0.9,
                }
            ],
            "summary": {
                "signal_count": 1,
                "active_signal_count": 1,
                "negative_feedback_sample_count": 0,
                "clarification_session_sample_count": 0,
            },
        }

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "最近30天各门店销售额怎么样？",
            semantic,
            snapshot={},
            feedback_signal_builder=feedback_signal_builder,
        )
    )

    assert trace["llm_materialized_request"]["business_object"] == "vw_store_expense_enriched"
    assert trace["feedback_reranked_request"]["business_object"] == "vw_sales_order_item_enriched"
    assert request.business_object == "vw_sales_order_item_enriched"
    assert trace["heuristic_projection"]["business_object"] == "vw_sales_order_item_enriched"
    assert any(
        item["effect_type"] == "candidate_rerank" and item["target"] == "business_object"
        for item in trace["feedback_signal_trace"]["effects"]
    )
    assert trace["slot_confidence"]["business_object"]["score"] < 0.92


def test_analyze_feedback_signal_prioritizes_low_confidence_dimension_rerank() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "overview",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["一级品类"],
            "confidence": 0.95,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    def feedback_signal_builder(
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
    ) -> dict[str, Any]:
        return {
            "scope": {"question_type": "unit_test"},
            "signals": [
                {
                    "signal_type": "clarification_slot_frequency",
                    "slot": "dimension",
                    "active": True,
                    "match_rate": 0.9,
                }
            ],
            "summary": {
                "signal_count": 1,
                "active_signal_count": 1,
                "negative_feedback_sample_count": 0,
                "clarification_session_sample_count": 0,
            },
        }

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "最近30天各门店销售额怎么样？",
            semantic,
            snapshot={},
            feedback_signal_builder=feedback_signal_builder,
        )
    )

    assert trace["llm_materialized_request"]["dimensions"] == ["一级品类"]
    assert trace["feedback_reranked_request"]["dimensions"] == ["门店"]
    assert request.dimensions == ["门店"]
    rerank_effect = next(
        item
        for item in trace["feedback_signal_trace"]["effects"]
        if item["effect_type"] == "candidate_rerank" and item["target"] == "dimension"
    )
    assert rerank_effect["slot_confidence"] < 0.78


def test_analyze_extracts_metric_threshold_into_metric_filters() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收超过20000的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.metrics == ["营收"]
    assert request.dimensions == ["门店"]
    assert [item.model_dump(mode="json") for item in request.metric_filters] == [
        {"metric_name": "营收", "operator": ">", "value": 20000}
    ]
    assert "指标阈值条件" in summary
    assert trace["heuristic_evidence"]["metric_filters_candidate"] == [
        {"metric_name": "营收", "operator": ">", "value": 20000}
    ]
    assert trace["slot_candidates"]["metric_filters"]["final_value"] == [
        {"metric_name": "营收", "operator": ">", "value": 20000}
    ]


def test_analyze_normalizes_llm_metric_filters_and_merges_metric_name() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": [],
            "dimensions": ["店铺"],
            "metric_filters": [{"metric_name": "销售额", "operator": ">=", "value": "2万"}],
            "confidence": 0.88,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月销售额不低于2万的店铺有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.metrics == ["营收"]
    assert [item.model_dump(mode="json") for item in request.metric_filters] == [
        {"metric_name": "营收", "operator": ">=", "value": 20000}
    ]
    assert trace["slot_candidates"]["metric_filters"]["llm_normalized_candidate"] == [
        {"metric_name": "营收", "operator": ">=", "value": 20000}
    ]


def test_analyze_records_validated_llm_candidate_trace() -> None:
    service = UnderstandingService()
    recorder = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["销售额"],
            "dimensions": ["店铺"],
            "result_limit": "5",
            "filters": [{"dimension_name": "大区", "operator": "=", "value": "华东"}],
            "metric_filters": [{"metric_name": "销售额", "operator": ">=", "value": "2万"}],
            "confidence": 0.88,
        }
    )
    service.llm_service = recorder
    semantic = _build_demo_enterprise_semantic()

    _request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月华东区域销售额不低于2万的店铺前5名有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert trace["validated_llm_candidate"]["intent_type"] == "ranking"
    assert trace["validated_llm_candidate"]["metrics"] == ["营收"]
    assert trace["validated_llm_candidate"]["dimensions"] == ["门店"]
    assert trace["validated_llm_candidate"]["result_limit"] == 5
    assert trace["llm_materialized_request"]["metrics"] == ["营收"]
    assert trace["llm_materialized_request"]["dimensions"] == ["门店"]
    assert trace["llm_materialized_request"]["result_limit"] == 5
    assert trace["slot_arbitration"]["metrics"]["slot"] == "metrics"
    assert trace["slot_arbitration"]["metrics"]["llm_materialized_value"] == ["营收"]
    assert trace["slot_arbitration"]["metrics"]["resolution_code"] == "llm_selected"
    assert trace["field_level_trace"]["metrics"]["llm_materialized_value"] == ["营收"]
    assert trace["arbitration_trace"][0]["slot"] == "metrics"
    assert trace["arbitration_trace"][0]["llm_materialized_value"] == ["营收"]
    assert trace["arbitration_trace"][0]["resolution_code"] == "llm_selected"
    assert trace["validated_llm_candidate"]["filters"] == [
        {"dimension_name": "区域", "operator": "=", "value": "华东"}
    ]
    assert trace["validated_llm_candidate"]["metric_filters"] == [
        {"metric_name": "营收", "operator": ">=", "value": 20000}
    ]
    assert recorder.last_variables is not None
    assert recorder.last_variables["clarification_candidates"] == []
    assert [item["stage"] for item in trace["analysis_stage_trace"]] == [
        "prepare_context_and_evidence",
        "build_llm_candidate",
        "validate_normalize_llm_candidate",
        "heuristic_fallback_guardrail",
        "final_arbitration",
        "clarification_and_confidence",
    ]
    assert trace["analysis_stage_trace"][2]["status"] == "completed"
    assert trace["analysis_stage_trace"][3] == {
        "stage": "heuristic_fallback_guardrail",
        "status": "available",
        "reason": "llm_candidate_validated",
    }
    assert trace["analysis_stage_trace"][4]["decision_source"] == "llm_arbitration_with_heuristic_guardrail"


def test_analyze_without_synonyms_or_business_terms_still_accepts_llm_grounded_candidate(
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("INSIGHTSQL_REFERENCE_DATE", "2026-04-15")
    get_settings.cache_clear()
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "overview",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "time_range": {"start": "2026-03-16", "end": "2026-04-16"},
            "confidence": 0.91,
        }
    )
    semantic = _build_demo_enterprise_semantic()
    for metric in semantic.metrics:
        metric.synonyms = []
    for dimension in semantic.dimensions:
        dimension.synonyms = []
    semantic.business_terms = []

    try:
        request, _summary, clarification_questions, trace = asyncio.run(
            service.analyze(
                "最近30天各店铺销售额怎么样？",
                semantic,
                snapshot={},
            )
        )
    finally:
        get_settings.cache_clear()

    assert request.metrics == ["营收"]
    assert request.dimensions == ["门店"]
    assert request.business_object == "vw_sales_order_item_enriched"
    assert request.time_range == {"start": "2026-03-16", "end": "2026-04-16"}
    assert clarification_questions == []
    assert trace["heuristic_signals"]["metrics"] == []
    assert trace["heuristic_signals"]["dimensions"] == []
    assert trace["heuristic_signals"]["metric_synonym_hints"] == []
    assert trace["heuristic_signals"]["dimension_synonym_hints"] == []
    assert trace["validated_llm_candidate"]["metrics"] == ["营收"]
    assert trace["validated_llm_candidate"]["dimensions"] == ["门店"]
    assert trace["validated_llm_candidate"]["business_object"] == "vw_sales_order_item_enriched"
    assert trace["llm_materialized_request"]["metrics"] == ["营收"]
    assert trace["llm_materialized_request"]["dimensions"] == ["门店"]
    assert trace["analysis_stage_trace"][2]["status"] == "completed"
    assert trace["analysis_stage_trace"][3]["status"] == "available"
    assert trace["analysis_stage_trace"][4]["decision_source"] == "llm_arbitration_with_heuristic_guardrail"


def test_apply_heuristic_fallback_does_not_append_heuristic_filters_when_llm_already_decided_slot() -> None:
    service = UnderstandingService()
    fallback_merger = service.heuristic_fallback_merger
    heuristic_projection = {
        "intent_type": IntentType.OVERVIEW,
        "filters": [FilterCondition(dimension_name="区域", operator="=", value="华东")],
        "metric_filters": [MetricFilterCondition(metric_name="营收", operator=">", value=20000)],
    }
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        filters=[FilterCondition(dimension_name="门店", operator="=", value="朝阳店")],
        metric_filters=[MetricFilterCondition(metric_name="营收", operator=">=", value=30000)],
    )

    merged = fallback_merger.apply(heuristic_projection, llm_request, overrides={})

    assert [item.model_dump(mode="json") for item in merged.filters] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]
    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": ">=", "value": 30000}
    ]
    assert "LLM 未稳定给出过滤条件，回退到启发式识别结果" not in merged.assumptions
    assert "LLM 未稳定给出指标阈值条件，回退到启发式识别结果" not in merged.assumptions


def test_apply_heuristic_fallback_marks_missing_slots_as_heuristic_fallback_source() -> None:
    service = UnderstandingService()

    source = service.slot_arbitration_view_service.slot_decision_source(
        "metric",
        ["营收"],
        ["营收"],
        [],
        {},
        set(),
    )

    assert source == "heuristic_fallback"


def test_merge_llm_candidate_retains_current_slot_when_slot_confidence_is_low() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=["门店"],
        business_object="vw_sales_order_item_enriched",
    )
    llm_request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=["一级品类"],
        business_object="vw_store_expense_enriched",
        confidence=0.91,
    )

    merged = fusion_service.merge(
        request,
        llm_request,
        semantic,
        overrides={},
        candidate_confidence=0.91,
        slot_confidence={
            "dimensions": {"score": 0.35},
            "business_object": {"score": 0.35},
        },
    )

    assert merged.dimensions == ["门店"]
    assert merged.business_object == "vw_sales_order_item_enriched"


def test_merge_llm_candidate_retains_intent_when_intent_slot_confidence_is_low() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
    )
    llm_request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.REASON,
        metrics=["营收"],
        confidence=0.91,
    )

    merged = fusion_service.merge(
        request,
        llm_request,
        semantic,
        overrides={},
        candidate_confidence=0.91,
        slot_confidence={
            "intent_type": {"score": 0.35},
        },
    )

    assert merged.intent_type == IntentType.OVERVIEW


def test_merge_llm_candidate_retains_existing_filters_when_filter_slot_confidence_is_low() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        filters=[FilterCondition(dimension_name="区域", operator="=", value="华北")],
        metric_filters=[MetricFilterCondition(metric_name="营收", operator=">=", value=10000)],
    )
    llm_request = StructuredQueryRequest(
        source_question="最近30天各门店销售额怎么样？",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        filters=[FilterCondition(dimension_name="活动", operator="=", value="春促")],
        metric_filters=[MetricFilterCondition(metric_name="营收", operator=">=", value=20000)],
        confidence=0.91,
    )

    merged = fusion_service.merge(
        request,
        llm_request,
        semantic,
        overrides={},
        candidate_confidence=0.91,
        slot_confidence={
            "filters": {"score": 0.25},
            "metric_filters": {"score": 0.25},
        },
    )

    assert [item.model_dump(mode="json") for item in merged.filters] == [
        {"dimension_name": "区域", "operator": "=", "value": "华北"}
    ]
    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": ">=", "value": 10000}
    ]


def test_merge_llm_candidate_retains_comparison_basis_when_slot_confidence_is_low() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    semantic = _build_demo_enterprise_semantic()
    request = StructuredQueryRequest(
        source_question="最近30天和上个月销售额对比如何？",
        intent_type=IntentType.COMPARISON,
        metrics=["营收"],
        comparison_basis="year_over_year",
    )
    llm_request = StructuredQueryRequest(
        source_question="最近30天和上个月销售额对比如何？",
        intent_type=IntentType.COMPARISON,
        metrics=["营收"],
        comparison_basis="period_over_period",
        confidence=0.91,
    )

    merged = fusion_service.merge(
        request,
        llm_request,
        semantic,
        overrides={},
        candidate_confidence=0.91,
        slot_confidence={
            "comparison_basis": {"score": 0.35},
        },
    )

    assert merged.comparison_basis == "year_over_year"


def test_arbitrate_semantic_name_list_does_not_treat_synonym_only_match_as_direct_grounding() -> None:
    service = UnderstandingService()
    semantic = _build_demo_enterprise_semantic()

    next_values, resolution = service._arbitrate_semantic_name_list(
        current_values=["营收"],
        llm_values=["订单数"],
        question_text="最近30天销售额怎么样？",
        semantic_items=semantic.metrics,
        candidate_confidence=0.88,
        slot_confidence=0.9,
    )

    assert next_values == ["订单数"]
    assert resolution == "replace_llm_preferred"


def test_analyze_extracts_result_limit_for_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收前2名的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["门店"]
    assert request.result_limit == 2
    assert "前 2 条" in summary
    assert trace["heuristic_evidence"]["result_limit_candidate"] == 2
    assert trace["slot_candidates"]["result_limit"]["final_value"] == 2


def test_analyze_uses_llm_result_limit_when_heuristic_does_not_extract_one() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "result_limit": 5,
            "confidence": 0.83,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收排名靠前的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.result_limit == 5
    assert trace["slot_candidates"]["result_limit"]["llm_normalized_candidate"] == 5


def test_analyze_rejects_llm_top_one_for_implicit_global_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "result_limit": 1,
            "ranking_order": "desc",
            "confidence": 0.92,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月哪个门店营收最高？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.ranking_order == "desc"
    assert request.result_limit is None
    assert any("保留完整全局排序" in item for item in request.assumptions)
    assert trace["slot_candidates"]["result_limit"]["llm_materialized_candidate"] == 1
    assert trace["slot_candidates"]["result_limit"]["final_value"] is None
    assert trace["llm_arbitration_contract"]["rejection_events"] == [
        {
            "slot": "result_limit",
            "reason": "implicit_global_top_one",
            "message": "LLM 建议返回 Top1，但问题未显式要求单条结果，本次保留完整全局排序。",
        }
    ]
    arbitration_decisions = {
        item["slot"]: item for item in trace["llm_arbitration_decisions"]
    }
    assert arbitration_decisions["result_limit"]["action"] == "rejected"
    assert arbitration_decisions["result_limit"]["rejection_reasons"] == [
        "implicit_global_top_one"
    ]


def test_analyze_accepts_llm_top_one_for_explicit_single_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "result_limit": 1,
            "ranking_order": "desc",
            "confidence": 0.92,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收最高的一个门店是哪家？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.ranking_order == "desc"
    assert request.result_limit == 1
    assert trace["slot_candidates"]["result_limit"]["llm_materialized_candidate"] == 1
    assert trace["slot_candidates"]["result_limit"]["final_value"] == 1


def test_analyze_accepts_llm_top_one_for_global_tied_first_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService(
        {
            "intent": "ranking",
            "business_object": "vw_sales_order_item_enriched",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "result_limit": 1,
            "ranking_order": "desc",
            "ranking_window_function": "rank",
            "confidence": 0.92,
        }
    )
    semantic = _build_demo_enterprise_semantic()

    request, _summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收并列第一的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.ranking_order == "desc"
    assert request.ranking_window_function == "rank"
    assert request.result_limit == 1
    assert trace["slot_candidates"]["result_limit"]["final_value"] == 1


def test_analyze_extracts_partitioned_ranking_for_grouped_top_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月每个区域营收最高的门店是哪家？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["区域", "门店"]
    assert request.partition_dimensions == ["区域"]
    assert request.ranking_order == "desc"
    assert request.result_limit == 1
    assert "分组内排名" in summary
    assert trace["heuristic_evidence"]["partition_dimensions_candidate"] == ["区域"]
    assert trace["heuristic_evidence"]["ranking_order_candidate"] == "desc"
    assert trace["slot_candidates"]["partition_dimensions"]["final_value"] == ["区域"]
    assert trace["slot_candidates"]["ranking_order"]["final_value"] == "desc"


def test_analyze_extracts_partitioned_bottom_n_for_grouped_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月每个区域营收倒数2名的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["区域", "门店"]
    assert request.partition_dimensions == ["区域"]
    assert request.ranking_order == "asc"
    assert request.result_limit == 2
    assert "前 2 条" in summary
    assert trace["heuristic_evidence"]["result_limit_candidate"] == 2
    assert trace["heuristic_evidence"]["partition_dimensions_candidate"] == ["区域"]
    assert trace["heuristic_evidence"]["ranking_order_candidate"] == "asc"
    assert trace["slot_candidates"]["partition_dimensions"]["final_value"] == ["区域"]
    assert trace["slot_candidates"]["ranking_order"]["final_value"] == "asc"


def test_analyze_extracts_rank_window_function_for_grouped_ties_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月每个区域营收前1名含并列的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["区域", "门店"]
    assert request.partition_dimensions == ["区域"]
    assert request.ranking_order == "desc"
    assert request.ranking_window_function == "rank"
    assert request.result_limit == 1
    assert "含并列名次" in summary
    assert trace["heuristic_evidence"]["ranking_window_function_candidate"] == "rank"
    assert trace["slot_candidates"]["ranking_window_function"]["final_value"] == "rank"


def test_analyze_extracts_dense_rank_window_function_for_dense_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月营收按密集排名前2名的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["门店"]
    assert request.ranking_order == "desc"
    assert request.ranking_window_function == "dense_rank"
    assert request.result_limit == 2
    assert "密集名次" in summary
    assert trace["heuristic_evidence"]["ranking_window_function_candidate"] == "dense_rank"
    assert trace["slot_candidates"]["ranking_window_function"]["final_value"] == "dense_rank"


def test_analyze_extracts_partitioned_dense_rank_for_grouped_dense_ranking_question() -> None:
    service = UnderstandingService()
    service.llm_service = _FakeRecordingUnderstandingLLMService()
    semantic = _build_demo_enterprise_semantic()

    request, summary, _clarification_questions, trace = asyncio.run(
        service.analyze(
            "上个月每个区域营收按密集排名前1名的门店有哪些？",
            semantic,
            snapshot={},
        )
    )

    assert request.intent_type == IntentType.RANKING
    assert request.metrics == ["营收"]
    assert request.dimensions == ["区域", "门店"]
    assert request.partition_dimensions == ["区域"]
    assert request.ranking_order == "desc"
    assert request.ranking_window_function == "dense_rank"
    assert request.result_limit == 1
    assert "分组内排名" in summary
    assert "密集名次" in summary
    assert trace["heuristic_evidence"]["partition_dimensions_candidate"] == ["区域"]
    assert trace["heuristic_evidence"]["ranking_window_function_candidate"] == "dense_rank"
