"""评测 case report 组装测试。

覆盖单 case 报告对已计算指标的字段透传契约，验证失败定位产物能携带可信观测证据分布。
"""

from typing import Any

from evaluation.metrics.case_outcome import EvaluationCaseOutcome
from evaluation.metrics.contract_gates import ContractGateEvaluation
from evaluation.reporting.case_report import (
    EvaluationCaseReportAssembler,
    EvaluationCaseReportInput,
)
from evaluation.reporting.run_summary import EvaluationRunSummaryBuilder


def test_case_report_exposes_trusted_observability_evidence_distributions() -> None:
    report = EvaluationCaseReportAssembler(EvaluationRunSummaryBuilder()).build(
        _case_report_input()
    )

    assert report["trusted_observability_evidence_type_distribution"] == {
        "safety_decisions": 1,
        "trace_events": 2,
    }
    assert report["trusted_observability_missing_evidence_distribution"] == {
        "semantic_context": 1
    }
    assert report["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert report["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-2",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]


def _case_report_input() -> EvaluationCaseReportInput:
    return EvaluationCaseReportInput(
        item={"id": "case_trusted_001", "metadata": {"category": "observability"}},
        index=1,
        question="最近 30 天营收是多少？",
        mode="full",
        expected={
            "intent_type": "overview",
            "metrics": ["营收"],
            "dimensions": [],
            "strategy": "single_sql",
            "requires_clarification": False,
        },
        session={"status": "completed", "insight_trace": {}},
        initial_status="completed",
        execute=True,
        request={"intent_type": "overview", "requires_clarification": False},
        plan={"strategy": "single_sql", "route_score": 0, "decomposition_score": 0},
        understanding_trace={},
        execution_result={"status": "success"},
        grounded_context={"candidate_tables": [], "required_tables": []},
        token_stats={"estimated_tokens": 0},
        metrics=["营收"],
        dimensions=[],
        logical_node_types=[],
        observed_plan_node_types=[],
        clarification_questions=[],
        clarification_answers={},
        planning_completed=True,
        execution_evaluated=True,
        placeholder_input_detected=False,
        repair_attempt_count=0,
        repair_attempted=False,
        repair_category_set=set(),
        compiler_contract_drift_detected=False,
        runtime_dependency_drift_detected=False,
        execution_elapsed_ms=12,
        max_wrapper_chain_length=0,
        max_post_node_chain_length=0,
        sql_result_match=True,
        sql_result_detail={"evaluated": True, "required": False},
        result_validation_summary=_result_validation_summary(),
        sql_ir_preview_summary=_sql_ir_preview_summary(),
        sql_generation_provenance_summary=_sql_generation_provenance_summary(),
        slot_decision_summary=_slot_decision_summary(),
        arbitration_rejection_summary=_arbitration_rejection_summary(),
        grounding_evidence_summary=_grounding_evidence_summary(),
        result_quality_summary=_result_quality_summary(),
        native_slot_decision_consistency_summary=_native_slot_decision_summary(),
        slot_level_match_summary=_slot_level_summary(),
        repair_taxonomy_summary=_repair_taxonomy_summary(),
        trusted_observability_summary=_trusted_observability_summary(),
        stage_timings={
            "time_to_understanding_ms": 1,
            "time_to_sql_draft_ms": 2,
            "time_to_first_result_ms": 3,
            "time_to_completion_ms": 4,
            "end_to_end_elapsed_ms": 5,
        },
        contract_gate_evaluation=_contract_gate_evaluation(),
        case_outcome=_case_outcome(),
    )


def _sql_ir_preview_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "status": "missing",
        "step_count": 0,
        "available_step_count": 0,
        "skipped_step_count": 0,
        "diff_step_count": 0,
        "matches_production_step_count": 0,
        "reason_samples": [],
        "diff_clause_counts": {},
    }


def _sql_generation_provenance_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "step_count": 0,
        "observed_step_count": 0,
        "missing_step_count": 0,
        "observed_step_rate": 0.0,
        "dialect_observed_step_count": 0,
        "dialect_missing_step_count": 0,
        "dialect_observed_step_rate": 0.0,
        "missing_step_ids": [],
        "fallback_step_count": 0,
        "source_counts": {},
        "owner_counts": {},
        "compiler_mode_counts": {},
        "dialect_counts": {},
        "fallback_sources": [],
    }


def _slot_decision_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "slot_count": 0,
        "low_confidence_slot_count": 0,
        "low_confidence_slots": [],
        "decision_source_counts": {},
        "evidence_count": 0,
        "evidence_count_by_slot": {},
    }


def _arbitration_rejection_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "event_count": 0,
        "reason_counts": {},
        "slot_counts": {},
        "events": [],
    }


def _grounding_evidence_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "evidence_count": 0,
        "scope_counts": {},
        "status_counts": {},
        "sensitive_field_count": 0,
        "role_scope_applied_filter_count": 0,
        "trimmed": False,
    }


def _result_quality_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "visualization_observed": False,
        "visualization_coverage_status": "missing",
        "visualization_chart_count": 0,
        "visualization_non_empty_dataset_count": 0,
        "visualization_uncovered_dataset_count": 0,
        "visualization_option_contract_violation_count": 0,
        "visualization_warning_codes": [],
        "insight_observed": False,
        "insight_coverage_status": "missing",
        "insight_statement_count": 0,
        "insight_unsupported_statement_count": 0,
        "insight_evidence_ref_drift_count": 0,
        "insight_evidence_field_ref_drift_count": 0,
        "insight_used_fallback": False,
        "insight_warning_codes": [],
        "warning_codes": [],
    }


def _native_slot_decision_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "checked_slot_count": 0,
        "consistent_slot_count": 0,
        "consistency_rate": 1.0,
        "inconsistent_slot_count": 0,
        "inconsistent_slots": [],
    }


def _slot_level_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "evaluated_slot_count": 0,
        "matched_slot_count": 0,
        "match_rate": 1.0,
        "mismatched_slots": [],
        "slots": [],
    }


def _repair_taxonomy_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "attempt_count": 0,
        "failure_family_counts": {},
        "category_counts": {},
        "layer_counts": {},
        "retryable_count": 0,
        "needs_user_input_count": 0,
    }


def _trusted_observability_summary() -> dict[str, Any]:
    return {
        "trace_event_observed": True,
        "trace_event_count": 2,
        "evidence_type_distribution": {
            "safety_decisions": 1,
            "trace_events": 2,
        },
        "missing_evidence_distribution": {"semantic_context": 1},
        "trace_stage_counts": {"grounding": 1, "execution": 1},
        "trace_status_counts": {"failed": 1, "succeeded": 1},
        "trace_failed_stage_count": 1,
        "trace_failed_stage_counts": {"execution": 1},
        "trace_failed_event_samples": [
            {
                "trace_id": "trace-2",
                "stage": "execution",
                "status": "failed",
                "message": "SQL execution failed",
                "error_type": "SQLITE_ERROR",
                "risk_flags": ["runtime_binding_drift"],
            }
        ],
        "trace_risk_flag_count": 0,
        "semantic_context_observed": False,
        "semantic_version": "unversioned",
        "semantic_revision_observed": False,
        "semantic_revision_number": None,
        "semantic_governance_signal_count": 0,
        "semantic_governance_signal_type_counts": {},
        "semantic_matched_metric_count": 0,
        "semantic_metric_definition_complete_count": 0,
        "semantic_metric_definition_coverage": 0.0,
        "semantic_metric_definition_missing_field_counts": {},
        "semantic_metric_permission_context_count": 0,
        "semantic_metric_permission_context_coverage": 0.0,
        "semantic_metric_constrained_count": 0,
        "semantic_matched_dimension_count": 0,
        "semantic_sensitive_field_count": 0,
        "semantic_role_policy_count": 0,
        "semantic_schema_warning_count": 0,
        "safety_decision_observed": True,
        "safety_decision_count": 1,
        "safety_decision_block_count": 0,
        "safety_visible_block_count": 0,
        "safety_policy_counts": {"readonly_query": 1},
        "safety_risk_level_counts": {"low": 1},
        "normalized_repair_attempt_count": 0,
        "normalized_repair_success_count": 0,
        "normalized_repair_category_counts": {},
        "normalized_repair_error_source_counts": {},
    }


def _result_validation_summary() -> dict[str, Any]:
    return {
        "observed": False,
        "status": "skipped",
        "reason": "",
        "source": "test",
        "reference_required": False,
        "evaluated": False,
        "semantic_mismatch": False,
        "semantic_warning_count": 0,
        "empty_result": False,
        "execution_error_type": "",
    }


def _contract_gate_evaluation() -> ContractGateEvaluation:
    detail = {"evaluated": False, "required": False}
    return ContractGateEvaluation(
        plan_node_matched=True,
        plan_node_detail=detail,
        join_path_matched=True,
        join_path_detail=detail,
        dependency_contract_matched=True,
        dependency_contract_detail=detail,
        cross_step_input_matched=True,
        cross_step_input_detail=detail,
        source_step_graph_matched=True,
        source_step_graph_detail=detail,
        wrapper_chain_matched=True,
        wrapper_chain_detail=detail,
        post_node_chain_matched=True,
        post_node_chain_detail=detail,
        step_graph_matched=True,
        step_graph_detail=detail,
        plan_segment_matched=True,
        plan_segment_detail=detail,
    )


def _case_outcome() -> EvaluationCaseOutcome:
    return EvaluationCaseOutcome(
        expected_requires_clarification=False,
        intent_matched=True,
        metrics_matched=True,
        dimensions_matched=True,
        clarification_matched=True,
        understanding_success=True,
        planning_success=True,
        compilation_success=True,
        result_end_to_end_matched=True,
        contract_gate_blockers=[],
        contract_gate_required_count=0,
        contract_gate_matched=True,
        contract_end_to_end_matched=True,
        baseline_end_to_end_matched=True,
    )
