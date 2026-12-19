"""理解仲裁 contract 服务测试。

覆盖变更 slot 提取、annotation 合并、contract dump、值比较和 decision trace 摘要。"""

from __future__ import annotations

from app.domain.understanding.arbitration_contract_service import (
    UnderstandingArbitrationContractService,
)
from app.models.enums import IntentType
from app.models.schemas import FilterCondition, MetricFilterCondition, StructuredQueryRequest


def test_extract_contract_captures_changed_slots_and_annotations() -> None:
    service = UnderstandingArbitrationContractService()
    base = StructuredQueryRequest(
        source_question="华北营收大于 20000 的品类",
        intent_type=IntentType.UNKNOWN,
        metrics=[],
        assumptions=["已有假设"],
        clarified_slots=["time_range"],
    )
    merged = base.model_copy(deep=True)
    merged.intent_type = IntentType.OVERVIEW
    merged.metrics = ["营收"]
    merged.filters = [FilterCondition(dimension_name="区域", operator="=", value="华北")]
    merged.metric_filters = [
        MetricFilterCondition(metric_name="营收", operator=">=", value=20000)
    ]
    merged.assumptions = ["已有假设", "LLM 融合理解补充了核心指标"]
    merged.clarified_slots = ["time_range", "metric"]

    contract = service.extract_contract(base, merged, candidate_confidence=0.91)

    assert contract["slot_updates"]["intent_type"]["value"] == IntentType.OVERVIEW
    assert contract["slot_updates"]["metrics"]["value"] == ["营收"]
    assert [
        item.model_dump(mode="json")
        for item in contract["slot_updates"]["filters"]["value"]
    ] == [{"dimension_name": "区域", "operator": "=", "value": "华北"}]
    assert [
        item.model_dump(mode="json")
        for item in contract["slot_updates"]["metric_filters"]["value"]
    ] == [{"metric_name": "营收", "operator": ">=", "value": 20000}]
    assert contract["assumptions_to_add"] == ["LLM 融合理解补充了核心指标"]
    assert contract["annotation_updates"] == {
        "clarified_slots": ["time_range", "metric"],
        "confidence": 0.91,
    }


def test_apply_contract_merges_annotations_and_ignores_invalid_entries() -> None:
    service = UnderstandingArbitrationContractService()
    base = StructuredQueryRequest(
        intent_type=IntentType.UNKNOWN,
        metrics=["订单数"],
        assumptions=["已有假设"],
        clarified_slots=["time_range"],
        confidence=0.2,
    )

    merged = service.apply_contract(
        base,
        {
            "slot_updates": {
                "metrics": {"value": ["营收"]},
                "missing_slot": {"value": "ignored"},
                "dimensions": "invalid",
                "business_object": {},
            },
            "assumptions_to_add": ["已有假设", "新增假设", 123],
            "annotation_updates": {
                "clarified_slots": ["metric", 123, "metric"],
                "confidence": "0.85",
            },
        },
    )

    assert merged.metrics == ["营收"]
    assert merged.assumptions == ["已有假设", "新增假设"]
    assert merged.clarified_slots == ["metric"]
    assert merged.confidence == 0.85
    assert base.metrics == ["订单数"]


def test_dump_contract_serializes_pydantic_models_and_filters_noise() -> None:
    service = UnderstandingArbitrationContractService()
    dumped = service.dump_contract(
        {
            "slot_updates": {
                "intent_type": {"value": IntentType.RANKING},
                "filters": {
                    "value": [
                        FilterCondition(dimension_name="区域", operator="=", value="华东")
                    ]
                },
                "bad": "ignored",
            },
            "assumptions_to_add": ["有效假设", 42],
            "annotation_updates": {"confidence": 0.7, "clarified_slots": ["metric"]},
            "rejection_events": [
                {
                    "slot": "result_limit",
                    "reason": "implicit_global_top_one",
                    "message": "ignored",
                },
                {"slot": 123, "reason": "bad"},
            ],
        }
    )

    assert dumped == {
        "slot_updates": {
            "intent_type": {"value": "ranking"},
            "filters": {
                "value": [{"dimension_name": "区域", "operator": "=", "value": "华东"}]
            },
        },
        "assumptions_to_add": ["有效假设"],
        "annotation_updates": {"confidence": 0.7, "clarified_slots": ["metric"]},
        "rejection_events": [
            {
                "slot": "result_limit",
                "reason": "implicit_global_top_one",
                "message": "ignored",
            }
        ],
    }


def test_slot_values_equal_compares_json_safe_values() -> None:
    service = UnderstandingArbitrationContractService()

    assert service.slot_values_equal(IntentType.RANKING, "ranking")
    assert service.slot_values_equal(
        [FilterCondition(dimension_name="区域", operator="=", value="华东")],
        [{"dimension_name": "区域", "operator": "=", "value": "华东"}],
    )


def test_build_decision_trace_summarizes_updated_and_retained_slots() -> None:
    service = UnderstandingArbitrationContractService()

    trace = service.build_decision_trace(
        {
            "slot_updates": {
                "metrics": {"value": ["营收"]},
                "filters": {
                    "value": [
                        FilterCondition(dimension_name="区域", operator="=", value="华南")
                    ]
                },
            },
            "rejection_events": [
                {
                    "slot": "dimensions",
                    "reason": "ambiguous_reason_without_dimension",
                    "message": "ignored dimension",
                }
            ],
        },
        {
            "metrics": {
                "final_value": ["营收"],
                "decision_source": "llm",
                "resolution_code": "llm_selected",
            },
            "dimensions": {
                "final_value": ["门店"],
                "decision_source": "heuristic",
                "resolution_code": "heuristic_confirmed",
            },
            "filters": {
                "final_value": [
                    FilterCondition(dimension_name="区域", operator="=", value="华南")
                ],
                "decision_source": "llm",
                "resolution_code": "llm_selected",
            },
        },
        {
            "metrics": {"score": "0.91", "reasons": ["llm_high_confidence"]},
            "dimensions": {"score": "bad", "reasons": None},
        },
    )

    by_slot = {item["slot"]: item for item in trace}
    assert by_slot["metrics"] == {
        "slot": "metrics",
        "action": "updated",
        "contract_value": ["营收"],
        "final_value": ["营收"],
        "decision_source": "llm",
        "resolution_code": "llm_selected",
        "confidence": 0.91,
        "confidence_reasons": ["llm_high_confidence"],
        "rejection_reasons": [],
        "rejection_events": [],
    }
    assert by_slot["dimensions"] == {
        "slot": "dimensions",
        "action": "rejected",
        "contract_value": None,
        "final_value": ["门店"],
        "decision_source": "heuristic",
        "resolution_code": "heuristic_confirmed",
        "confidence": None,
        "confidence_reasons": [],
        "rejection_reasons": ["ambiguous_reason_without_dimension"],
        "rejection_events": [
            {
                "slot": "dimensions",
                "reason": "ambiguous_reason_without_dimension",
                "message": "ignored dimension",
            }
        ],
    }
    assert by_slot["filters"]["contract_value"] == [
        {"dimension_name": "区域", "operator": "=", "value": "华南"}
    ]
