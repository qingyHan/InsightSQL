"""失败归因分类测试。

覆盖 evaluation 的 failure_root_cause 与 first_blocking_stage 分桶。
不覆盖真实查询会话、SQL 执行或报告渲染。
"""

from __future__ import annotations

from evaluation.metrics.failure_taxonomy import (
    classify_failure_root_cause,
    first_blocking_stage,
)

from app.query_runtime import failure_attribution


def _passing_case() -> dict[str, object]:
    return {
        "end_to_end_matched": True,
        "understanding_success": True,
        "planning_success": True,
        "compilation_success": True,
        "repair_attempted": False,
        "repair_success": True,
        "execution_evaluated": True,
        "execution_success": True,
        "sql_result_evaluated": True,
        "sql_result_matched": True,
    }


def _healthy_failed_case() -> dict[str, object]:
    return {
        "end_to_end_matched": False,
        "understanding_success": True,
        "planning_success": True,
        "compilation_success": True,
        "repair_attempted": False,
        "repair_success": True,
        "execution_evaluated": False,
        "execution_success": False,
        "sql_result_evaluated": False,
        "sql_result_matched": False,
        "intent_matched": True,
        "metrics_matched": True,
        "dimensions_matched": True,
        "strategy_matched": True,
        "clarification_matched": True,
        "initial_status": "completed",
    }


def test_normalize_failure_stage_distribution_merges_legacy_stage_aliases() -> None:
    assert failure_attribution.normalize_failure_stage_distribution(
        {
            "execution": 2,
            "sql_execution": 1,
            "approval": 1,
            "visualization": 1,
            "unknown": 1,
            "empty": 0,
        }
    ) == {
        "sql_execution": 3,
        "sql_safety": 1,
        "unknown": 1,
        "visualization": 1,
    }


def test_pass_case_keeps_existing_pass_bucket() -> None:
    case_report = _passing_case()

    assert classify_failure_root_cause(case_report, {}) == "PASS"
    assert first_blocking_stage(case_report) == "pass"


def test_existing_stage_ordering_stays_understanding_planning_compilation_first() -> None:
    understanding = {**_healthy_failed_case(), "understanding_success": False}
    planning = {**_healthy_failed_case(), "planning_success": False}
    compilation = {**_healthy_failed_case(), "compilation_success": False}

    assert classify_failure_root_cause(understanding, {}) == "U-understanding"
    assert first_blocking_stage(understanding) == "understanding"
    assert classify_failure_root_cause(planning, {}) == "P-planning"
    assert first_blocking_stage(planning) == "planning"
    assert classify_failure_root_cause(compilation, {}) == "C-compilation"
    assert first_blocking_stage(compilation) == "compilation"


def test_grounding_trace_failure_maps_to_grounding_bucket() -> None:
    case_report = _healthy_failed_case()
    session = {
        "trace_events": [
            {
                "stage": "grounding",
                "status": "failed",
                "risk_flags": [{"code": "schema_drift"}],
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "U-grounding"
    assert first_blocking_stage({**case_report, "failure_root_cause": "U-grounding"}) == (
        "grounding"
    )


def test_safety_block_maps_to_safety_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "safety_decisions": [
            {
                "decision": "block",
                "policy": "sensitive_field",
                "risk_level": "high",
            }
        ],
        "execution_result": {
            "status": "failed",
            "error_type": "UNREASONABLE_RESULT",
            "safety_decisions": [
                {
                    "decision": "block",
                    "policy": "sensitive_field",
                    "risk_level": "high",
                }
            ],
        },
    }

    assert classify_failure_root_cause(case_report, session) == "S-safety"
    assert first_blocking_stage({**case_report, "failure_root_cause": "S-safety"}) == "safety"


def test_contract_drift_maps_to_contract_bucket_before_generic_execution() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "execution_result": {
            "status": "failed",
            "error_type": "DEPENDENCY_CONTRACT_DRIFT",
            "message": "compiled dependency contract drift",
        }
    }

    assert classify_failure_root_cause(case_report, session) == "C-contract-drift"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "C-contract-drift"}
    ) == "compilation"


def test_sql_generation_trace_failure_maps_to_compilation_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
    }
    session = {
        "trace_events": [
            {
                "stage": "sql_generation",
                "status": "failed",
                "message": "SQL draft failed before execution",
                "risk_flags": [{"code": "compiler_unavailable"}],
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "C-sql-generation"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "C-sql-generation"}
    ) == "compilation"


def test_visualization_trace_failure_maps_to_visualization_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "result_quality_observed": True,
        "visualization_quality_observed": True,
        "visualization_coverage_status": "needs_review",
    }
    session = {
        "trace_events": [
            {
                "stage": "visualization",
                "status": "failed",
                "message": "chart binding drift",
                "risk_flags": [{"code": "chart_binding_field_drift"}],
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "V-visualization"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "V-visualization"}
    ) == "visualization"


def test_insight_trace_block_maps_to_insight_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "result_quality_observed": True,
        "insight_quality_observed": True,
        "insight_coverage_status": "needs_review",
    }
    session = {
        "trace_events": [
            {
                "stage": "insight",
                "status": "blocked",
                "message": "insight evidence drift",
                "risk_flags": [{"code": "insight_evidence_ref_drift"}],
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "I-insight"
    assert first_blocking_stage({**case_report, "failure_root_cause": "I-insight"}) == (
        "insight"
    )


def test_generic_execution_failure_maps_to_execution_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "execution_result": {
            "status": "failed",
            "error_type": "SYNTAX_ERROR",
            "message": "near SELECT syntax error",
        }
    }

    assert classify_failure_root_cause(case_report, session) == "X-execution"
    assert first_blocking_stage({**case_report, "failure_root_cause": "X-execution"}) == (
        "execution"
    )


def test_repair_failure_uses_repair_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "repair_attempted": True,
        "repair_success": False,
    }
    session = {
        "repair_attempts": [
            {
                "status": "failed",
                "repair_taxonomy": {
                    "failure": {"family": "schema_reference"},
                    "repair": {"categories": ["missing_column"], "layer": "semantic_fix"},
                },
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "R-repair"
    assert first_blocking_stage(case_report) == "repair"


def test_result_mismatch_with_semantic_warning_maps_to_semantic_mismatch() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
    }
    session = {
        "semantic_context": {
            "schema_warnings": ["orders.legacy_region missing"],
            "matched_metrics": [{"name": "营收"}],
        }
    }

    assert classify_failure_root_cause(case_report, session) == "M-semantic-mismatch"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "M-semantic-mismatch"}
    ) == "semantic_mismatch"


def test_result_validation_semantic_mismatch_maps_to_semantic_mismatch_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
        "result_validation_semantic_mismatch": True,
    }

    assert classify_failure_root_cause(case_report, {}) == "M-semantic-mismatch"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "M-semantic-mismatch"}
    ) == "semantic_mismatch"


def test_result_mismatch_without_semantic_evidence_maps_to_result_mismatch() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
    }

    assert classify_failure_root_cause(case_report, {}) == "E-result-mismatch"
    assert first_blocking_stage(
        {**case_report, "failure_root_cause": "E-result-mismatch"}
    ) == "result_validation"
