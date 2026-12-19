"""Test layout governance checks for repository structure validation."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _evaluation_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    evaluation_test_root = unit_root / "evaluation"
    violations: list[str] = []
    if not unit_root.exists():
        return violations
    for path in sorted(unit_root.glob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        if "from evaluation" in source or "import evaluation" in source:
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: tests importing evaluation must live under "
                "apps/api/tests/unit/evaluation/"
            )
    if not evaluation_test_root.is_dir():
        violations.append("apps/api/tests/unit/evaluation/ is required for evaluation tests")
    return violations


def _unit_root_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    if not unit_root.exists():
        return []
    return [
        f"{path.relative_to(ROOT).as_posix()}: unit tests must live under a bounded test domain"
        for path in sorted(unit_root.glob("test_*.py"))
    ]


def _domain_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_logical_plan_guard_flag_builder.py": "apps/api/tests/unit/domain/planning/",
        "test_logical_plan_validator.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_compiler_risk_policy.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_llm_candidate_normalizer.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_risk_flag_builder.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_routing_policy.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_scope_contract_policy.py": "apps/api/tests/unit/domain/planning/",
        "test_planning_understanding_guardrail_policy.py": "apps/api/tests/unit/domain/planning/",
        "test_sql_ir_compiler.py": "apps/api/tests/unit/domain/planning/",
        "test_execution_domain_services.py": "apps/api/tests/unit/domain/execution/",
        "test_runtime_clarification_service.py": "apps/api/tests/unit/domain/execution/",
        "test_chart_option_factory.py": "apps/api/tests/unit/domain/result/",
        "test_insight_evidence_policy.py": "apps/api/tests/unit/domain/result/",
        "test_result_quality_service.py": "apps/api/tests/unit/domain/result/",
        "test_join_path_policy.py": "apps/api/tests/unit/domain/semantic/",
        "test_semantic_evidence_service.py": "apps/api/tests/unit/domain/semantic/",
        "test_sql_average_threshold_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_compiler_contracts.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_compiler_narrative_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_compiler_node_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_compiler_wrapper_builder.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_derived_step_builder.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_empty_result_prune_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_having_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_ir_preview_service.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_join_planner.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_logical_plan_step_resolver.py": "apps/api/tests/unit/domain/sql/",
        "test_multi_source_sql_compiler.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_order_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_parent_breakdown_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_period_comparison_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_repair_artifacts.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_repair_strategy_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_role_scope_repair_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_runtime_step_prune_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_schema_repair_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_sql_share_of_total_policy.py": "apps/api/tests/unit/domain/sql/",
        "test_understanding_arbitration_contract_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_arbitration_specs.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_clarification_policy.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_condition_arbitration_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_contracts.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_decision_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_domain_services.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_evidence_resolver.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_fast_path_policy.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_scalar_arbitration_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_semantic_arbitration_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_semantic_signal_resolver.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_slot_arbitration_view_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_slot_candidate_service.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_time_resolver.py": "apps/api/tests/unit/domain/understanding/",
        "test_understanding_trace_serialization_service.py": "apps/api/tests/unit/domain/understanding/",
    }
    for filename, target in sorted(retired_root_tests.items()):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: domain tests must live under {target}"
            )
    return violations


def _service_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_approval_queue_review_service.py",
        "test_chart_service.py",
        "test_correction_repository_service.py",
        "test_execution_service.py",
        "test_few_shot_service.py",
        "test_insight_service.py",
        "test_multi_source_sql_compiler.py",
        "test_planning_service.py",
        "test_query_service_approval_guards.py",
        "test_report_export_service.py",
        "test_result_service.py",
        "test_scheduler_service.py",
        "test_security_baseline_service.py",
        "test_session_diagnostics_service.py",
        "test_session_result_dataset_service.py",
        "test_sql_generator_service.py",
        "test_sql_repair_service.py",
        "test_understanding_feedback_adapter.py",
        "test_understanding_service.py",
        "test_understanding_time_guard.py",
        "test_visualization_preference_service.py",
        "test_llm_stage_timeout_fallback.py",
    }
    for filename in sorted(retired_root_tests):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: service tests must live under apps/api/tests/unit/services/"
            )
    if (unit_root / "services" / "test_few_shot_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_few_shot_service.py: few-shot selection "
            "belongs under apps/api/tests/unit/application/llm/"
        )
    if (unit_root / "services" / "test_multi_source_sql_compiler.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_multi_source_sql_compiler.py: multi-source "
            "SQL compiler tests belong under apps/api/tests/unit/domain/sql/"
        )
    if (unit_root / "services" / "test_query_service_approval_guards.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_query_service_approval_guards.py: "
            "QueryService tests belong under apps/api/tests/unit/application/query/"
        )
    if (unit_root / "services" / "test_chart_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_chart_service.py: chart spec rules "
            "belong under apps/api/tests/unit/domain/result/"
        )
    if (unit_root / "services" / "test_session_result_dataset_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_session_result_dataset_service.py: result dataset "
            "storage tests belong under apps/api/tests/unit/application/result/"
        )
    if (unit_root / "services" / "test_execution_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_execution_service.py: execution application "
            "tests belong under apps/api/tests/unit/application/execution/"
        )
    if (unit_root / "services" / "test_result_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_result_service.py: result enrichment rules "
            "belong under apps/api/tests/unit/domain/result/"
        )
    if (unit_root / "services" / "test_insight_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_insight_service.py: insight stage tests "
            "belong under apps/api/tests/unit/application/insight/"
        )
    if (unit_root / "services" / "test_visualization_preference_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_visualization_preference_service.py: visualization "
            "preference tests belong under apps/api/tests/unit/application/result/"
        )
    if (unit_root / "services" / "test_understanding_feedback_adapter.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_understanding_feedback_adapter.py: "
            "understanding feedback adapter tests belong under "
            "apps/api/tests/unit/application/understanding/"
        )
    if (unit_root / "services" / "test_datasource_service_resilience.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_datasource_service_resilience.py: "
            "datasource application tests belong under apps/api/tests/unit/application/datasource/"
        )
    if (unit_root / "services" / "test_semantic_bootstrap_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_semantic_bootstrap_service.py: "
            "semantic application tests belong under apps/api/tests/unit/application/semantic/"
        )
    if (unit_root / "services" / "test_background_task_forensics_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_background_task_forensics_service.py: "
            "background task forensics tests belong under "
            "apps/api/tests/unit/application/tasks/"
        )
    if (unit_root / "services" / "test_approval_queue_review_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_approval_queue_review_service.py: "
            "approval queue review tests belong under "
            "apps/api/tests/unit/application/system_runtime/"
        )
    if (unit_root / "services" / "test_scheduler_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_scheduler_service.py: monitoring scheduler "
            "tests belong under apps/api/tests/unit/application/monitoring/"
        )
    if (unit_root / "services" / "test_security_baseline_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_security_baseline_service.py: security baseline "
            "tests belong under apps/api/tests/unit/application/access_control/"
        )
    if (unit_root / "services" / "test_report_export_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_report_export_service.py: query report export "
            "tests belong under apps/api/tests/unit/application/query/"
        )
    if (unit_root / "services" / "test_sql_generator_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_sql_generator_service.py: SQL generation "
            "tests belong under apps/api/tests/unit/application/sql/"
        )
    if (unit_root / "services" / "test_sql_repair_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_sql_repair_service.py: SQL repair "
            "tests belong under apps/api/tests/unit/application/sql/"
        )
    if (unit_root / "services" / "test_correction_repository_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_correction_repository_service.py: correction "
            "repository tests belong under apps/api/tests/unit/application/sql/"
        )
    if (unit_root / "services" / "test_planning_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_planning_service.py: planning tests belong "
            "under apps/api/tests/unit/application/planning/"
        )
    if (unit_root / "services" / "test_understanding_service.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_understanding_service.py: understanding tests "
            "belong under apps/api/tests/unit/application/understanding/"
        )
    if (unit_root / "services" / "test_understanding_time_guard.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_understanding_time_guard.py: understanding time "
            "guard tests belong under apps/api/tests/unit/application/understanding/"
        )
    if (unit_root / "services" / "test_llm_stage_timeout_fallback.py").exists():
        violations.append(
            "apps/api/tests/unit/services/test_llm_stage_timeout_fallback.py: LLM stage timeout "
            "fallback tests belong under apps/api/tests/unit/application/llm/"
        )
    return violations


def _infrastructure_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_external_database_service.py": "apps/api/tests/unit/infrastructure/db/",
        "test_sql_executor.py": "apps/api/tests/unit/infrastructure/db/",
        "test_llm_data_policy_service.py": "apps/api/tests/unit/infrastructure/llm/",
        "test_llm_service.py": "apps/api/tests/unit/infrastructure/llm/",
        "test_local_llm_service.py": "apps/api/tests/unit/infrastructure/llm/",
        "test_query_event_service.py": "apps/api/tests/unit/infrastructure/events/",
    }
    for filename, target in sorted(retired_root_tests.items()):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: infrastructure tests must live under {target}"
            )
    return violations


def _application_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_few_shot_service.py": "apps/api/tests/unit/application/llm/",
        "test_execution_service.py": "apps/api/tests/unit/application/execution/",
        "test_insight_service.py": "apps/api/tests/unit/application/insight/",
        "test_llm_stage_runner.py": "apps/api/tests/unit/application/llm/",
        "test_llm_stage_timeout_fallback.py": "apps/api/tests/unit/application/llm/",
        "test_datasource_service_resilience.py": "apps/api/tests/unit/application/datasource/",
        "test_background_task_forensics_service.py": "apps/api/tests/unit/application/tasks/",
        "test_approval_queue_review_service.py": "apps/api/tests/unit/application/system_runtime/",
        "test_query_service_approval_guards.py": "apps/api/tests/unit/application/query/",
        "test_query_service_registry.py": "apps/api/tests/unit/application/query/",
        "test_report_export_service.py": "apps/api/tests/unit/application/query/",
        "test_planning_service.py": "apps/api/tests/unit/application/planning/",
        "test_runtime_execution_service.py": "apps/api/tests/unit/application/query/",
        "test_sql_generator_service.py": "apps/api/tests/unit/application/sql/",
        "test_sql_repair_service.py": "apps/api/tests/unit/application/sql/",
        "test_correction_repository_service.py": "apps/api/tests/unit/application/sql/",
        "test_scheduler_service.py": "apps/api/tests/unit/application/monitoring/",
        "test_security_baseline_service.py": "apps/api/tests/unit/application/access_control/",
        "test_session_diagnostics_service.py": "apps/api/tests/unit/application/query/",
        "test_session_result_dataset_service.py": "apps/api/tests/unit/application/result/",
        "test_semantic_bootstrap_service.py": "apps/api/tests/unit/application/semantic/",
        "test_understanding_service.py": "apps/api/tests/unit/application/understanding/",
        "test_understanding_feedback_adapter.py": "apps/api/tests/unit/application/understanding/",
        "test_understanding_time_guard.py": "apps/api/tests/unit/application/understanding/",
        "test_visualization_preference_service.py": "apps/api/tests/unit/application/result/",
    }
    for filename, target in sorted(retired_root_tests.items()):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: application tests must live under {target}"
            )
    return violations


def _query_runtime_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_query_runtime_events.py",
        "test_query_runtime_kernel.py",
    }
    for filename in sorted(retired_root_tests):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: query runtime tests must live under apps/api/tests/unit/query_runtime/"
            )
    return violations


def _modeling_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    violations: list[str] = []
    retired_root_tests = {
        "test_generate_dlcv_bootstrap.py",
        "test_hf_lora_runner.py",
        "test_nl_ir_training_pipeline.py",
        "test_package_understanding_adapter.py",
        "test_runtime_feedback_training_pack.py",
        "test_training_execution_report.py",
        "test_training_launch_bundle.py",
        "test_training_preflight.py",
        "test_training_readiness_bundle.py",
    }
    for filename in sorted(retired_root_tests):
        if (unit_root / filename).exists():
            violations.append(
                f"apps/api/tests/unit/{filename}: modeling tests must live under apps/api/tests/unit/modeling/training/"
            )
    return violations


def _modeling_served_model_id_naming_violations() -> list[str]:
    guarded_paths = [
        ROOT / "modeling" / "training" / "run_nl_ir_pipeline.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "modeling"
        / "training"
        / "test_package_understanding_adapter.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "modeling"
        / "training"
        / "test_training_launch_bundle.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "modeling"
        / "training"
        / "test_nl_ir_training_pipeline.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_evaluate_understanding_adapter.py",
    ]
    retired_literals = (
        "nl-ir-qwen-7b-lora-v1",
        "nl-ir-qwen-7b-lora-combined-v1",
        "nl-ir-test-model-v2",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for literal in retired_literals:
                if literal in line:
                    violations.append(
                        f"{relative}:{line_number}: served_model_id examples must use current/refreshed naming"
                    )
    return violations


def _api_test_layout_violations() -> list[str]:
    unit_root = ROOT / "apps" / "api" / "tests" / "unit"
    if not unit_root.exists():
        return []
    route_test_paths = set(unit_root.glob("test_*_api.py"))
    route_test_paths.update(unit_root.glob("test_*rest_completeness.py"))
    for explicit_name in (
        "test_api_prefix_contract.py",
        "test_api_versioning.py",
        "test_tenant_isolation_endpoints.py",
    ):
        explicit_path = unit_root / explicit_name
        if explicit_path.exists():
            route_test_paths.add(explicit_path)
    return [
        f"{path.relative_to(ROOT).as_posix()}: API route tests belong in apps/api/tests/unit/api/"
        for path in sorted(route_test_paths)
        if path.is_file()
    ]
