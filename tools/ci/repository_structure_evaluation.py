"""Evaluation layout and reporting governance checks."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

EVALUATION_SOURCE_DOMAINS = {
    "adapters",
    "datasets",
    "diagbench",
    "feedback",
    "holdout",
    "metrics",
    "reporting",
    "runners",
    "training",
    "workflows",
}

EVALUATION_CURRENT_ENTRYPOINT_GUARD_ROOTS = (
    ROOT / "tools" / "dev",
    ROOT / "docs",
    ROOT / "plan",
    ROOT / "apps" / "api" / "scripts",
    ROOT / "apps" / "web" / "src",
    ROOT / "Makefile",
)

EVALUATION_CURRENT_ENTRYPOINT_TEXT_SUFFIXES = {
    ".js",
    ".json",
    ".md",
    ".mjs",
    ".ps1",
    ".py",
    ".sh",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}


def _evaluation_layout_violations(paths: list[str]) -> list[str]:
    violations: list[str] = []
    allowed_root_files = {"evaluation/__init__.py"}
    for path in paths:
        if not path.startswith("evaluation/"):
            continue
        parts = path.split("/")
        if len(parts) == 2:
            if path not in allowed_root_files:
                violations.append(
                    f"{path}: evaluation source must live in a bounded subdomain, not the package root"
                )
            continue
        domain = parts[1]
        if domain in {".runtime", "__pycache__", "reports"}:
            continue
        if domain not in EVALUATION_SOURCE_DOMAINS:
            violations.append(
                f"{path}: unknown evaluation domain '{domain}'; expected one of "
                f"{', '.join(sorted(EVALUATION_SOURCE_DOMAINS))}"
            )

    evaluation_root = ROOT / "evaluation"
    for domain in sorted(EVALUATION_SOURCE_DOMAINS):
        if not (evaluation_root / domain / "__init__.py").is_file():
            violations.append(f"evaluation/{domain}/__init__.py is required")
    return violations


def _evaluation_current_entrypoint_violations() -> list[str]:
    retired_entrypoints = {
        "evaluation.refresh_runtime_feedback_assets": (
            "runtime feedback refresh entrypoints must use "
            "evaluation.feedback.refresh_runtime_feedback_assets"
        ),
        "evaluation.refresh_training_ops_assets": (
            "training ops refresh entrypoints must use "
            "evaluation.workflows.refresh_training_ops_assets"
        ),
    }
    violations: list[str] = []
    for guard_root in EVALUATION_CURRENT_ENTRYPOINT_GUARD_ROOTS:
        if not guard_root.exists():
            continue
        files = (guard_root,) if guard_root.is_file() else guard_root.rglob("*")
        for path in files:
            if path.is_dir() or "__pycache__" in path.parts:
                continue
            if path.name != "Makefile" and path.suffix not in EVALUATION_CURRENT_ENTRYPOINT_TEXT_SUFFIXES:
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            relative = path.relative_to(ROOT).as_posix()
            for line_number, line in enumerate(lines, start=1):
                for snippet, reason in retired_entrypoints.items():
                    if snippet in line:
                        violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _evaluation_runner_boundary_violations() -> list[str]:
    runner_path = ROOT / "evaluation" / "runners" / "run.py"
    if not runner_path.exists():
        return []
    source = runner_path.read_text(encoding="utf-8")
    forbidden_snippets = {
        "INSIGHTSQL_SYSTEM_DATABASE_URL": "runtime bootstrap belongs in evaluation/runners/runtime_bootstrap.py",
        "_skip_clarification": "ablation mode patches belong in evaluation/runners/mode_patches.py",
        "_naive_ground_schema": "ablation mode patches belong in evaluation/runners/mode_patches.py",
        "_disable_repair": "ablation mode patches belong in evaluation/runners/mode_patches.py",
        "_naive_generate": "ablation mode patches belong in evaluation/runners/mode_patches.py",
        "def _build_dataset_overlap_audit": "dataset overlap audit belongs in evaluation/datasets/overlap_audit.py",
        "def _load_few_shot_overlap_sources": "few-shot overlap source loading belongs in evaluation/datasets/overlap_audit.py",
        "def _normalize_question_for_overlap": "dataset overlap normalization belongs in evaluation/datasets/overlap_audit.py",
        "def _summarize(": "evaluation run summary belongs in evaluation/reporting/run_summary.py",
        "def _summarize_breakdowns": "evaluation run breakdowns belong in evaluation/reporting/run_summary.py",
        "def _build_summary_delta": "evaluation ablation summary delta belongs in evaluation/reporting/run_summary.py",
        "def _join_bucket": "evaluation summary bucket logic belongs in evaluation/reporting/run_summary.py",
        "def _operator_bucket": "evaluation summary bucket logic belongs in evaluation/reporting/run_summary.py",
        "def _nested_operator_bucket": "evaluation summary bucket logic belongs in evaluation/reporting/run_summary.py",
        "def _conditional_ratio_by_bucket": "evaluation summary ratio helpers belong in evaluation/reporting/run_summary.py",
        "def _ratio_by_case_key": "evaluation summary ratio helpers belong in evaluation/reporting/run_summary.py",
        "def _count_by_case_key": "evaluation summary count helpers belong in evaluation/reporting/run_summary.py",
        "def _breakdown_by_key": "evaluation run breakdown helpers belong in evaluation/reporting/run_summary.py",
        "def _breakdown_by_case_key": "evaluation run breakdown helpers belong in evaluation/reporting/run_summary.py",
        "def _expected_plan_node_types": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_join_path_tables": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_dependency_contract_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_cross_step_input_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_source_step_graph_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_wrapper_chain_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_post_node_chain_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_step_graph_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _expected_plan_segment_signatures": "contract gate expectations belong in evaluation/metrics/contract_gates.py",
        "def _reference_sql_text": "contract gate reference SQL helpers belong in evaluation/metrics/contract_gates.py",
        "def _reference_sql_has_subquery_wrapper": "contract gate reference SQL helpers belong in evaluation/metrics/contract_gates.py",
        "def _reference_sql_has_semantic_limit": "contract gate reference SQL helpers belong in evaluation/metrics/contract_gates.py",
        "def _infer_expected_plan_nodes_from_reference_sql": "contract gate inference belongs in evaluation/metrics/contract_gates.py",
        "def _infer_expected_join_path_tables_from_reference_sql": "contract gate inference belongs in evaluation/metrics/contract_gates.py",
        "def _infer_expected_wrapper_chain_signatures_from_reference_sql": "contract gate inference belongs in evaluation/metrics/contract_gates.py",
        "def _infer_expected_post_node_chain_signatures_from_reference_sql": "contract gate inference belongs in evaluation/metrics/contract_gates.py",
        "def _observed_plan_node_types": "contract gate observation helpers belong in evaluation/metrics/contract_gates.py",
        "def _infer_plan_nodes_from_sql_text": "contract gate SQL node inference belongs in evaluation/metrics/contract_gates.py",
        "def _plan_node_satisfied": "contract gate equivalence belongs in evaluation/metrics/contract_gates.py",
        "def _evaluate_plan_node_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_join_path_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_dependency_contract_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_cross_step_input_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_source_step_graph_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_wrapper_chain_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_post_node_chain_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_step_graph_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _evaluate_plan_segment_match": "contract gate evaluators belong in evaluation/metrics/contract_gates.py",
        "def _compiled_chain_signatures_from_sql_draft": "contract gate compiled chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _split_chain_signature": "contract gate chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _compact_chain_nodes": "contract gate chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _join_chain_nodes": "contract gate chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _chain_signature_variants": "contract gate chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _chain_signature_equivalent_set": "contract gate chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _compiled_chain_signature": "contract gate compiled chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _compiled_step_graph_signatures_from_sql_draft": "contract gate compiled graph helpers belong in evaluation/metrics/contract_gates.py",
        "def _compiled_plan_segment_signatures_from_sql_draft": "contract gate compiled segment helpers belong in evaluation/metrics/contract_gates.py",
        "def _compiled_plan_segment_signature": "contract gate compiled segment helpers belong in evaluation/metrics/contract_gates.py",
        "def _compiled_chain_lengths_from_sql_draft": "contract gate compiled chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _max_compiled_chain_length": "contract gate compiled chain helpers belong in evaluation/metrics/contract_gates.py",
        "def _normalize_text_list": "contract gate normalization helper belongs in evaluation/metrics/contract_gates.py",
        "def _evaluate_sql_result_match": "SQL result match evaluation belongs in evaluation/metrics/sql_result_matcher.py",
        "def _execute_reference_sqlite": "SQL result reference execution belongs in evaluation/metrics/sql_result_matcher.py",
        "def _normalize_result_dataset_for_compare": "SQL result column normalization belongs in evaluation/metrics/sql_result_matcher.py",
        "def _union_result_columns": "SQL result column normalization belongs in evaluation/metrics/sql_result_matcher.py",
        "def _slot_decisions_by_slot": "slot decision helpers belong in evaluation/metrics/slot_level.py",
        "def _normalize_slot_value_list": "slot normalization belongs in evaluation/metrics/slot_level.py",
        "def _expected_reference_ir": "expected slot payload resolution belongs in evaluation/metrics/slot_level.py",
        "def _expected_slot_payload": "expected slot payload resolution belongs in evaluation/metrics/slot_level.py",
        "def _expected_time_range": "expected time range resolution belongs in evaluation/metrics/slot_level.py",
        "def _normalize_time_range_for_compare": "time range normalization belongs in evaluation/metrics/slot_level.py",
        "def _normalize_filter_conditions_for_compare": "filter normalization belongs in evaluation/metrics/slot_level.py",
        "def _normalize_filter_operator": "filter normalization belongs in evaluation/metrics/slot_level.py",
        "def _normalize_filter_value": "filter normalization belongs in evaluation/metrics/slot_level.py",
        "def _slot_decision_summary": "slot decision summary belongs in evaluation/metrics/slot_level.py",
        "def _slot_level_match_summary": "slot-level match summary belongs in evaluation/metrics/slot_level.py",
        "def _sql_ir_preview_summary": "SQL IR preview summary belongs in evaluation/metrics/sql_ir_preview.py",
        "def _grounding_evidence_summary": "grounding evidence summary belongs in evaluation/metrics/observability.py",
        "def _repair_taxonomy_summary": "repair taxonomy summary belongs in evaluation/metrics/observability.py",
        "def _result_quality_summary": "result quality summary belongs in evaluation/metrics/result_quality.py",
    }
    violations: list[str] = []
    try:
        ast.parse(source, filename=runner_path.as_posix())
    except SyntaxError as exc:
        violations.append(
            f"{runner_path.relative_to(ROOT).as_posix()}:{exc.lineno or 0}: "
            f"evaluation runner must remain syntactically valid: {exc.msg}"
        )
    for line_number, line in enumerate(source.splitlines(), start=1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(
                    f"{runner_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                )
    timeout_policy_retired_terms = (
        "保留旧行为",
        "旧行为",
        "向后兼容",
        "backward compatibility",
        "legacy behavior",
    )
    timeout_policy_test_path = (
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_evaluation_runner.py"
    )
    guarded_timeout_paths = (runner_path, timeout_policy_test_path)
    for path in guarded_timeout_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "timeout" not in line and "超时" not in line and "abort_after" not in line:
                continue
            if any(term in line for term in timeout_policy_retired_terms):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "evaluation timeout abort policy is a current conservative default, "
                    "not legacy/backward compatibility behavior"
                )
    return violations


def _evaluation_release_scorecard_boundary_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "reporting" / "release_scorecard.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "evaluation" / "test_release_scorecard.py",
    )
    forbidden_snippets = {
        "evaluation_layers_v2": "stratified evaluation layers must not use versioned structure names",
        "_build_evaluation_layers_v2": "stratified evaluation builder must not use versioned names",
        "Layered Evaluation (v2)": "release scorecard headings must describe the current structure, not v2",
        "sme_full_183": "stratified layer keys must not encode case counts",
        "simple_l1_104": "stratified layer keys must not encode case counts",
        "complex_gate_39": "stratified layer keys must not encode case counts",
        "with_183_cases": "test names must not encode retired layer sample counts",
        "183 条用例": "layer notes must read case_count instead of hardcoding sample counts",
        "新旧报告": "release scorecard review messages must describe current report comparison",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _evaluation_contract_gate_current_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "metrics" / "contract_gates.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_contract_gate_evaluator.py",
    )
    forbidden_snippets = {
        "legacy_key": "contract gate fallback payload keys must use current naming",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _evaluation_current_baseline_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "runners" / "run_demo_enterprise_eval.py",
        ROOT / "evaluation" / "datasets" / "demo_environment.py",
        ROOT / "evaluation" / "metrics" / "case_classification.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_run_demo_enterprise_eval.py",
    )
    forbidden_snippets = {
        "Legacy category names": "case classification categories must use current alias terminology",
        "backward compatibility": "case classification categories must use current alias terminology",
        "legacy demo semantic config": "enterprise runner default config must use current terminology",
        "Legacy 16-row baseline": "demo seed baseline must use deterministic baseline terminology",
        "legacy 16-row baseline": "demo seed baseline must use deterministic baseline terminology",
        "legacy rows": "demo seed rows must use deterministic baseline terminology",
        "backward-compat tests": "demo seed tests must describe current deterministic coverage",
        "签名兼容": "runner override tests must describe base signature consistency",
    }
    baseline_metric_paths = (
        ROOT / "evaluation" / "metrics" / "case_outcome.py",
        ROOT / "evaluation" / "reporting" / "case_report.py",
        ROOT / "evaluation" / "reporting" / "run_summary.py",
        ROOT / "evaluation" / "reporting" / "merge_baseline_2026_05_10.py",
        ROOT / "apps" / "api" / "scripts" / "run_llm_api_suite_parallel.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "evaluation" / "test_evaluation_runner.py",
    )
    strategy_doc_path = ROOT / "docs" / "evaluation" / "insightsql-long-term-strategy.md"
    strategy_doc_retired_snippets = {
        "三个连续版本": "product strategy stages must not use software version naming",
        "V1：": "product strategy stages must use named phases, not V1/V2/V3 labels",
        "V2：": "product strategy stages must use named phases, not V1/V2/V3 labels",
        "V3：": "product strategy stages must use named phases, not V1/V2/V3 labels",
        "V1 验收": "product stage acceptance must use named phases",
        "V2 验收": "product stage acceptance must use named phases",
        "V3 验收": "product stage acceptance must use named phases",
        "每个版本都要": "product stage acceptance must not use version wording",
        "有向后兼容策略": "engineering criteria must require contract change entry and retirement policy",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    for path in baseline_metric_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "legacy_end_to_end" in line or "legacy_e2e" in line:
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "current evaluation baseline E2E metrics must use baseline_end_to_end naming"
                )
    if strategy_doc_path.exists():
        for line_number, line in enumerate(
            strategy_doc_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            for snippet, reason in strategy_doc_retired_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{strategy_doc_path.relative_to(ROOT).as_posix()}:{line_number}: "
                        f"{reason}"
                    )
    return violations


def _evaluation_current_dataset_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "datasets" / "build_independent_eval_dataset.py",
        ROOT / "configs" / "evaluation" / "independent_eval_current.json",
        ROOT / "configs" / "evaluation" / "real_holdout_derived_candidates.json",
        ROOT / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json",
        ROOT / "evaluation" / "runners" / "system_ablation.py",
        ROOT / "evaluation" / "holdout" / "sync_real_holdout_review.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_sync_real_holdout_review.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_materialize_real_holdout_current_review_pool.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_rebuild_real_holdout_review_pool.py",
    )
    forbidden_snippets = {
        "independent_eval_v1": "independent evaluation dataset must use current naming",
        "independent_eval_v2": "independent evaluation dataset must use current naming",
        "insightsql-real-holdout-derived-v1": "real holdout derived candidate schema label must use current naming",
        "insightsql-real-holdout-derived-v2": "real holdout derived candidate schema label must use current naming",
        "Pydantic v2": "system ablation comments must describe the current Settings contract",
        "临时切换 LLM 后端": "system ablation backend switching must be described as a scoped current policy",
        "legacy_001": "real holdout historical review fixtures must use archived naming",
        "旧审核结果": "real holdout review inheritance must use historical review naming",
        "def _evaluate_compatibility": "real holdout review carry decisions must use alignment/carry naming",
        "_evaluate_compatibility(": "real holdout review carry decisions must use alignment/carry naming",
        "compatible_matches": "real holdout review match selection must use alignment naming",
        '"compatible"': "real holdout review carry decision fields must use carryable naming",
        "compatible_review": "real holdout review tests must use aligned/carry naming",
        "兼容 review": "real holdout review tests must describe aligned review carry",
        "Analyze compatibility": "real holdout review sync CLI must describe carry alignment",
    }
    violations: list[str] = []
    retired_path = ROOT / "configs" / "evaluation" / "independent_eval_v1.json"
    if retired_path.exists():
        violations.append(
            "configs/evaluation/independent_eval_v1.json: independent evaluation config "
            "must use current naming"
        )
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _evaluation_backend_provider_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "runners" / "backend_benchmark.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "evaluation"
        / "test_backend_benchmark.py",
    )
    forbidden_snippets = {
        "缺少第三方兼容 API 配置": "benchmark skip reasons must describe current remote API provider config",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _evaluation_current_ir_wording_violations() -> list[str]:
    guarded_paths = (
        ROOT / "evaluation" / "datasets" / "export_ir_schema.py",
        ROOT / "evaluation" / "datasets" / "validate_ir_datasets.py",
        ROOT / "evaluation" / "training" / "training_export.py",
        ROOT / "configs" / "prompts" / "understanding.user.txt",
        ROOT / "apps" / "api" / "tests" / "unit" / "infrastructure" / "llm" / "test_llm_service.py",
    )
    retired_phrases = (
        "IR v1 JSON",
        "IR v1 schema",
        "IR v1 JSON schema",
        "完整的 IR v1 JSON",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for phrase in retired_phrases:
                if phrase in line:
                    violations.append(
                        f"{relative}:{line_number}: current IR wording must not use v1 labels"
                    )
    return violations


def _evaluation_report_metadata_current_naming_violations() -> list[str]:
    report_snapshot_paths = tuple(sorted((ROOT / "modeling" / "reports").glob("*.json")))
    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "application" / "operations" / "report_metadata.py",
        ROOT / "evaluation" / "reporting" / "report_metadata.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "evaluation" / "test_report_metadata.py",
    ) + report_snapshot_paths
    retired_literals = (
        "insightsql-report-v1",
        "insightsql-report-v2",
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
                        f"{relative}:{line_number}: report metadata schema label must use current naming"
                    )
    return violations
