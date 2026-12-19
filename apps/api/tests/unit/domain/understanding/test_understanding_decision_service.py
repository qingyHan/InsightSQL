"""理解 decision 服务测试。

覆盖 slot arbitration 到 slot decision、单 metric 决策、native sidecar 和 consistency 诊断。"""

from __future__ import annotations

from enum import StrEnum

from app.domain.understanding.decision_service import UnderstandingDecisionService


class DemoEnum(StrEnum):
    VALUE = "value"


def test_understanding_decision_service_builds_slot_decisions_from_arbitration_trace() -> None:
    trace = UnderstandingDecisionService().build_trace(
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
        {"metrics": {"score": "0.92", "reasons": ["direct_match", DemoEnum.VALUE]}},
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


def test_understanding_decision_service_builds_one_metric_slot_decision() -> None:
    decision = UnderstandingDecisionService().build_slot_decision(
        slot="metrics",
        arbitration_view={
            "heuristic_value": ["营收"],
            "llm_raw_value": ["销售额"],
            "llm_normalized_value": ["营收"],
            "llm_materialized_value": ["营收"],
            "final_value": ["营收"],
            "decision_source": "heuristic",
            "resolution_code": "heuristic_confirmed",
        },
        confidence_view={"score": 0.94, "reasons": ["direct_match"]},
        slot_candidate_view={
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
        },
    )

    assert decision.slot == "metrics"
    assert decision.final_value == ["营收"]
    assert decision.confidence == 0.94
    assert decision.evidence[0].canonical_name == "营收"


def test_understanding_decision_service_builds_native_sidecar_and_consistency() -> None:
    service = UnderstandingDecisionService()
    native = service.build_native_sidecar(
        ("metrics",),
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
        {"metrics": {"score": 0.94, "reasons": ["direct_match"]}},
        {"metrics": {"heuristic_matches": []}},
    )
    canonical = {"by_slot": {"metrics": dict(native["metrics"])}}

    consistency = service.build_consistency_trace(native, canonical)

    assert native["metrics"]["final_value"] == ["营收"]
    assert consistency["metrics"] == {
        "consistent": True,
        "native_final_value": ["营收"],
        "canonical_final_value": ["营收"],
    }


def test_understanding_decision_service_tolerates_invalid_optional_payloads() -> None:
    trace = UnderstandingDecisionService().build_trace(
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
        {"time_range": {"score": "bad", "reasons": None}},
        slot_candidates={"time_range": {"heuristic_matches": "invalid"}},
    ).model_dump()

    decision = trace["by_slot"]["time_range"]
    assert decision["confidence"] is None
    assert decision["confidence_reasons"] == []
    assert decision["evidence"] == []
