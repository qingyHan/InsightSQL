from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.query_runtime.failure_attribution import normalize_failure_stage
from evaluation.metrics.case_outcome import EvaluationCaseOutcome
from evaluation.metrics.contract_gates import ContractGateEvaluation
from evaluation.metrics.failure_taxonomy import classify_failure_root_cause, first_blocking_stage
from evaluation.reporting.run_summary import EvaluationRunSummaryBuilder


def _normalize_failure_stage_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    normalized: dict[str, int] = {}
    for raw_stage, raw_count in value.items():
        try:
            count = int(raw_count or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0:
            continue
        stage = normalize_failure_stage(raw_stage)
        normalized[stage] = normalized.get(stage, 0) + count
    return dict(sorted(normalized.items()))


def _normalize_trace_failed_event_samples(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    samples: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        sample = dict(item)
        sample["failure_stage"] = normalize_failure_stage(
            sample.get("failure_stage") or sample.get("stage")
        )
        samples.append(sample)
    return samples


@dataclass(frozen=True)
class EvaluationCaseReportInput:
    item: dict[str, Any]
    index: int
    question: str
    mode: str
    expected: dict[str, Any]
    session: dict[str, Any]
    initial_status: str
    execute: bool
    request: dict[str, Any]
    plan: dict[str, Any]
    understanding_trace: dict[str, Any]
    execution_result: dict[str, Any]
    grounded_context: dict[str, Any]
    token_stats: dict[str, Any]
    metrics: list[str]
    dimensions: list[str]
    logical_node_types: list[str]
    observed_plan_node_types: list[str]
    clarification_questions: list[Any]
    clarification_answers: dict[str, Any]
    planning_completed: bool
    execution_evaluated: bool
    placeholder_input_detected: bool
    repair_attempt_count: int
    repair_attempted: bool
    repair_category_set: set[str]
    compiler_contract_drift_detected: bool
    runtime_dependency_drift_detected: bool
    execution_elapsed_ms: Any
    max_wrapper_chain_length: int
    max_post_node_chain_length: int
    sql_result_match: bool
    sql_result_detail: dict[str, Any]
    result_validation_summary: dict[str, Any]
    sql_ir_preview_summary: dict[str, Any]
    sql_generation_provenance_summary: dict[str, Any]
    slot_decision_summary: dict[str, Any]
    arbitration_rejection_summary: dict[str, Any]
    grounding_evidence_summary: dict[str, Any]
    result_quality_summary: dict[str, Any]
    native_slot_decision_consistency_summary: dict[str, Any]
    slot_level_match_summary: dict[str, Any]
    repair_taxonomy_summary: dict[str, Any]
    trusted_observability_summary: dict[str, Any]
    stage_timings: dict[str, Any]
    contract_gate_evaluation: ContractGateEvaluation
    case_outcome: EvaluationCaseOutcome


class EvaluationCaseReportAssembler:
    """Builds canonical per-case evaluation reports from computed metrics."""

    def __init__(self, summary_builder: EvaluationRunSummaryBuilder) -> None:
        self._summary_builder = summary_builder

    def build(self, payload: EvaluationCaseReportInput) -> dict[str, Any]:
        item = payload.item
        session = payload.session
        request = payload.request
        plan = payload.plan
        expected = payload.expected
        initial_status = payload.initial_status
        case_outcome = payload.case_outcome
        contract_gate_evaluation = payload.contract_gate_evaluation
        observed_plan_node_type_set = set(payload.observed_plan_node_types)

        case_report = {
            "id": item.get("id", f"case_{payload.index:03d}"),
            "question": payload.question,
            "mode": payload.mode,
            "metadata": item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {},
            "initial_status": initial_status,
            "final_status": session["status"],
            "intent_matched": case_outcome.intent_matched,
            "metrics_matched": case_outcome.metrics_matched,
            "dimensions_matched": case_outcome.dimensions_matched,
            "clarification_matched": case_outcome.clarification_matched,
            "clarification_false_positive": initial_status == "clarify_pending"
            and not case_outcome.expected_requires_clarification,
            "clarification_false_negative": initial_status != "clarify_pending"
            and case_outcome.expected_requires_clarification,
            "clarification_mismatch": (
                (
                    initial_status == "clarify_pending"
                    and not case_outcome.expected_requires_clarification
                )
                or (
                    initial_status != "clarify_pending"
                    and case_outcome.expected_requires_clarification
                )
            ),
            "strategy_matched": plan.get("strategy") == expected.get("strategy"),
            "understanding_success": case_outcome.understanding_success,
            "planning_success": case_outcome.planning_success,
            "compilation_success": case_outcome.compilation_success,
            "sql_ir_preview_observed": payload.sql_ir_preview_summary["observed"],
            "sql_ir_preview_status": payload.sql_ir_preview_summary["status"],
            "sql_ir_preview_available": payload.sql_ir_preview_summary["available_step_count"]
            > 0,
            "sql_ir_preview_skipped": payload.sql_ir_preview_summary["skipped_step_count"] > 0,
            "sql_ir_preview_step_count": payload.sql_ir_preview_summary["step_count"],
            "sql_ir_preview_available_step_count": payload.sql_ir_preview_summary[
                "available_step_count"
            ],
            "sql_ir_preview_skipped_step_count": payload.sql_ir_preview_summary[
                "skipped_step_count"
            ],
            "sql_ir_preview_diff_step_count": payload.sql_ir_preview_summary["diff_step_count"],
            "sql_ir_preview_matches_production_step_count": payload.sql_ir_preview_summary[
                "matches_production_step_count"
            ],
            "sql_ir_preview_reason_samples": payload.sql_ir_preview_summary["reason_samples"],
            "sql_ir_preview_diff_clause_counts": payload.sql_ir_preview_summary[
                "diff_clause_counts"
            ],
            "sql_generation_provenance_observed": payload.sql_generation_provenance_summary[
                "observed"
            ],
            "sql_generation_provenance_step_count": payload.sql_generation_provenance_summary[
                "step_count"
            ],
            "sql_generation_provenance_observed_step_count": (
                payload.sql_generation_provenance_summary["observed_step_count"]
            ),
            "sql_generation_provenance_missing_step_count": (
                payload.sql_generation_provenance_summary["missing_step_count"]
            ),
            "sql_generation_provenance_observed_step_rate": (
                payload.sql_generation_provenance_summary["observed_step_rate"]
            ),
            "sql_generation_dialect_observed_step_count": (
                payload.sql_generation_provenance_summary["dialect_observed_step_count"]
            ),
            "sql_generation_dialect_missing_step_count": (
                payload.sql_generation_provenance_summary["dialect_missing_step_count"]
            ),
            "sql_generation_dialect_observed_step_rate": (
                payload.sql_generation_provenance_summary["dialect_observed_step_rate"]
            ),
            "sql_generation_provenance_missing_step_ids": (
                payload.sql_generation_provenance_summary["missing_step_ids"]
            ),
            "sql_generation_provenance_fallback_step_count": (
                payload.sql_generation_provenance_summary["fallback_step_count"]
            ),
            "sql_generation_source_counts": payload.sql_generation_provenance_summary[
                "source_counts"
            ],
            "sql_generation_owner_counts": payload.sql_generation_provenance_summary[
                "owner_counts"
            ],
            "sql_generation_compiler_mode_counts": payload.sql_generation_provenance_summary[
                "compiler_mode_counts"
            ],
            "sql_generation_dialect_counts": payload.sql_generation_provenance_summary[
                "dialect_counts"
            ],
            "sql_generation_fallback_sources": payload.sql_generation_provenance_summary[
                "fallback_sources"
            ],
            "slot_decision_observed": payload.slot_decision_summary["observed"],
            "slot_decision_slot_count": payload.slot_decision_summary["slot_count"],
            "slot_decision_low_confidence_slot_count": payload.slot_decision_summary[
                "low_confidence_slot_count"
            ],
            "slot_decision_low_confidence_slots": payload.slot_decision_summary[
                "low_confidence_slots"
            ],
            "slot_decision_source_counts": payload.slot_decision_summary[
                "decision_source_counts"
            ],
            "slot_decision_evidence_count": payload.slot_decision_summary["evidence_count"],
            "slot_decision_evidence_count_by_slot": payload.slot_decision_summary[
                "evidence_count_by_slot"
            ],
            "arbitration_rejection_observed": payload.arbitration_rejection_summary[
                "observed"
            ],
            "arbitration_rejection_event_count": payload.arbitration_rejection_summary[
                "event_count"
            ],
            "arbitration_rejection_reason_counts": payload.arbitration_rejection_summary[
                "reason_counts"
            ],
            "arbitration_rejection_slot_counts": payload.arbitration_rejection_summary[
                "slot_counts"
            ],
            "arbitration_rejection_events": payload.arbitration_rejection_summary["events"],
            "grounding_evidence_observed": payload.grounding_evidence_summary["observed"],
            "grounding_evidence_count": payload.grounding_evidence_summary["evidence_count"],
            "grounding_evidence_scope_counts": payload.grounding_evidence_summary[
                "scope_counts"
            ],
            "grounding_evidence_status_counts": payload.grounding_evidence_summary[
                "status_counts"
            ],
            "grounding_sensitive_field_count": payload.grounding_evidence_summary[
                "sensitive_field_count"
            ],
            "grounding_role_scope_applied_filter_count": payload.grounding_evidence_summary[
                "role_scope_applied_filter_count"
            ],
            "grounding_evidence_trimmed": payload.grounding_evidence_summary["trimmed"],
            "result_quality_observed": payload.result_quality_summary["observed"],
            "visualization_quality_observed": payload.result_quality_summary[
                "visualization_observed"
            ],
            "visualization_coverage_status": payload.result_quality_summary[
                "visualization_coverage_status"
            ],
            "visualization_chart_count": payload.result_quality_summary[
                "visualization_chart_count"
            ],
            "visualization_non_empty_dataset_count": payload.result_quality_summary[
                "visualization_non_empty_dataset_count"
            ],
            "visualization_uncovered_dataset_count": payload.result_quality_summary[
                "visualization_uncovered_dataset_count"
            ],
            "visualization_option_contract_violation_count": payload.result_quality_summary[
                "visualization_option_contract_violation_count"
            ],
            "visualization_warning_codes": payload.result_quality_summary[
                "visualization_warning_codes"
            ],
            "insight_quality_observed": payload.result_quality_summary["insight_observed"],
            "insight_coverage_status": payload.result_quality_summary[
                "insight_coverage_status"
            ],
            "insight_statement_count": payload.result_quality_summary["insight_statement_count"],
            "insight_unsupported_statement_count": payload.result_quality_summary[
                "insight_unsupported_statement_count"
            ],
            "insight_evidence_ref_drift_count": payload.result_quality_summary[
                "insight_evidence_ref_drift_count"
            ],
            "insight_evidence_field_ref_drift_count": payload.result_quality_summary[
                "insight_evidence_field_ref_drift_count"
            ],
            "insight_used_fallback": payload.result_quality_summary["insight_used_fallback"],
            "insight_warning_codes": payload.result_quality_summary["insight_warning_codes"],
            "result_quality_warning_codes": payload.result_quality_summary["warning_codes"],
            "native_slot_decision_consistency_observed": (
                payload.native_slot_decision_consistency_summary["observed"]
            ),
            "native_slot_decision_checked_slot_count": (
                payload.native_slot_decision_consistency_summary["checked_slot_count"]
            ),
            "native_slot_decision_consistent_slot_count": (
                payload.native_slot_decision_consistency_summary["consistent_slot_count"]
            ),
            "native_slot_decision_consistency_rate": (
                payload.native_slot_decision_consistency_summary["consistency_rate"]
            ),
            "native_slot_decision_inconsistent_slot_count": (
                payload.native_slot_decision_consistency_summary["inconsistent_slot_count"]
            ),
            "native_slot_decision_inconsistent_slots": (
                payload.native_slot_decision_consistency_summary["inconsistent_slots"]
            ),
            "slot_level_observed": payload.slot_level_match_summary["observed"],
            "slot_level_evaluated_slot_count": payload.slot_level_match_summary[
                "evaluated_slot_count"
            ],
            "slot_level_matched_slot_count": payload.slot_level_match_summary[
                "matched_slot_count"
            ],
            "slot_level_match_rate": payload.slot_level_match_summary["match_rate"],
            "slot_level_mismatched_slots": payload.slot_level_match_summary[
                "mismatched_slots"
            ],
            "slot_level_details": payload.slot_level_match_summary["slots"],
            "completed": session["status"] == "completed",
            "planning_completed": payload.planning_completed,
            "execution_requested": payload.execute,
            "execution_skipped": not payload.execute,
            "execution_evaluated": payload.execution_evaluated,
            "execution_success": payload.execution_evaluated
            and payload.execution_result.get("status") == "success",
            "sql_result_evaluated": payload.sql_result_detail.get("evaluated", False),
            "sql_result_matched": payload.sql_result_match,
            "sql_result_detail": payload.sql_result_detail,
            "result_validation_observed": payload.result_validation_summary["observed"],
            "result_validation_status": payload.result_validation_summary["status"],
            "result_validation_reason": payload.result_validation_summary["reason"],
            "result_validation_source": payload.result_validation_summary["source"],
            "result_validation_reference_required": payload.result_validation_summary[
                "reference_required"
            ],
            "result_validation_evaluated": payload.result_validation_summary["evaluated"],
            "result_validation_semantic_mismatch": payload.result_validation_summary[
                "semantic_mismatch"
            ],
            "result_validation_semantic_warning_count": payload.result_validation_summary[
                "semantic_warning_count"
            ],
            "result_validation_empty_result": payload.result_validation_summary[
                "empty_result"
            ],
            "result_validation_execution_error_type": payload.result_validation_summary[
                "execution_error_type"
            ],
            "plan_node_evaluated": contract_gate_evaluation.plan_node_detail.get(
                "evaluated", False
            ),
            "plan_node_matched": contract_gate_evaluation.plan_node_matched,
            "plan_node_detail": contract_gate_evaluation.plan_node_detail,
            "join_path_evaluated": contract_gate_evaluation.join_path_detail.get(
                "evaluated", False
            ),
            "join_path_matched": contract_gate_evaluation.join_path_matched,
            "join_path_detail": contract_gate_evaluation.join_path_detail,
            "dependency_contract_evaluated": (
                contract_gate_evaluation.dependency_contract_detail.get("evaluated", False)
            ),
            "dependency_contract_matched": (
                contract_gate_evaluation.dependency_contract_matched
            ),
            "dependency_contract_detail": contract_gate_evaluation.dependency_contract_detail,
            "cross_step_input_evaluated": (
                contract_gate_evaluation.cross_step_input_detail.get("evaluated", False)
            ),
            "cross_step_input_matched": contract_gate_evaluation.cross_step_input_matched,
            "cross_step_input_detail": contract_gate_evaluation.cross_step_input_detail,
            "source_step_graph_evaluated": (
                contract_gate_evaluation.source_step_graph_detail.get("evaluated", False)
            ),
            "source_step_graph_matched": contract_gate_evaluation.source_step_graph_matched,
            "source_step_graph_detail": contract_gate_evaluation.source_step_graph_detail,
            "wrapper_chain_evaluated": contract_gate_evaluation.wrapper_chain_detail.get(
                "evaluated", False
            ),
            "wrapper_chain_matched": contract_gate_evaluation.wrapper_chain_matched,
            "wrapper_chain_detail": contract_gate_evaluation.wrapper_chain_detail,
            "post_node_chain_evaluated": contract_gate_evaluation.post_node_chain_detail.get(
                "evaluated", False
            ),
            "post_node_chain_matched": contract_gate_evaluation.post_node_chain_matched,
            "post_node_chain_detail": contract_gate_evaluation.post_node_chain_detail,
            "step_graph_evaluated": contract_gate_evaluation.step_graph_detail.get(
                "evaluated", False
            ),
            "step_graph_matched": contract_gate_evaluation.step_graph_matched,
            "step_graph_detail": contract_gate_evaluation.step_graph_detail,
            "plan_segment_evaluated": contract_gate_evaluation.plan_segment_detail.get(
                "evaluated", False
            ),
            "plan_segment_matched": contract_gate_evaluation.plan_segment_matched,
            "plan_segment_detail": contract_gate_evaluation.plan_segment_detail,
            "result_end_to_end_matched": case_outcome.result_end_to_end_matched,
            "contract_end_to_end_matched": case_outcome.contract_end_to_end_matched,
            "strict_end_to_end_matched": case_outcome.contract_end_to_end_matched,
            "baseline_end_to_end_matched": case_outcome.baseline_end_to_end_matched,
            "end_to_end_matched": case_outcome.baseline_end_to_end_matched,
            "contract_gate_required_count": case_outcome.contract_gate_required_count,
            "contract_gate_matched": case_outcome.contract_gate_matched,
            "contract_gate_blockers": case_outcome.contract_gate_blockers,
            "placeholder_input_detected": payload.placeholder_input_detected,
            "repair_attempt_count": payload.repair_attempt_count,
            "repair_attempted": payload.repair_attempted,
            "repair_recovered": payload.repair_attempted and session["status"] == "completed",
            "repair_success": (not payload.repair_attempted) or (session["status"] == "completed"),
            "repair_categories": sorted(payload.repair_category_set),
            "repair_taxonomy_observed": payload.repair_taxonomy_summary["observed"],
            "repair_taxonomy_attempt_count": payload.repair_taxonomy_summary[
                "attempt_count"
            ],
            "repair_taxonomy_failure_family_counts": payload.repair_taxonomy_summary[
                "failure_family_counts"
            ],
            "repair_taxonomy_category_counts": payload.repair_taxonomy_summary[
                "category_counts"
            ],
            "repair_taxonomy_layer_counts": payload.repair_taxonomy_summary["layer_counts"],
            "repair_taxonomy_retryable_count": payload.repair_taxonomy_summary[
                "retryable_count"
            ],
            "repair_taxonomy_needs_user_input_count": payload.repair_taxonomy_summary[
                "needs_user_input_count"
            ],
            "trace_event_observed": payload.trusted_observability_summary[
                "trace_event_observed"
            ],
            "trace_event_count": payload.trusted_observability_summary["trace_event_count"],
            "trusted_observability_evidence_type_distribution": (
                payload.trusted_observability_summary.get("evidence_type_distribution", {})
            ),
            "trusted_observability_missing_evidence_distribution": (
                payload.trusted_observability_summary.get("missing_evidence_distribution", {})
            ),
            "trace_stage_counts": payload.trusted_observability_summary[
                "trace_stage_counts"
            ],
            "trace_status_counts": payload.trusted_observability_summary[
                "trace_status_counts"
            ],
            "trace_failed_stage_count": payload.trusted_observability_summary[
                "trace_failed_stage_count"
            ],
            "trace_failed_stage_counts": _normalize_failure_stage_counts(
                payload.trusted_observability_summary.get("trace_failed_stage_counts", {})
            ),
            "trace_failed_event_samples": _normalize_trace_failed_event_samples(
                payload.trusted_observability_summary.get(
                    "trace_failed_event_samples", []
                )
            ),
            "trace_risk_flag_count": payload.trusted_observability_summary[
                "trace_risk_flag_count"
            ],
            "semantic_context_observed": payload.trusted_observability_summary[
                "semantic_context_observed"
            ],
            "semantic_version": payload.trusted_observability_summary["semantic_version"],
            "semantic_revision_observed": payload.trusted_observability_summary[
                "semantic_revision_observed"
            ],
            "semantic_revision_number": payload.trusted_observability_summary[
                "semantic_revision_number"
            ],
            "semantic_governance_signal_count": payload.trusted_observability_summary[
                "semantic_governance_signal_count"
            ],
            "semantic_governance_signal_type_counts": (
                payload.trusted_observability_summary[
                    "semantic_governance_signal_type_counts"
                ]
            ),
            "semantic_matched_metric_count": payload.trusted_observability_summary[
                "semantic_matched_metric_count"
            ],
            "semantic_metric_definition_complete_count": (
                payload.trusted_observability_summary[
                    "semantic_metric_definition_complete_count"
                ]
            ),
            "semantic_metric_definition_coverage": payload.trusted_observability_summary[
                "semantic_metric_definition_coverage"
            ],
            "semantic_metric_definition_missing_field_counts": (
                payload.trusted_observability_summary[
                    "semantic_metric_definition_missing_field_counts"
                ]
            ),
            "semantic_metric_permission_context_count": (
                payload.trusted_observability_summary[
                    "semantic_metric_permission_context_count"
                ]
            ),
            "semantic_metric_permission_context_coverage": (
                payload.trusted_observability_summary[
                    "semantic_metric_permission_context_coverage"
                ]
            ),
            "semantic_metric_constrained_count": payload.trusted_observability_summary[
                "semantic_metric_constrained_count"
            ],
            "semantic_matched_dimension_count": payload.trusted_observability_summary[
                "semantic_matched_dimension_count"
            ],
            "semantic_sensitive_field_count": payload.trusted_observability_summary[
                "semantic_sensitive_field_count"
            ],
            "semantic_role_policy_count": payload.trusted_observability_summary[
                "semantic_role_policy_count"
            ],
            "semantic_schema_warning_count": payload.trusted_observability_summary[
                "semantic_schema_warning_count"
            ],
            "safety_decision_observed": payload.trusted_observability_summary[
                "safety_decision_observed"
            ],
            "safety_decision_count": payload.trusted_observability_summary[
                "safety_decision_count"
            ],
            "safety_decision_block_count": payload.trusted_observability_summary[
                "safety_decision_block_count"
            ],
            "safety_visible_block_count": payload.trusted_observability_summary[
                "safety_visible_block_count"
            ],
            "safety_policy_counts": payload.trusted_observability_summary[
                "safety_policy_counts"
            ],
            "safety_risk_level_counts": payload.trusted_observability_summary[
                "safety_risk_level_counts"
            ],
            "normalized_repair_attempt_count": payload.trusted_observability_summary[
                "normalized_repair_attempt_count"
            ],
            "normalized_repair_success_count": payload.trusted_observability_summary[
                "normalized_repair_success_count"
            ],
            "normalized_repair_category_counts": payload.trusted_observability_summary[
                "normalized_repair_category_counts"
            ],
            "normalized_repair_error_source_counts": payload.trusted_observability_summary[
                "normalized_repair_error_source_counts"
            ],
            "compiler_contract_drift_detected": payload.compiler_contract_drift_detected,
            "runtime_dependency_drift_detected": payload.runtime_dependency_drift_detected,
            "runtime_binding_repair_attempted": "runtime_binding" in payload.repair_category_set,
            "operator_chain_repair_attempted": "operator_chain" in payload.repair_category_set,
            "clarification_question_count": len(payload.clarification_questions),
            "clarification_turn_count": 1 if initial_status == "clarify_pending" else 0,
            "clarification_answer_count": len(payload.clarification_answers),
            "clarification_recovered": initial_status == "clarify_pending"
            and session["status"] == "completed",
            "candidate_table_count": len(payload.grounded_context.get("candidate_tables", [])),
            "required_table_count": len(payload.grounded_context.get("required_tables", [])),
            "logical_node_count": len(payload.logical_node_types),
            "logical_node_types": payload.logical_node_types,
            "observed_plan_node_types": payload.observed_plan_node_types,
            "join_count": sum(1 for node_type in payload.logical_node_types if node_type == "join"),
            "uses_having": "having" in observed_plan_node_type_set,
            "uses_window": "window" in observed_plan_node_type_set,
            "uses_cte": "cte" in observed_plan_node_type_set,
            "uses_subquery": "subquery" in observed_plan_node_type_set,
            "uses_multitable": len(payload.grounded_context.get("required_tables", [])) > 1,
            "uses_complex_sql": bool(
                len(payload.grounded_context.get("required_tables", [])) > 1
                or {"having", "window", "cte", "subquery"} & observed_plan_node_type_set
            ),
            "max_wrapper_chain_length": payload.max_wrapper_chain_length,
            "max_post_node_chain_length": payload.max_post_node_chain_length,
            "grounding_estimated_tokens": int(payload.token_stats.get("estimated_tokens", 0) or 0),
            "execution_elapsed_ms": int(payload.execution_elapsed_ms or 0),
            "stage_time_to_understanding_ms": payload.stage_timings.get(
                "time_to_understanding_ms"
            ),
            "stage_time_to_sql_draft_ms": payload.stage_timings.get("time_to_sql_draft_ms"),
            "stage_time_to_first_result_ms": payload.stage_timings.get(
                "time_to_first_result_ms"
            ),
            "stage_time_to_completion_ms": payload.stage_timings.get(
                "time_to_completion_ms"
            ),
            "stage_end_to_end_ms": payload.stage_timings.get("end_to_end_elapsed_ms"),
            "route_score": int(plan.get("route_score", 0) or 0),
            "decomposition_score": int(plan.get("decomposition_score", 0) or 0),
            "expected": expected,
            "observed": {
                "intent_type": request.get("intent_type"),
                "metrics": payload.metrics,
                "dimensions": payload.dimensions,
                "strategy": plan.get("strategy"),
                "status": session["status"],
                "understanding_trace": payload.understanding_trace,
                "slot_decision_summary": payload.slot_decision_summary,
                "arbitration_rejection_summary": payload.arbitration_rejection_summary,
                "grounding_evidence_summary": payload.grounding_evidence_summary,
                "repair_taxonomy_summary": payload.repair_taxonomy_summary,
                "trusted_observability_summary": payload.trusted_observability_summary,
                "native_slot_decision_consistency_summary": (
                    payload.native_slot_decision_consistency_summary
                ),
                "slot_level_match_summary": payload.slot_level_match_summary,
                "insight_trace": session.get("insight_trace", {}),
                "result_validation_summary": payload.result_validation_summary,
                "sql_ir_preview": payload.sql_ir_preview_summary,
                "sql_generation_provenance": payload.sql_generation_provenance_summary,
            },
        }
        case_report.update(self._summary_builder.case_buckets(case_report))
        case_report["failure_root_cause"] = classify_failure_root_cause(case_report, session)
        case_report["first_blocking_stage"] = first_blocking_stage(case_report)
        return case_report
