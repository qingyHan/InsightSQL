"""SQL 生成来源评测测试。

覆盖逐步骤 provenance 归一化和 suite 级覆盖率汇总。
"""

from evaluation.metrics.sql_generation_provenance import (
    summarize_sql_generation_provenance_cases,
    summarize_sql_generation_provenance_steps,
)


def test_summarize_sql_generation_provenance_steps_normalizes_current_and_legacy_payloads() -> None:
    summary = summarize_sql_generation_provenance_steps(
        {
            "steps": [
                {
                    "step_id": "logical",
                    "execution_mode": "sql",
                    "derived_spec": {
                        "generation_provenance": {
                            "source": "logical_plan_compiler",
                            "owner": "SQLLogicalPlanDraftCompiler",
                            "compiler_mode": "logical_plan",
                            "dialect": "sqlite",
                            "fallback": False,
                        }
                    },
                },
                {
                    "step_id": "template",
                    "execution_mode": "sql",
                    "derived_spec": {"source": "template_generation"},
                },
                {
                    "step_id": "derived",
                    "execution_mode": "derived",
                    "derived_spec": {"operation": "share_of_total"},
                },
                {
                    "step_id": "missing",
                    "execution_mode": "sql",
                    "derived_spec": {},
                },
            ]
        }
    )

    assert summary["observed"] is True
    assert summary["step_count"] == 4
    assert summary["observed_step_count"] == 3
    assert summary["missing_step_count"] == 1
    assert summary["observed_step_rate"] == 0.75
    assert summary["dialect_observed_step_count"] == 1
    assert summary["dialect_missing_step_count"] == 2
    assert summary["dialect_observed_step_rate"] == 0.3333
    assert summary["missing_step_ids"] == ["missing"]
    assert summary["source_counts"] == {
        "derived_step": 1,
        "logical_plan_compiler": 1,
        "template_generation": 1,
    }
    assert summary["owner_counts"] == {
        "SQLDerivedStepBuilder": 1,
        "SQLLogicalPlanDraftCompiler": 1,
        "SQLTemplateDraftCompiler": 1,
    }
    assert summary["compiler_mode_counts"] == {
        "logical_plan": 1,
        "share_of_total": 1,
        "template_generation": 1,
    }
    assert summary["dialect_counts"] == {"sqlite": 1}
    assert summary["fallback_step_count"] == 1
    assert summary["fallback_sources"] == ["template_generation"]


def test_summarize_sql_generation_provenance_cases_reports_suite_coverage() -> None:
    summary = summarize_sql_generation_provenance_cases(
        [
            {
                "sql_generation_provenance_observed": True,
                "sql_generation_provenance_step_count": 2,
                "sql_generation_provenance_observed_step_count": 2,
                "sql_generation_provenance_missing_step_count": 0,
                "sql_generation_dialect_observed_step_count": 1,
                "sql_generation_dialect_missing_step_count": 1,
                "sql_generation_provenance_fallback_step_count": 1,
                "sql_generation_source_counts": {"template_generation": 1},
                "sql_generation_owner_counts": {"SQLTemplateDraftCompiler": 1},
                "sql_generation_compiler_mode_counts": {"template_generation": 1},
                "sql_generation_dialect_counts": {"sqlite": 1},
            },
            {
                "sql_generation_provenance_observed": False,
                "sql_generation_provenance_step_count": 1,
                "sql_generation_provenance_observed_step_count": 0,
                "sql_generation_provenance_missing_step_count": 1,
                "sql_generation_dialect_observed_step_count": 0,
                "sql_generation_dialect_missing_step_count": 0,
                "sql_generation_provenance_fallback_step_count": 0,
            },
        ]
    )

    assert summary["sql_generation_provenance_observed_case_count"] == 1
    assert summary["sql_generation_provenance_observed_case_rate"] == 0.5
    assert summary["sql_generation_provenance_step_count"] == 3
    assert summary["sql_generation_provenance_observed_step_count"] == 2
    assert summary["sql_generation_provenance_missing_step_count"] == 1
    assert summary["sql_generation_provenance_observed_step_rate"] == 0.6667
    assert summary["sql_generation_dialect_observed_step_count"] == 1
    assert summary["sql_generation_dialect_missing_step_count"] == 1
    assert summary["sql_generation_dialect_observed_step_rate"] == 0.5
    assert summary["sql_generation_provenance_fallback_step_count"] == 1
    assert summary["sql_generation_source_counts"] == {"template_generation": 1}
    assert summary["sql_generation_owner_counts"] == {"SQLTemplateDraftCompiler": 1}
    assert summary["sql_generation_compiler_mode_counts"] == {"template_generation": 1}
    assert summary["sql_generation_dialect_counts"] == {"sqlite": 1}
