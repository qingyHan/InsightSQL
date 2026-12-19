"""理解 trace 契约测试。

覆盖 slot payload 转换、可选 payload 容错和 slot decisions sidecar 输出。"""

from __future__ import annotations

from enum import StrEnum

from app.domain.understanding.contracts import build_understanding_decision_trace


class DemoEnum(StrEnum):
    VALUE = "value"


def test_build_understanding_decision_trace_converts_slot_payload() -> None:
    trace = build_understanding_decision_trace(
        {
            "metrics": {
                "heuristic_value": ["营收"],
                "llm_raw_value": ["销售额"],
                "llm_normalized_value": ["营收"],
                "llm_materialized_value": ["营收"],
                "final_value": ["营收"],
                "decision_source": "heuristic",
                "resolution_code": "heuristic_confirmed",
            }
        },
        {"metrics": {"score": 0.92, "reasons": ["direct_match", DemoEnum.VALUE]}},
        slot_candidates={
            "metrics": {
                "heuristic_matches": [
                    {
                        "slot_type": "metric",
                        "canonical_name": "营收",
                        "matched_term": "营收",
                        "match_source": "name",
                        "start_index": 0,
                        "end_index": 2,
                        "term_length": 2,
                    }
                ]
            }
        },
    ).model_dump()

    metrics = trace["by_slot"]["metrics"]
    assert metrics["slot"] == "metrics"
    assert metrics["final_value"] == ["营收"]
    assert metrics["decision_source"] == "heuristic"
    assert metrics["confidence"] == 0.92
    assert metrics["confidence_reasons"] == ["direct_match", "value"]
    assert metrics["candidates"] == [
        {"source": "heuristic", "value": ["营收"]},
        {"source": "llm_raw", "value": ["销售额"]},
        {"source": "llm_normalized", "value": ["营收"]},
        {"source": "llm_materialized", "value": ["营收"]},
    ]
    assert metrics["evidence"] == [
        {
            "source_type": "metric",
            "canonical_name": "营收",
            "matched_term": "营收",
            "match_source": "name",
            "start_index": 0,
            "end_index": 2,
            "term_length": 2,
        }
    ]


def test_build_understanding_decision_trace_tolerates_missing_optional_payloads() -> None:
    trace = build_understanding_decision_trace(
        {
            "time_range": {
                "heuristic_value": None,
                "llm_raw_value": {},
                "llm_normalized_value": {},
                "llm_materialized_value": {},
                "final_value": None,
                "decision_source": None,
                "resolution_code": None,
            }
        },
        {},
        slot_candidates={"time_range": {"heuristic_matches": "invalid"}},
    ).model_dump()

    decision = trace["by_slot"]["time_range"]
    assert decision["confidence"] is None
    assert decision["confidence_reasons"] == []
    assert decision["evidence"] == []


def test_understanding_trace_includes_slot_decisions_sidecar() -> None:
    from app.application.understanding.service import UnderstandingService
    from app.models.enums import IntentType
    from app.models.schemas import SemanticConfig, SemanticMetricDefinition

    service = UnderstandingService()
    semantic = SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales",
                display_name="营收",
            )
        ]
    )

    request, _summary, _questions, trace = __import__("asyncio").run(
        service.analyze(
            "营收是多少",
            semantic,
            {"tables": [{"name": "sales", "columns": [{"name": "net_sales"}]}]},
        )
    )

    assert request.intent_type == IntentType.OVERVIEW
    assert "slot_decisions" in trace
    arbitration_decisions = {
        item["slot"]: item for item in trace["llm_arbitration_decisions"]
    }
    assert arbitration_decisions["metrics"]["final_value"] == ["营收"]
    assert arbitration_decisions["metrics"]["action"] in {"retained", "updated"}
    assert trace["slot_decisions"]["by_slot"]["metrics"]["final_value"] == ["营收"]
    assert trace["native_slot_decisions"]["metrics"] == trace["slot_decisions"]["by_slot"]["metrics"]
    assert (
        trace["native_slot_decisions"]["dimensions"]
        == trace["slot_decisions"]["by_slot"]["dimensions"]
    )
    assert (
        trace["native_slot_decisions"]["time_range"]
        == trace["slot_decisions"]["by_slot"]["time_range"]
    )
    assert trace["native_slot_decisions"]["filters"] == trace["slot_decisions"]["by_slot"]["filters"]
    assert (
        trace["native_slot_decisions"]["metric_filters"]
        == trace["slot_decisions"]["by_slot"]["metric_filters"]
    )
    assert trace["slot_decision_consistency"]["metrics"] == {
        "consistent": True,
        "native_final_value": ["营收"],
        "canonical_final_value": ["营收"],
    }
    assert trace["slot_decision_consistency"]["dimensions"]["consistent"] is True
    assert trace["slot_decision_consistency"]["time_range"]["consistent"] is True
    assert trace["slot_decision_consistency"]["filters"]["consistent"] is True
    assert trace["slot_decision_consistency"]["metric_filters"]["consistent"] is True
