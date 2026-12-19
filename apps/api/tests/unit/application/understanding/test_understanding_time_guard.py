"""understanding application 时间与意图守卫测试。

覆盖 LLM time range/metric filter 证据校验、中文排名数量提取和显式意图防降级。
不覆盖自然语言时间解析器的全部日期格式。
"""

from __future__ import annotations

from app.application.understanding.service import UnderstandingService
from app.models.enums import IntentType
from app.models.schemas import MetricFilterCondition, SemanticConfig, StructuredQueryRequest


def _semantic_config() -> SemanticConfig:
    return SemanticConfig.model_validate(
        {
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(order_amount)",
                    "source_table": "sales_orders",
                    "default_time_column": "order_date",
                }
            ],
            "dimensions": [
            {
                "name": "门店",
                "source_table": "sales_orders",
                "column": "store_name",
            },
            {
                "name": "一级品类",
                "source_table": "sales_orders",
                "column": "category_name",
            }
        ],
        "default_entity_table": "sales_orders",
    }
    )


def test_llm_time_range_is_rejected_without_question_or_context_evidence() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        assumptions=["营收指标需要时间范围，因此假设上个月。"],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"time_range": {"score": 0.99}},
    )

    assert merged.time_range is None
    assert "LLM 给出的时间范围缺少用户问题或上下文证据，已忽略。" in merged.assumptions


def test_llm_time_range_is_allowed_when_question_has_time_evidence() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月各门店营收是多少？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"time_range": {"score": 0.99}},
    )

    assert merged.time_range == {"start": "2026-03-01", "end": "2026-04-01"}


def test_chinese_result_limit_is_extracted_from_ranking_question() -> None:
    service = UnderstandingService()

    assert service._extract_result_limit("上个月哪些门店营收排名前三但库存量最低？") == 3
    assert service._extract_result_limit("各门店营收前十名") == 10


def test_question_pronouns_do_not_force_ranking_intent() -> None:
    service = UnderstandingService()

    intent, _trace = service._detect_intent_with_trace("哪些门店营收超过3万但客诉量也超过5个？")

    assert intent != IntentType.RANKING


def test_explicit_ranking_evidence_prevents_llm_downgrade_and_spurious_metric_filters() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月哪些门店营收排名前三但库存量最低？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        result_limit=3,
        ranking_order="asc",
        aggregation_mode="ranking",
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月哪些门店营收排名前三但库存量最低？",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        aggregation_mode="aggregate",
        metric_filters=[
            MetricFilterCondition(metric_name="营收", operator=">", value=0),
        ],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={
            "intent_type": {"score": 0.99},
            "aggregation_mode": {"score": 0.99},
            "metric_filters": {"score": 0.99},
        },
    )

    assert merged.intent_type == IntentType.RANKING
    assert merged.aggregation_mode == "ranking"
    assert merged.result_limit == 3
    assert merged.metric_filters == []


def test_parent_breakdown_allows_llm_top_one_limit() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月营收最高的门店的品类分布是什么？",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        ranking_order="desc",
        drilldown_target="品类",
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月营收最高的门店的品类分布是什么？",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        result_limit=1,
        ranking_order="desc",
        drilldown_target="品类",
        assumptions=[
            "先找出上个月营收最高的门店（Top1），再展开该门店的品类分布。result_limit=1 表示父级门店的Top1限制，不是最终结果行数。"
        ],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"result_limit": {"score": 0.99}, "drilldown_target": {"score": 0.99}},
    )

    assert merged.result_limit == 1
    assert "LLM 建议返回 Top1，但问题未显式要求单条结果，本次保留完整全局排序。" not in merged.assumptions


def test_llm_metric_filter_is_allowed_when_question_has_numeric_threshold() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="最近30天营收不到2万的渠道",
        metrics=["营收"],
        dimensions=[],
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="最近30天营收不到2万的渠道",
        metrics=["营收"],
        dimensions=[],
        metric_filters=[
            MetricFilterCondition(metric_name="营收", operator="<", value=20000),
        ],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"metric_filters": {"score": 0.99}},
    )

    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": "<", "value": 20000}
    ]


def test_llm_metric_filter_is_allowed_when_question_uses_average_threshold() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收高于平均值的门店有哪些？",
        metrics=["营收"],
        dimensions=["门店"],
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收高于平均值的门店有哪些？",
        metrics=["营收"],
        dimensions=["门店"],
        metric_filters=[
            MetricFilterCondition(metric_name="营收", operator=">", value="average"),
        ],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"metric_filters": {"score": 0.99}},
    )

    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": ">", "value": "average"}
    ]


def test_llm_metric_filter_is_allowed_when_question_uses_previous_period_direction() -> None:
    service = UnderstandingService()
    fusion_service = service.llm_fusion_service
    base_request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="哪些品类上个月营收下降了但库存增加了？",
        metrics=["营收"],
        dimensions=[],
    )
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        source_question="哪些品类上个月营收下降了但库存增加了？",
        metrics=["营收"],
        dimensions=[],
        metric_filters=[
            MetricFilterCondition(metric_name="营收", operator="<", value="previous_period"),
        ],
    )

    merged = fusion_service.merge(
        base_request,
        llm_request,
        _semantic_config(),
        {},
        candidate_confidence=0.95,
        slot_confidence={"metric_filters": {"score": 0.99}},
    )

    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": "<", "value": "previous_period"}
    ]


def test_heuristic_fallback_preserves_explicit_ranking_intent_after_llm_seed_merge() -> None:
    service = UnderstandingService()
    fallback_merger = service.heuristic_fallback_merger
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="上个月哪些门店营收排名前三但库存量最低？",
        metrics=["营收"],
        dimensions=["门店"],
        result_limit=3,
        ranking_order="desc",
        aggregation_mode="ranking",
    )

    merged = fallback_merger.apply(
        {
            "intent_type": IntentType.RANKING,
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "result_limit": 3,
            "ranking_order": "asc",
            "ranking_window_function": None,
        },
        llm_request,
        overrides={},
    )

    assert merged.intent_type == IntentType.RANKING
    assert merged.ranking_order == "desc"
