"""SQL IR preview evaluator 测试。

覆盖 step diff、skip reason 和 suite coverage 汇总。"""

from evaluation.metrics.sql_ir_preview import (
    summarize_sql_ir_preview_cases,
    summarize_sql_ir_preview_steps,
)


def test_summarize_sql_ir_preview_steps_reports_diff_and_skip_reason() -> None:
    summary = summarize_sql_ir_preview_steps(
        {
            "steps": [
                {
                    "sql": "SELECT store_name, SUM(order_amount) FROM sales_orders GROUP BY store_name",
                    "derived_spec": {
                        "sql_ir_preview": {
                            "status": "available",
                            "mode": "single_table_aggregate_preview",
                            "sql": "SELECT store_name FROM sales_orders",
                        }
                    },
                },
                {
                    "sql": "SELECT 1",
                    "derived_spec": {
                        "sql_ir_preview": {
                            "status": "skipped",
                            "mode": "single_table_aggregate_preview",
                            "reason": "multi-table query",
                        }
                    },
                },
            ]
        }
    )

    assert summary["observed"] is True
    assert summary["status"] == "mixed"
    assert summary["available_step_count"] == 1
    assert summary["skipped_step_count"] == 1
    assert summary["diff_step_count"] == 1
    assert summary["diff_clause_counts"]["select"] == 1
    assert summary["reason_samples"] == ["multi-table query"]


def test_summarize_sql_ir_preview_cases_reports_suite_coverage() -> None:
    summary = summarize_sql_ir_preview_cases(
        [
            {
                "sql_ir_preview_observed": True,
                "sql_ir_preview_available": True,
                "sql_ir_preview_status": "available",
                "sql_ir_preview_diff_step_count": 1,
                "sql_ir_preview_diff_clause_counts": {"select": 1},
            },
            {
                "sql_ir_preview_observed": True,
                "sql_ir_preview_available": False,
                "sql_ir_preview_status": "skipped",
                "sql_ir_preview_diff_step_count": 0,
            },
        ]
    )

    assert summary["sql_ir_preview_observed_case_count"] == 2
    assert summary["sql_ir_preview_available_case_rate"] == 0.5
    assert summary["sql_ir_preview_skipped_case_rate"] == 0.5
    assert summary["sql_ir_preview_diff_case_rate"] == 0.5
    assert summary["sql_ir_preview_diff_clause_counts"] == {"select": 1}
