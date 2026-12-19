"""治理应用层 report、understanding、planning 和 insight 边界。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def _report_export_boundary_violations() -> list[str]:
    report_export_path = ROOT / "apps" / "api" / "app" / "application" / "query" / "report_export.py"
    if not report_export_path.exists():
        return []
    query_session_scope_reason = (
        "ReportExportService must stay scoped to query-session exports; "
        "operational exports belong in app.application.operations"
    )
    current_template_fallback_reason = (
        "HTML report template fallback is a current resilience policy, "
        "not a historical fix or backward-compatibility layer"
    )
    forbidden_snippets = {
        "AccessControlBriefingRead": query_session_scope_reason,
        "AccessControlHandoffRead": query_session_scope_reason,
        "DeliveryCenterBriefingRead": query_session_scope_reason,
        "DeliveryCenterHandoffRead": query_session_scope_reason,
        "RuntimeFeedbackBriefingRead": query_session_scope_reason,
        "RuntimeFeedbackHandoffRead": query_session_scope_reason,
        "SystemRuntimeBriefingRead": query_session_scope_reason,
        "SystemRuntimeHandoffRead": query_session_scope_reason,
        "TaskCenterBriefingRead": query_session_scope_reason,
        "TaskCenterHandoffRead": query_session_scope_reason,
        "TrainingOpsBriefingRead": query_session_scope_reason,
        "TrainingOpsHandoffRead": query_session_scope_reason,
        "render_system_runtime_": query_session_scope_reason,
        "render_training_ops_": query_session_scope_reason,
        "render_runtime_feedback_": query_session_scope_reason,
        "render_access_control_": query_session_scope_reason,
        "render_task_center_": query_session_scope_reason,
        "render_delivery_center_": query_session_scope_reason,
        "build_system_runtime_": query_session_scope_reason,
        "build_training_ops_": query_session_scope_reason,
        "build_runtime_feedback_": query_session_scope_reason,
        "build_access_control_": query_session_scope_reason,
        "build_task_center_": query_session_scope_reason,
        "build_delivery_center_": query_session_scope_reason,
        "render_operational_archive_readme": query_session_scope_reason,
        "_render_operational_": query_session_scope_reason,
        "_build_operational_": query_session_scope_reason,
        "弊病1修复": current_template_fallback_reason,
        "以保证向后兼容": current_template_fallback_reason,
    }
    violations: list[str] = []
    for line_number, line in enumerate(
        report_export_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(
                    f"{report_export_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                )
    return violations


def _understanding_boundary_violations() -> list[str]:
    understanding_service_path = (
        ROOT / "apps" / "api" / "app" / "application" / "understanding" / "service.py"
    )
    if not understanding_service_path.exists():
        return []
    forbidden_snippets = (
        "class UnderstandingAnalysisState",
        "class UnderstandingFusionParseError",
        "def _understanding_executor",
        "extract_json_payload",
        "validate_candidate_schema",
        "LLMStageRunner",
        "self.llm_stage_runner",
        "def _build_table_relationship_hints",
        "UnderstandingSemanticSignalDependencies",
        "def _build_semantic_signal_dependencies",
        "dependencies=self._build_semantic_signal_dependencies",
        "semantic_match_trace=self._semantic_match_trace",
        "def _build_business_term_trace_map",
        "def _semantic_match_trace",
        "def _resolve_semantic_candidates_from_trace",
        "UnderstandingClarificationDependencies",
        "def _build_clarification_dependencies",
        "dependencies=self._build_clarification_dependencies",
        "semantic_metrics = [",
        "few_shot_examples =",
        "data_policy_audit =",
        "def _build_field_level_trace",
        "def _build_conflict_trace",
        "def _build_arbitration_trace",
        "def _dump_heuristic_projection",
        "def _dump_heuristic_signals",
        "def _dump_llm_arbitration_contract",
        "def _build_slot_candidates",
        "def _build_slot_arbitration_views",
        "def _build_clarification_reason_trace",
        "def _build_structured_clarification_reasons",
        "def _clarification_questions_from_reasons",
        "def _finalize_analysis_state",
        "def _finalize_structured_request_flags",
        "def _build_grounding_issues",
        "def _build_clarification_questions",
        "def _build_context_request",
        "def _build_heuristic_projection_payload",
        "def _compose_heuristic_fallback_request_from_projection",
        "def _build_llm_seed_request",
        "def _build_heuristic_evidence",
        "def _apply_heuristic_fallback",
        "def _should_fallback_heuristic_top_one",
        "def _stabilize_share_of_total_request",
        "def _question_requests_share_of_total",
        "def _validate_llm_candidate",
        "def _materialize_validated_llm_request",
        "def _should_reject_llm_inferred_dimensions",
        "def _llm_time_range_allowed",
        "def _assumption_mentions_time_range",
        "def _merge_llm_candidate",
        "def _build_llm_arbitration_contract",
        "def _apply_llm_arbitration_contract",
        "def _extract_llm_arbitration_contract",
        "def _arbitrate_intent_slot",
        "def _apply_semantic_slot_arbitration",
        "def _apply_scalar_slot_arbitration",
        "def _apply_condition_slot_arbitration",
        "def _merge_llm_annotation_slots",
        "def _slot_confidence_score",
        "def _merge_condition_items",
        "def _adopt_llm_slot",
        "def _should_reject_llm_implicit_global_top_one",
        "def _question_requests_parent_limited_breakdown",
        "def _question_mentions_parent_limited_breakdown",
        "def _clone_arbitration_value",
        "def _serialize_arbitration_value",
        "def _slot_values_equal",
        'trace["llm_arbitration_decisions"]',
        'trace["slot_candidates"]',
        'trace["slot_decisions"]',
        'trace["native_slot_decisions"]',
        'trace["slot_decision_consistency"]',
        'trace["field_level_trace"]',
        'trace["conflict_trace"]',
        'trace["arbitration_trace"]',
        "llm_time_range_allowed=lambda",
        "has_explicit_ranking_evidence=lambda",
        "requests_parent_limited_breakdown=lambda",
        "has_metric_filter_evidence=",
        "def _slot_decision_source",
        "def _slot_has_value",
        "def _slot_value(",
        "def _projection_slot_value(",
        "def _calculate_confidence",
        "def _build_confidence_breakdown",
        "def _llm_candidate_confidence",
        "def _build_uncertainty_reason_trace",
        "def _build_slot_confidence_map",
        "def _build_feedback_signal_trace",
        "def _safe_build_feedback_signal_trace",
        "def _apply_feedback_signals",
        "def _slot_conflicts_between_requests",
        "def _adopt_heuristic_slot_for_rerank",
        "def _apply_feedback_candidate_rerank",
        "def _feedback_confidence_penalty",
        "def _has_active_feedback_signals",
        "reason_superlative",
        "comparison_basis_with_direction",
        "average_threshold_filter",
        "keyword_score",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        understanding_service_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{understanding_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "understanding runtime state belongs in app.application.understanding"
            )
    semantic_signal_resolver_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "understanding"
        / "semantic_signal_resolver.py"
    )
    if semantic_signal_resolver_path.exists():
        forbidden_resolver_snippets = (
            "UnderstandingSemanticSignalDependencies",
            "from collections.abc import Callable",
            "semantic_match_trace: Callable",
        )
        for line_number, line in enumerate(
            semantic_signal_resolver_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_resolver_snippets):
                violations.append(
                    f"{semantic_signal_resolver_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: semantic signal resolver must compose stable "
                    "understanding policies directly, not receive service callbacks"
                )
    clarification_policy_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "understanding"
        / "clarification_policy.py"
    )
    if clarification_policy_path.exists():
        forbidden_clarification_policy_snippets = (
            "UnderstandingClarificationDependencies",
            "from collections.abc import Callable",
            "slot_has_value: Callable",
            "question_requires_time_clarification: Callable",
        )
        for line_number, line in enumerate(
            clarification_policy_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_clarification_policy_snippets):
                violations.append(
                    f"{clarification_policy_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: clarification policy must compose stable "
                    "understanding policies directly, not receive service callbacks"
                )
    semantic_evidence_test_path = (
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "domain"
        / "semantic"
        / "test_semantic_evidence_service.py"
    )
    if semantic_evidence_test_path.exists():
        forbidden_semantic_test_snippets = (
            "旧 semantic trace",
            "legacy semantic",
            "from app.application.understanding.service import UnderstandingService",
            "UnderstandingService()",
            "service._build_business_term_trace_map",
            "service._semantic_match_trace",
            "service._resolve_semantic_candidates_from_trace",
        )
        for line_number, line in enumerate(
            semantic_evidence_test_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_semantic_test_snippets):
                violations.append(
                    f"{semantic_evidence_test_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: semantic evidence tests must target "
                    "SemanticEvidenceService directly, not retired UnderstandingService delegates"
                )
    understanding_service_test_path = (
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "understanding"
        / "test_understanding_service.py"
    )
    if understanding_service_test_path.exists():
        retired_understanding_test_terms = (
            "legacy_request",
            "legacy request",
        )
        for line_number, line in enumerate(
            understanding_service_test_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(term in line for term in retired_understanding_test_terms):
                violations.append(
                    f"{understanding_service_test_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: understanding tests must describe structured "
                    "request materialization with current contract naming"
                )
    scalar_arbitration_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "understanding"
        / "scalar_arbitration_service.py"
    )
    if scalar_arbitration_path.exists():
        forbidden_scalar_arbitration_snippets = (
            "llm_time_range_allowed: Callable",
            "has_explicit_ranking_evidence: Callable",
            "requests_parent_limited_breakdown: Callable",
        )
        for line_number, line in enumerate(
            scalar_arbitration_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_scalar_arbitration_snippets):
                violations.append(
                    f"{scalar_arbitration_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: scalar arbitration must compose time/evidence "
                    "policies directly, not receive service callbacks"
                )
    condition_arbitration_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "understanding"
        / "condition_arbitration_service.py"
    )
    if condition_arbitration_path.exists():
        forbidden_condition_arbitration_snippets = (
            "has_metric_filter_evidence: Callable",
        )
        for line_number, line in enumerate(
            condition_arbitration_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_condition_arbitration_snippets):
                violations.append(
                    f"{condition_arbitration_path.relative_to(ROOT).as_posix()}:"
                    f"{line_number}: condition arbitration must compose evidence "
                    "policies directly, not receive service callbacks"
                )
    return violations


def _planning_boundary_violations() -> list[str]:
    planning_service_path = ROOT / "apps" / "api" / "app" / "application" / "planning" / "service.py"
    async_selector_path = (
        ROOT / "apps" / "api" / "app" / "application" / "planning" / "async_plan_selector.py"
    )
    plan_contract_path = ROOT / "apps" / "api" / "app" / "domain" / "planning" / "plan_contract.py"
    llm_step_materializer_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "llm_plan_step_materializer.py"
    )
    guard_flag_builder_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "logical_plan_guard_flag_builder.py"
    )
    logical_plan_validator_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "logical_plan_validator.py"
    )
    planning_naming_paths = (
        planning_service_path,
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "compiler_risk_policy.py",
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "risk_flag_builder.py",
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "planning"
        / "rule_logical_plan_builder.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "planning"
        / "test_planning_service.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "domain"
        / "planning"
        / "test_planning_compiler_risk_policy.py",
    )
    if not planning_service_path.exists():
        return []
    forbidden_snippets = (
        "def _planning_executor",
        "extract_json_payload",
        "LLM plan candidate 未返回有效 steps",
        "LLM plan candidate 的首个步骤必须是 main/main",
        "allowed_source_steps = set(depends_on)",
        "post_node_chain.window 缺少 ORDER BY",
        "post_node_chain.window 缺少有效 limit",
        "LLM logical_plan 未提供可用于反推 step",
        "LLM logical_plan 反推出的首个步骤",
        "step_node_map: dict[str, list[LogicalPlanNode]]",
        "wrapper_chain.reverse()",
        "LLM planning candidate 未生成可用 logical_nodes",
        "LLM logical_nodes 未覆盖以下 SQL step",
        "candidate_step_ids = {",
        "covered_step_ids",
        "allowed_source_steps = set(step_dependency_map",
        "def _normalize_llm_logical_node_metadata",
        "def _normalize_llm_join_path_payload",
        "def _normalize_join_path_table_set",
        "def _collect_join_path_evidence",
        "def _join_tables_connected",
        "def _discover_llm_logical_candidate_step_ids",
        "def _step_requires_logical_node",
        "def _normalize_llm_plan_step_metadata",
        "def _normalize_llm_plan_candidate_logical_nodes",
        "def _normalize_llm_logical_node_filters",
        "def _logical_terminal_nodes_for_step",
        "def _infer_step_type_from_logical_step",
        "def _infer_step_target_dimension_from_logical_step",
        "def _derive_step_wrapper_chain_from_logical_nodes",
        "def _derive_step_post_chain_from_logical_nodes",
        "def _derive_step_name_from_logical_step",
        "def _derive_step_goal_from_logical_step",
        "def _order_derived_step_ids",
        "def _validate_llm_plan_post_node_chain",
        "def _normalize_llm_plan_wrapper_node_chain",
        "def _normalize_llm_plan_post_node_chain",
        "def _materialize_llm_plan_candidate_steps",
        "def _derive_plan_steps_from_logical_plan",
        "def _validate_llm_plan_dependency_contract",
        "def _logical_node_type_for_step",
        "def _logical_wrapper_nodes_for_step",
        "def _logical_post_nodes_for_step",
        "def _append_logical_post_node_chain",
        "def _step_dependency_contract",
        'node_id="scan_main"',
        "LogicalPlanNode(",
        "def _build_planning_signal_trace",
        "def _default_step_dependency_contract",
        "def _low_confidence_slot_details",
        "def _format_understanding_slot_labels",
        "def _augment_explanation_with_understanding_uncertainty",
        "\"code\": \"planning_route_summary\"",
        "\"code\": \"structured_comparison_basis\"",
        "\"code\": \"structured_share_of_total\"",
        "\"code\": \"window_ranking_path\"",
        "\"code\": \"grounding_join_path\"",
        "validate_join_requirements=self._validate_logical_node_join_requirements",
        "def _validate_llm_logical_node_join_requirements",
        "def _validate_logical_node_join_requirements",
        "def _materialize_llm_plan_candidate_logical_plan",
        "def _build_llm_plan_candidate_async",
        "def _validate_llm_logical_node_dependency_contract",
        "def _validate_llm_logical_node_cross_step_inputs",
        "deterministic_share_of_total_fast_path",
        "deterministic_comparison_reason_fast_path",
        "deterministic_ranking_display_fast_path",
        "llm_plan_candidate_skipped",
        "llm_plan_candidate_fallback",
        "llm_plan_candidate_selected",
        "llm_plan_candidate_generated",
        "llm_plan_candidate_notes",
        "llm_plan_steps_derived_from_logical_plan",
        "baseline_has_substantive_multistep",
        "llm_logical_plan_selected",
        "llm_logical_plan_fallback",
        "llm_plan_operator_hint_applied",
    )
    forbidden_contract_coupling_snippets = (
        "PlanContractMixin",
        "class PlanningService(PlanContract",
    )
    forbidden_rule_query_snippets = {
        "def _build_drilldown_steps": "rule planning drilldown steps belong in PlanningRuleQueryPlanBuilder",
        "def _resolve_drilldown_chain": "rule planning drilldown chain resolution belongs in PlanningRuleQueryPlanBuilder",
        "def _resolve_aggregate_target_dimension": "rule planning aggregate target resolution belongs in PlanningRuleQueryPlanBuilder",
        "def _requires_aggregate_rollup": "rule planning aggregate rollup detection belongs in PlanningRuleQueryPlanBuilder",
        "def _has_drilldown_expansion_cue": "rule planning drilldown cue detection belongs in PlanningRuleQueryPlanBuilder",
        "def _has_period_change_metric_filter": "rule planning period-change detection belongs in PlanningRuleQueryPlanBuilder",
        "def _resolve_explicit_drilldown_target": "rule planning drilldown target resolution belongs in PlanningRuleQueryPlanBuilder",
        "def _requires_comparison_rollup": "rule planning comparison rollup decision belongs in PlanningRuleQueryPlanBuilder",
        "def _understanding_low_confidence_slots": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _has_low_confidence_slot": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _should_suppress_comparison_step": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _should_suppress_comparison_rollup": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _should_suppress_drilldown_expansion": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _should_suppress_window_ranking": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _window_ranking_guardrail_metadata": "rule planning confidence guardrails belong in PlanningRuleQueryPlanBuilder",
        "def _decomposition_score": "rule planning score calculation belongs in PlanningRuleQueryPlanBuilder",
        "def _route_score": "rule planning score calculation belongs in PlanningRuleQueryPlanBuilder",
        "def _ensure_step_dependency_contracts": "rule planning step contracts belong in PlanningRuleQueryPlanBuilder",
    }
    forbidden_async_selector_adoption_snippets = {
        "PlanningLLMLogicalPlanMaterializer": "LLM candidate logical-plan materialization belongs in PlanningLLMCandidateAdopter",
        "PlanningLLMLogicalStepDeriver": "LLM candidate step derivation belongs in PlanningLLMCandidateAdopter",
        "PlanningLLMPlanStepMaterializer": "LLM candidate step materialization belongs in PlanningLLMCandidateAdopter",
        "PlanningStepContractPolicy": "LLM candidate step contracts belong in PlanningLLMCandidateAdopter",
        "PlanningRuleLogicalPlanBuilder": "LLM candidate fallback logical-plan build belongs in PlanningLLMCandidateAdopter",
        "LogicalPlanGuardFlagBuilder": "LLM candidate logical-plan guard analysis belongs in PlanningLLMCandidateAdopter",
        "LogicalPlanValidator": "LLM candidate logical-plan validation belongs in PlanningLLMCandidateAdopter",
        "def _adopt_llm_candidate": "LLM candidate adoption belongs in PlanningLLMCandidateAdopter",
        "def _candidate_notes": "LLM candidate notes belong in PlanningLLMCandidateAdopter",
        "def _baseline_has_substantive_multistep": "LLM candidate strategy guards belong in PlanningLLMCandidateAdopter",
        "def _candidate_strategy": "LLM candidate strategy guards belong in PlanningLLMCandidateAdopter",
        "def _selected_strategy": "LLM candidate strategy guards belong in PlanningLLMCandidateAdopter",
        "def _materialize_llm_logical_plan": "LLM candidate logical-plan materialization belongs in PlanningLLMCandidateAdopter",
        "def _build_rule_logical_plan": "LLM candidate fallback logical-plan build belongs in PlanningLLMCandidateAdopter",
        "def _logical_plan_guard_flags": "LLM candidate logical-plan guard analysis belongs in PlanningLLMCandidateAdopter",
        "def _validate_logical_plan": "LLM candidate logical-plan validation belongs in PlanningLLMCandidateAdopter",
        "def _build_selected_trace": "LLM candidate selected trace belongs in PlanningLLMCandidateAdopter",
        "def _operator_hint_signals": "LLM candidate operator hint signals belong in PlanningLLMCandidateAdopter",
        "llm_plan_candidate_selected": "LLM candidate selected trace belongs in PlanningLLMCandidateAdopter",
        "llm_plan_candidate_generated": "LLM candidate selected trace belongs in PlanningLLMCandidateAdopter",
        "llm_plan_candidate_notes": "LLM candidate selected trace belongs in PlanningLLMCandidateAdopter",
        "llm_plan_steps_derived_from_logical_plan": "LLM candidate selected trace belongs in PlanningLLMCandidateAdopter",
        "llm_logical_plan_selected": "LLM candidate logical-plan selection trace belongs in PlanningLLMCandidateAdopter",
        "llm_logical_plan_fallback": "LLM candidate logical-plan fallback trace belongs in PlanningLLMCandidateAdopter",
        "llm_plan_operator_hint_applied": "LLM candidate operator hint signals belong in PlanningLLMCandidateAdopter",
    }
    forbidden_planning_current_policy_naming_snippets = {
        "兼容同步流程": "logical-plan sync entrypoint is a current PlanningService reuse API, not a compatibility flow",
        "兼容模板链": "compiler fallback should be described as the current deterministic template chain, not a compatibility layer",
        "兼容型表达层": "rule logical_plan is the current planning expression layer, not a compatibility layer",
    }
    violations: list[str] = []
    for line_number, line in enumerate(
        planning_service_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{planning_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "planning LLM candidate parsing belongs in app.application.planning"
            )
        if any(snippet in line for snippet in forbidden_contract_coupling_snippets):
            violations.append(
                f"{planning_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "planning contract checks must be composed via PlanContractService, not inherited"
            )
        for snippet, reason in forbidden_rule_query_snippets.items():
            if snippet in line:
                violations.append(
                    f"{planning_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    f"{reason}"
                )
    if async_selector_path.exists():
        for line_number, line in enumerate(
            async_selector_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            for snippet, reason in forbidden_async_selector_adoption_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{async_selector_path.relative_to(ROOT).as_posix()}:{line_number}: "
                        f"{reason}"
                    )
    if plan_contract_path.exists():
        for line_number, line in enumerate(
            plan_contract_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if "PlanContractMixin" in line:
                violations.append(
                    f"{plan_contract_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "planning contract owner must remain a service, not a mixin"
                )
    if llm_step_materializer_path.exists():
        for line_number, line in enumerate(
            llm_step_materializer_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if "def default_step_dependency_contract" in line:
                violations.append(
                    f"{llm_step_materializer_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "default PlanStep dependency contracts belong in PlanningStepContractPolicy"
                )
    if guard_flag_builder_path.exists():
        forbidden_guard_builder_snippets = (
            "from collections.abc import Callable",
            "conflicting_scope_dimensions: Callable",
            "compiled_dependency_contract_drifts: Callable",
            "contract_service._",
        )
        for line_number, line in enumerate(
            guard_flag_builder_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_guard_builder_snippets):
                violations.append(
                    f"{guard_flag_builder_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "logical plan guard builder must consume PlanContractService as a "
                    "stable contract API, not a callback table or private method surface"
                )
    if logical_plan_validator_path.exists():
        forbidden_validator_snippets = (
            "from collections.abc import Callable",
            "validate_join_requirements: Callable",
            "self.deps.validate_join_requirements",
        )
        for line_number, line in enumerate(
            logical_plan_validator_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(snippet in line for snippet in forbidden_validator_snippets):
                violations.append(
                    f"{logical_plan_validator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                        "logical plan join validation must be owned by PlanningLogicalPlanJoinValidator, "
                        "not callback injection"
                )
    for path in planning_naming_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_planning_current_policy_naming_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _session_storage_current_naming_violations() -> list[str]:
    """Keep current session-row storage policies from being described as legacy payloads."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "core" / "config.py",
        ROOT / "apps" / "api" / "app" / "application" / "result" / "session_result_dataset.py",
        ROOT / "apps" / "api" / "app" / "application" / "query" / "session_state_history.py",
        ROOT / "apps" / "api" / "app" / "application" / "query" / "session_repair_attempts.py",
        ROOT / "apps" / "api" / "app" / "application" / "audit" / "service.py",
        ROOT / "apps" / "api" / "scripts" / "backfill_session_audit_events.py",
        ROOT / "apps" / "api" / "scripts" / "backfill_session_repair_attempts.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "result"
        / "test_session_result_dataset_service.py",
    )
    retired_terms = (
        "legacy_payload",
        "_legacy_payload",
        "legacy_execution_result",
        "recommended_legacy_payload_mode",
        "effective_legacy_payload_mode",
        "session_with_legacy_dataset_payload_count",
        "legacy_execution_result_bytes",
        "session_result_allow_legacy_fallback",
        "session_result_legacy_payload_mode",
        "session_state_history_legacy_tail_limit",
        "session_repair_attempt_legacy_tail_limit",
        "session_audit_log_legacy_tail_limit",
        "trim_legacy_history",
        "trim_legacy_attempts",
        "_trim_legacy_session_events",
        "bounded legacy tail",
        "legacy execution result",
        "backfill legacy",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            normalized_line = line.lower()
            if any(term in normalized_line for term in retired_terms):
                violations.append(
                    f"{relative}:{line_number}: session result/state/audit storage uses "
                    "current session-row payload naming, not legacy payload naming"
                )
    return violations


def _background_task_current_failure_naming_violations() -> list[str]:
    """Keep task recovery and forensics failure categories in current terminology."""

    guarded_paths = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "application"
        / "tasks"
        / "background_task_service.py",
        ROOT
        / "apps"
        / "api"
        / "app"
        / "application"
        / "tasks"
        / "background_task_forensics_service.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "tasks"
        / "test_background_task_forensics_service.py",
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "query"
        / "background_task_errors.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "api" / "test_task_center_api.py",
    )
    retired_terms = (
        "legacy_async_failure",
        "legacy async",
        "legacy_candidates",
        "legacy-failed-session",
        "forensics-task-legacy",
        "forensics-session-legacy",
        "forensics-datasource-legacy",
        "历史异步执行遗留失败",
        "历史失败任务",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            normalized_line = line.lower()
            for term in retired_terms:
                if term.lower() in normalized_line:
                    violations.append(
                        f"{relative}:{line_number}: background task failure forensics must use "
                        "current recovery/failure category naming, not legacy async terminology"
                    )
    return violations


def _operational_current_copy_naming_violations() -> list[str]:
    """Keep operational guidance copy in current historical/stale terminology."""

    guarded_paths = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "application"
        / "training_ops"
        / "builder.py",
        ROOT
        / "apps"
        / "api"
        / "app"
        / "application"
        / "delivery_center"
        / "builder.py",
    )
    retired_phrases = (
        "旧审核不可直接继承",
        "旧待办",
        "旧 approved",
        "旧数字",
        "旧版本结论",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(phrase in line for phrase in retired_phrases):
                violations.append(
                    f"{relative}:{line_number}: operational guidance copy must use current "
                    "historical/stale terminology, not old/legacy wording"
                )
    return violations


def _access_control_security_baseline_naming_violations() -> list[str]:
    """Keep access-control security baseline private deployment keys current."""

    guarded_paths = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "application"
        / "access_control"
        / "security_baseline.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "access_control"
        / "test_security_baseline_service.py",
    )
    retired_terms = {
        "compatible_private_inference": "private deployment checks must use remote_api_inference",
        "兼容接口": "remote API inference copy must describe the current unified API interface",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for term, reason in retired_terms.items():
                if term in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations



def _insight_boundary_violations() -> list[str]:
    insight_service_path = ROOT / "apps" / "api" / "app" / "services" / "insight_service.py"
    if not insight_service_path.exists():
        return []
    forbidden_snippets = (
        "def _insight_executor",
        "extract_json_payload",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        insight_service_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{insight_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "insight LLM candidate parsing belongs in app.application.insight"
            )
    return violations
