"""理解条件 slot 仲裁服务测试。

覆盖低置信保留、LLM 条件合并、无证据拒绝和 metric filter 回填。"""

from __future__ import annotations

from app.domain.understanding.condition_arbitration_service import (
    UnderstandingConditionArbitrationService,
)
from app.models.schemas import FilterCondition, MetricFilterCondition, StructuredQueryRequest


def _filter_signature(item: FilterCondition) -> tuple[str, str, str]:
    return (item.dimension_name, str(item.operator or "="), str(item.value))


def test_merge_condition_items_keeps_current_when_confidence_is_low() -> None:
    service = UnderstandingConditionArbitrationService()
    current = [FilterCondition(dimension_name="区域", operator="=", value="华东")]
    llm_items = [FilterCondition(dimension_name="区域", operator="=", value="华北")]

    merged, added = service.merge_condition_items(
        current,
        llm_items,
        signature_builder=_filter_signature,
        slot_confidence=0.64,
    )

    assert added is False
    assert [item.model_dump(mode="json") for item in merged] == [
        {"dimension_name": "区域", "operator": "=", "value": "华东"}
    ]
    assert merged[0] is not current[0]


def test_merge_condition_items_adopts_or_merges_llm_conditions() -> None:
    service = UnderstandingConditionArbitrationService()
    llm_items = [FilterCondition(dimension_name="区域", operator="=", value="华东")]

    merged, added = service.merge_condition_items(
        [],
        llm_items,
        signature_builder=_filter_signature,
        slot_confidence=0.3,
    )

    assert added is True
    assert [item.model_dump(mode="json") for item in merged] == [
        {"dimension_name": "区域", "operator": "=", "value": "华东"}
    ]

    merged_again, added_again = service.merge_condition_items(
        merged,
        [
            FilterCondition(dimension_name="区域", operator="=", value="华东"),
            FilterCondition(dimension_name="渠道", operator="=", value="线上"),
        ],
        signature_builder=_filter_signature,
        slot_confidence=0.99,
    )

    assert added_again is True
    assert [item.model_dump(mode="json") for item in merged_again] == [
        {"dimension_name": "区域", "operator": "=", "value": "华东"},
        {"dimension_name": "渠道", "operator": "=", "value": "线上"},
    ]


def test_apply_rejects_metric_filters_without_evidence() -> None:
    service = UnderstandingConditionArbitrationService()
    merged = StructuredQueryRequest(source_question="营收怎么样", metrics=["营收"])
    llm_request = StructuredQueryRequest(
        metric_filters=[MetricFilterCondition(metric_name="营收", operator=">=", value=20000)]
    )
    rejection_events: list[dict[str, str]] = []

    service.apply(
        merged,
        llm_request,
        slot_confidence={"metric_filters": {"score": 0.99}},
        rejection_events=rejection_events,
    )

    assert merged.metric_filters == []
    assert merged.metrics == ["营收"]
    assert merged.assumptions == ["LLM 给出的指标过滤缺少用户阈值证据，已忽略。"]
    assert rejection_events == [
        {
            "slot": "metric_filters",
            "reason": "missing_metric_filter_evidence",
            "message": "LLM 给出的指标过滤缺少用户阈值证据，已忽略。",
        }
    ]


def test_apply_merges_filters_and_metric_filters_with_metric_backfill() -> None:
    service = UnderstandingConditionArbitrationService()
    merged = StructuredQueryRequest(
        source_question="华东营收不低于 20000",
        metrics=[],
    )
    llm_request = StructuredQueryRequest(
        filters=[FilterCondition(dimension_name="区域", operator="=", value="华东")],
        metric_filters=[MetricFilterCondition(metric_name="营收", operator=">=", value=20000)],
    )

    service.apply(
        merged,
        llm_request,
        slot_confidence={"filters": {"score": 0.99}, "metric_filters": {"score": 0.99}},
    )

    assert [item.model_dump(mode="json") for item in merged.filters] == [
        {"dimension_name": "区域", "operator": "=", "value": "华东"}
    ]
    assert [item.model_dump(mode="json") for item in merged.metric_filters] == [
        {"metric_name": "营收", "operator": ">=", "value": 20000}
    ]
    assert merged.metrics == ["营收"]
    assert merged.assumptions == [
        "LLM 融合理解补充了过滤条件",
        "LLM 融合理解补充了指标阈值条件",
    ]
