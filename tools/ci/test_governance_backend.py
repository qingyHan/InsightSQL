"""Backend pytest purpose and runtime artifact checks for test governance."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON_TEST_ROOT = ROOT / "apps" / "api" / "tests"
PYTHON_TEST_UTILS_ROOT = PYTHON_TEST_ROOT / "utils"

FORBIDDEN_PATHS = (
    ROOT / "old",
    PYTHON_TEST_ROOT / ".runtime",
)

FORBIDDEN_TEST_SUFFIXES = (
    ".db",
    ".log",
    ".sqlite",
    ".sqlite3",
)

TEST_PURPOSE_KEYWORDS = (
    "覆盖",
    "验证",
    "回归",
    "契约",
    "边界",
)

PYTEST_SKIP_REASON_KEYWORDS = (
    "environment unavailable",
    "not available",
    "platform",
    "unavailable",
)

ENGLISH_TEST_SECTION_COMMENT_PREFIXES = (
    "# Test ",
    "# Helper ",
    "# Helper",
    "# Helpers ",
    "# Helpers",
    "# Verify ",
    "# Verify",
)

LARGE_TEST_LINE_THRESHOLD = 1000
LARGE_TEST_FUNCTION_THRESHOLD = 15


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _python_module_docstring(path: Path) -> str:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return ""
    return ast.get_docstring(tree) or ""


def _python_has_module_docstring(path: Path) -> bool:
    return bool(_python_module_docstring(path))


def _has_chinese_text(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _describes_test_purpose(value: str) -> bool:
    return any(keyword in value for keyword in TEST_PURPOSE_KEYWORDS)


def _python_has_xfail_marker(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    return "@pytest.mark.xfail" in text or "pytest.mark.xfail(" in text


def _ast_reason_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value
            for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
    return ""


def _python_skip_policy_violations(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    violations: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if "@pytest.mark.skip" in line or "pytest.mark.skip(" in line:
            violations.append(
                f"{_relative(path)}:{line_number}: pytest skip markers must be removed"
            )

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return violations

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and func.attr == "skip"
            and isinstance(func.value, ast.Name)
            and func.value.id == "pytest"
        ):
            continue
        reason = _ast_reason_text(node.args[0]) if node.args else ""
        normalized_reason = reason.lower()
        if not any(keyword in normalized_reason for keyword in PYTEST_SKIP_REASON_KEYWORDS):
            violations.append(
                f"{_relative(path)}:{node.lineno}: pytest.skip must be limited to "
                "environment/platform unavailable conditions"
            )
    return violations


def _python_test_comment_language_violations(path: Path) -> list[str]:
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(ENGLISH_TEST_SECTION_COMMENT_PREFIXES):
            violations.append(
                f"{_relative(path)}:{line_number}: backend test section comments must be Chinese"
            )
    return violations


def _python_member_docstring_language_violations(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        docstring = ast.get_docstring(node) or ""
        if docstring and not _has_chinese_text(docstring):
            violations.append(
                f"{_relative(path)}:{node.lineno}: backend test member docstring must be Chinese"
            )
    return violations


def _requires_chinese_test_docstring(path: Path) -> bool:
    return path.is_relative_to(PYTHON_TEST_ROOT)


def _backend_test_file_violations(path: Path) -> list[str]:
    if path.is_relative_to(PYTHON_TEST_UTILS_ROOT):
        return [f"test utility modules must not use test_ prefix: {_relative(path)}"]

    violations: list[str] = []
    docstring = _python_module_docstring(path)
    if not docstring:
        violations.append(f"missing backend test purpose docstring: {_relative(path)}")
    elif _requires_chinese_test_docstring(path) and not _has_chinese_text(docstring):
        violations.append(f"backend test purpose docstring must be Chinese: {_relative(path)}")
    elif "覆盖" not in docstring:
        violations.append(
            f"backend test purpose docstring must state coverage scope with `覆盖`: {_relative(path)}"
        )
    elif not _describes_test_purpose(docstring):
        violations.append(
            "backend test purpose docstring must describe coverage/verification "
            f"scope: {_relative(path)}"
        )
    if _python_has_xfail_marker(path):
        violations.append(
            f"xfail tests must be fixed or removed, not kept as expected failures: {_relative(path)}"
        )
    violations.extend(_python_skip_policy_violations(path))
    violations.extend(_python_test_comment_language_violations(path))
    violations.extend(_python_member_docstring_language_violations(path))
    violations.extend(_large_backend_test_boundary_violations(path, docstring))
    return violations


def _python_test_function_count(path: Path) -> int:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return 0
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name.startswith("test_")
    )


def _large_backend_test_boundary_violations(path: Path, docstring: str) -> list[str]:
    line_count = len(path.read_text(encoding="utf-8").splitlines())
    test_count = _python_test_function_count(path)
    if line_count < LARGE_TEST_LINE_THRESHOLD or test_count < LARGE_TEST_FUNCTION_THRESHOLD:
        return []
    missing_terms = [
        term
        for term in ("职责边界", "不覆盖")
        if term not in docstring
    ]
    if not missing_terms:
        return []
    return [
        f"{_relative(path)}: large backend test files must document responsibility "
        f"boundary and non-coverage scope; missing {', '.join(missing_terms)}"
    ]


def _backend_package_docstring_violations(path: Path) -> list[str]:
    docstring = _python_module_docstring(path)
    if not docstring:
        return [f"missing backend test package purpose docstring: {_relative(path)}"]
    if not _has_chinese_text(docstring):
        return [f"backend test package purpose docstring must be Chinese: {_relative(path)}"]
    return []


def _backend_test_utility_violations(path: Path) -> list[str]:
    docstring = _python_module_docstring(path)
    if not docstring:
        return [f"missing test utility purpose docstring: {_relative(path)}"]
    if not _has_chinese_text(docstring):
        return [f"test utility purpose docstring must be Chinese: {_relative(path)}"]
    if not _describes_test_purpose(docstring):
        return [
            "test utility purpose docstring must describe coverage/verification "
            f"scope: {_relative(path)}"
        ]
    retired_utility_terms = ("兼容层", "legacy helper", "legacy utility")
    for term in retired_utility_terms:
        if term in docstring:
            return [
                "test utility purpose docstring must use current helper/adapter "
                f"terminology, not `{term}`: {_relative(path)}"
            ]
    return []


def _backend_conftest_violations(path: Path) -> list[str]:
    violations: list[str] = []
    if not _python_has_module_docstring(path):
        violations.append(f"missing backend test purpose docstring: {_relative(path)}")
    elif not _has_chinese_text(_python_module_docstring(path)):
        violations.append(f"backend test purpose docstring must be Chinese: {_relative(path)}")
    elif not _describes_test_purpose(_python_module_docstring(path)):
        violations.append(
            "backend test purpose docstring must describe coverage/verification "
            f"scope: {_relative(path)}"
        )
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if "import" in line and "兼容" in line:
            violations.append(
                f"{_relative(path)}:{line_number}: conftest import anchors must be "
                "described as current test support entrypoints, not compatibility"
            )
    violations.extend(_python_member_docstring_language_violations(path))
    return violations


def _result_compare_prefix_policy_naming_violations() -> list[str]:
    path = PYTHON_TEST_ROOT / "unit" / "evaluation" / "test_result_compare_prefix.py"
    if not path.exists():
        return []
    retired_terms = ("保持向后兼容", "backward compatibility")
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if any(term in line for term in retired_terms):
            violations.append(
                f"{_relative(path)}:{line_number}: result compare prefix default policy "
                "is the current strict row-count policy, not backward compatibility"
            )
    return violations


def _audit_request_id_contract_naming_violations() -> list[str]:
    path = PYTHON_TEST_ROOT / "unit" / "infrastructure" / "migrations" / (
        "test_alembic_incremental_migration.py"
    )
    if not path.exists():
        return []
    retired_terms = (
        "不抛错，向后兼容",
        "向后兼容",
        "backward compatibility",
    )
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if "request_id" not in line:
            continue
        if any(term in line for term in retired_terms):
            violations.append(
                f"{_relative(path)}:{line_number}: audit request_id NULL behavior is "
                "the current audit contract, not backward compatibility"
            )
    return violations


def _runtime_artifact_cleanup_current_naming_violations() -> list[str]:
    path = PYTHON_TEST_ROOT / "unit" / "runtime" / "test_runtime_artifact_cleanup.py"
    if not path.exists():
        return []
    retired_terms = (
        "旧的残留",
        "旧的 stale",
    )
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if any(term in line for term in retired_terms):
            violations.append(
                f"{_relative(path)}:{line_number}: runtime artifact cleanup tests must "
                "describe stale artifacts as expired/current cleanup targets"
            )
    return violations


def _api_test_current_support_comment_violations() -> list[str]:
    guarded_paths = (
        PYTHON_TEST_ROOT / "unit" / "api" / "test_app_middleware_stack.py",
    )
    retired_terms = {
        "gzip 兼容": "gzip middleware behavior is current compression support",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for term, reason in retired_terms.items():
                if term in line:
                    violations.append(f"{_relative(path)}:{line_number}: {reason}")
    return violations


def _api_test_application_owner_violations() -> list[str]:
    api_test_root = PYTHON_TEST_ROOT / "unit" / "api"
    forbidden_snippets = {
        "reconcile_async_failure_state_drift(": (
            "async failure drift reconciliation is an application/query service "
            "owner and must not be tested through query API tests"
        ),
        "visualization_preference_service.build_context(": (
            "visualization preference context building is an application/result "
            "service owner and must not be tested through query API tests"
        ),
        "test_tenant_ready_services_scope_datasources_and_sessions": (
            "tenant-scoped datasource/query service behavior belongs under "
            "application tests, not API dependency tests"
        ),
        "test_datasource_service_list_requires_actor_to_filter_tenants": (
            "DatasourceService tenant filtering belongs under application/datasource "
            "tests, not endpoint regression tests"
        ),
        "from app.application.datasource.service import DatasourceService": (
            "DatasourceService direct behavior belongs under application/datasource tests"
        ),
        "from app.application.query.service import QueryService": (
            "QueryService direct behavior belongs under application/query tests"
        ),
        "from app.application.query_service_registry import query_service_registry": (
            "API tests must use route dependency_overrides instead of reaching "
            "into the application query service registry"
        ),
        "query_service.understanding_service.llm_service": (
            "understanding LLM wiring belongs under application/understanding or "
            "LLM owner tests; API tests must use route dependency_overrides"
        ),
        "query_service.planning_service.llm_service": (
            "planning LLM wiring belongs under application/planning or LLM owner "
            "tests; API tests must use route dependency_overrides"
        ),
        "query_service.insight_service.llm_service": (
            "insight LLM wiring belongs under application/insight or LLM owner "
            "tests; API tests must use route dependency_overrides"
        ),
        "query_service.settings.llm_backend": (
            "runtime backend selection belongs under application/LLM owner tests; "
            "API tests must not mutate QueryService settings"
        ),
        "from app.application.query.session_lifecycle import SessionLifecycleService": (
            "SessionLifecycleService direct behavior belongs under application/query tests"
        ),
        "from app.application.tasks.background_task_service import BackgroundTaskService": (
            "BackgroundTaskService direct behavior belongs under application/tasks tests"
        ),
        "test_background_task_service_reuses_idempotent_task_and_records_state_transitions": (
            "BackgroundTaskService idempotent submit behavior belongs under "
            "application/tasks tests, not system-runtime API tests"
        ),
        "test_parse_time_range_": (
            "time parser behavior belongs under unit/utils tests, not request-context API tests"
        ),
        "test_normalize_time_range_payload_": (
            "time range payload normalization belongs under unit/utils tests, "
            "not request-context API tests"
        ),
        "test_settings_validate_runtime_": (
            "Settings.validate_runtime behavior belongs under unit/core settings tests, "
            "not request-context API tests"
        ),
        ".validate_runtime()": (
            "runtime settings validation belongs under unit/core settings tests, "
            "not API tests"
        ),
        "test_query_session_briefing_exposes_high_scan_guard_blocker": (
            "SessionBriefingService guard blocker details belong under "
            "application/query tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_exposes_scope_conflict_guard_guidance": (
            "SessionBriefingService role-scope guidance belongs under "
            "application/query tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_exposes_unenforceable_role_scope_guard_guidance": (
            "SessionBriefingService role-scope guidance belongs under "
            "application/query tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_exposes_understanding_low_confidence_risk": (
            "SessionBriefingService low-confidence guidance belongs under "
            "application/query tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_exposes_role_scope_": (
            "SessionBriefingService role-scope guidance belongs under "
            "application/query tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_tracks_compiled_plan_segment_as_review_warning": (
            "compiled-plan briefing classification belongs under application/query "
            "tests, not API tests with planning monkeypatches"
        ),
        "test_query_session_briefing_exposes_approval_diagnostics": (
            "SessionDiagnosticsService approval metric details belong under "
            "application/query owner tests; API tests should assert briefing "
            "endpoint shape only"
        ),
        'metrics["approval_attention_level"]': (
            "approval diagnostics metrics belong under application/query owner "
            "tests, not query API endpoint tests"
        ),
        'metrics["approval_sensitive_field_count"]': (
            "approval diagnostics metrics belong under application/query owner "
            "tests, not query API endpoint tests"
        ),
        '"approval_compiled_wrapper_chain_step_count" in payload["trace_summary"]': (
            "evidence trace compiled-operator diagnostics belong under "
            "application/query owner tests, not API export smoke tests"
        ),
        '"top_compiled_wrapper_chain" in payload["trace_summary"]': (
            "evidence trace compiled-operator diagnostics belong under "
            "application/query owner tests, not API export smoke tests"
        ),
        '"latest_window_repair_reason" in payload["trace_summary"]': (
            "evidence trace repair diagnostics belong under application/query owner "
            "tests, not API export smoke tests"
        ),
        '"role_scope_alignment_scope_counts" in payload["trace_summary"]': (
            "evidence trace role-scope diagnostics belong under application/query "
            "owner tests, not API export smoke tests"
        ),
        '"slot_candidates" in payload["session"]["understanding_trace"]': (
            "raw understanding trace details belong under understanding/query owner "
            "tests, not API export smoke tests"
        ),
        '"planning_signal_trace" in payload["session"]["grounded_context"]': (
            "raw planning trace details belong under planning/query owner tests, "
            "not API export smoke tests"
        ),
        "test_query_session_approval_is_blocked_by_high_scan_guard": (
            "approval guard classification belongs under application/query tests; "
            "API tests should use real endpoint-visible guard scenarios"
        ),
        "test_query_session_approval_task_is_blocked_by_high_scan_guard": (
            "approval task guard classification belongs under application/query tests; "
            "API tests should use real endpoint-visible guard scenarios"
        ),
        "test_query_session_allows_execution_with_compiled_": (
            "compiled logical-plan drift generation and review classification belong "
            "under application/planning and application/query owner tests, not API "
            "tests with SQL generator or planning LLM monkeypatches"
        ),
        "test_query_session_preflight_realigns_primary_target_table_drift_from_scope_allowed_main_object": (
            "role-scope primary target drift realignment is already covered by "
            "application/sql and application/planning owner tests; API tests should "
            "avoid duplicate SQL generator and grounding monkeypatch flows"
        ),
        "test_query_session_preflight_prefers_step_patch_for_role_scope": (
            "role-scope step-patch strategy selection belongs under application/sql "
            "tests, not API tests with SQL generator and grounding monkeypatches"
        ),
        "test_query_session_blocks_when_final_sql_targets_tables_outside_role_scope": (
            "role-scope SQL target table gap guard generation belongs under "
            "application/planning tests and hard-block classification belongs under "
            "application/query tests, not API tests with SQL generator monkeypatches"
        ),
        "test_query_session_preflight_realigns_followup_step_target_table_drift_from_scope_allowed_main_object": (
            "role-scope follow-up step target drift realignment belongs under "
            "application/sql and application/planning owner tests, not duplicate API "
            "tests with SQL generator and grounding monkeypatches"
        ),
        "test_query_session_preflight_realigns_role_scope_target_drift_before_approval": (
            "role-scope primary target preflight realignment belongs under "
            "application/sql and application/planning owner tests, not API tests "
            "with SQL generator and grounding monkeypatches"
        ),
        "test_query_session_preflight_realigns_derived_step_depends_on_drifted_source_step": (
            "role-scope derived source-step realignment belongs under "
            "application/sql and application/planning owner tests, not API tests "
            "with SQL generator and grounding monkeypatches"
        ),
        "test_query_session_runtime_prefers_step_patch_for_wrapper_chain_drift": (
            "operator-chain step-patch strategy selection belongs under "
            "application/sql repair owner tests; API tests should keep endpoint-visible "
            "runtime repair behavior only"
        ),
        "test_query_session_runtime_repairs_post_node_chain_drifted_main_step": (
            "post-node operator-chain drift detection and repair details belong "
            "under application/planning and application/sql owner tests; one "
            "endpoint-visible runtime repair API sample is enough"
        ),
        "test_query_session_runtime_repairs_wrapper_chain_drifted_main_step": (
            "wrapper-chain runtime drift detection and repair details belong "
            "under application/planning and application/sql owner tests; API "
            "tests should assert endpoint-visible runtime repair completion only"
        ),
        "test_query_session_runtime_repair_reports_success_after_approval": (
            "wrapper-chain runtime drift samples that require planning LLM fakes "
            "and direct compiled draft mutation belong under planning, query, or "
            "SQL owner tests, not query API endpoint tests"
        ),
        "test_query_session_runtime_repairs_dependency_contract_drifted_aggregate_rollup": (
            "dependency-contract runtime repair internals belong under planning, "
            "execution, and SQL repair owner tests; API tests should assert "
            "endpoint-visible execution after repair"
        ),
        "test_query_session_runtime_repairs_cross_step_input_drifted_aggregate_rollup": (
            "cross-step input runtime repair internals belong under planning, "
            "execution, and SQL repair owner tests; API tests should assert "
            "endpoint-visible execution after repair"
        ),
        "test_query_session_runtime_repairs_cross_step_input_drifted_comparison_step": (
            "comparison cross-step runtime repair internals belong under planning, "
            "execution, and SQL repair owner tests; API tests should assert "
            "endpoint-visible execution after repair"
        ),
        "test_query_session_runtime_repairs_source_step_graph_drifted_comparison_step": (
            "source-step graph repair contracts belong under planning and "
            "execution owner tests; API tests should assert endpoint-visible "
            "runtime repair completion only"
        ),
        "test_query_session_runtime_repair_keeps_aggregate_rollup_executable": (
            "runtime dependency-contract drift samples that mutate sql_draft_json "
            "belong under execution/planning/SQL owner tests, not query API tests"
        ),
        "test_query_session_runtime_repair_keeps_cross_step_aggregate_rollup_executable": (
            "runtime cross-step input drift samples that mutate compiled drafts "
            "belong under execution/planning/SQL owner tests, not query API tests"
        ),
        "test_query_session_runtime_repair_keeps_comparison_rollup_executable": (
            "runtime comparison-rollup drift samples that mutate compiled drafts "
            "belong under execution/planning/SQL owner tests, not query API tests"
        ),
        "test_query_session_runtime_repair_reports_source_graph_success_after_approval": (
            "runtime source-step graph drift samples that mutate compiled drafts "
            "belong under execution/planning/SQL owner tests, not query API tests"
        ),
        'aggregate_step["derived_spec"]["compiled_dependency_contract"] =': (
            "compiled dependency-contract drift mutation belongs under execution "
            "or planning owner tests, not query API endpoint tests"
        ),
        'aggregate_step["derived_spec"]["compiled_dependency_signature"] =': (
            "compiled dependency signature mutation belongs under execution or "
            "planning owner tests, not query API endpoint tests"
        ),
        'aggregate_step["derived_spec"]["compiled_cross_step_input_nodes"] =': (
            "compiled cross-step input mutation belongs under execution or "
            "planning owner tests, not query API endpoint tests"
        ),
        'comparison_step["derived_spec"]["compiled_cross_step_input_nodes"] =': (
            "comparison-rollup compiled cross-step mutation belongs under "
            "execution or planning owner tests, not query API endpoint tests"
        ),
        'comparison_step["derived_spec"]["compiled_source_step_graph_contracts"] =': (
            "compiled source-step graph mutation belongs under execution or "
            "planning owner tests, not query API endpoint tests"
        ),
        'comparison_step["derived_spec"]["compiled_source_step_graph_signature"] =': (
            "compiled source-step graph signature mutation belongs under "
            "execution or planning owner tests, not query API endpoint tests"
        ),
        '(main_step.get("derived_spec") or {}).get("compiled_step_graph_signature")': (
            "compiled step graph drift setup belongs under execution or planning "
            "owner tests, not query API endpoint tests"
        ),
        "FakeLocalPlanningMainPostChainLLMService": (
            "API tests should not reintroduce a planning-only post-node-chain fake "
            "service; use application/planning owner tests for post-node chain "
            "materialization"
        ),
        "FakeLocalPlanningMainWrapperChainLLMService": (
            "API tests should not reintroduce a planning-only wrapper-chain fake "
            "service; use application/planning owner tests for wrapper-chain "
            "materialization"
        ),
        "FakeRuntimeRepairPlanningLLMService": (
            "API tests should not reintroduce runtime-repair-only planning LLM "
            "fakes; use application/planning and application/sql owner tests"
        ),
        'main_step["derived_spec"]["compiled_wrapper_chain"]': (
            "compiled wrapper-chain drift mutation belongs under planning/query "
            "or SQL owner tests, not query API endpoint tests"
        ),
        "compiled_wrapper_chain_drift": (
            "compiled wrapper-chain drift guard codes belong under planning/query "
            "owner tests, not query API endpoint tests"
        ),
        "wrapper / post operator chain": (
            "operator-chain strategy wording belongs under SQL repair owner tests, "
            "not query API endpoint tests"
        ),
        'runtime_attempt["strategy"]': (
            "runtime repair strategy wording belongs under SQL repair owner tests, "
            "not query API endpoint tests"
        ),
        'runtime_attempt["categories"]': (
            "runtime repair taxonomy belongs under SQL repair owner tests, not "
            "query API endpoint tests"
        ),
        'attempt.get("strategy"': (
            "repair strategy wording belongs under SQL repair owner tests, not "
            "query API endpoint tests"
        ),
        'attempt.get("categories"': (
            "repair taxonomy belongs under SQL repair owner tests, not query "
            "API endpoint tests"
        ),
        '["repair_attempts"][-1]["strategy"]': (
            "repair strategy wording belongs under SQL repair owner tests, not "
            "query API endpoint tests"
        ),
        '["repair_attempts"][-1]["categories"]': (
            "repair taxonomy belongs under SQL repair owner tests, not query "
            "API endpoint tests"
        ),
        "依赖/算子链漂移仅重编译受影响的 SQL/派生步骤": (
            "operator-chain strategy wording belongs under SQL repair owner tests, "
            "not query API endpoint tests"
        ),
        "test_query_session_runtime_prefers_step_patch_for_source_step_graph": (
            "source-step graph step-patch strategy selection belongs under "
            "application/sql repair owner tests; API tests should keep endpoint-visible "
            "runtime repair behavior only"
        ),
        "test_query_session_accepts_llm_main_step_wrapper_chain_into_logical_plan": (
            "LLM main-step wrapper chain materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "test_query_session_accepts_llm_main_step_post_node_chain_into_logical_plan": (
            "LLM main-step post-node chain materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "test_query_session_accepts_llm_main_complex_operator_chain": (
            "LLM complex operator-chain materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "test_query_session_accepts_llm_main_nested_complex_operator_chain": (
            "LLM nested operator-chain materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "test_query_session_accepts_llm_logical_nodes_into_logical_plan": (
            "LLM logical_nodes materialization belongs under application/planning "
            "owner tests, not API tests with planning LLM monkeypatches"
        ),
        "test_query_session_accepts_llm_multistep_logical_nodes_into_logical_plan": (
            "LLM multistep logical_nodes materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "test_query_session_executes_multistep_nested_logical_nodes_into_comparison_rollup": (
            "LLM nested logical_nodes materialization, compiled source graph "
            "contracts, and comparison-rollup execution are covered by "
            "application/planning, domain/sql, and endpoint-visible natural API "
            "tests; do not reintroduce this mixed-owner API test"
        ),
        'session["query_plan"]["planning_signal_trace"]': (
            "planning signal trace details belong under application/planning "
            "owner tests, not query API endpoint tests"
        ),
        'assert aggregate_step["derived_spec"]["compiled_dependency_signature"]': (
            "compiled dependency signatures belong under domain/sql or planning "
            "owner tests, not natural query API endpoint tests"
        ),
        'assert aggregate_step["derived_spec"]["compiled_cross_step_input_nodes"]': (
            "compiled cross-step input nodes belong under domain/sql, execution, "
            "or planning owner tests, not natural query API endpoint tests"
        ),
        'assert aggregate_step["derived_spec"]["compiled_source_step_graph_contracts"]': (
            "compiled source-step graph contracts belong under planning/execution "
            "owner tests, not natural query API endpoint tests"
        ),
        'assert aggregate_step["derived_spec"]["compiled_terminal_node_type"]': (
            "compiled terminal node details belong under planning/domain owner "
            "tests, not query API endpoint tests"
        ),
        'aggregate_step["derived_spec"]["compiled_step_graph_signature"]': (
            "compiled step graph signatures belong under planning/execution "
            "owner tests, not natural query API endpoint tests"
        ),
        'assert comparison_rollup_step["derived_spec"]["compiled_dependency_signature"]': (
            "comparison-rollup compiled dependency signatures belong under "
            "domain/sql owner tests, not natural query API endpoint tests"
        ),
        'assert comparison_rollup_step["derived_spec"]["compiled_cross_step_input_nodes"]': (
            "comparison-rollup compiled cross-step input nodes belong under "
            "domain/sql or execution owner tests, not query API endpoint tests"
        ),
        'assert comparison_rollup_step["derived_spec"]["compiled_source_step_graph_contracts"]': (
            "comparison-rollup source-step graph contracts belong under "
            "planning/execution owner tests, not query API endpoint tests"
        ),
        'assert comparison_rollup_step["derived_spec"]["compiled_terminal_node_type"]': (
            "comparison-rollup compiled terminal node details belong under "
            "planning/domain owner tests, not query API endpoint tests"
        ),
        'comparison_rollup_step["derived_spec"]["compiled_step_graph_signature"]': (
            "comparison-rollup compiled step graph signatures belong under "
            "planning/execution owner tests, not natural query API endpoint tests"
        ),
        "test_query_session_builds_ranking_sort_node_and_executes_sorted_results": (
            "ranking sort-node materialization belongs under application/planning "
            "owner tests; query API tests should assert endpoint-visible ranking results"
        ),
        "test_query_session_builds_limit_node_for_top_n_ranking_question": (
            "ranking limit-node materialization belongs under application/planning "
            "owner tests; query API tests should assert endpoint-visible top-N results"
        ),
        "test_query_session_builds_partitioned_window_node_for_grouped_top_question": (
            "partitioned window-node materialization belongs under application/planning "
            "owner tests; query API tests should assert endpoint-visible grouped ranking results"
        ),
        "test_query_session_builds_partitioned_window_node_for_grouped_bottom_n_question": (
            "partitioned bottom-N window materialization belongs under "
            "application/planning owner tests, not query API endpoint tests"
        ),
        "test_query_session_builds_rank_window_node_for_grouped_ties_question": (
            "rank window-node materialization belongs under application/planning "
            "owner tests; query API tests should assert endpoint-visible tie-aware results"
        ),
        "test_query_session_builds_dense_rank_window_node_for_dense_ranking_question": (
            "dense-rank window-node materialization belongs under application/planning "
            "owner tests; query API tests should assert endpoint-visible ranking results"
        ),
        "test_query_session_builds_partitioned_dense_rank_window_node_for_grouped_dense_ranking_question": (
            "partitioned dense-rank window-node materialization belongs under "
            "application/planning owner tests, not query API endpoint tests"
        ),
        "test_query_session_builds_having_node_for_metric_threshold_question": (
            "having-node materialization belongs under application/planning owner "
            "tests; query API tests should assert endpoint-visible threshold filtering"
        ),
        'sort_nodes = [node for node in logical_nodes if node["node_type"] == "sort"]': (
            "logical sort-node structure belongs under application/planning owner "
            "tests, not query API endpoint tests"
        ),
        'limit_nodes = [node for node in logical_nodes if node["node_type"] == "limit"]': (
            "logical limit-node structure belongs under application/planning owner "
            "tests, not query API endpoint tests"
        ),
        'window_nodes = [node for node in logical_nodes if node["node_type"] == "window"]': (
            "logical window-node structure belongs under application/planning owner "
            "tests, not query API endpoint tests"
        ),
        'having_nodes = [node for node in logical_nodes if node["node_type"] == "having"]': (
            "logical having-node structure belongs under application/planning owner "
            "tests, not query API endpoint tests"
        ),
        'session["query_plan"]["logical_plan"]["compiler_supported"]': (
            "logical-plan compiler diagnostics belong under planning owner tests, "
            "not query API endpoint tests"
        ),
        'session["query_plan"]["logical_plan"]["fallback_reason"]': (
            "logical-plan fallback diagnostics belong under planning owner tests, "
            "not query API endpoint tests"
        ),
        "FakeLocalPlanningMultiStepNestedLogicalNodesLLMService": (
            "API tests should not reintroduce planning-only nested logical_nodes "
            "fake services; use application/planning owner tests for LLM "
            "logical plan materialization"
        ),
        "test_query_session_accepts_llm_planning_operator_hints_into_logical_plan": (
            "LLM operator-hint materialization belongs under application/planning "
            "owner tests, not API tests with planning LLM monkeypatches"
        ),
        "test_query_session_accepts_llm_main_step_operator_hints_into_logical_plan": (
            "LLM main-step operator-hint materialization belongs under "
            "application/planning owner tests, not API tests with planning LLM "
            "monkeypatches"
        ),
        "FakeLocalPlanningWrapperLLMService": (
            "API tests should not reintroduce planning-only LLM wrapper-node fake "
            "services; use application/planning owner tests for operator hints"
        ),
        "FakeLocalPlanningMainWrapperLLMService": (
            "API tests should not reintroduce planning-only main-step wrapper fake "
            "services; use application/planning owner tests for operator hints"
        ),
        "test_query_session_accepts_llm_planning_candidate_trace_and_steps": (
            "LLM planning candidate selection and planning_signal_trace details "
            "belong under application/planning owner tests, not query API tests"
        ),
        '"llm_plan_candidate_selected"': (
            "LLM planning candidate selection details belong under "
            "application/planning owner tests, not query API tests"
        ),
        "test_query_session_accepts_local_llm_understanding_trace_and_canonical_ir": (
            "local LLM understanding trace and canonical IR details belong under "
            "application/understanding owner tests; API tests should keep only "
            "endpoint-visible local-hybrid behavior"
        ),
        "test_query_session_exposes_fallback_understanding_trace": (
            "understanding fallback provider/reason details belong under "
            "application/understanding or LLM owner tests, not query API tests"
        ),
        "FakeFallbackUnderstandingLLMService": (
            "API tests should not reintroduce fallback-only understanding LLM "
            "services; use application/understanding or LLM owner tests"
        ),
        'session["understanding_trace"]["provider"] == "openai"': (
            "fallback provider selection details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'session["understanding_trace"]["used_fallback"]': (
            "understanding fallback trace flags belong under application/LLM "
            "owner tests, not query API tests"
        ),
        'session["understanding_trace"]["reason"]': (
            "understanding fallback reason details belong under application/LLM "
            "owner tests, not query API tests"
        ),
        'snapshot["payload"]["understanding_trace"]["provider"]': (
            "WebSocket API tests should verify event protocol and state flow, "
            "not provider internals from understanding trace"
        ),
        'snapshot["payload"]["understanding_trace"]["used_fallback"]': (
            "WebSocket API tests should verify event protocol and state flow, "
            "not fallback flags from understanding trace"
        ),
        "test_query_session_websocket_includes_local_trace_snapshot_and_events": (
            "local-hybrid LLM trace event collection belongs under application/LLM "
            "owner tests; query API WebSocket tests should keep snapshot and state "
            "flow protocol coverage"
        ),
        'if event["event_type"] == "llm_stage_trace":': (
            "LLM stage trace event internals belong under application/LLM owner "
            "tests, not query API WebSocket endpoint tests"
        ),
        "test_query_session_approval_task_failure_marks_session_failed": (
            "async approval-task failure marking belongs under application/query "
            "command owner tests; API tests should keep successful task creation "
            "and endpoint response coverage"
        ),
        "query_sessions_route.query_commands.command_service.execute_prepared_session": (
            "query API tests must not monkeypatch the route command-service tree; "
            "exercise command failure handling under application/query owner tests"
        ),
        "query_sessions.query_commands =": (
            "query-sessions API tests must use FastAPI dependency_overrides for "
            "query route use cases instead of mutating module-level facade globals"
        ),
        "query_sessions.query_sessions =": (
            "query-sessions API tests must use FastAPI dependency_overrides for "
            "query route use cases instead of mutating module-level facade globals"
        ),
        "query_sessions.query_feedback =": (
            "query-sessions API tests must use FastAPI dependency_overrides for "
            "query route use cases instead of mutating module-level facade globals"
        ),
        "query_sessions.query_suggestions =": (
            "query-sessions API tests must use FastAPI dependency_overrides for "
            "query route use cases instead of mutating module-level facade globals"
        ),
        "query_sessions.query_exports =": (
            "query-sessions API tests must use FastAPI dependency_overrides for "
            "query route use cases instead of mutating module-level facade globals"
        ),
        "query_sessions.background_task_service =": (
            "query-sessions API tests must override get_background_task_service "
            "instead of mutating the route module singleton"
        ),
        "query_sessions.query_event_broker =": (
            "query-sessions API tests must override get_query_event_broker instead "
            "of mutating the route module singleton"
        ),
        "failing_execute_prepared_session": (
            "async execution failure fakes belong under application/query command "
            "owner tests, not query API endpoint tests"
        ),
        "local_llm.service =": (
            "local-llm API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "local_llm.runtime_service =": (
            "local-llm API tests must use FastAPI dependency_overrides for runtime "
            "service injection instead of mutating module-level globals"
        ),
        "alerts.service =": (
            "alerts API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "alerts.monitor_service =": (
            "alerts API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "monitor_rules.service =": (
            "monitor-rules API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "monitor_rules.monitor_service =": (
            "monitor-rules API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "runtime_feedback.runtime_feedback_service =": (
            "runtime-feedback API tests must use FastAPI dependency_overrides "
            "for route services instead of mutating module-level service globals"
        ),
        "tasks.background_task_service =": (
            "tasks API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "tasks.task_center_metrics_service =": (
            "tasks API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "tasks.operational_export_service =": (
            "tasks API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "tasks.operational_archive_package_builder =": (
            "tasks API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "access_control.access_control_dependencies =": (
            "access-control API tests must use FastAPI dependency_overrides for "
            "route dependencies instead of mutating module-level service globals"
        ),
        "access_control.operational_export_service =": (
            "access-control API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "access_control.llm_data_policy_service =": (
            "access-control API tests must override get_access_control_dependencies "
            "instead of mutating module-level service globals"
        ),
        "access_control.security_baseline_service =": (
            "access-control API tests must override get_access_control_dependencies "
            "instead of mutating module-level service globals"
        ),
        "datasources.service =": (
            "datasources API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "datasources.profile_service =": (
            "datasources API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "delivery_center.delivery_center_service =": (
            "delivery-center API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "delivery_center_route.delivery_center_service =": (
            "delivery-center API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "semantic.service =": (
            "semantic API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "semantic.suggestion_service =": (
            "semantic API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "semantic.bootstrap_service =": (
            "semantic API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "training_ops.training_ops_service =": (
            "training-ops API tests must use FastAPI dependency_overrides for route "
            "services instead of mutating module-level service globals"
        ),
        "system_runtime.system_runtime_service =": (
            "system-runtime API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        "system_runtime_route.system_runtime_service =": (
            "system-runtime API tests must use FastAPI dependency_overrides for "
            "route services instead of mutating module-level service globals"
        ),
        'monkeypatch.setattr(alerts_route, "service"': (
            "alerts API tests must override get_monitor_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(alerts_route, "monitor_service"': (
            "alerts API tests must override get_monitor_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(monitor_rules_route, "service"': (
            "monitor-rules API tests must override get_monitor_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(monitor_rules_route, "monitor_service"': (
            "monitor-rules API tests must override get_monitor_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(runtime_feedback_route, "runtime_feedback_service"': (
            "runtime-feedback API tests must override get_runtime_feedback_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(tasks_route, "background_task_service"': (
            "tasks API tests must override get_background_task_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(tasks_route, "task_center_metrics_service"': (
            "tasks API tests must override get_task_center_metrics_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(tasks_route, "operational_export_service"': (
            "tasks API tests must override get_operational_export_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(tasks_route, "operational_archive_package_builder"': (
            "tasks API tests must override get_operational_archive_package_builder "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(access_control_route, "access_control_dependencies"': (
            "access-control API tests must override get_access_control_dependencies "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(access_control_route, "operational_export_service"': (
            "access-control API tests must override get_operational_export_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(access_control_route, "llm_data_policy_service"': (
            "access-control API tests must override get_access_control_dependencies "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(access_control_route, "security_baseline_service"': (
            "access-control API tests must override get_access_control_dependencies "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(datasources_route, "service"': (
            "datasources API tests must override get_datasource_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(datasources_route, "profile_service"': (
            "datasources API tests must override get_metadata_profile_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(semantic_route, "service"': (
            "semantic API tests must override get_semantic_service through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(semantic_route, "suggestion_service"': (
            "semantic API tests must override get_semantic_suggestion_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(semantic_route, "bootstrap_service"': (
            "semantic API tests must override get_semantic_bootstrap_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_commands"': (
            "query-sessions API tests must override get_query_command_use_cases "
            "through app.dependency_overrides, not mutate the route module facade"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_sessions"': (
            "query-sessions API tests must override get_query_read_use_cases "
            "through app.dependency_overrides, not mutate the route module facade"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_feedback"': (
            "query-sessions API tests must override get_query_feedback_use_cases "
            "through app.dependency_overrides, not mutate the route module facade"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_suggestions"': (
            "query-sessions API tests must override get_query_suggestion_use_cases "
            "through app.dependency_overrides, not mutate the route module facade"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_exports"': (
            "query-sessions API tests must override get_query_export_use_cases "
            "through app.dependency_overrides, not mutate the route module facade"
        ),
        'monkeypatch.setattr(query_sessions_route, "background_task_service"': (
            "query-sessions API tests must override get_background_task_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(query_sessions_route, "query_event_broker"': (
            "query-sessions API tests must override get_query_event_broker through "
            "app.dependency_overrides, not mutate the route module singleton"
        ),
        'monkeypatch.setattr(training_ops_route, "training_ops_service"': (
            "training-ops API tests must override get_training_ops_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        'event["payload"]["stage"] == "insight"': (
            "WebSocket API tests should not pin exact LLM stage internals; "
            "application/LLM owner tests cover stage trace payloads"
        ),
        'trace_payload["model"]': (
            "understanding provider model trace details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["structured_request"]': (
            "understanding structured-request trace mirrors belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["data_policy_audit"]': (
            "understanding data policy trace details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'understanding_events[-1]["payload"]["provider"]': (
            "local LLM provider audit payload details belong under "
            "application/understanding or LLM owner tests, not query API tests"
        ),
        'approved_session["understanding_trace"]["data_policy_audit"]': (
            "understanding data policy trace details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'approved_session["insight_trace"]["data_policy_audit"]': (
            "insight data policy trace details belong under application/insight "
            "owner tests, not query API tests"
        ),
        'trace_payload["context_request"]': (
            "understanding context-request trace details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["heuristic_signals"]': (
            "understanding heuristic signal details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["heuristic_projection"]': (
            "understanding heuristic projection details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["llm_seed_request"]': (
            "understanding LLM seed request details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["validated_llm_candidate"]': (
            "validated LLM candidate details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["llm_materialized_request"]': (
            "LLM materialized request details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["llm_arbitration_contract"]': (
            "LLM arbitration contract details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["slot_arbitration"]': (
            "understanding slot arbitration details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["slot_confidence"]': (
            "understanding slot confidence details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["slot_candidates"]': (
            "understanding slot candidate details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        'trace_payload["understanding_confidence_breakdown"]': (
            "understanding confidence breakdown details belong under "
            "application/understanding owner tests, not query API tests"
        ),
        "test_query_session_runtime_repairs_step_graph_signature_drifted_main_step": (
            "step-graph drift detection and repair orchestration belong under "
            "domain/execution, application/planning, and application/sql owner "
            "tests, not API tests bypassing execution precheck internals"
        ),
        "query_service.planning_service._build_logical_plan_guard_flags": (
            "planning guard flag construction belongs under application/planning "
            "or application/query tests, not API tests"
        ),
        "query_service._ensure_approval_guards_allow_execution": (
            "approval guard bypassing belongs in application owner tests; API tests "
            "must exercise endpoint-visible approval behavior"
        ),
        "query_service.planning_service.build_planning_risk_flags": (
            "planning risk flag construction belongs under application/planning "
            "or application/query briefing tests, not API tests"
        ),
        "query_service.execution_orchestrator.execution_precheck_policy": (
            "execution precheck internals belong under domain/execution or "
            "application/execution tests; API tests must not bypass drift "
            "prechecks"
        ),
        "delivery_center_route.delivery_center_service.dependencies": (
            "delivery-center API tests must install a route-level test service "
            "instead of mutating the production service dependencies"
        ),
        "delivery_center_route.delivery_center_service.refresh_runner": (
            "delivery-center refresh behavior must be injected through "
            "DeliveryCenterService construction, not production service mutation"
        ),
        'monkeypatch.setattr(delivery_center_route, "delivery_center_service"': (
            "delivery-center API tests must override get_delivery_center_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        "query_service_registry.session_projection_service": (
            "session projection serialization is an application/query owner; "
            "system-runtime API tests must verify endpoint-visible metrics behavior"
        ),
        'monkeypatch.setattr(system_runtime_route, "system_runtime_service"': (
            "system-runtime API tests must override get_system_runtime_service "
            "through app.dependency_overrides, not mutate the route module singleton"
        ),
        "query_service.execution_service.execute": (
            "query execution failure orchestration belongs under application/query "
            "tests; API tests must use endpoint-visible states and fixtures"
        ),
        "query_service.repair_service.attempt_repair": (
            "runtime repair orchestration belongs under application/query or "
            "application/sql tests, not API tests mutating QueryService internals"
        ),
        "query_service.repair_service.sql_generator": (
            "SQL repair full-draft regeneration internals belong under "
            "application/sql tests; API tests must assert endpoint-visible "
            "repair state and repaired drafts"
        ),
        "query_service.sql_generator_service.generate_async": (
            "SQL draft generation internals belong under application/sql tests; "
            "API tests should avoid manufacturing drift by replacing QueryService "
            "internals"
        ),
        "query_service.planning_service.ground_schema": (
            "grounding internals belong under application/planning tests; API tests "
            "should use endpoint-visible role-scope scenarios instead of patching "
            "PlanningService internals"
        ),
    }
    violations: list[str] = []
    if not api_test_root.exists():
        return violations
    for path in sorted(api_test_root.glob("test_*.py")):
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(f"{_relative(path)}:{line_number}: {reason}")
    return violations


def _is_test_module_import(module_name: str) -> bool:
    if not module_name.startswith("tests."):
        return False
    return any(part.startswith("test_") for part in module_name.split("."))


def _import_from_references_test_module(node: ast.ImportFrom) -> bool:
    if node.module and _is_test_module_import(node.module):
        return True
    if node.module and node.module.startswith("tests."):
        return any(alias.name.startswith("test_") for alias in node.names)
    if node.level == 0:
        return False
    if node.module and any(part.startswith("test_") for part in node.module.split(".")):
        return True
    return any(alias.name.startswith("test_") for alias in node.names)


def _cross_test_module_import_violations() -> list[str]:
    violations: list[str] = []
    for path in sorted(PYTHON_TEST_ROOT.rglob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and _import_from_references_test_module(node):
                violations.append(
                    f"{_relative(path)}:{node.lineno}: backend tests must share "
                    "helpers through tests.utils, not another test_*.py module"
                )
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if not _is_test_module_import(alias.name):
                        continue
                    violations.append(
                        f"{_relative(path)}:{node.lineno}: backend tests must share "
                        "helpers through tests.utils, not another test_*.py module"
                    )
    return violations


def _retired_backend_test_name_violations() -> list[str]:
    violations: list[str] = []
    retired_name_terms = (
        "versioning",
    )
    for path in sorted(PYTHON_TEST_ROOT.rglob("test_*.py")):
        normalized_name = path.name.lower()
        if any(term in normalized_name for term in retired_name_terms):
            violations.append(
                f"{_relative(path)}: retired/versioned test names must be removed or "
                "renamed to the current contract they verify"
            )
    return violations


def backend_test_governance_violations() -> list[str]:
    violations: list[str] = []

    for path in FORBIDDEN_PATHS:
        if path.exists():
            violations.append(f"forbidden path exists: {_relative(path)}")

    for path in sorted(PYTHON_TEST_ROOT.rglob("*")):
        if "__pycache__" in path.parts:
            continue
        if path.is_file() and path.suffix in FORBIDDEN_TEST_SUFFIXES:
            violations.append(f"test runtime artifact is inside tests: {_relative(path)}")

    for path in sorted(PYTHON_TEST_ROOT.rglob("test_*.py")):
        violations.extend(_backend_test_file_violations(path))

    for path in sorted(PYTHON_TEST_ROOT.rglob("__init__.py")):
        violations.extend(_backend_package_docstring_violations(path))

    for path in sorted(PYTHON_TEST_UTILS_ROOT.glob("*.py")):
        violations.extend(_backend_test_utility_violations(path))

    conftest = PYTHON_TEST_ROOT / "conftest.py"
    if conftest.exists():
        violations.extend(_backend_conftest_violations(conftest))
    violations.extend(_result_compare_prefix_policy_naming_violations())
    violations.extend(_audit_request_id_contract_naming_violations())
    violations.extend(_runtime_artifact_cleanup_current_naming_violations())
    violations.extend(_api_test_current_support_comment_violations())
    violations.extend(_api_test_application_owner_violations())
    violations.extend(_cross_test_module_import_violations())
    violations.extend(_retired_backend_test_name_violations())

    return violations
