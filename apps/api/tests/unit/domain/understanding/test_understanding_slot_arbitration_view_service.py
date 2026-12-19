"""理解 slot 仲裁视图服务测试。

覆盖 LLM selected view、人工时间覆盖、冲突选项和待澄清标记。"""

from app.domain.understanding.slot_arbitration_view_service import (
    UnderstandingSlotArbitrationViewService,
)
from app.models.enums import IntentType
from app.models.schemas import ClarificationQuestion, StructuredQueryRequest


def test_slot_arbitration_view_service_builds_llm_selected_view() -> None:
    service = UnderstandingSlotArbitrationViewService()
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["毛利"],
        dimensions=["门店"],
    )
    final_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["毛利"],
        dimensions=["门店"],
    )

    views = service.build_views(
        {"metrics": ["营收"], "dimensions": ["门店"], "intent_type": IntentType.OVERVIEW},
        llm_request,
        final_request,
        {"metrics": ["毛利"], "dimensions": ["门店"], "intent_type": "overview"},
        {"metrics": ["毛利"], "dimensions": ["门店"], "intent_type": "overview"},
        {},
        [],
    )

    assert views["metrics"]["heuristic_value"] == ["营收"]
    assert views["metrics"]["llm_materialized_value"] == ["毛利"]
    assert views["metrics"]["final_value"] == ["毛利"]
    assert views["metrics"]["decision_source"] == "llm_candidate"
    assert views["metrics"]["resolution_code"] == "llm_selected"


def test_slot_arbitration_view_service_marks_manual_time_override() -> None:
    service = UnderstandingSlotArbitrationViewService()

    source = service.slot_decision_source(
        "time_range",
        {"start": "2026-01-01", "end": "2026-02-01"},
        {"start": "2026-03-01", "end": "2026-04-01"},
        None,
        {"time_range_start": "2026-03-01", "time_range_end": "2026-04-01"},
        set(),
    )

    assert source == "manual_override"


def test_slot_arbitration_view_service_builds_conflict_options() -> None:
    service = UnderstandingSlotArbitrationViewService()

    options = service.slot_view_conflict_options(
        {
            "heuristic_value": ["营收", "订单数"],
            "final_value": ["毛利", "营收"],
            "llm_materialized_value": ["毛利", "营收"],
            "resolution_code": "llm_selected",
        }
    )

    assert options == ["毛利", "营收", "订单数"]


def test_slot_arbitration_view_service_marks_clarification_pending() -> None:
    service = UnderstandingSlotArbitrationViewService()
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW)

    views = service.build_views(
        {},
        None,
        request,
        {},
        {},
        {},
        [ClarificationQuestion(key="metric", question="请选择指标", options=["营收"])],
    )

    assert views["metrics"]["needs_clarification"] is True
    assert views["metrics"]["decision_source"] == "clarification_required"
    assert views["metrics"]["resolution_code"] == "clarification_pending"
