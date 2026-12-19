from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from evaluation.metrics.contract_gates import ContractGateEvaluation


@dataclass(frozen=True)
class EvaluationCaseOutcome:
    expected_requires_clarification: bool
    intent_matched: bool
    metrics_matched: bool
    dimensions_matched: bool
    clarification_matched: bool
    understanding_success: bool
    planning_success: bool
    compilation_success: bool
    result_end_to_end_matched: bool
    contract_gate_blockers: list[str]
    contract_gate_required_count: int
    contract_gate_matched: bool
    contract_end_to_end_matched: bool
    baseline_end_to_end_matched: bool


def evaluate_case_outcome(
    *,
    request: dict[str, Any],
    plan: dict[str, Any],
    expected: dict[str, Any],
    metrics: list[str],
    dimensions: list[str],
    expected_metrics: list[str],
    expected_dimensions: list[str],
    initial_status: str,
    final_status: str,
    planning_completed: bool,
    sql_draft_payload: dict[str, Any],
    sql_draft_steps: list[Any],
    sql_result_match: bool,
    sql_result_detail: dict[str, Any],
    clarification_answer_expected: bool,
    contract_gate_evaluation: ContractGateEvaluation,
) -> EvaluationCaseOutcome:
    expected_requires_clarification = bool(expected.get("requires_clarification"))
    expected_strategy = expected.get("strategy")
    intent_matched = request.get("intent_type") == expected.get("intent_type")
    metrics_matched = sorted(metrics) == sorted(expected_metrics)
    dimensions_matched = sorted(dimensions) == sorted(expected_dimensions)
    clarification_matched = (
        initial_status == "clarify_pending"
        if expected_requires_clarification
        else initial_status != "clarify_pending"
    )
    if expected_requires_clarification:
        understanding_success = intent_matched and initial_status == "clarify_pending"
    else:
        understanding_success = (
            intent_matched
            and metrics_matched
            and dimensions_matched
            and not request.get("requires_clarification", False)
        )
    planning_success = planning_completed and bool(plan) and plan.get("strategy") == expected_strategy
    compilation_success = bool(sql_draft_payload) and bool(sql_draft_steps)
    sql_result_required = bool(sql_result_detail.get("required", False))
    sql_result_requirement_met = (not sql_result_required) or sql_result_match
    if expected_requires_clarification:
        clarification_result_ready = not clarification_answer_expected or final_status == "completed"
        result_end_to_end_matched = (
            intent_matched
            and initial_status == "clarify_pending"
            and clarification_result_ready
            and (
                (not clarification_answer_expected)
                or (plan.get("strategy") == expected_strategy and sql_result_requirement_met)
            )
        )
    else:
        result_end_to_end_matched = (
            intent_matched
            and metrics_matched
            and dimensions_matched
            and initial_status != "clarify_pending"
            and plan.get("strategy") == expected_strategy
            and sql_result_requirement_met
        )

    contract_gate_blockers = contract_gate_evaluation.blockers
    contract_gate_required_count = contract_gate_evaluation.required_count
    contract_gate_matched = contract_gate_evaluation.matched
    contract_end_to_end_matched = result_end_to_end_matched and contract_gate_matched
    baseline_end_to_end_matched = _baseline_end_to_end_matched(
        request=request,
        plan=plan,
        expected=expected,
        metrics=metrics,
        dimensions=dimensions,
        expected_metrics=expected_metrics,
        expected_dimensions=expected_dimensions,
        initial_status=initial_status,
        sql_result_match=sql_result_match,
        sql_result_detail=sql_result_detail,
        contract_gate_evaluation=contract_gate_evaluation,
    )
    return EvaluationCaseOutcome(
        expected_requires_clarification=expected_requires_clarification,
        intent_matched=intent_matched,
        metrics_matched=metrics_matched,
        dimensions_matched=dimensions_matched,
        clarification_matched=clarification_matched,
        understanding_success=understanding_success,
        planning_success=planning_success,
        compilation_success=compilation_success,
        result_end_to_end_matched=result_end_to_end_matched,
        contract_gate_blockers=contract_gate_blockers,
        contract_gate_required_count=contract_gate_required_count,
        contract_gate_matched=contract_gate_matched,
        contract_end_to_end_matched=contract_end_to_end_matched,
        baseline_end_to_end_matched=baseline_end_to_end_matched,
    )


def _baseline_end_to_end_matched(
    *,
    request: dict[str, Any],
    plan: dict[str, Any],
    expected: dict[str, Any],
    metrics: list[str],
    dimensions: list[str],
    expected_metrics: list[str],
    expected_dimensions: list[str],
    initial_status: str,
    sql_result_match: bool,
    sql_result_detail: dict[str, Any],
    contract_gate_evaluation: ContractGateEvaluation,
) -> bool:
    if expected.get("requires_clarification"):
        return (
            request.get("intent_type") == expected.get("intent_type")
            and initial_status == "clarify_pending"
        )
    return (
        request.get("intent_type") == expected.get("intent_type")
        and sorted(metrics) == sorted(expected_metrics)
        and sorted(dimensions) == sorted(expected_dimensions)
        and initial_status != "clarify_pending"
        and plan.get("strategy") == expected.get("strategy")
        and (
            not contract_gate_evaluation.dependency_contract_detail.get("required", False)
            or contract_gate_evaluation.dependency_contract_matched
        )
        and (
            not contract_gate_evaluation.cross_step_input_detail.get("required", False)
            or contract_gate_evaluation.cross_step_input_matched
        )
        and (
            not contract_gate_evaluation.source_step_graph_detail.get("required", False)
            or contract_gate_evaluation.source_step_graph_matched
        )
        and (
            not contract_gate_evaluation.wrapper_chain_detail.get("required", False)
            or contract_gate_evaluation.wrapper_chain_matched
        )
        and (
            not contract_gate_evaluation.post_node_chain_detail.get("required", False)
            or contract_gate_evaluation.post_node_chain_matched
        )
        and (
            not contract_gate_evaluation.step_graph_detail.get("required", False)
            or contract_gate_evaluation.step_graph_matched
        )
        and (
            not contract_gate_evaluation.plan_segment_detail.get("required", False)
            or contract_gate_evaluation.plan_segment_matched
        )
        and (not sql_result_detail.get("required", False) or sql_result_match)
    )
