"""理解 semantic slot 仲裁服务测试。

覆盖 metric/dimension 采纳、override、维度拒绝、歧义问题约束和名称列表阈值。"""

from __future__ import annotations

from app.domain.understanding.semantic_arbitration_service import (
    UnderstandingSemanticArbitrationService,
)
from app.models.enums import IntentType
from app.models.schemas import (
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
)


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                column="store_name",
                source_table="sales",
            )
        ],
    )

def test_semantic_arbitration_service_adopts_metric_and_dimension_slots() -> None:
    service = UnderstandingSemanticArbitrationService()
    merged = StructuredQueryRequest(
        source_question="各门店营收",
        intent_type=IntentType.OVERVIEW,
    )
    llm_request = StructuredQueryRequest(
        source_question="各门店营收",
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=["门店"],
    )

    service.apply(
        merged,
        llm_request,
        question_text="各门店营收",
        semantic=_semantic(),
        overrides={},
        candidate_confidence=0.88,
        slot_confidence={
            "metrics": {"score": 0.91},
            "dimensions": {"score": 0.91},
        },
    )

    assert merged.metrics == ["营收"]
    assert merged.dimensions == ["门店"]
    assert merged.assumptions == [
        "LLM 融合理解补充了核心指标",
        "LLM 融合理解补充了分析维度",
    ]


def test_semantic_arbitration_service_respects_overrides() -> None:
    service = UnderstandingSemanticArbitrationService()
    merged = StructuredQueryRequest(metrics=["订单数"])
    llm_request = StructuredQueryRequest(metrics=["营收"], dimensions=["门店"])

    service.apply(
        merged,
        llm_request,
        question_text="营收",
        semantic=_semantic(),
        overrides={"metric": "订单数"},
        candidate_confidence=0.9,
        slot_confidence=None,
    )

    assert merged.metrics == ["订单数"]
    assert merged.dimensions == ["门店"]
    assert merged.assumptions == ["LLM 融合理解补充了分析维度"]


def test_semantic_arbitration_service_records_dimension_rejection() -> None:
    service = UnderstandingSemanticArbitrationService()
    merged = StructuredQueryRequest(metrics=["营收"])
    llm_request = StructuredQueryRequest(metrics=["营收"], dimensions=["门店"])
    rejection_events: list[dict[str, str]] = []

    service.apply(
        merged,
        llm_request,
        question_text="营收为什么下降",
        semantic=_semantic(),
        overrides={},
        candidate_confidence=0.9,
        slot_confidence=None,
        rejection_events=rejection_events,
    )

    assert merged.dimensions == []
    assert "模糊原因问题未显式指定分析维度，已忽略 LLM 自动补充的维度。" in merged.assumptions
    assert rejection_events == [
        {
            "slot": "dimensions",
            "reason": "ambiguous_reason_without_dimension",
            "message": "模糊原因问题未显式指定分析维度，已忽略 LLM 自动补充的维度。",
        }
    ]


def test_should_reject_llm_inferred_dimensions_only_for_ambiguous_reason_questions() -> None:
    service = UnderstandingSemanticArbitrationService()
    base = StructuredQueryRequest(
        source_question="营收为什么下降",
        metrics=["营收"],
    )

    assert service.should_reject_llm_inferred_dimensions(
        None,
        base,
        ["门店"],
        overrides={},
    )
    assert not service.should_reject_llm_inferred_dimensions(
        None,
        base,
        [],
        overrides={},
    )
    assert not service.should_reject_llm_inferred_dimensions(
        None,
        base,
        ["门店"],
        overrides={"dimension": "门店"},
    )
    assert not service.should_reject_llm_inferred_dimensions(
        "各门店营收为什么下降",
        StructuredQueryRequest(
            source_question="各门店营收为什么下降",
            metrics=["营收"],
            dimensions=["门店"],
        ),
        ["门店"],
        overrides={},
    )
    assert not service.should_reject_llm_inferred_dimensions(
        "各门店营收",
        StructuredQueryRequest(source_question="各门店营收", metrics=["营收"]),
        ["门店"],
        overrides={},
    )


def test_arbitrate_name_list_matches_llm_first_thresholds() -> None:
    service = UnderstandingSemanticArbitrationService()

    assert service.arbitrate_name_list(
        current_values=[],
        llm_values=["营收"],
        question_text="营收",
        semantic_items=[],
        candidate_confidence=0.8,
    ) == (["营收"], "replace_empty")
    assert service.arbitrate_name_list(
        current_values=["订单数"],
        llm_values=["营收"],
        question_text="营收",
        semantic_items=[],
        candidate_confidence=0.8,
        slot_confidence=0.6,
    ) == (["订单数"], None)
    assert service.arbitrate_name_list(
        current_values=["订单数"],
        llm_values=["订单数", "营收"],
        question_text="订单数和营收",
        semantic_items=[],
        candidate_confidence=0.8,
        slot_confidence=0.66,
    ) == (["订单数", "营收"], "merge_extra")
    assert service.arbitrate_name_list(
        current_values=["订单数"],
        llm_values=["营收"],
        question_text="营收",
        semantic_items=[],
        candidate_confidence=0.8,
        slot_confidence=0.75,
    ) == (["营收"], "replace_llm_preferred")
