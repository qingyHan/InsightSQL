"""结果验证归因测试。

覆盖 SQL result match 明细、执行结果和语义上下文归一为可聚合 taxonomy。
"""

from evaluation.metrics.result_validation import (
    summarize_result_validation_cases,
    summarize_result_validation_context,
)


def test_summarize_result_validation_context_classifies_semantic_mismatch() -> None:
    summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={
            "required": True,
            "evaluated": True,
            "source": "expected_result",
            "reason": "row_mismatch",
        },
        execution_result={"status": "success", "warnings": []},
        grounded_context={"semantic_warnings": ["指标 营收 缺少默认时间口径"]},
    )

    assert summary["observed"] is True
    assert summary["status"] == "failed"
    assert summary["reason"] == "semantic_mismatch"
    assert summary["source"] == "expected_result"
    assert summary["semantic_mismatch"] is True
    assert summary["semantic_warning_count"] == 1
    assert summary["reference_required"] is True
    assert summary["evaluated"] is True


def test_summarize_result_validation_context_consumes_top_level_semantic_context() -> None:
    summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={
            "required": True,
            "evaluated": True,
            "source": "expected_result",
            "reason": "row_mismatch",
        },
        execution_result={"status": "success"},
        grounded_context={},
        semantic_context={
            "schema_warnings": ["orders.legacy_region missing"],
            "matched_metrics": [{"name": "营收"}],
        },
    )

    assert summary["status"] == "failed"
    assert summary["reason"] == "semantic_mismatch"
    assert summary["semantic_mismatch"] is True
    assert summary["semantic_warning_count"] == 1


def test_summarize_result_validation_context_deduplicates_semantic_context_warnings() -> None:
    summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={
            "required": True,
            "evaluated": True,
            "source": "expected_result",
            "reason": "row_mismatch",
        },
        execution_result={"status": "success"},
        grounded_context={
            "semantic_context": {
                "schema_warnings": ["orders.legacy_region missing"],
            }
        },
        semantic_context={
            "schema_warnings": ["orders.legacy_region missing"],
        },
    )

    assert summary["semantic_mismatch"] is True
    assert summary["semantic_warning_count"] == 1


def test_summarize_result_validation_context_classifies_empty_result_and_missing_reference() -> None:
    empty_summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={"required": True, "evaluated": False, "reason": "observed_dataset_missing"},
        execution_result={"status": "success", "error_type": "EMPTY_RESULT", "datasets": []},
        grounded_context={},
    )
    no_reference_summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={"required": False, "evaluated": False, "reason": "no_reference"},
        execution_result={"status": "success"},
        grounded_context={},
    )

    assert empty_summary["status"] == "failed"
    assert empty_summary["reason"] == "empty_result"
    assert empty_summary["empty_result"] is True
    assert no_reference_summary["status"] == "not_required"
    assert no_reference_summary["reason"] == "no_reference"


def test_summarize_result_validation_context_classifies_empty_observed_rows() -> None:
    summary = summarize_result_validation_context(
        sql_result_match=False,
        sql_result_detail={
            "required": True,
            "evaluated": True,
            "source": "expected_result",
            "reason": "row_count_mismatch",
            "observed": 0,
            "expected": 3,
        },
        execution_result={
            "status": "success",
            "datasets": [
                {
                    "step_id": "main",
                    "columns": ["门店", "营收"],
                    "rows": [],
                    "row_count": 0,
                }
            ],
        },
        grounded_context={},
    )

    assert summary["status"] == "failed"
    assert summary["reason"] == "empty_result"
    assert summary["source"] == "expected_result"
    assert summary["empty_result"] is True


def test_summarize_result_validation_cases_merges_suite_counts() -> None:
    summary = summarize_result_validation_cases(
        [
            {
                "result_validation_observed": True,
                "result_validation_status": "passed",
                "result_validation_reason": "matched",
                "result_validation_source": "reference_sql",
                "result_validation_semantic_mismatch": False,
                "result_validation_empty_result": False,
            },
            {
                "result_validation_observed": True,
                "result_validation_status": "failed",
                "result_validation_reason": "semantic_mismatch",
                "result_validation_source": "expected_result",
                "result_validation_semantic_mismatch": True,
                "result_validation_empty_result": False,
            },
            {
                "result_validation_observed": True,
                "result_validation_status": "failed",
                "result_validation_reason": "empty_result",
                "result_validation_source": "execution",
                "result_validation_semantic_mismatch": False,
                "result_validation_empty_result": True,
            },
            {
                "result_validation_observed": False,
            },
        ]
    )

    assert summary["result_validation_observed_case_count"] == 3
    assert summary["result_validation_observed_case_rate"] == 0.75
    assert summary["result_validation_passed_case_count"] == 1
    assert summary["result_validation_failed_case_count"] == 2
    assert summary["result_validation_failed_case_rate"] == 0.5
    assert summary["result_validation_semantic_mismatch_case_count"] == 1
    assert summary["result_validation_semantic_mismatch_case_rate"] == 0.25
    assert summary["result_validation_empty_result_case_count"] == 1
    assert summary["result_validation_empty_result_case_rate"] == 0.25
    assert summary["result_validation_status_counts"] == {"failed": 2, "passed": 1}
    assert summary["result_validation_reason_counts"] == {
        "empty_result": 1,
        "matched": 1,
        "semantic_mismatch": 1,
    }
    assert summary["result_validation_source_counts"] == {
        "expected_result": 1,
        "execution": 1,
        "reference_sql": 1,
    }
