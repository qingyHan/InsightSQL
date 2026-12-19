"""治理 SQL 生成、修复、编译和 domain owner 回调边界。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def _sql_generator_boundary_violations() -> list[str]:
    violations: list[str] = []
    guarded_files = (
        ROOT / "apps" / "api" / "app" / "domain" / "sql" / "multi_source_sql_compiler.py",
    )
    forbidden_snippets = ("self.owner", "owner._", "from_owner(")
    for path in guarded_files:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "multi-source compiler must use explicit dependencies instead of owner callbacks"
                )
    retired_dependency_path = (
        ROOT
        / "apps"
        / "api"
        / "app"
        / "domain"
        / "sql"
        / "multi_source_compiler_dependencies.py"
    )
    if retired_dependency_path.exists():
        violations.append(
            f"{retired_dependency_path.relative_to(ROOT).as_posix()}: "
            "multi-source compiler dependencies were retired; the compiler must compose "
            "domain policy objects directly instead of receiving SQLGeneratorService callbacks"
        )
    retired_builder_support_path = (
        ROOT / "apps" / "api" / "app" / "application" / "sql" / "builder_support.py"
    )
    if retired_builder_support_path.exists():
        violations.append(
            f"{retired_builder_support_path.relative_to(ROOT).as_posix()}: "
            "SQLBuilderMixin was retired; deterministic template fallback belongs in "
            "domain/sql/template_draft_compiler.py"
        )
    generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    forbidden_generator_snippets = {
        "SQLCompilerSourceContext.from_inputs": "template fallback source context belongs in SQLTemplateDraftCompiler",
        "prepare_joins(": "template fallback join preparation belongs in SQLTemplateDraftCompiler",
        "build_filter_clauses(": "template fallback predicate construction belongs in SQLTemplateDraftCompiler",
        "build_runtime_filter_clauses(": "template fallback runtime predicates belong in SQLTemplateDraftCompiler",
        "template_generation": "template fallback draft metadata belongs in SQLTemplateDraftCompiler",
        "SQLLogicalPlanSupportPolicy": "logical plan support belongs in SQLLogicalPlanDraftCompiler",
        "SQLLogicalPlanStepResolver": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "SQLLogicalStepCompiler": "logical step compilation belongs in SQLLogicalPlanDraftCompiler",
        "SQLDerivedStepBuilder": "logical derived-step construction belongs in SQLLogicalPlanDraftCompiler",
        "SQLCompilerContractService": "logical dependency contracts belong in SQLLogicalPlanDraftCompiler",
        "def _compile_logical_plan_draft": "logical plan draft compilation belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_plan_supported": "logical plan support belongs in SQLLogicalPlanDraftCompiler",
        "def _unsupported_logical_plan_nodes": "logical plan support belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_plan_is_compatible_with_grounding": "logical grounding compatibility belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_node_for_step": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_step_nodes": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_step_terminal_node_id": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_step_node_chain": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "def _logical_step_cross_step_inputs": "logical plan step resolution belongs in SQLLogicalPlanDraftCompiler",
        "def _mark_logical_plan_compiler_status": "logical compiler status marking belongs in SQLLogicalPlanDraftCompiler",
        "def _build_derived_step": "logical derived-step construction belongs in SQLLogicalPlanDraftCompiler",
        "def _compiled_dependency_contract": "logical dependency contracts belong in SQLLogicalPlanDraftCompiler",
        "def _compiled_dependency_signature": "logical dependency contracts belong in SQLLogicalPlanDraftCompiler",
        "def _compile_logical_sql_step": "logical step compilation belongs in SQLLogicalPlanDraftCompiler",
        "def _compile_multi_source_metric_draft": "multi-source draft compilation belongs in MultiSourceSQLCompiler",
        "def _compile_multi_source_metric_step": "multi-source step compilation belongs in MultiSourceSQLCompiler",
    }
    if generator_path.exists():
        for line_number, line in enumerate(
            generator_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            for snippet, reason in forbidden_generator_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{generator_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _sql_correction_repository_boundary_violations() -> list[str]:
    path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "correction_repository.py"
    test_path = (
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "sql"
        / "test_correction_repository_service.py"
    )
    forbidden_snippets = {
        "from app.application.sql.repair_service import SQLRepairService": (
            "correction repository must depend on SQLRepairArtifactService, not the repair orchestrator"
        ),
        "SQLRepairService(": (
            "correction repository must not instantiate the repair orchestrator"
        ),
    }
    violations: list[str] = []
    if path.exists():
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    retired_test_terms = (
        "legacy fallback",
        "legacy_entry",
        "corr-legacy",
        "legacy-signature",
        "legacy-fix",
    )
    if test_path.exists():
        for line_number, line in enumerate(
            test_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            normalized_line = line.lower()
            if any(term in normalized_line for term in retired_test_terms):
                violations.append(
                    f"{test_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "correction repository fallback recall is a current strategy and "
                    "must not be described as legacy"
                )
    return violations


def _sql_current_fixture_naming_violations() -> list[str]:
    """Keep SQL domain tests from using legacy terminology for current fixtures."""

    guarded_paths = (
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "domain"
        / "sql"
        / "test_sql_empty_result_prune_policy.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "domain"
        / "sql"
        / "test_sql_schema_repair_policy.py",
    )
    retired_terms = ("legacy_orders",)
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(term in line for term in retired_terms):
                violations.append(
                    f"{relative}:{line_number}: SQL domain fixtures must describe current "
                    "empty/missing table scenarios, not legacy table names"
                )
    return violations


def _sql_repair_service_boundary_violations() -> list[str]:
    path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "repair_service.py"
    if not path.exists():
        return []
    forbidden_snippets = {
        "def _table_has_rows": "table presence probing belongs in app.infrastructure.db.table_presence",
        "def _quote_table_name": "dialect identifier quoting belongs in app.infrastructure.db.table_presence",
        "SELECT 1 FROM": "table row-existence probes belong in app.infrastructure.db.table_presence",
        "def _should_attempt_role_scope_step_patch": "step patch eligibility belongs in SQLDraftStepPatchService",
        "def _should_attempt_dependency_drift_step_patch": "step patch eligibility belongs in SQLDraftStepPatchService",
        "def _attempt_role_scope_step_patch": "role-scope step patching belongs in SQLDraftStepPatchService",
        "def _attempt_dependency_drift_step_patch": "dependency-drift step patching belongs in SQLDraftStepPatchService",
        "sql_generator._compile_logical_sql_step": "repair step patching must use SQLDraftStepPatchService instead of SQLGeneratorService private APIs",
        "sql_generator._build_derived_step": "repair step patching must use SQLDraftStepPatchService instead of SQLGeneratorService private APIs",
        "sql_generator._logical_node_for_step": "repair step patching must use SQLDraftStepPatchService instead of SQLGeneratorService private APIs",
        "def _apply_strategy": "repair strategy application belongs in SQLRepairStrategyApplicationService",
        "def _default_strategy_category_sequence": "repair strategy sequencing belongs in SQLRepairStrategyApplicationService",
        "def _merge_strategy_category_sequence": "repair strategy sequencing belongs in SQLRepairStrategyApplicationService",
        "def _prune_empty_tables_for_empty_result": "empty-result repair strategy application belongs in SQLRepairStrategyApplicationService",
        "def _apply_window_repair_category": "window repair category application belongs in SQLRepairStrategyApplicationService",
        "def _extract_active_understanding_guardrails": "repair guardrail strategy application belongs in SQLRepairStrategyApplicationService",
        "def _build_understanding_guardrail_strategy": "repair guardrail strategy application belongs in SQLRepairStrategyApplicationService",
        "def _build_attempt_payload": "repair attempt payload assembly belongs in SQLRepairAttemptPayloadAssembler",
        "def _attach_repair_taxonomy": "repair taxonomy attachment belongs in SQLRepairAttemptPayloadAssembler",
        "build_attempt_taxonomy(": "repair taxonomy construction belongs in SQLRepairAttemptPayloadAssembler",
        "def classify_attempt_": "repair attempt classification belongs in SQLRepairArtifactService",
        "def classify_strategy_categories": "repair strategy classification belongs in SQLRepairArtifactService",
        "def label_for_": "repair taxonomy labels belong in SQLRepairArtifactService",
        "def _draft_signature": "repair draft signature belongs in SQLRepairArtifactService",
        "def _repair_state_signature": "repair state signature belongs in SQLRepairArtifactService",
        "def _build_repair_artifact_summary": "repair artifact summary belongs in SQLRepairArtifactService",
        "def _collect_understanding_guardrails": "understanding guardrail collection belongs in SQLRepairArtifactService",
        "def _detect_window_failure_context": "window failure detection belongs in SQLRepairArtifactService",
        "def _prepare_repair_baseline": "repair baseline preparation belongs in SQLRepairBaselinePreparer",
        "def _clone_semantic_for_repair": "repair semantic cloning belongs in SQLRepairBaselinePreparer",
        "def _prune_unstable_runtime_steps": "runtime step pruning orchestration belongs in SQLRepairBaselinePreparer",
        "def _build_repository_recall": "repair repository recall belongs in SQLRepairRuntimeLoopExecutor",
        "def _execute_repaired_draft": "repaired draft execution belongs in SQLRepairRuntimeLoopExecutor",
        "for attempt_no in range": "runtime retry loop belongs in SQLRepairRuntimeLoopExecutor",
        "seen_signatures": "runtime draft signature de-duplication belongs in SQLRepairRuntimeLoopExecutor",
        "seen_repair_state_signatures": "runtime repair state de-duplication belongs in SQLRepairRuntimeLoopExecutor",
        "recall_strategy_categories(": "repair repository recall belongs in SQLRepairRuntimeLoopExecutor",
        "ExecutionResult.model_validate(payload)": "runtime repair error normalization belongs in SQLRepairRuntimeLoopExecutor",
    }
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}")
    return violations


def _sql_repair_strategy_application_boundary_violations() -> list[str]:
    path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "strategy_application.py"
    if not path.exists():
        return []
    current_policy_naming_paths = (
        ROOT / "apps" / "api" / "app" / "domain" / "sql" / "repair_strategy_policy.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "sql"
        / "test_sql_repair_service.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "application"
        / "query"
        / "test_session_diagnostics_service.py",
    )
    forbidden_snippets = {
        "def default_strategy_category_sequence": (
            "strategy category sequencing belongs in SQLRepairStrategyPolicy"
        ),
        "def merge_strategy_category_sequence": (
            "strategy category sequencing belongs in SQLRepairStrategyPolicy"
        ),
        "def apply_window_repair_category": (
            "window repair category dispatch belongs in SQLRepairStrategyPolicy"
        ),
        "def extract_active_understanding_guardrails": (
            "understanding guardrail extraction belongs in SQLRepairArtifactService"
        ),
        "def build_understanding_guardrail_strategy": (
            "understanding guardrail strategy text belongs in SQLRepairArtifactService"
        ),
    }
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}")
    for current_policy_path in current_policy_naming_paths:
        if not current_policy_path.exists():
            continue
        for line_number, line in enumerate(
            current_policy_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if "以兼容当前执行环境" in line:
                violations.append(
                    f"{current_policy_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "window ranking fallback is a current runtime adaptation policy, "
                    "not a compatibility layer"
                )
    return violations


def _sql_runtime_loop_state_boundary_violations() -> list[str]:
    path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "runtime_loop.py"
    if not path.exists():
        return []

    forbidden_snippets = {
        "seen_signatures": "runtime draft signature de-duplication belongs in SQLRepairRuntimeStateTracker",
        "seen_repair_state_signatures": (
            "runtime repair state de-duplication belongs in SQLRepairRuntimeStateTracker"
        ),
        "_seen_draft_signatures": (
            "runtime draft signature storage belongs in SQLRepairRuntimeStateTracker"
        ),
        "_seen_repair_state_signatures": (
            "runtime repair state storage belongs in SQLRepairRuntimeStateTracker"
        ),
    }
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}")
    return violations


def _domain_owner_callback_violations() -> list[str]:
    domain_root = ROOT / "apps" / "api" / "app" / "domain"
    if not domain_root.exists():
        return []
    violations: list[str] = []
    for path in sorted(domain_root.rglob("*.py")):
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "self.owner" in line or "owner._" in line or "from_owner(" in line:
                violations.append(
                    f"{relative}:{line_number}: domain modules must use explicit dependencies instead of owner callbacks"
                )
    return violations


def _sql_llm_generation_boundary_violations() -> list[str]:
    guarded_files = (
        ROOT / "apps" / "api" / "app" / "application" / "sql" / "builder_support.py",
        ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py",
    )
    forbidden_snippets = (
        "extract_json_payload",
        "def _guard_llm_sql",
        "def _sanitize_llm_sql",
        "def _tables_referenced_in_sql",
        "def _try_build_llm_sql_draft",
        "def _build_sql_generation_variables",
        "def _sql_bind_params_from_request",
        "def _llm(",
        "def _data_policy(",
        "SQLLLMGenerationParser",
        "SQLLLMGenerationGuard",
        "LLMDataPolicyService",
        "LLMService",
        "sql_llm_enabled",
    )
    violations: list[str] = []
    for path in guarded_files:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "SQL LLM fallback belongs in SQLLLMFallbackGenerator"
                )
    return violations


def _sql_compiler_context_boundary_violations() -> list[str]:
    guarded_files = (
        ROOT / "apps" / "api" / "app" / "application" / "sql" / "builder_support.py",
        ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py",
    )
    forbidden_snippets = ("def _build_join_graph",)
    violations: list[str] = []
    for path in guarded_files:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "SQL join graph construction belongs in domain semantic/sql compiler context"
                )
    return violations


def _sql_compiler_join_context_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "def _normalize_join_tables",
        "def _normalize_llm_join_path_payload",
        "def _normalize_join_path_table_set",
        "def _join_path_table_set_from_payload",
        "def _find_graph_edge",
        "def _normalize_join_path_payload_to_edges",
        "def _merge_join_graph",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "logical SQL compiler join context belongs in app.domain.sql"
            )
    return violations


def _sql_compiler_target_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = ("def _resolve_compiler_target_table",)
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "logical SQL compiler target resolution belongs in app.domain.sql"
            )
    return violations


def _sql_compiler_selection_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    selection_path = ROOT / "apps" / "api" / "app" / "domain" / "sql" / "compiler_selection.py"
    forbidden_snippets = (
        "select_parts: list[str] = []",
        "group_by_parts: list[str] = []",
        "skipped_sensitive_dimensions: list[str] = []",
        "skipped_unresolved_dimensions: list[str] = []",
        "metric_aliases: list[str] = []",
    )
    violations: list[str] = []
    if sql_generator_path.exists():
        for line_number, line in enumerate(
            sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped_line = line.strip()
            if any(stripped_line.startswith(snippet) for snippet in forbidden_snippets):
                violations.append(
                    f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "SQL compiler selection policy belongs in app.domain.sql"
                )
    if selection_path.exists():
        for line_number, line in enumerate(
            selection_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if "SQLCompilerSelectionDependencies" in line or "self.dependencies" in line:
                violations.append(
                    f"{selection_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "SQL compiler selection must own stable domain policies directly, "
                    "not receive SQLGeneratorService callbacks"
                )
    return violations


def _sql_compiler_time_window_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "shift_time_range(",
        "t_range_start_",
        "t_range_end_",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "SQL compiler time window resolution belongs in app.domain.sql"
            )
    return violations


def _sql_logical_step_context_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    logical_context_path = (
        ROOT / "apps" / "api" / "app" / "domain" / "sql" / "logical_step_context.py"
    )
    forbidden_snippets = (
        "SQLCompilerSourceContext.from_inputs(",
        "logical_source_tables=list(logical_node.source_tables)",
        "filter_dimension_names =",
        "scope_dimension_names =",
        "self.compiler_join_context_resolver.resolve(logical_node)",
        "self.compiler_selection_builder.build(",
        "self.compiler_time_window_resolver.resolve(",
    )
    violations: list[str] = []
    if sql_generator_path.exists():
        for line_number, line in _function_body_lines(
            sql_generator_path,
            "_compile_logical_sql_step",
        ):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "logical SQL step context preparation belongs in app.domain.sql.logical_step_context"
                )
        retired_context_helpers = (
            "def _resolve_drilldown_dimension",
            "def _build_runtime_bindings",
            "def _coerce_compiler_filters",
            "def _prepare_joins",
        )
        for line_number, line in enumerate(
            sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if any(snippet in line for snippet in retired_context_helpers):
                violations.append(
                    f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "logical SQL context helper policy belongs in app.domain.sql"
                )
    if logical_context_path.exists():
        retired_dependency_fields = (
            "resolve_drilldown_dimension:",
            "build_runtime_bindings:",
            "coerce_compiler_filters:",
            "prepare_joins:",
            "safe_identifier:",
        )
        for line_number, line in enumerate(
            logical_context_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if any(snippet in line for snippet in retired_dependency_fields):
                violations.append(
                    f"{logical_context_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "logical step context must compose SQL domain policy objects, "
                    "not receive SQLGeneratorService callbacks"
                )
    return violations


def _sql_logical_step_compiler_facade_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "SQLLogicalStepContextBuilder",
        "SQLLogicalStepContextDependencies",
        "SQLLogicalBaseStepBuilder",
        "SQLLogicalWrapperStepBuilder",
        "SQLLogicalWindowStepBuilder",
        "SQLLogicalAverageStepBuilder",
        "SQLLogicalShareStepBuilder",
        "SQLLogicalParentStepBuilder",
        "SQLLogicalBaseStepInput",
        "SQLLogicalWrapperStepInput",
        "SQLLogicalWindowStepInput",
        "SQLLogicalAverageStepInput",
        "SQLLogicalShareStepInput",
        "SQLLogicalParentStepInput",
        "SQLCompilerNarrativeContext",
        "SQLCompilerNarrativePolicy",
        "SQLCompilerNodePolicy",
        "SQLCompilerWindowResolver",
        "SQLCompilerWrapperBuilder",
        "SQLHavingPolicy",
        "SQLParentBreakdownPolicy",
        "SQLShareOfTotalPolicy",
        "def _compile_logical_period_comparison_step",
        "def _build_compiler_having_clauses",
        "def _build_compiler_order_by_parts",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "logical SQL step compilation belongs in app.domain.sql.logical_step_compiler; "
                "SQLGeneratorService should only choose the compiler path"
            )
    return violations


def _sql_logical_base_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    forbidden_snippets = (
        "当前问题缺少维度拆分，可能影响归因分析深度",
        "f\"维度为 {', '.join([d for d in dimensions",
    )
    violations: list[str] = []
    if sql_generator_path.exists():
        for line_number, line in _function_body_lines(
            sql_generator_path,
            "_compile_logical_sql_step",
        ):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "plain logical SQL step draft assembly belongs in app.domain.sql.logical_base_step_builder"
                )
    logical_builder_files = (
        "logical_average_step_builder.py",
        "logical_parent_step_builder.py",
        "logical_share_step_builder.py",
        "logical_window_step_builder.py",
        "logical_wrapper_step_builder.py",
    )
    for filename in logical_builder_files:
        path = ROOT / "apps" / "api" / "app" / "domain" / "sql" / filename
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "safe_identifier: Callable" in line or "payload.safe_identifier" in line:
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "logical SQL branch builders must own SQLCompilerIdentifierPolicy "
                    "instead of receiving identifier callbacks from SQLGeneratorService"
                )
    return violations


def _sql_logical_wrapper_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "当前 SQL 通过 CTE 包装聚合结果",
        "当前 SQL 通过子查询包装聚合结果",
        "先在 CTE",
        "先在子查询",
        "compiled_wrapper_type = self._wrap_compiler_sql",
    )
    violations: list[str] = []
    for line_number, line in _function_body_lines(
        sql_generator_path,
        "_compile_logical_sql_step",
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "wrapped logical SQL step draft assembly belongs in app.domain.sql.logical_wrapper_step_builder"
            )
    return violations


def _sql_logical_window_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "当前 SQL 使用窗口函数完成排名",
        "ranked_main",
        "base_result",
        "rank_filter_clause",
        "window_source_sql",
        "w_{step.step_id}_rank_limit",
    )
    violations: list[str] = []
    for line_number, line in _function_body_lines(
        sql_generator_path,
        "_compile_logical_sql_step",
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "window logical SQL step draft assembly belongs in app.domain.sql.logical_window_step_builder"
            )
    return violations


def _sql_logical_average_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "__metric_average",
        "average_filter_clauses",
        "当前 SQL 使用 CTE 计算分组指标均值",
        "再与所有分组平均",
    )
    violations: list[str] = []
    for line_number, line in _function_body_lines(
        sql_generator_path,
        "_compile_logical_sql_step",
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "average-threshold logical SQL step draft assembly belongs in app.domain.sql.logical_average_step_builder"
            )
    return violations


def _sql_logical_share_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "__share_total",
        "share_filter_clauses",
        "share_order_by_parts",
        "当前 SQL 使用 CTE 先计算分组指标和总指标",
        "作为占比分母分区",
        "计算占比。",
    )
    violations: list[str] = []
    for line_number, line in _function_body_lines(
        sql_generator_path,
        "_compile_logical_sql_step",
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "share-of-total logical SQL step draft assembly belongs in app.domain.sql.logical_share_step_builder"
            )
    return violations


def _sql_logical_parent_step_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "__parent_selection",
        "parent_limit_param",
        "parent_order_direction =",
        "父级 TopN",
    )
    violations: list[str] = []
    for line_number, line in _function_body_lines(
        sql_generator_path,
        "_compile_logical_sql_step",
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "parent-limited logical SQL step draft assembly belongs in app.domain.sql.logical_parent_step_builder"
            )
    return violations


def _function_body_lines(path: Path, function_name: str) -> list[tuple[int, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start_index: int | None = None
    for index, line in enumerate(lines):
        if line.startswith(f"    def {function_name}("):
            start_index = index
            break
    if start_index is None:
        return []
    end_index = len(lines)
    for index in range(start_index + 1, len(lines)):
        if lines[index].startswith("    def "):
            end_index = index
            break
    return [
        (line_number, line)
        for line_number, line in enumerate(lines[start_index:end_index], start=start_index + 1)
    ]


def _sql_compiler_window_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "request_window_order_by_spec",
        "window_order_clause",
        "window_partition_fields",
        "window_function_sql = {",
        "outer_order_parts = []",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "logical SQL compiler window spec resolution belongs in app.domain.sql"
            )
    return violations


def _sql_order_policy_boundary_violations() -> list[str]:
    order_policy_path = ROOT / "apps" / "api" / "app" / "domain" / "sql" / "order_policy.py"
    if not order_policy_path.exists():
        return []
    forbidden_snippets = (
        "from collections.abc import Callable",
        "safe_identifier: Callable",
        "safe_identifier=",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        order_policy_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{order_policy_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "SQLOrderPolicy must compose SQLCompilerIdentifierPolicy directly, "
                "not receive identifier callbacks"
            )
    return violations


def _sql_identifier_callback_boundary_violations() -> list[str]:
    sql_domain_root = ROOT / "apps" / "api" / "app" / "domain" / "sql"
    if not sql_domain_root.exists():
        return []
    forbidden_snippets = (
        "from collections.abc import Callable",
        "Callable[",
        "safe_identifier: Callable",
        "qualify_expression: Callable",
        "question_extrema_directions: Callable",
        "safe_identifier=",
        "qualify_expression=",
        "question_extrema_directions=",
    )
    violations: list[str] = []
    for path in sorted(sql_domain_root.rglob("*.py")):
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(snippet in line for snippet in forbidden_snippets):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "SQL domain policies must compose stable policy objects directly, "
                    "not receive identifier/order callbacks from callers"
                )
    return violations


def _sql_compiler_node_policy_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "def _chain_has_node",
        'chain.insert(insert_at, {"node_type": "having"})',
        'chain.append({"node_type": "sort"})',
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "SQL compiler post-node chain policy belongs in app.domain.sql"
            )
    return violations


def _sql_compiler_contract_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        '"source": "logical_plan_compiler"',
        '"compiled_step_graph_signature": compiled_step_graph_signature',
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "logical SQL compiler derived_spec assembly belongs in SQLCompilerContractService"
            )
    return violations


def _sql_compiler_specialized_sql_boundary_violations() -> list[str]:
    sql_generator_path = ROOT / "apps" / "api" / "app" / "application" / "sql" / "generator_service.py"
    if not sql_generator_path.exists():
        return []
    forbidden_snippets = (
        "WITH __metric_groups AS",
        "CROSS JOIN __metric_average",
        "WITH __share_base AS",
        "FROM __share_base b",
        "share_total_sql =",
        "share_join_sql =",
        "WITH __breakdown_base AS",
        "FROM __breakdown_base b",
        "ORDER BY __parent_metric",
        "parent_order_direction = str(",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        sql_generator_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if any(snippet in line for snippet in forbidden_snippets):
            violations.append(
                f"{sql_generator_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "specialized average/share SQL text belongs in the matching domain policy"
            )
    return violations
