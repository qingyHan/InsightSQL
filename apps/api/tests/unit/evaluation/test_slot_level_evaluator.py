"""Slot-level evaluator 测试。

覆盖 slot match、list-shaped slot decisions、嵌套 filter、decision observability 和 rejection trace 汇总。"""

from __future__ import annotations

from evaluation.metrics.slot_level import (
    SlotLevelEvaluator,
    summarize_arbitration_rejection_cases,
    summarize_arbitration_rejection_trace,
    summarize_native_slot_decision_consistency_cases,
    summarize_native_slot_decision_consistency_trace,
    summarize_slot_decision_cases,
    summarize_slot_level_cases,
)


def test_slot_level_evaluator_builds_match_summary_with_filters() -> None:
    evaluator = SlotLevelEvaluator({"店铺": "门店", "销售额": "营收"})

    summary = evaluator.build_match_summary(
        expected_metrics=["营收"],
        expected_dimensions=["门店"],
        observed_metrics=["销售额"],
        observed_dimensions=["店铺"],
        expected_time_range={"start": "2026-03-01", "end": "2026-04-01"},
        observed_time_range={"start": "2026-03-01", "end": "2026-04-01"},
        expected_filters=[
            {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
        ],
        observed_filters=[
            {"dimension_name": "店铺", "operator": "==", "value": "朝阳店"}
        ],
        expected_metric_filters=[
            {"metric_name": "营收", "operator": "<", "value": "previous_period"}
        ],
        observed_metric_filters=[
            {"metric_name": "销售额", "operator": "<", "value": "previous_period"}
        ],
        understanding_trace={},
    )

    assert summary["matched_slot_count"] == 5
    assert summary["match_rate"] == 1.0
    assert summary["slots"]["filters"]["observed_request"] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]
    assert summary["slots"]["metric_filters"]["matched"] is True


def test_slot_level_evaluator_reads_list_shaped_slot_decisions() -> None:
    trace = {
        "slot_decisions": {
            "slots": [
                {
                    "slot": "metrics",
                    "final_value": ["营收"],
                    "confidence": 0.91,
                    "evidence": [{"matched_term": "营收"}],
                }
            ]
        }
    }

    by_slot = SlotLevelEvaluator.slot_decisions_by_slot(trace)

    assert by_slot["metrics"]["confidence"] == 0.91


def test_slot_level_evaluator_normalizes_nested_filter_values() -> None:
    evaluator = SlotLevelEvaluator({"华东大区": "华东"})

    normalized = evaluator.normalize_filter_conditions_for_compare(
        [
            {
                "dimension_name": "区域",
                "operator": "IN",
                "value": ["华东大区", "华北"],
            }
        ],
        name_key="dimension_name",
    )

    assert normalized == [
        {"dimension_name": "区域", "operator": "IN", "value": ["华东", "华北"]}
    ]


def test_summarize_slot_level_cases_aggregates_slot_rates() -> None:
    summary = summarize_slot_level_cases(
        [
            {
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 3,
                "slot_level_matched_slot_count": 2,
                "slot_level_mismatched_slots": ["time_range"],
                "slot_level_details": {
                    "metrics": {"matched": True},
                    "dimensions": {"matched": True},
                    "time_range": {"matched": False},
                },
            },
            {
                "slot_level_observed": False,
                "slot_level_evaluated_slot_count": 2,
                "slot_level_matched_slot_count": 1,
                "slot_level_mismatched_slots": ["metric_filters"],
                "slot_level_details": {
                    "filters": {"matched": True},
                    "metric_filters": {"matched": False},
                },
            },
        ]
    )

    assert summary["slot_level_observed_case_count"] == 1
    assert summary["slot_level_observed_case_rate"] == 0.5
    assert summary["slot_level_match_rate"] == 0.6
    assert summary["slot_level_mismatch_counts"] == {
        "time_range": 1,
        "metric_filters": 1,
    }
    assert summary["metrics_slot_match_rate"] == 1.0
    assert summary["time_range_slot_match_rate"] == 0.0
    assert summary["filters_slot_match_rate"] == 1.0
    assert summary["metric_filters_slot_match_rate"] == 0.0


def test_summarize_slot_decision_cases_aggregates_observability() -> None:
    summary = summarize_slot_decision_cases(
        [
            {
                "slot_decision_observed": True,
                "slot_decision_slot_count": 3,
                "slot_decision_evidence_count": 4,
                "slot_decision_low_confidence_slot_count": 1,
                "slot_decision_source_counts": {"heuristic": 2, "llm_candidate": 1},
            },
            {
                "slot_decision_observed": False,
                "slot_decision_slot_count": 1,
                "slot_decision_evidence_count": 0,
                "slot_decision_low_confidence_slot_count": 0,
                "slot_decision_source_counts": {"heuristic": 1},
            },
        ]
    )

    assert summary["slot_decision_observed_case_count"] == 1
    assert summary["slot_decision_observed_case_rate"] == 0.5
    assert summary["avg_slot_decision_slot_count"] == 2.0
    assert summary["avg_slot_decision_evidence_count"] == 2.0
    assert summary["slot_decision_low_confidence_case_count"] == 1
    assert summary["slot_decision_low_confidence_case_rate"] == 0.5
    assert summary["slot_decision_low_confidence_slot_count"] == 1
    assert summary["slot_decision_source_counts"] == {"heuristic": 3, "llm_candidate": 1}


def test_summarize_native_slot_decision_consistency_trace() -> None:
    summary = summarize_native_slot_decision_consistency_trace(
        {
            "slot_decision_consistency": {
                "metrics": {
                    "consistent": True,
                    "native_final_value": ["营收"],
                    "canonical_final_value": ["营收"],
                },
                "dimensions": {
                    "consistent": False,
                    "native_final_value": ["门店"],
                    "canonical_final_value": ["区域"],
                },
            }
        }
    )

    assert summary["observed"] is True
    assert summary["checked_slot_count"] == 2
    assert summary["consistent_slot_count"] == 1
    assert summary["consistency_rate"] == 0.5
    assert summary["inconsistent_slots"] == [
        {"slot": "dimensions", "native_final_value": ["门店"], "canonical_final_value": ["区域"]}
    ]


def test_summarize_native_slot_decision_consistency_cases() -> None:
    summary = summarize_native_slot_decision_consistency_cases(
        [
            {
                "native_slot_decision_consistency_observed": True,
                "native_slot_decision_checked_slot_count": 2,
                "native_slot_decision_consistent_slot_count": 2,
                "native_slot_decision_inconsistent_slot_count": 0,
                "native_slot_decision_inconsistent_slots": [],
            },
            {
                "native_slot_decision_consistency_observed": True,
                "native_slot_decision_checked_slot_count": 2,
                "native_slot_decision_consistent_slot_count": 1,
                "native_slot_decision_inconsistent_slot_count": 1,
                "native_slot_decision_inconsistent_slots": [{"slot": "dimensions"}],
            },
        ]
    )

    assert summary["native_slot_decision_observed_case_count"] == 2
    assert summary["native_slot_decision_observed_case_rate"] == 1.0
    assert summary["native_slot_decision_checked_slot_count"] == 4
    assert summary["native_slot_decision_consistent_slot_count"] == 3
    assert summary["native_slot_decision_consistency_rate"] == 0.75
    assert summary["native_slot_decision_inconsistent_case_count"] == 1
    assert summary["native_slot_decision_inconsistent_case_rate"] == 0.5
    assert summary["native_slot_decision_inconsistent_slot_count"] == 1
    assert summary["native_slot_decision_inconsistent_slot_counts"] == {"dimensions": 1}


def test_summarize_arbitration_rejection_trace_and_cases() -> None:
    trace_summary = summarize_arbitration_rejection_trace(
        {
            "llm_arbitration_contract": {
                "rejection_events": [
                    {
                        "slot": "result_limit",
                        "reason": "implicit_global_top_one",
                        "message": "ignored",
                    },
                    {"slot": "metric_filters", "reason": "missing_metric_filter_evidence"},
                    {"slot": 123, "reason": "bad"},
                ]
            }
        }
    )

    assert trace_summary["observed"] is True
    assert trace_summary["event_count"] == 2
    assert trace_summary["reason_counts"] == {
        "implicit_global_top_one": 1,
        "missing_metric_filter_evidence": 1,
    }
    assert trace_summary["slot_counts"] == {"result_limit": 1, "metric_filters": 1}

    case_summary = summarize_arbitration_rejection_cases(
        [
            {
                "arbitration_rejection_observed": True,
                "arbitration_rejection_event_count": 2,
                "arbitration_rejection_reason_counts": trace_summary["reason_counts"],
                "arbitration_rejection_slot_counts": trace_summary["slot_counts"],
            },
            {
                "arbitration_rejection_observed": False,
                "arbitration_rejection_event_count": 0,
                "arbitration_rejection_reason_counts": {},
                "arbitration_rejection_slot_counts": {},
            },
        ]
    )

    assert case_summary["arbitration_rejection_observed_case_count"] == 1
    assert case_summary["arbitration_rejection_observed_case_rate"] == 0.5
    assert case_summary["arbitration_rejection_event_count"] == 2
    assert case_summary["arbitration_rejection_reason_counts"] == trace_summary["reason_counts"]
    assert case_summary["arbitration_rejection_slot_counts"] == trace_summary["slot_counts"]
