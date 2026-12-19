"""理解基础领域服务测试。

覆盖置信度惩罚、反馈信号重排、候选 rerank 和高优先级 intent 说明。"""

from __future__ import annotations

from app.domain.understanding.confidence_service import UnderstandingConfidenceService
from app.domain.understanding.feedback_signal_service import UnderstandingFeedbackSignalService
from app.domain.understanding.intent_detection_policy import UnderstandingIntentDetectionPolicy
from app.models.enums import IntentType
from app.models.schemas import ClarificationQuestion, StructuredQueryRequest


def test_understanding_confidence_penalizes_uncertainty_and_feedback() -> None:
    service = UnderstandingConfidenceService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["营收"],
        dimensions=[],
        business_object="sales_orders",
    )

    breakdown = service.build_confidence_breakdown(
        request,
        has_parent_request=False,
        llm_candidate_applied=True,
        clarification_count=1,
        feedback_penalty=0.08,
        slot_arbitration={"metrics": {"resolution_code": "clarification_pending"}},
        uncertainty_reasons=[
            {
                "slot": "metrics",
                "reason_code": "heuristic_llm_conflict",
            }
        ],
        grounding_issues=[{"slot": "business_object"}],
        active_feedback_signal_count=2,
    )

    components = breakdown["components"]
    assert components["clarification_penalty"] > 0
    assert components["uncertainty_conflict_count"] == 1
    assert components["grounding_issue_count"] == 1
    assert 0.1 <= breakdown["final_confidence"] <= 0.99


def test_feedback_signals_reorder_clarifications_and_record_effects() -> None:
    service = UnderstandingFeedbackSignalService()
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=[], dimensions=[])
    questions = [
        ClarificationQuestion(key="dimension", question="维度？", options=[]),
        ClarificationQuestion(key="metric", question="指标？", options=[]),
    ]

    effects = service.apply_feedback_signals(
        request,
        questions,
        {
            "signals": [
                {
                    "active": True,
                    "signal_type": "default_metric_fallback_negative",
                    "match_rate": 0.9,
                }
            ]
        },
    )

    assert questions[0].key == "metric"
    assert effects == [
        {
            "signal_type": "default_metric_fallback_negative",
            "effect_type": "clarification_priority",
            "target": "metric",
        }
    ]
    assert "默认记录数指标经常被否定" in request.assumptions[-1]


def test_feedback_candidate_rerank_does_not_reuse_previous_slot_for_unknown_signal() -> None:
    service = UnderstandingFeedbackSignalService()
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["记录数"],
        dimensions=[],
        business_object="sales_items",
    )

    reranked_request, effects = service.apply_feedback_candidate_rerank(
        {"business_object": "sales_orders", "metrics": ["营收"]},
        llm_request,
        {
            "signals": [
                {"active": True, "signal_type": "semantic_object_mismatch"},
                {
                    "active": True,
                    "signal_type": "clarification_slot_frequency",
                    "slot": "unknown_slot",
                    "match_rate": 0.9,
                },
            ]
        },
        slot_confidence={"business_object": {"score": 0.2}},
    )

    assert reranked_request.business_object == "sales_orders"
    assert [item["target"] for item in effects] == ["business_object"]


def test_intent_detection_policy_explains_high_priority_intent_rules() -> None:
    policy = UnderstandingIntentDetectionPolicy()

    intent, trace = policy.detect_with_trace("上个月营收和上上个月比变化了多少？")
    assert intent == IntentType.COMPARISON
    assert trace[0]["reason_code"] == "comparison_basis_with_direction"

    intent, trace = policy.detect_with_trace("营收低于平均的门店")
    assert intent == IntentType.ANOMALY
    assert trace[0]["reason_code"] == "average_threshold_filter"

    intent, trace = policy.detect_with_trace("各门店各品类的营收和库存量对比")
    assert intent == IntentType.OVERVIEW
    assert trace[0]["reason_code"] == "contrast_without_baseline"
