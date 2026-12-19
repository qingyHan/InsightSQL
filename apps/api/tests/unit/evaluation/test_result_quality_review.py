"""结果质量复核契约测试。

覆盖 runtime feedback 结果质量 observed / needs-review 的共享判定，避免 dashboard、
gap report 和训练导出各自复制不一致规则。
"""

from __future__ import annotations

from evaluation.feedback import result_quality_review

from app.models.constants import RESULT_QUALITY_WARNING_LABELS


def test_result_quality_warning_labels_are_human_readable() -> None:
    assert RESULT_QUALITY_WARNING_LABELS["insight_fallback_used"] == "洞察回退"
    assert "fallback" not in RESULT_QUALITY_WARNING_LABELS["insight_fallback_used"]


def test_result_quality_warning_codes_are_merged_deduplicated_and_sorted() -> None:
    row = {
        "trace": {
            "result_quality_summary": {
                "warning_codes": ["insight_evidence_ref_drift", "dataset_without_chart", ""]
            }
        },
        "ui_context": {
            "result_quality_warning_codes": [
                "dataset_without_chart",
                " insight_statement_without_evidence ",
                None,
            ]
        },
    }

    assert result_quality_review.result_quality_warning_codes(row) == [
        "dataset_without_chart",
        "insight_evidence_ref_drift",
        "insight_statement_without_evidence",
    ]


def test_result_quality_failed_trace_stages_returns_reviewable_trace_stage_list() -> None:
    row = {
        "trace": {
            "trace_events": [
                {"stage": "visualization", "status": "failed"},
                {"stage": "insight", "status": "blocked"},
                {"stage": "grounding", "status": "failed"},
                {"stage": "preflight", "status": "blocked"},
                {"stage": "execution_prepare", "status": "failed"},
                {"stage": "", "status": "failed"},
                {"stage": "execution", "status": "succeeded"},
                {"stage": "visualization", "status": "failed"},
                "not-a-trace-event",
            ]
        }
    }

    assert result_quality_review.result_quality_failed_trace_stages(row) == [
        "visualization",
        "insight",
        "semantic_grounding",
        "sql_safety",
        "sql_execution",
        "unknown",
        "visualization",
    ]


def test_result_quality_observed_treats_failed_trace_event_as_observed_and_reviewable() -> None:
    row = {
        "trace": {
            "trace_events": [
                {"stage": "visualization", "status": "failed"},
                {"stage": "execution", "status": "succeeded"},
            ]
        }
    }

    assert result_quality_review.result_quality_observed(row) is True
    assert result_quality_review.result_quality_needs_review(row) is True


def test_result_quality_valid_review_action_clears_needs_review_but_stays_observed() -> None:
    row = {
        "trace": {
            "result_quality_summary": {
                "observed": True,
                "needs_review": True,
                "warning_codes": ["insight_fallback_used"],
            }
        },
        "ui_context": {
            "result_quality_review_action": {
                "key": "result_quality_review",
                "target": "runtime_feedback_smoke",
            }
        },
    }

    assert result_quality_review.result_quality_observed(row) is True
    assert result_quality_review.result_quality_needs_review(row) is False


def test_result_quality_unknown_review_action_does_not_clear_needs_review() -> None:
    row = {
        "trace": {
            "result_quality_summary": {
                "observed": True,
                "needs_review": True,
                "warning_codes": ["insight_fallback_used"],
            }
        },
        "ui_context": {"result_quality_review_action": {"key": "unknown_action"}},
    }

    assert result_quality_review.result_quality_needs_review(row) is True


def test_result_quality_observed_ignores_unrelated_feedback_rows() -> None:
    row = {
        "trace": {
            "trace_events": [
                {"stage": "execution", "status": "succeeded"},
            ]
        },
        "ui_context": {},
    }

    assert result_quality_review.result_quality_observed(row) is False
    assert result_quality_review.result_quality_needs_review(row) is False
