from __future__ import annotations

from typing import Any

from evaluation.metrics.observability import (
    summarize_grounding_repair_cases,
    summarize_trusted_query_observability_cases,
)
from evaluation.metrics.result_quality import summarize_result_quality_cases
from evaluation.metrics.result_validation import summarize_result_validation_cases
from evaluation.metrics.slot_level import (
    summarize_arbitration_rejection_cases,
    summarize_native_slot_decision_consistency_cases,
    summarize_slot_decision_cases,
    summarize_slot_level_cases,
)
from evaluation.metrics.sql_generation_provenance import (
    summarize_sql_generation_provenance_cases,
)
from evaluation.metrics.sql_ir_preview import summarize_sql_ir_preview_cases


class EvaluationRunSummaryBuilder:
    """Build report-level summaries from completed evaluation case reports."""

    def case_buckets(self, case_report: dict[str, Any]) -> dict[str, Any]:
        nested_operator_bucket = self._nested_operator_bucket(case_report)
        return {
            "join_bucket": self._join_bucket(case_report),
            "operator_bucket": self._operator_bucket(case_report),
            "nested_operator_bucket": nested_operator_bucket,
            "uses_nested_operator_chain": nested_operator_bucket != "flat",
        }

    def summarize(self, cases: list[dict[str, Any]]) -> dict[str, Any]:
        total = max(len(cases), 1)

        def ratio(key: str) -> float:
            matched = sum(1 for item in cases if item.get(key))
            return round(matched / total, 4)

        def avg(key: str) -> float:
            return round(sum(float(item.get(key, 0) or 0) for item in cases) / total, 4)

        def conditional_ratio(condition_key: str, success_key: str) -> float:
            scoped = [item for item in cases if item.get(condition_key)]
            if not scoped:
                return 0.0
            matched = sum(1 for item in scoped if item.get(success_key))
            return round(matched / len(scoped), 4)

        def boolean_rate(key: str) -> float:
            return round(sum(1 for item in cases if item.get(key)) / total, 4)

        execution_requested_case_count = sum(1 for item in cases if item.get("execution_requested"))
        execution_evaluated_case_count = sum(1 for item in cases if item.get("execution_evaluated"))
        sql_result_evaluated_case_count = sum(1 for item in cases if item.get("sql_result_evaluated"))
        sql_result_matched_case_count = sum(1 for item in cases if item.get("sql_result_matched"))
        slot_decision_summary = summarize_slot_decision_cases(cases)
        native_slot_decision_consistency_summary = (
            summarize_native_slot_decision_consistency_cases(cases)
        )
        arbitration_rejection_summary = summarize_arbitration_rejection_cases(cases)
        slot_level_summary = summarize_slot_level_cases(cases)
        placeholder_input_count = sum(1 for item in cases if item.get("placeholder_input_detected"))
        result_end_to_end_matched_case_count = sum(
            1 for item in cases if item.get("result_end_to_end_matched")
        )
        contract_end_to_end_matched_case_count = sum(
            1 for item in cases if item.get("contract_end_to_end_matched")
        )
        baseline_end_to_end_matched_case_count = sum(
            1 for item in cases if item.get("end_to_end_matched")
        )
        contract_gate_required_case_count = sum(
            1 for item in cases if int(item.get("contract_gate_required_count", 0) or 0) > 0
        )
        contract_gate_blocked_case_count = sum(
            1
            for item in cases
            if item.get("result_end_to_end_matched") and not item.get("contract_gate_matched", True)
        )

        return {
            "case_count": len(cases),
            "completed_rate": ratio("completed"),
            "task_completion_rate": ratio("completed"),
            "understanding_success_rate": ratio("understanding_success"),
            "planning_success_rate": ratio("planning_success"),
            "compilation_success_rate": ratio("compilation_success"),
            **summarize_sql_ir_preview_cases(cases),
            **summarize_sql_generation_provenance_cases(cases),
            **slot_decision_summary,
            **arbitration_rejection_summary,
            **native_slot_decision_consistency_summary,
            **slot_level_summary,
            **summarize_grounding_repair_cases(cases),
            **summarize_trusted_query_observability_cases(cases),
            **summarize_result_quality_cases(cases),
            **summarize_result_validation_cases(cases),
            "repair_success_rate": ratio("repair_success"),
            "planning_completed_rate": ratio("planning_completed"),
            "execution_success_rate": conditional_ratio("execution_evaluated", "execution_success"),
            "execution_accuracy": conditional_ratio("execution_evaluated", "execution_success"),
            "sql_result_match_rate": conditional_ratio(
                "sql_result_evaluated", "sql_result_matched"
            ),
            "sql_result_evaluated_case_count": sql_result_evaluated_case_count,
            "sql_result_matched_case_count": sql_result_matched_case_count,
            "sql_result_match_rate_overall": ratio("sql_result_matched"),
            "result_end_to_end_accuracy": ratio("result_end_to_end_matched"),
            "result_end_to_end_matched_case_count": result_end_to_end_matched_case_count,
            "contract_end_to_end_accuracy": ratio("contract_end_to_end_matched"),
            "strict_end_to_end_accuracy": ratio("strict_end_to_end_matched"),
            "contract_end_to_end_matched_case_count": contract_end_to_end_matched_case_count,
            "baseline_end_to_end_accuracy": ratio("end_to_end_matched"),
            "baseline_end_to_end_matched_case_count": baseline_end_to_end_matched_case_count,
            "contract_gate_required_case_count": contract_gate_required_case_count,
            "contract_gate_blocked_case_count": contract_gate_blocked_case_count,
            "contract_gate_blocked_rate": round(contract_gate_blocked_case_count / total, 4),
            "result_vs_contract_end_to_end_gap": round(
                ratio("result_end_to_end_matched") - ratio("contract_end_to_end_matched"),
                4,
            ),
            "end_to_end_accuracy": ratio("end_to_end_matched"),
            "stage_success_funnel": {
                "understanding": ratio("understanding_success"),
                "planning": ratio("planning_success"),
                "compilation": ratio("compilation_success"),
                "repair": ratio("repair_success"),
                "execution": conditional_ratio("execution_evaluated", "execution_success"),
                "result_validation": conditional_ratio(
                    "sql_result_evaluated", "sql_result_matched"
                ),
                "result_end_to_end": ratio("result_end_to_end_matched"),
                "contract_end_to_end": ratio("contract_end_to_end_matched"),
                "end_to_end": ratio("end_to_end_matched"),
            },
            "execution_requested_case_count": execution_requested_case_count,
            "execution_evaluated_case_count": execution_evaluated_case_count,
            "non_execution_case_count": len(cases) - execution_requested_case_count,
            "placeholder_input_count": placeholder_input_count,
            "placeholder_input_rate": round(placeholder_input_count / total, 4),
            "intent_accuracy": ratio("intent_matched"),
            "metric_accuracy": ratio("metrics_matched"),
            "dimension_accuracy": ratio("dimensions_matched"),
            "clarification_accuracy": ratio("clarification_matched"),
            "clarification_false_positive_rate": boolean_rate("clarification_false_positive"),
            "clarification_false_negative_rate": boolean_rate("clarification_false_negative"),
            "clarification_mismatch_rate": boolean_rate("clarification_mismatch"),
            "over_clarification_rate": boolean_rate("clarification_false_positive"),
            "mis_clarification_rate": boolean_rate("clarification_mismatch"),
            "strategy_accuracy": ratio("strategy_matched"),
            "clarification_trigger_rate": round(
                sum(1 for item in cases if item.get("initial_status") == "clarify_pending") / total,
                4,
            ),
            "clarification_completion_rate": conditional_ratio(
                "clarification_turn_count", "clarification_recovered"
            ),
            "avg_repair_attempt_count": avg("repair_attempt_count"),
            "repair_recovery_rate": conditional_ratio("repair_attempt_count", "repair_recovered"),
            "compiler_contract_drift_case_rate": boolean_rate("compiler_contract_drift_detected"),
            "runtime_dependency_drift_case_rate": boolean_rate("runtime_dependency_drift_detected"),
            "runtime_binding_repair_activation_rate": boolean_rate(
                "runtime_binding_repair_attempted"
            ),
            "operator_chain_repair_activation_rate": boolean_rate(
                "operator_chain_repair_attempted"
            ),
            "failure_root_cause_rate": self._ratio_by_case_key(cases, "failure_root_cause"),
            "first_blocking_stage_rate": self._ratio_by_case_key(cases, "first_blocking_stage"),
            "first_blocking_stage_count": self._count_by_case_key(cases, "first_blocking_stage"),
            "repair_recovery_rate_by_failure_root_cause": self._conditional_ratio_by_bucket(
                cases,
                bucket_key="failure_root_cause",
                condition_key="repair_attempt_count",
                success_key="repair_recovered",
            ),
            "avg_clarification_turn_count": avg("clarification_turn_count"),
            "avg_clarification_question_count": avg("clarification_question_count"),
            "avg_clarification_answer_count": avg("clarification_answer_count"),
            "avg_candidate_table_count": avg("candidate_table_count"),
            "avg_required_table_count": avg("required_table_count"),
            "avg_join_count": avg("join_count"),
            "plan_node_accuracy": conditional_ratio("plan_node_evaluated", "plan_node_matched"),
            "join_path_accuracy": conditional_ratio("join_path_evaluated", "join_path_matched"),
            "dependency_contract_accuracy": conditional_ratio(
                "dependency_contract_evaluated", "dependency_contract_matched"
            ),
            "cross_step_input_accuracy": conditional_ratio(
                "cross_step_input_evaluated", "cross_step_input_matched"
            ),
            "source_step_graph_accuracy": conditional_ratio(
                "source_step_graph_evaluated", "source_step_graph_matched"
            ),
            "wrapper_chain_accuracy": conditional_ratio(
                "wrapper_chain_evaluated", "wrapper_chain_matched"
            ),
            "post_node_chain_accuracy": conditional_ratio(
                "post_node_chain_evaluated", "post_node_chain_matched"
            ),
            "step_graph_accuracy": conditional_ratio("step_graph_evaluated", "step_graph_matched"),
            "plan_segment_accuracy": conditional_ratio(
                "plan_segment_evaluated", "plan_segment_matched"
            ),
            "complex_sql_coverage": boolean_rate("uses_complex_sql"),
            "multi_table_case_rate": boolean_rate("uses_multitable"),
            "having_case_rate": boolean_rate("uses_having"),
            "window_case_rate": boolean_rate("uses_window"),
            "cte_case_rate": boolean_rate("uses_cte"),
            "subquery_case_rate": boolean_rate("uses_subquery"),
            "nested_operator_case_rate": boolean_rate("uses_nested_operator_chain"),
            "avg_wrapper_chain_length": avg("max_wrapper_chain_length"),
            "avg_post_node_chain_length": avg("max_post_node_chain_length"),
            "sql_result_match_rate_by_join_bucket": self._conditional_ratio_by_bucket(
                cases,
                bucket_key="join_bucket",
                condition_key="sql_result_evaluated",
                success_key="sql_result_matched",
            ),
            "sql_result_match_rate_by_operator_bucket": self._conditional_ratio_by_bucket(
                cases,
                bucket_key="operator_bucket",
                condition_key="sql_result_evaluated",
                success_key="sql_result_matched",
            ),
            "sql_result_match_rate_by_nested_bucket": self._conditional_ratio_by_bucket(
                cases,
                bucket_key="nested_operator_bucket",
                condition_key="sql_result_evaluated",
                success_key="sql_result_matched",
            ),
            "avg_grounding_estimated_tokens": avg("grounding_estimated_tokens"),
            "avg_execution_elapsed_ms": avg("execution_elapsed_ms"),
            "avg_route_score": avg("route_score"),
            "avg_decomposition_score": avg("decomposition_score"),
        }

    def build_summary_delta(
        self,
        summary: dict[str, Any],
        baseline_summary: dict[str, Any],
    ) -> dict[str, Any]:
        delta: dict[str, Any] = {}
        for key, baseline_value in baseline_summary.items():
            current_value = summary.get(key, 0.0)
            if isinstance(current_value, dict) or isinstance(baseline_value, dict):
                current_dict = current_value if isinstance(current_value, dict) else {}
                baseline_dict = baseline_value if isinstance(baseline_value, dict) else {}
                nested_delta: dict[str, float] = {}
                for nested_key in sorted({*current_dict.keys(), *baseline_dict.keys()}):
                    nested_delta[str(nested_key)] = round(
                        self._safe_float_like(current_dict.get(nested_key))
                        - self._safe_float_like(baseline_dict.get(nested_key)),
                        4,
                    )
                delta[key] = nested_delta
                continue
            delta[key] = round(
                self._safe_float_like(current_value) - self._safe_float_like(baseline_value),
                4,
            )
        return delta

    def summarize_breakdowns(self, cases: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "by_category": self._breakdown_by_metadata_key(cases, "category"),
            "by_complexity": self._breakdown_by_metadata_key(cases, "complexity"),
            "by_join_bucket": self._breakdown_by_case_key(cases, "join_bucket"),
            "by_operator_bucket": self._breakdown_by_case_key(cases, "operator_bucket"),
            "by_nested_operator_bucket": self._breakdown_by_case_key(
                cases, "nested_operator_bucket"
            ),
            "by_first_blocking_stage": self._breakdown_by_case_key(cases, "first_blocking_stage"),
        }

    def _join_bucket(self, case_report: dict[str, Any]) -> str:
        join_count = int(case_report.get("join_count", 0) or 0)
        if join_count <= 0:
            return "join_0"
        if join_count == 1:
            return "join_1"
        return "join_2_plus"

    def _operator_bucket(self, case_report: dict[str, Any]) -> str:
        parts: list[str] = []
        if case_report.get("uses_multitable"):
            parts.append("multitable")
        if case_report.get("uses_having"):
            parts.append("having")
        if case_report.get("uses_window"):
            parts.append("window")
        if case_report.get("uses_cte"):
            parts.append("cte")
        if case_report.get("uses_subquery"):
            parts.append("subquery")
        return "+".join(parts) if parts else "simple"

    def _nested_operator_bucket(self, case_report: dict[str, Any]) -> str:
        wrapper_depth = int(case_report.get("max_wrapper_chain_length", 0) or 0)
        post_depth = int(case_report.get("max_post_node_chain_length", 0) or 0)
        if wrapper_depth > 0 and post_depth > 0:
            return "wrapper_and_post"
        if wrapper_depth > 0:
            return "wrapper_only"
        if post_depth > 1:
            return "post_chain_only"
        return "flat"

    def _conditional_ratio_by_bucket(
        self,
        cases: list[dict[str, Any]],
        *,
        bucket_key: str,
        condition_key: str,
        success_key: str,
    ) -> dict[str, float]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for item in cases:
            bucket = str(item.get(bucket_key) or "unknown")
            buckets.setdefault(bucket, []).append(item)
        summary: dict[str, float] = {}
        for bucket, bucket_cases in sorted(buckets.items()):
            scoped = [item for item in bucket_cases if item.get(condition_key)]
            if not scoped:
                summary[bucket] = 0.0
                continue
            matched = sum(1 for item in scoped if item.get(success_key))
            summary[bucket] = round(matched / len(scoped), 4)
        return summary

    def _ratio_by_case_key(self, cases: list[dict[str, Any]], key: str) -> dict[str, float]:
        buckets: dict[str, int] = {}
        total = max(len(cases), 1)
        for item in cases:
            bucket = str(item.get(key) or "unknown")
            buckets[bucket] = buckets.get(bucket, 0) + 1
        return {bucket: round(count / total, 4) for bucket, count in sorted(buckets.items())}

    def _count_by_case_key(self, cases: list[dict[str, Any]], key: str) -> dict[str, int]:
        buckets: dict[str, int] = {}
        for item in cases:
            bucket = str(item.get(key) or "unknown")
            buckets[bucket] = buckets.get(bucket, 0) + 1
        return dict(sorted(buckets.items()))

    def _breakdown_by_metadata_key(
        self, cases: list[dict[str, Any]], key: str
    ) -> dict[str, dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for item in cases:
            metadata = item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}
            bucket_key = str(metadata.get(key, "unknown"))
            buckets.setdefault(bucket_key, []).append(item)
        return {
            bucket_key: self.summarize(bucket_cases)
            for bucket_key, bucket_cases in sorted(buckets.items())
        }

    def _breakdown_by_case_key(
        self, cases: list[dict[str, Any]], key: str
    ) -> dict[str, dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for item in cases:
            bucket_key = str(item.get(key, "unknown"))
            buckets.setdefault(bucket_key, []).append(item)
        return {
            bucket_key: self.summarize(bucket_cases)
            for bucket_key, bucket_cases in sorted(buckets.items())
        }

    def _safe_float_like(self, value: Any) -> float:
        try:
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0
