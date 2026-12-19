# ruff: noqa: E402,I001

"""验证本地完整质量门禁，覆盖后端、前端、契约、Docker 和报告产物。"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
WEB_DIR = ROOT_DIR / "apps" / "web"
for path in (ROOT_DIR, API_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.application.governance_labels import (
    GOVERNANCE_STAGE_LABELS,
    GOVERNANCE_STATUS_LABELS,
    full_verify_step_label,
    governance_status_label,
)
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.infrastructure.vcs.git_revision import (
    REPORT_SOURCE_REVISION_ENV,
    resolve_git_revision,
)
from evaluation.reporting.display_labels import (
    EVALUATION_EVIDENCE_TIER_LABELS,
    EVALUATION_LAYER_LABELS,
    FAILURE_STAGE_LABELS,
    HOLDOUT_REVIEW_STATUS_LABELS,
    INSIGHT_EVIDENCE_CALIBRATION_CASE_LABELS,
    INSIGHT_EVIDENCE_VALIDATION_FIELD_LABELS,
    MODEL_BACKED_QUESTION_SOURCE_LABELS,
    MODEL_ROUTE_CASE_LABELS,
    MODEL_ROUTE_THRESHOLD_LABELS,
    RUNTIME_FEEDBACK_PROVIDER_LABELS,
    RUNTIME_FEEDBACK_TYPE_LABELS,
    TRAINING_DATA_SOURCE_LABELS,
    TRAINING_EXPERIMENT_CLASSIFICATION_LABELS,
    TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
    TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
    TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS,
    format_boolean_label,
)
from evaluation.reporting.report_metadata import current_utc_iso, stamp_report_metadata
from tools.dev.check_training_runtime import (
    DEFAULT_IMPORT_MODULES,
    DEFAULT_PYTHON_COMMAND,
    build_training_runtime_preflight,
)
from tools.dev.container_runtime import (
    ContainerRuntimeUnavailableError,
    resolve_container_runtime,
)

REPORT_ARTIFACT_DIRECTORIES = [
    ROOT_DIR / "evaluation" / "reports",
    ROOT_DIR / "modeling" / "reports",
]
UNEXPECTED_ARTIFACT_LOCATION_RELATIVE_DIRS = (
    Path("apps/api/modeling"),
    Path("apps/api/evaluation/reports"),
    Path("apps/web/modeling"),
    Path("apps/web/evaluation/reports"),
)
FORBIDDEN_REPORT_ARTIFACT_PATTERNS = ("*.partial.json", "*.tmp", "*.bak")
GOVERNANCE_SECRET_SCAN_DIRECTORIES = [
    ROOT_DIR / "evaluation" / "reports",
    ROOT_DIR / "modeling" / "reports",
    ROOT_DIR / "modeling" / "exports",
    ROOT_DIR / "configs" / "evaluation",
    ROOT_DIR / "datasets" / "labels",
    ROOT_DIR / "packages" / "contracts",
    ROOT_DIR / "apps" / "api" / "API.md",
    ROOT_DIR / "apps" / "web" / "src" / "types" / "api.gen.ts",
]
GOVERNANCE_SECRET_TEXT_SUFFIXES = {
    ".csv",
    ".json",
    ".jsonl",
    ".log",
    ".md",
    ".txt",
    ".ts",
    ".yaml",
    ".yml",
}
VERIFY_SOURCE_REVISION: str | None = None
GOVERNANCE_ARCHIVE_SUFFIXES = {".zip"}
PYTHON_BYTECODE_ARTIFACT_RELATIVE_DIRS = (
    Path("apps/api/app"),
    Path("apps/api/scripts"),
    Path("apps/api/tests"),
    Path("evaluation"),
    Path("modeling"),
    Path("tools"),
)
RAW_SECRET_PATTERNS = [
    (
        "database_url_password",
        re.compile(
            r"\b[A-Za-z][A-Za-z0-9+.-]*://[^:/@\s]+:"
            r"(?!(?:\*{3}|redacted|placeholder|dummy|test|changeme|none|null)@)"
            r"[^@\s/]+@",
            re.IGNORECASE,
        ),
    ),
    (
        "bearer_token",
        re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    ),
    (
        "openai_style_secret",
        re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token)\b[\"']?\s*[:=]\s*[\"']?"
            r"(?!redacted\b|placeholder\b|dummy\b|test\b|changeme\b|null\b|none\b)"
            r"[A-Za-z0-9._~+/=-]{12,}"
        ),
    ),
]
FORBIDDEN_GOVERNANCE_ARTIFACT_REFERENCE_PATTERNS = [
    (
        "runtime_test_artifacts",
        re.compile(r"(?:^|[^A-Za-z0-9_.-])runtime[/\\]test-artifacts(?:[/\\]|$)"),
    ),
    (
        "local_virtualenv_path",
        re.compile(
            r"(?<![A-Za-z0-9_.-])(?:apps[/\\]api[/\\])?\.venv[/\\]"
            r"(?:bin[/\\]python(?:\d+(?:\.\d+)?)?|Scripts[/\\]python(?:\.exe)?)"
            r"(?![A-Za-z0-9_.-])"
        ),
    ),
]
GOVERNANCE_HUMAN_REPORT_KEY_SCAN_SUFFIXES = {".md", ".txt"}
GOVERNANCE_ARTIFACT_NOISE_TEXT_SUFFIXES = {".md", ".txt"}
GOVERNANCE_ARTIFACT_NOISE_JSON_SUFFIXES = {".json"}
GOVERNANCE_ARTIFACT_NOISE_JSON_SCALAR_KEYS = {
    "description",
    "detail",
    "db_refresh_message",
    "label",
    "message",
    "note",
    "reason",
    "remediation_hint",
    "stderr",
    "stdout",
    "threshold",
    "title",
}
GOVERNANCE_ARTIFACT_NOISE_JSON_LIST_KEYS = {
    "blockers",
    "next_steps",
    "notes",
    "review_notes",
}
GOVERNANCE_ARTIFACT_NOISE_JSON_FIELD_KEYS = {
    "input_cost_per_million_tokens",
    "output_cost_per_million_tokens",
}


def _compile_raw_key_pattern(raw_keys: tuple[str, ...]) -> re.Pattern[str]:
    escaped_keys = [re.escape(raw_key) for raw_key in raw_keys if raw_key]
    return re.compile(
        r"(?<![A-Za-z0-9_])(?:" + "|".join(escaped_keys) + r")(?![A-Za-z0-9_])"
    )


def _compile_review_status_context_pattern(raw_keys: tuple[str, ...]) -> re.Pattern[str]:
    escaped_keys = [re.escape(raw_key) for raw_key in raw_keys if raw_key]
    return re.compile(
        r"(?<![A-Za-z0-9_])status\s*[:=]?\s*`?(?:"
        + "|".join(escaped_keys)
        + r")`?(?![A-Za-z0-9_])"
    )


def _compile_governance_status_context_pattern(raw_keys: tuple[str, ...]) -> re.Pattern[str]:
    escaped_keys = [re.escape(raw_key) for raw_key in raw_keys if raw_key]
    return re.compile(
        r"(?<![A-Za-z0-9_])(?:状态|status|准入|复核|门禁|主系统链)[^\n:=：]{0,40}"
        r"[:=：]\s*`?(?:"
        + "|".join(escaped_keys)
        + r")`?(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )


FORBIDDEN_GOVERNANCE_HUMAN_REPORT_RAW_KEY_PATTERNS = [
    (
        "governance_stage",
        _compile_raw_key_pattern(tuple(key for key in GOVERNANCE_STAGE_LABELS if "_" in key)),
    ),
    (
        "governance_status",
        _compile_governance_status_context_pattern(tuple(GOVERNANCE_STATUS_LABELS)),
    ),
    (
        "result_quality_warning",
        _compile_raw_key_pattern(tuple(RESULT_QUALITY_WARNING_LABELS)),
    ),
    (
        "result_quality_review_action",
        _compile_raw_key_pattern(("mark_for_revision",)),
    ),
    (
        "failure_attribution_stage",
        _compile_raw_key_pattern(tuple(stage for stage in FAILURE_STAGE_LABELS if "_" in stage)),
    ),
    (
        "runtime_feedback_provider",
        _compile_raw_key_pattern(
            tuple(key for key in RUNTIME_FEEDBACK_PROVIDER_LABELS if "_" in key)
        ),
    ),
    (
        "runtime_feedback_type",
        _compile_raw_key_pattern(
            tuple(key for key in RUNTIME_FEEDBACK_TYPE_LABELS if "_" in key)
        ),
    ),
    (
        "model_route_threshold",
        _compile_raw_key_pattern(
            tuple(key for key in MODEL_ROUTE_THRESHOLD_LABELS if "_" in key)
        ),
    ),
    (
        "model_route_case",
        _compile_raw_key_pattern(tuple(key for key in MODEL_ROUTE_CASE_LABELS if "_" in key)),
    ),
    (
        "insight_evidence_calibration_case",
        _compile_raw_key_pattern(
            tuple(key for key in INSIGHT_EVIDENCE_CALIBRATION_CASE_LABELS if "_" in key)
        ),
    ),
    (
        "insight_evidence_validation_field",
        _compile_raw_key_pattern(
            tuple(key for key in INSIGHT_EVIDENCE_VALIDATION_FIELD_LABELS if "_" in key)
        ),
    ),
    (
        "training_experiment_classification",
        _compile_raw_key_pattern(
            tuple(key for key in TRAINING_EXPERIMENT_CLASSIFICATION_LABELS if "_" in key)
        ),
    ),
    (
        "training_data_source",
        _compile_raw_key_pattern(tuple(key for key in TRAINING_DATA_SOURCE_LABELS if "_" in key)),
    ),
    (
        "model_backed_question_source",
        _compile_raw_key_pattern(
            tuple(key for key in MODEL_BACKED_QUESTION_SOURCE_LABELS if "_" in key)
        ),
    ),
    (
        "evaluation_layer",
        _compile_raw_key_pattern(tuple(key for key in EVALUATION_LAYER_LABELS if "_" in key)),
    ),
    (
        "evaluation_evidence_tier",
        _compile_raw_key_pattern(
            tuple(key for key in EVALUATION_EVIDENCE_TIER_LABELS if "_" in key)
        ),
    ),
    (
        "holdout_review_status",
        _compile_review_status_context_pattern(tuple(HOLDOUT_REVIEW_STATUS_LABELS)),
    ),
    (
        "holdout_review_approval_flag",
        re.compile(
            r"(?<![A-Za-z0-9_])approved\s*[:=]?\s*`?(?:True|False)`?(?![A-Za-z0-9_])"
        ),
    ),
    (
        "python_boolean_literal",
        re.compile(r"`(?:True|False)`"),
    ),
    (
        "trusted_observability_evidence",
        _compile_raw_key_pattern(tuple(TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS)),
    ),
    (
        "trusted_observability_review_action",
        _compile_raw_key_pattern(tuple(TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS)),
    ),
    (
        "trusted_observability_semantic_evidence",
        _compile_raw_key_pattern(tuple(TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS)),
    ),
]
FORBIDDEN_GOVERNANCE_ARTIFACT_NOISE_PATTERNS = [
    (
        "runtime_feedback_records_threshold",
        re.compile(
            r">=\s*0\.95\s+for\s+(?:runtime\s+feedback|运行反馈)\s+records",
            re.IGNORECASE,
        ),
    ),
    (
        "english_observability_threshold_scope",
        re.compile(
            r"(?:>=\s*0\.95\s+for\s+(?:blocked\s+safety\s+decisions|repair\s+attempts)"
            r"|1\.0\s+for\s+repaired\s+cases)",
            re.IGNORECASE,
        ),
    ),
    (
        "english_evaluation_layer_reference",
        re.compile(
            r"\b(?:synthetic|demo\s+regression|enterprise\s+schema|demo\s+holdout|"
            r"真实\s+holdout|real\s+holdout)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "english_db_refresh_fallback",
        re.compile(
            r"System database unavailable|existing runtime feedback artifacts",
            re.IGNORECASE,
        ),
    ),
    (
        "query_session_route_phrase",
        re.compile(r"query-session\s+route", re.IGNORECASE),
    ),
    (
        "session_only_smoke_phrase",
        re.compile(r"session-only\s+smoke", re.IGNORECASE),
    ),
    (
        "trace_provider_local_phrase",
        re.compile(r"trace\s+provider\s*=\s*local", re.IGNORECASE),
    ),
    (
        "session_nl_ir_phrase",
        re.compile(r"\bsession_nl_ir\b", re.IGNORECASE),
    ),
    (
        "provider_reachability_phrase",
        re.compile(r"\bprovider\s*可达"),
    ),
    (
        "main_session_export_phrase",
        re.compile(r"主\s*session\s*导出", re.IGNORECASE),
    ),
    (
        "sessions_local_phrase",
        re.compile(r"\bsessions-local\b\s*以及", re.IGNORECASE),
    ),
    (
        "llm_backend_placeholder_command",
        re.compile(r"\bINSIGHTSQL_LLM_BACKEND=<[^>\n]+>"),
    ),
    (
        "collection_gap_spacing_phrase",
        re.compile(r"偏好反馈\s+与\s+修订反馈\s+缺口"),
    ),
    (
        "unknown_training_preflight_executable",
        re.compile(r"训练环境预检:\s*`(?:是|否|未记录)`\s+\(`unknown`\)"),
    ),
    (
        "unknown_training_readiness_bundle_field",
        re.compile(r"(?:包类型|变体):\s*`unknown`"),
    ),
    (
        "concrete_model_route_model_id",
        re.compile(
            r"(?:\"model\"\s*:\s*\"[A-Za-z0-9_.-]+/[A-Za-z0-9_.:/-]+\""
            r"|(?:统一远程 API|本地模型|兼容 API|OpenAI|DeepSeek)"
            r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.:/-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "model_route_cost_field",
        re.compile(r"\b(?:input|output)_cost_per_million_tokens\b"),
    ),
    (
        "local_transport_error_phrase",
        re.compile(r"(?:\bErrno\s+\d+\b|\bConnection refused\b)", re.IGNORECASE),
    ),
]
GOVERNANCE_HUMAN_REPORT_PATTERN_LABELS = {
    "governance_stage": "治理阶段",
    "governance_status": "治理状态",
    "result_quality_warning": "结果质量预警",
    "result_quality_review_action": "结果质量复核动作",
    "failure_attribution_stage": "失败归因阶段",
    "runtime_feedback_provider": "运行反馈供应商",
    "runtime_feedback_type": "运行反馈类型",
    "model_route_threshold": "模型路由阈值",
    "model_route_case": "模型路由样本",
    "insight_evidence_calibration_case": "洞察证据校准样本",
    "insight_evidence_validation_field": "洞察证据校验字段",
    "training_experiment_classification": "训练实验分类",
    "training_data_source": "训练数据来源",
    "model_backed_question_source": "模型驱动问题来源",
    "holdout_review_status": "留出集复核状态",
    "holdout_review_approval_flag": "留出集审批标记",
    "python_boolean_literal": "Python 布尔字面量",
    "trusted_observability_evidence": "可信观测证据",
    "trusted_observability_review_action": "可信观测复核动作",
    "trusted_observability_semantic_evidence": "可信观测语义证据",
}
RELEASE_SCORECARD_READY_STATUS = "ready"
PRESERVED_ARTIFACTS_AFTER_TESTS = [
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-dashboard-latest.json",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-dashboard-latest.md",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-export-refresh-latest.json",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-gap-report-latest.json",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-gap-report-latest.md",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-gap-report-latest.queue.csv",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-gap-report-latest.result-quality.csv",
    ROOT_DIR
    / "modeling"
    / "reports"
    / "runtime-feedback-gap-report-latest.trusted-observability.csv",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-training-pack-latest.json",
    ROOT_DIR / "modeling" / "reports" / "runtime-feedback-training-pack-latest.md",
    ROOT_DIR / "modeling" / "reports" / "training-data-report-latest.json",
    ROOT_DIR / "modeling" / "reports" / "training-data-report-latest.md",
    ROOT_DIR / "modeling" / "reports" / "data-governance-report-latest.json",
    ROOT_DIR / "modeling" / "reports" / "data-governance-report-latest.md",
    ROOT_DIR / "modeling" / "reports" / "holdout-review-dashboard-latest.json",
    ROOT_DIR / "modeling" / "reports" / "holdout-review-dashboard-latest.md",
    ROOT_DIR / "modeling" / "reports" / "training-readiness-bundle-latest.json",
    ROOT_DIR / "modeling" / "reports" / "training-readiness-bundle-latest.md",
    ROOT_DIR / "modeling" / "reports" / "training-ops-refresh-latest.json",
    ROOT_DIR / "modeling" / "reports" / "project-readiness-report-latest.json",
    ROOT_DIR / "modeling" / "reports" / "project-readiness-report-latest.md",
    ROOT_DIR / "modeling" / "reports" / "release-scorecard-latest.json",
    ROOT_DIR / "modeling" / "reports" / "release-scorecard-latest.md",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_manifest.json",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference.jsonl",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference_manifest.json",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision.jsonl",
    ROOT_DIR / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision_manifest.json",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_chat_mix.jsonl",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_instruction_mix.jsonl",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_preference_pack.jsonl",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_revision_pack.jsonl",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_supervised_mix.jsonl",
    ROOT_DIR
    / "modeling"
    / "exports"
    / "runtime_feedback"
    / "training_pack"
    / "runtime_feedback_training_pack_manifest.json",
    ROOT_DIR / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl",
    ROOT_DIR / "modeling" / "exports" / "sessions" / "session_ir_sql.jsonl",
    ROOT_DIR / "modeling" / "exports" / "sessions" / "session_result_insight.jsonl",
    ROOT_DIR / "modeling" / "exports" / "sessions" / "session_manifest.json",
]
PRESERVED_FINAL_REFRESH_INPUTS = [
    Path("datasets/labels/runtime_feedback/runtime_feedback_collection_workbook.csv"),
    Path(
        "datasets/labels/runtime_feedback/"
        "runtime_feedback_collection_workbook_manifest.json"
    ),
]
BOOTSTRAPPED_REGENERATED_GOVERNANCE_ARTIFACTS = [
    Path("modeling/reports/runtime-feedback-export-refresh-latest.json"),
    Path("modeling/reports/training-ops-refresh-latest.json"),
    Path("modeling/reports/training-readiness-bundle-latest.json"),
    Path("modeling/reports/training-readiness-bundle-latest.md"),
    Path("modeling/reports/project-readiness-report-latest.json"),
    Path("modeling/reports/project-readiness-report-latest.md"),
    Path("modeling/reports/release-scorecard-latest.json"),
    Path("modeling/reports/release-scorecard-latest.md"),
]


def build_planned_steps(
    *, skip_docker: bool, docker_build: bool
) -> list[tuple[str, list[str], Path | None]]:
    planned_steps: list[tuple[str, list[str], Path | None]] = [
        (
            "python_syntax_check",
            [
                "python",
                "tools/ci/check_python_syntax.py",
                "apps/api/app",
                "apps/api/scripts",
                "apps/api/tests",
                "evaluation",
                "modeling",
                "tools",
            ],
            ROOT_DIR,
        ),
        (
            "backend_unit_tests",
            ["python", "-m", "pytest", "tests/unit", "-q", "-o", "cache_dir=.pytest_backend_cache"],
            API_DIR,
        ),
        ("schema_sync", ["python", "-m", "scripts.check_schema_sync"], API_DIR),
        (
            "export_ir_schema",
            [
                "python",
                "-m",
                "evaluation.datasets.export_ir_schema",
                "--output",
                str(
                    ROOT_DIR
                    / "packages"
                    / "contracts"
                    / "schemas"
                    / "structured_query_request.ir-v1.schema.json"
                ),
            ],
            ROOT_DIR,
        ),
        (
            "validate_ir_datasets",
            [
                "python",
                "-m",
                "evaluation.datasets.validate_ir_datasets",
                "--output",
                str(ROOT_DIR / "modeling" / "reports" / "ir-dataset-validation-latest.json"),
            ],
            ROOT_DIR,
        ),
        (
            "evaluation_smoke_suite",
            [
                "python",
                "-m",
                "evaluation.runners.run",
                "--dataset",
                "configs/evaluation/sme_test.json",
                "--output",
                "evaluation/reports/suite-latest.json",
                "--case-timeout-seconds",
                "30",
                "--abort-after-consecutive-timeouts",
                "1",
            ],
            ROOT_DIR,
        ),
        (
            "demo_enterprise_evaluation_suite",
            [
                "python",
                "-m",
                "evaluation.runners.run",
                "--dataset",
                "configs/evaluation/demo_enterprise_suite.json",
                "--output",
                "evaluation/reports/demo-enterprise-eval-latest.json",
                "--case-timeout-seconds",
                "30",
                "--abort-after-consecutive-timeouts",
                "1",
            ],
            ROOT_DIR,
        ),
        (
            "frontend_api_type_contract_check",
            ["npm", "run", "check:types"],
            WEB_DIR,
        ),
        ("frontend_lint", ["npm", "run", "lint"], WEB_DIR),
        ("frontend_unit_tests", ["npm", "run", "test"], WEB_DIR),
        ("frontend_build", ["npm", "run", "build"], WEB_DIR),
    ]
    if not skip_docker:
        container_available, _container_unavailable_reason = container_runtime_available()
        if container_available:
            docker_command = ["python", "tools/dev/validate_docker_stack.py", "--reset-data", "--no-build"]
            if docker_build:
                docker_command = ["python", "tools/dev/validate_docker_stack.py", "--reset-data"]
            planned_steps.append(("docker_validate", docker_command, ROOT_DIR))
    return planned_steps


def resolve_command(command: list[str]) -> list[str]:
    if not command:
        return command
    executable = command[0]
    if executable == "python":
        return [sys.executable, *command[1:]]
    if executable == "npm":
        npm_binary = shutil.which("npm") or shutil.which("npm.cmd")
        if npm_binary:
            return [npm_binary, *command[1:]]
    return command


def run_command(command: list[str], *, cwd: Path | None = None) -> dict[str, Any]:
    started_at = time.time()
    resolved_command = resolve_command(command)
    env = {
        **dict(os.environ),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": (
            f"{API_DIR}{os.pathsep}{ROOT_DIR}"
            + (
                f"{os.pathsep}{os.environ['PYTHONPATH']}"
                if os.environ.get("PYTHONPATH")
                else ""
            )
        ),
    }
    if VERIFY_SOURCE_REVISION:
        env[REPORT_SOURCE_REVISION_ENV] = VERIFY_SOURCE_REVISION
    result = subprocess.run(
        resolved_command,
        cwd=str(cwd or ROOT_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    duration_seconds = round(time.time() - started_at, 2)
    return sanitize_local_artifact_references(
        {
            "command": command,
            "resolved_command": resolved_command,
            "cwd": str(cwd or ROOT_DIR),
            "returncode": result.returncode,
            "duration_seconds": duration_seconds,
            "stdout": _sanitize_diagnostic_text(result.stdout),
            "stderr": _sanitize_diagnostic_text(result.stderr),
            "ok": result.returncode == 0,
        },
        root_dir=ROOT_DIR,
    )


def build_runtime_feedback_model_backed_preflight() -> dict[str, Any]:
    try:
        from evaluation.workflows.refresh_training_ops_assets import (
            build_model_backed_runtime_preflight,
        )

        payload = build_model_backed_runtime_preflight()
    except Exception as exc:
        error_message = redact_raw_secret_text(exc)
        return {
            "ready": False,
            "backend_mode": os.environ.get("INSIGHTSQL_LLM_BACKEND", "unknown"),
            "local_configured": None,
            "local_reachable": None,
            "local_model": None,
            "remote_api_configured": None,
            "message": f"模型驱动运行预检失败：{error_message}",
        }
    if isinstance(payload, dict):
        return payload
    return {
        "ready": False,
        "backend_mode": os.environ.get("INSIGHTSQL_LLM_BACKEND", "unknown"),
        "local_configured": None,
        "local_reachable": None,
        "local_model": None,
        "remote_api_configured": None,
        "message": "模型驱动运行预检返回了非对象结果。",
    }


def build_training_runtime_preflight_for_release_scorecard() -> dict[str, Any]:
    python_command = os.environ.get("DLCV_PYTHON", DEFAULT_PYTHON_COMMAND)
    try:
        payload = build_training_runtime_preflight(
            python_command=python_command,
            import_modules=list(DEFAULT_IMPORT_MODULES),
        )
    except Exception as exc:
        return {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "probe_failed",
            "python_command": python_command,
            "executable": None,
            "message": f"训练 Python 命令预检失败：{exc}",
        }
    if isinstance(payload, dict):
        return payload
    return {
        "stage": "training_runtime_preflight",
        "ok": False,
        "reason": "invalid_preflight_payload",
        "python_command": python_command,
        "executable": None,
        "message": "训练 Python 命令预检返回了非对象结果。",
    }


def build_release_scorecard_preflights(
    *, defer_model_preflights: bool
) -> tuple[dict[str, Any], dict[str, Any]]:
    if defer_model_preflights:
        return (
            {
                "ready": None,
                "backend_mode": os.environ.get("INSIGHTSQL_LLM_BACKEND", "unknown"),
                "message": "本次验收按策略未执行远程 API 或本地模型连通性测试。",
            },
            {
                "stage": "training_runtime_preflight",
                "ok": None,
                "reason": "deferred_by_verification_policy",
                "executable": None,
                "message": "本次验收按策略未执行本地训练运行时探测。",
            },
        )
    return (
        build_runtime_feedback_model_backed_preflight(),
        build_training_runtime_preflight_for_release_scorecard(),
    )


def container_runtime_available() -> tuple[bool, str | None]:
    try:
        runtime = resolve_container_runtime()
    except ContainerRuntimeUnavailableError as exc:
        return False, str(exc)

    runtime_version = subprocess.run(
        runtime.command("version"),
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
    )
    if runtime_version.returncode != 0:
        stderr = (runtime_version.stderr or runtime_version.stdout or "").strip()
        return False, stderr or f"{runtime.name} version failed"

    runtime_compose = subprocess.run(
        runtime.compose_command("version"),
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
    )
    if runtime_compose.returncode != 0:
        stderr = (runtime_compose.stderr or runtime_compose.stdout or "").strip()
        return False, stderr or f"{runtime.name} compose version failed"

    return True, None


def docker_runtime_available() -> tuple[bool, str | None]:
    """Compatibility alias for callers that still use the historical helper name."""
    return container_runtime_available()


def is_windows_pytest_cleanup_flake(result: dict[str, Any]) -> bool:
    if result.get("ok"):
        return False
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "")
    combined = f"{stdout}\n{stderr}"
    return (
        (".pytest_backend_tmp" in combined or ".pytest_tmp_" in combined or "pytest-of-" in combined)
        and ("PermissionError" in combined or "FileNotFoundError" in combined or "拒绝访问" in combined)
    )


def snapshot_files(paths: list[Path]) -> dict[Path, bytes | None]:
    snapshot: dict[Path, bytes | None] = {}
    for path in paths:
        snapshot[path] = path.read_bytes() if path.exists() else None
    return snapshot


def restore_files(snapshot: dict[Path, bytes | None]) -> None:
    for path, content in snapshot.items():
        if content is None:
            if path.exists():
                path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def bootstrap_regenerated_governance_artifacts(
    *,
    root_dir: Path,
    generated_at: str,
) -> None:
    bootstrap_json = {
        "generated_at": generated_at,
        "ok": False,
        "bootstrap": True,
        "steps": [],
    }
    bootstrap_markdown = (
        "# Bootstrap Report\n\n"
        "Temporary placeholder written before full_verify rebuilds this governance artifact.\n"
    )
    for relative_path in BOOTSTRAPPED_REGENERATED_GOVERNANCE_ARTIFACTS:
        path = root_dir / relative_path
        if not path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".json":
            path.write_text(
                json.dumps(bootstrap_json, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            continue
        if path.suffix == ".md":
            path.write_text(bootstrap_markdown, encoding="utf-8")


def _display_path(path: Path, root_dir: Path) -> str:
    try:
        return path.relative_to(root_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _local_workspace_roots(root_dir: Path) -> tuple[str, ...]:
    native_root = str(root_dir).rstrip("\\/")
    roots = {
        root_dir.as_posix().rstrip("/"),
        native_root,
        native_root.replace("\\", "\\\\"),
    }
    return tuple(sorted((root for root in roots if root), key=len, reverse=True))


def _relativize_local_workspace_reference_text(value: Any, *, root_dir: Path) -> str:
    text = str(value)
    for root_text in _local_workspace_roots(root_dir):
        for separator in ("\\\\", "\\", "/"):
            text = text.replace(f"{root_text}{separator}", "")
        text = text.replace(root_text, ".")
    text = text.replace("\\\\", "/")
    return re.sub(r"(?<=[A-Za-z0-9_.): -])\\(?=[A-Za-z0-9_. -])", "/", text)


def _sanitize_local_artifact_reference_text(value: Any, *, root_dir: Path) -> str:
    text = _relativize_local_workspace_reference_text(value, root_dir=root_dir)
    local_virtualenv_pattern = dict(FORBIDDEN_GOVERNANCE_ARTIFACT_REFERENCE_PATTERNS)[
        "local_virtualenv_path"
    ]
    return local_virtualenv_pattern.sub("python", text)


def sanitize_local_artifact_references(value: Any, *, root_dir: Path = ROOT_DIR) -> Any:
    if isinstance(value, str):
        return _sanitize_local_artifact_reference_text(value, root_dir=root_dir)
    if isinstance(value, list):
        return [
            sanitize_local_artifact_references(item, root_dir=root_dir)
            for item in value
        ]
    if isinstance(value, tuple):
        return tuple(
            sanitize_local_artifact_references(item, root_dir=root_dir)
            for item in value
        )
    if isinstance(value, dict):
        return {
            key: sanitize_local_artifact_references(item, root_dir=root_dir)
            for key, item in value.items()
        }
    return value


def _iter_governance_text_lines(
    path: Path,
    *,
    root_dir: Path,
    text_suffixes: set[str],
) -> list[tuple[str, list[str]]]:
    suffix = path.suffix.lower()
    if suffix in text_suffixes:
        try:
            return [
                (
                    _display_path(path, root_dir),
                    path.read_text(encoding="utf-8", errors="ignore").splitlines(),
                )
            ]
        except OSError:
            return []
    if suffix not in GOVERNANCE_ARCHIVE_SUFFIXES:
        return []
    reports: list[tuple[str, list[str]]] = []
    try:
        with zipfile.ZipFile(path) as archive:
            for member in sorted(archive.infolist(), key=lambda item: item.filename):
                if member.is_dir():
                    continue
                if Path(member.filename).suffix.lower() not in text_suffixes:
                    continue
                try:
                    content = archive.read(member).decode("utf-8", errors="ignore")
                except (KeyError, OSError, RuntimeError, zipfile.BadZipFile):
                    continue
                display_path = f"{_display_path(path, root_dir)}!/{member.filename}"
                reports.append((display_path, content.splitlines()))
    except (OSError, zipfile.BadZipFile):
        return []
    return reports


def _iter_governance_scan_files(scan_paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for scan_path in scan_paths:
        if not scan_path.exists():
            continue
        if scan_path.is_file():
            files.append(scan_path)
            continue
        files.extend(path for path in sorted(scan_path.rglob("*")) if path.is_file())
    return files


def normalize_governance_local_artifact_references(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
) -> dict[str, Any]:
    scanned_dirs = scan_dirs or GOVERNANCE_SECRET_SCAN_DIRECTORIES
    normalized_files: list[str] = []
    for path in _iter_governance_scan_files(scanned_dirs):
        if path.suffix.lower() not in GOVERNANCE_SECRET_TEXT_SUFFIXES:
            continue
        try:
            original_text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        normalized_text = _sanitize_local_artifact_reference_text(
            original_text,
            root_dir=root_dir,
        )
        if normalized_text == original_text:
            continue
        path.write_text(normalized_text, encoding="utf-8")
        normalized_files.append(_display_path(path, root_dir))
    normalized_files.sort()
    return {
        "normalized_local_reference_file_count": len(normalized_files),
        "normalized_local_reference_files": normalized_files,
    }


def _iter_forbidden_report_archive_members(
    archive_path: Path,
    *,
    root_dir: Path,
) -> list[str]:
    forbidden_artifacts: list[str] = []
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for member in sorted(archive.infolist(), key=lambda item: item.filename):
                if member.is_dir():
                    continue
                member_path = PurePosixPath(member.filename)
                member_name = member_path.name
                member_display_path = member_path.as_posix()
                if any(
                    fnmatch.fnmatch(member_name, pattern)
                    or fnmatch.fnmatch(member_display_path, pattern)
                    for pattern in FORBIDDEN_REPORT_ARTIFACT_PATTERNS
                ):
                    forbidden_artifacts.append(
                        f"{_display_path(archive_path, root_dir)}!/{member.filename}"
                    )
    except (OSError, zipfile.BadZipFile):
        return []
    return forbidden_artifacts


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        redact_raw_secret_text(item.strip())
        for item in value
        if isinstance(item, str) and item.strip()
    ]


def redact_raw_secret_text(value: Any) -> str:
    if value is None:
        return ""
    redacted = str(value)
    for pattern_name, pattern in RAW_SECRET_PATTERNS:
        redacted = pattern.sub(f"[redacted:{pattern_name}]", redacted)
    return redacted


def redact_raw_secrets(value: Any) -> Any:
    if isinstance(value, str):
        return redact_raw_secret_text(value)
    if isinstance(value, list):
        return [redact_raw_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_raw_secrets(item) for item in value)
    if isinstance(value, dict):
        return {key: redact_raw_secrets(item) for key, item in value.items()}
    return value


def redact_command_result(result: dict[str, Any]) -> dict[str, Any]:
    redacted = {key: redact_raw_secrets(value) for key, value in result.items()}
    return sanitize_local_artifact_references(redacted, root_dir=ROOT_DIR)


def _humanize_release_scorecard_diagnostic(value: Any) -> str:
    text = redact_raw_secret_text(value).strip()
    protected_metadata_fields: dict[str, str] = {}
    for index, field in enumerate(dict.fromkeys(re.findall(r"metadata\.[A-Za-z0-9_]+", text))):
        token = f"__INSIGHTSQL_METADATA_FIELD_{index}__"
        protected_metadata_fields[token] = field
        text = text.replace(field, token)
    replacements = (
        (
            ">=0.95 for runtime feedback records",
            "运行反馈样本可信观测覆盖率 >= 0.95",
        ),
        (
            ">=0.95 for 运行反馈 records",
            "运行反馈样本可信观测覆盖率 >= 0.95",
        ),
        (
            ">=0.95 for blocked safety decisions",
            "被阻断安全决策说明覆盖率 >= 0.95",
        ),
        (
            ">=0.95 for repair attempts",
            "修复尝试契约覆盖率 >= 0.95",
        ),
        (
            "1.0 for repaired cases",
            "已修复案例分类覆盖率 = 1.0",
        ),
        (
            "System database unavailable; refreshed governance reports from "
            "existing runtime feedback artifacts.",
            "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
        ),
        (
            "System database unavailable; refreshed governance reports from "
            "existing 运行反馈 artifacts.",
            "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
        ),
        ("System database unavailable", "系统数据库不可用"),
        ("existing runtime feedback artifacts", "现有运行反馈导出物"),
        ("existing 运行反馈 artifacts", "现有运行反馈导出物"),
        ("INSIGHTSQL_LLM_BACKEND 为 heuristic", "模型后端为规则引擎"),
        ("INSIGHTSQL_LLM_BACKEND 为", "模型后端为"),
        ("chat completions", "对话补全"),
        ("provider code", "供应商错误码"),
        ("provider message", "供应商错误信息"),
        ("model-backed provider", "模型驱动供应商"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed", "模型驱动"),
        ("runtime feedback", "运行反馈"),
        ("training ops", "训练运营"),
        ("release scorecard", "发布评分卡"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("failed", "失败"),
        ("heuristic", "规则引擎"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = text.replace("当前 模型后端", "当前模型后端")
    text = text.replace("采集 模型驱动反馈", "采集模型驱动反馈")
    text = text.replace("足够 模型驱动反馈", "足够模型驱动反馈")
    text = text.replace("修复 模型驱动运行预检", "修复模型驱动运行预检")
    text = text.replace("模型驱动运行 预检", "模型驱动运行预检")
    text = text.replace("修复 模型驱动运行预检", "修复模型驱动运行预检")
    text = text.replace("修复 模型驱动供应商", "修复模型驱动供应商")
    text = text.replace("模型驱动供应商 可达性", "模型驱动供应商可达性")
    text = text.replace("发布评分卡 失败", "发布评分卡失败")
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("刷新 训练运营", "刷新训练运营")
    text = text.replace("运行反馈 目标", "运行反馈目标")
    text = text.replace("偏好反馈 目标", "偏好反馈目标")
    text = text.replace("修订反馈 目标", "修订反馈目标")
    text = text.replace("偏好反馈 与 修订反馈 缺口", "偏好反馈与修订反馈缺口")
    text = re.sub(r"(?:^|[，,；;]\s*)供应商错误码\s*[=:：]\s*[^，。；;]+", "", text)
    text = re.sub(r"(?:^|[，,；;]\s*)供应商错误信息\s*[=:：]\s*[^。；;]+", "", text)
    text = text.replace("，。", "。")
    text = text.replace("；。", "。")
    for token, field in protected_metadata_fields.items():
        text = text.replace(token, field)
    return "" if text.strip() == "。" else text


RELEASE_SCORECARD_PUBLIC_REMOTE_API_STATUS_KEYS = {
    "runtime_feedback_model_backed_preflight_remote_api_configured",
    "runtime_feedback_model_backed_preflight_remote_api_reachable",
    "runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    "runtime_feedback_model_backed_preflight_remote_api_error_code",
}


def _sanitize_release_scorecard_summary_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _humanize_release_scorecard_diagnostic(value)
    if isinstance(value, list):
        return [_sanitize_release_scorecard_summary_payload(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.startswith(
                "runtime_feedback_model_backed_preflight_remote_api_"
            ) and key_text not in RELEASE_SCORECARD_PUBLIC_REMOTE_API_STATUS_KEYS:
                continue
            sanitized[key_text] = _sanitize_release_scorecard_summary_payload(item)
        return sanitized
    return value


REMOTE_API_PUBLIC_STATUS_KEYS = {
    "remote_api_configured",
    "remote_api_reachable",
    "runtime_feedback_model_backed_preflight_remote_api_configured",
    "runtime_feedback_model_backed_preflight_remote_api_reachable",
    "runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    "runtime_feedback_model_backed_preflight_remote_api_error_code",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
    "remote_api_http_status_code",
    "remote_api_error_code",
}
REMOTE_API_SENSITIVE_DIAGNOSTIC_KEY_SUFFIXES = (
    "remote_api_host",
    "remote_api_base_path",
    "remote_api_model",
    "remote_api_chat_path",
    "remote_api_http_status_code",
    "remote_api_error_code",
    "remote_api_error_message",
    "remote_api_error",
    "remote_api_response_body",
)


def _is_sensitive_remote_api_diagnostic_key(key: str) -> bool:
    if key in REMOTE_API_PUBLIC_STATUS_KEYS:
        return False
    return any(key.endswith(suffix) for suffix in REMOTE_API_SENSITIVE_DIAGNOSTIC_KEY_SUFFIXES)


def _sanitize_structured_diagnostic_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _humanize_release_scorecard_diagnostic(value)
    if isinstance(value, list):
        return [_sanitize_structured_diagnostic_payload(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _is_sensitive_remote_api_diagnostic_key(key_text):
                continue
            sanitized[key_text] = _sanitize_structured_diagnostic_payload(item)
        return sanitized
    return value


def _sanitize_diagnostic_text(value: Any) -> str:
    parsed = _parse_json_payload(value)
    if parsed:
        sanitized = _sanitize_structured_diagnostic_payload(parsed)
        if isinstance(sanitized, dict) and sanitized:
            return json.dumps(sanitized, ensure_ascii=False)
    return _humanize_release_scorecard_diagnostic(value)


def _sanitize_release_scorecard_stdout(value: Any, summary: dict[str, Any]) -> str:
    parsed = _parse_json_payload(value)
    if not parsed:
        parsed = summary
    sanitized = _sanitize_release_scorecard_summary_payload(parsed)
    if isinstance(sanitized, dict) and sanitized:
        return json.dumps(sanitized, ensure_ascii=False, indent=2)
    return _humanize_release_scorecard_diagnostic(value)


FULL_VERIFY_DIAGNOSTIC_TEXT_KEYS = {
    "stdout",
    "stderr",
    "initial_failure_stdout",
    "initial_failure_stderr",
}


def _sanitize_release_scorecard_report_payload(payload: dict[str, Any]) -> dict[str, Any]:
    stdout_summary = _parse_json_payload(payload.get("stdout"))
    sanitized: dict[str, Any] = {}
    for key, item in payload.items():
        key_text = str(key)
        if key_text == "stdout":
            sanitized[key_text] = _sanitize_release_scorecard_stdout(item, stdout_summary)
        elif key_text == "stderr":
            sanitized[key_text] = _humanize_release_scorecard_diagnostic(item)
        else:
            sanitized[key_text] = _sanitize_full_verify_report_diagnostics(item)
    return sanitized


def _sanitize_full_verify_report_diagnostics(value: Any) -> Any:
    if isinstance(value, list):
        return [_sanitize_full_verify_report_diagnostics(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text == "release_scorecard" and isinstance(item, dict):
                sanitized[key_text] = _sanitize_release_scorecard_report_payload(item)
            elif key_text in FULL_VERIFY_DIAGNOSTIC_TEXT_KEYS:
                sanitized[key_text] = _sanitize_diagnostic_text(item)
            else:
                sanitized[key_text] = _sanitize_full_verify_report_diagnostics(item)
        return sanitized
    return value


def _repo_relative_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return ROOT_DIR / path


def validate_report_artifact_hygiene(
    *,
    report_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "report_artifact_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = report_dirs or REPORT_ARTIFACT_DIRECTORIES
    forbidden_artifacts: list[str] = []
    for report_dir in scanned_dirs:
        if not report_dir.exists():
            continue
        for pattern in FORBIDDEN_REPORT_ARTIFACT_PATTERNS:
            forbidden_artifacts.extend(
                _display_path(path, root_dir)
                for path in sorted(report_dir.rglob(pattern))
                if path.is_file()
            )
        for archive_path in sorted(report_dir.rglob("*")):
            if (
                archive_path.is_file()
                and archive_path.suffix.lower() in GOVERNANCE_ARCHIVE_SUFFIXES
            ):
                forbidden_artifacts.extend(
                    _iter_forbidden_report_archive_members(
                        archive_path,
                        root_dir=root_dir,
                    )
                )
    forbidden_artifacts.sort()
    duration_seconds = round(time.time() - started_at, 2)
    ok = not forbidden_artifacts
    payload = {
        "forbidden_artifact_count": len(forbidden_artifacts),
        "forbidden_artifacts": forbidden_artifacts,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Forbidden report artifacts found. Remove stale "
            f"{', '.join(FORBIDDEN_REPORT_ARTIFACT_PATTERNS)} files before release."
        ),
        "ok": ok,
        **payload,
    }


def validate_openapi_response_content_hygiene(
    *,
    openapi_path: Path | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "openapi_response_content_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    contract_path = (
        openapi_path
        or root_dir / "packages" / "contracts" / "openapi" / "openapi.json"
    )
    payload = _read_json_payload(contract_path)
    paths = payload.get("paths")
    missing_content: list[dict[str, str]] = []
    if isinstance(paths, dict):
        for path, operation_map in sorted(paths.items()):
            if not isinstance(operation_map, dict):
                continue
            for method, operation in sorted(operation_map.items()):
                method_text = str(method).lower()
                if method_text not in {"get", "post", "put", "patch", "delete"}:
                    continue
                if not isinstance(operation, dict):
                    continue
                responses = operation.get("responses")
                if not isinstance(responses, dict):
                    continue
                response = responses.get("200") or responses.get(200)
                if response is None:
                    continue
                content = response.get("content") if isinstance(response, dict) else None
                if not isinstance(content, dict) or not content:
                    missing_content.append(
                        {
                            "path": str(path),
                            "method": method_text,
                            "operation_id": str(operation.get("operationId") or ""),
                            "status_code": "200",
                        }
                    )
                    continue
                for media_type, media_payload in sorted(content.items()):
                    if isinstance(media_payload, dict) and "schema" in media_payload:
                        continue
                    missing_content.append(
                        {
                            "path": str(path),
                            "method": method_text,
                            "operation_id": str(operation.get("operationId") or ""),
                            "status_code": "200",
                            "media_type": str(media_type),
                        }
                    )
    elif contract_path.exists():
        missing_content.append(
            {
                "path": _display_path(contract_path, root_dir),
                "method": "",
                "operation_id": "",
                "status_code": "invalid_openapi_paths",
            }
        )
    else:
        missing_content.append(
            {
                "path": _display_path(contract_path, root_dir),
                "method": "",
                "operation_id": "",
                "status_code": "missing_openapi_contract",
            }
        )

    duration_seconds = round(time.time() - started_at, 2)
    ok = not missing_content
    result_payload = {
        "openapi_path": _display_path(contract_path, root_dir),
        "missing_openapi_response_content_count": len(missing_content),
        "missing_openapi_response_content": missing_content,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(result_payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "OpenAPI 200 responses without content schemas found. "
            "Declare response content media types before publishing generated contracts."
        ),
        "ok": ok,
        **result_payload,
    }


def validate_python_bytecode_artifact_hygiene(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "python_bytecode_artifact_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = scan_dirs or [
        root_dir / relative_dir
        for relative_dir in PYTHON_BYTECODE_ARTIFACT_RELATIVE_DIRS
    ]
    forbidden_artifacts: list[str] = []
    for scan_dir in scanned_dirs:
        if not scan_dir.exists():
            continue
        for path in sorted(scan_dir.rglob("*")):
            if path.name == "__pycache__" or path.suffix in {".pyc", ".pyo"}:
                forbidden_artifacts.append(_display_path(path, root_dir))
    forbidden_artifacts = sorted(set(forbidden_artifacts))
    duration_seconds = round(time.time() - started_at, 2)
    ok = not forbidden_artifacts
    payload = {
        "forbidden_bytecode_artifact_count": len(forbidden_artifacts),
        "forbidden_bytecode_artifacts": forbidden_artifacts,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Python bytecode artifacts found in governance/offline directories. "
            "Remove __pycache__, *.pyc and *.pyo files before release."
        ),
        "ok": ok,
        **payload,
    }


def validate_artifact_location_hygiene(
    *,
    root_dir: Path = ROOT_DIR,
    relative_dirs: tuple[Path, ...] = UNEXPECTED_ARTIFACT_LOCATION_RELATIVE_DIRS,
    name: str = "artifact_location_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    unexpected_locations = [
        relative_dir.as_posix()
        for relative_dir in relative_dirs
        if (root_dir / relative_dir).exists()
    ]
    duration_seconds = round(time.time() - started_at, 2)
    ok = not unexpected_locations
    payload = {
        "unexpected_artifact_location_count": len(unexpected_locations),
        "unexpected_artifact_locations": unexpected_locations,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Unexpected generated artifact locations found. Generated governance "
            "reports must live under repository-level evaluation/ or modeling/ paths."
        ),
        "ok": ok,
        **payload,
    }


def validate_governance_secret_hygiene(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "governance_secret_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = scan_dirs or GOVERNANCE_SECRET_SCAN_DIRECTORIES
    raw_secret_hits: list[dict[str, Any]] = []
    for path in _iter_governance_scan_files(scanned_dirs):
        for display_path, lines in _iter_governance_text_lines(
            path,
            root_dir=root_dir,
            text_suffixes=GOVERNANCE_SECRET_TEXT_SUFFIXES,
        ):
            for line_number, line in enumerate(lines, start=1):
                for pattern_name, pattern in RAW_SECRET_PATTERNS:
                    if not pattern.search(line):
                        continue
                    raw_secret_hits.append(
                        {
                            "path": display_path,
                            "line": line_number,
                            "pattern": pattern_name,
                        }
                    )
                    break

    duration_seconds = round(time.time() - started_at, 2)
    ok = not raw_secret_hits
    payload = {
        "raw_secret_hit_count": len(raw_secret_hits),
        "raw_secret_hits": raw_secret_hits,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Raw secret-like values found in governance artifacts. "
            "Redact keys before release; this report intentionally omits matched values."
        ),
        "ok": ok,
        **payload,
    }


def validate_governance_artifact_reference_hygiene(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "governance_artifact_reference_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = scan_dirs or GOVERNANCE_SECRET_SCAN_DIRECTORIES
    forbidden_reference_hits: list[dict[str, Any]] = []
    for path in _iter_governance_scan_files(scanned_dirs):
        for display_path, lines in _iter_governance_text_lines(
            path,
            root_dir=root_dir,
            text_suffixes=GOVERNANCE_SECRET_TEXT_SUFFIXES,
        ):
            for line_number, line in enumerate(lines, start=1):
                normalized_line = line.replace("\\/", "/")
                if any(
                    root_text and root_text in normalized_line
                    for root_text in _local_workspace_roots(root_dir)
                ):
                    forbidden_reference_hits.append(
                        {
                            "path": display_path,
                            "line": line_number,
                            "pattern": "local_workspace_absolute_path",
                        }
                    )
                    break
                normalized_line = _relativize_local_workspace_reference_text(
                    normalized_line,
                    root_dir=root_dir,
                )
                for pattern_name, pattern in FORBIDDEN_GOVERNANCE_ARTIFACT_REFERENCE_PATTERNS:
                    if not pattern.search(normalized_line):
                        continue
                    forbidden_reference_hits.append(
                        {
                            "path": display_path,
                            "line": line_number,
                            "pattern": pattern_name,
                        }
                    )
                    break

    duration_seconds = round(time.time() - started_at, 2)
    ok = not forbidden_reference_hits
    payload = {
        "forbidden_reference_hit_count": len(forbidden_reference_hits),
        "forbidden_reference_hits": forbidden_reference_hits,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Forbidden test-artifact references found in governance artifacts. "
            "Regenerate reports from repository-level runtime inputs before release."
        ),
        "ok": ok,
        **payload,
    }


def validate_governance_human_report_key_hygiene(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "governance_human_report_key_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = scan_dirs or REPORT_ARTIFACT_DIRECTORIES
    raw_key_hits: list[dict[str, Any]] = []
    for scan_dir in scanned_dirs:
        if not scan_dir.exists():
            continue
        for path in sorted(scan_dir.rglob("*")):
            if not path.is_file():
                continue
            for display_path, lines in _iter_governance_text_lines(
                path,
                root_dir=root_dir,
                text_suffixes=GOVERNANCE_HUMAN_REPORT_KEY_SCAN_SUFFIXES,
            ):
                for line_number, line in enumerate(lines, start=1):
                    for pattern_name, pattern in FORBIDDEN_GOVERNANCE_HUMAN_REPORT_RAW_KEY_PATTERNS:
                        if not pattern.search(line):
                            continue
                        raw_key_hits.append(
                            {
                                "path": display_path,
                                "line": line_number,
                                "pattern": pattern_name,
                            }
                        )
                        break

    duration_seconds = round(time.time() - started_at, 2)
    ok = not raw_key_hits
    payload = {
        "raw_key_hit_count": len(raw_key_hits),
        "raw_key_hits": raw_key_hits,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Raw internal keys found in human-readable governance reports. "
            "Render known warning, stage and observability keys through display labels before release."
        ),
        "ok": ok,
        **payload,
    }


def _json_path_append(parent: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{parent}[{key}]"
    if not parent:
        return key
    return f"{parent}.{key}"


def _iter_governance_human_json_strings(
    value: Any,
    *,
    json_path: str = "",
    key_path: tuple[str, ...] = (),
) -> list[tuple[str, str]]:
    if isinstance(value, dict):
        entries: list[tuple[str, str]] = []
        for raw_key, item in value.items():
            key = str(raw_key)
            if key in GOVERNANCE_ARTIFACT_NOISE_JSON_FIELD_KEYS:
                entries.append((_json_path_append(json_path, key), key))
            entries.extend(
                _iter_governance_human_json_strings(
                    item,
                    json_path=_json_path_append(json_path, key),
                    key_path=(*key_path, key),
                )
            )
        return entries
    if isinstance(value, list):
        entries = []
        for index, item in enumerate(value):
            entries.extend(
                _iter_governance_human_json_strings(
                    item,
                    json_path=_json_path_append(json_path, index),
                    key_path=key_path,
                )
            )
        return entries
    if not isinstance(value, str):
        return []
    leaf_key = key_path[-1] if key_path else ""
    if leaf_key == "model":
        return [(json_path, f'"model": "{value}"')]
    if leaf_key in GOVERNANCE_ARTIFACT_NOISE_JSON_SCALAR_KEYS or any(
        key in GOVERNANCE_ARTIFACT_NOISE_JSON_LIST_KEYS for key in key_path
    ):
        return [(json_path, value)]
    return []


def _iter_governance_human_json_entries(
    path: Path,
    *,
    root_dir: Path,
) -> list[tuple[str, str, str]]:
    if path.suffix.lower() not in GOVERNANCE_ARTIFACT_NOISE_JSON_SUFFIXES:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [
        (_display_path(path, root_dir), json_path, value)
        for json_path, value in _iter_governance_human_json_strings(payload)
    ]


def validate_governance_artifact_noise_hygiene(
    *,
    scan_dirs: list[Path] | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "governance_artifact_noise_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    scanned_dirs = scan_dirs or REPORT_ARTIFACT_DIRECTORIES
    noise_hits: list[dict[str, Any]] = []
    for scan_dir in scanned_dirs:
        if not scan_dir.exists():
            continue
        for path in _iter_governance_scan_files([scan_dir]):
            for display_path, lines in _iter_governance_text_lines(
                path,
                root_dir=root_dir,
                text_suffixes=GOVERNANCE_ARTIFACT_NOISE_TEXT_SUFFIXES,
            ):
                for line_number, line in enumerate(lines, start=1):
                    for pattern_name, pattern in FORBIDDEN_GOVERNANCE_ARTIFACT_NOISE_PATTERNS:
                        if not pattern.search(line):
                            continue
                        noise_hits.append(
                            {
                                "path": display_path,
                                "line": line_number,
                                "pattern": pattern_name,
                            }
                        )
                        break
            for display_path, json_path, value in _iter_governance_human_json_entries(
                path,
                root_dir=root_dir,
            ):
                for pattern_name, pattern in FORBIDDEN_GOVERNANCE_ARTIFACT_NOISE_PATTERNS:
                    if not pattern.search(value):
                        continue
                    noise_hits.append(
                        {
                            "path": display_path,
                            "line": 0,
                            "json_path": json_path,
                            "pattern": pattern_name,
                        }
                    )
                    break

    noise_hits.sort(
        key=lambda item: (
            str(item.get("path", "")),
            _safe_int(item.get("line")),
            str(item.get("json_path", "")),
            str(item.get("pattern", "")),
        )
    )
    duration_seconds = round(time.time() - started_at, 2)
    ok = not noise_hits
    payload = {
        "noise_hit_count": len(noise_hits),
        "noise_hits": noise_hits,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Human-facing governance artifacts contain internal English/noise phrases. "
            "Render public reports and human JSON fields with delivery-ready wording."
        ),
        "ok": ok,
        **payload,
    }


def _read_json_payload(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _read_jsonl_payloads(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _runtime_feedback_trace_provider(trace: Any) -> str:
    if not isinstance(trace, dict):
        return "unknown"
    provider = str(trace.get("provider") or "").strip()
    if provider and provider != "unknown":
        return provider
    understanding_trace = trace.get("understanding_trace")
    if isinstance(understanding_trace, dict):
        provider = str(understanding_trace.get("provider") or "").strip()
        if provider:
            return provider
    provider = str(trace.get("runtime_backend") or "").strip()
    return provider or "unknown"


def _feedback_trace_provider_by_session(feedback_rows: list[dict[str, Any]]) -> dict[str, str]:
    providers: dict[str, str] = {}
    for row in feedback_rows:
        session_id = str(row.get("session_id") or "").strip()
        if not session_id or session_id in providers:
            continue
        provider = _runtime_feedback_trace_provider(row.get("trace"))
        if provider and provider != "unknown":
            providers[session_id] = provider
    return providers


def _increment_count(counts: dict[str, int], key: str) -> None:
    counts[key] = counts.get(key, 0) + 1


def _safe_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "y", "是"}:
            return True
        if normalized in {"false", "0", "no", "n", "否", ""}:
            return False
    return bool(value)


def validate_runtime_feedback_gap_trace_freshness(
    *,
    session_nl_ir_path: Path | None = None,
    feedback_path: Path | None = None,
    gap_report_path: Path | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "runtime_feedback_gap_trace_freshness",
) -> dict[str, Any]:
    started_at = time.time()
    resolved_session_nl_ir_path = session_nl_ir_path or (
        root_dir / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl"
    )
    resolved_feedback_path = feedback_path or (
        root_dir / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
    )
    resolved_gap_report_path = gap_report_path or (
        root_dir / "modeling" / "reports" / "runtime-feedback-gap-report-latest.json"
    )
    required_inputs = [
        ("会话训练导出", resolved_session_nl_ir_path),
        ("运行反馈导出", resolved_feedback_path),
        ("运行反馈缺口报告", resolved_gap_report_path),
    ]
    missing_inputs = [
        label for label, path in required_inputs if not path.exists()
    ]
    if missing_inputs:
        duration_seconds = round(time.time() - started_at, 2)
        payload = {
            "skipped_reason": "missing_runtime_feedback_gap_inputs",
            "missing_input_count": len(missing_inputs),
            "missing_inputs": missing_inputs,
            "expected_provider_session_counts": {},
            "actual_provider_session_counts": {},
            "provider_count_mismatches": [],
        }
        return {
            "name": name,
            "command": ["internal", name],
            "resolved_command": ["internal", name],
            "cwd": _display_path(root_dir, root_dir),
            "returncode": 0,
            "duration_seconds": duration_seconds,
            "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
            "stderr": "",
            "ok": True,
            "skipped": True,
            **payload,
        }

    session_rows = _read_jsonl_payloads(resolved_session_nl_ir_path)
    feedback_rows = _read_jsonl_payloads(resolved_feedback_path)
    feedback_provider_by_session = _feedback_trace_provider_by_session(feedback_rows)
    expected_provider_counts: dict[str, int] = {}
    for row in session_rows:
        session_id = str(row.get("id") or row.get("session_id") or "").strip()
        provider = _runtime_feedback_trace_provider(row.get("trace"))
        if provider == "unknown" and session_id:
            provider = feedback_provider_by_session.get(session_id, provider)
        _increment_count(expected_provider_counts, provider)

    gap_report = _read_json_payload(resolved_gap_report_path)
    provider_coverage = gap_report.get("provider_coverage")
    actual_provider_counts: dict[str, int] = {}
    if isinstance(provider_coverage, dict):
        for provider, profile in provider_coverage.items():
            if not isinstance(profile, dict):
                continue
            actual_provider_counts[str(provider)] = _safe_int(
                profile.get("session_count")
            )

    mismatches: list[dict[str, Any]] = []
    for provider in sorted(set(expected_provider_counts) | set(actual_provider_counts)):
        expected_count = expected_provider_counts.get(provider, 0)
        actual_count = actual_provider_counts.get(provider, 0)
        if expected_count == actual_count:
            continue
        mismatches.append(
            {
                "provider": provider,
                "expected_session_count": expected_count,
                "actual_session_count": actual_count,
            }
        )

    duration_seconds = round(time.time() - started_at, 2)
    ok = not mismatches
    payload = {
        "session_record_count": len(session_rows),
        "feedback_record_count": len(feedback_rows),
        "feedback_trace_provider_session_count": len(feedback_provider_by_session),
        "expected_provider_session_counts": dict(sorted(expected_provider_counts.items())),
        "actual_provider_session_counts": dict(sorted(actual_provider_counts.items())),
        "provider_count_mismatches": mismatches,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Runtime feedback gap report provider coverage is stale. "
            "Regenerate runtime feedback gap artifacts after trace fallback changes."
        ),
        "ok": ok,
        **payload,
    }


def _holdout_gap_expected_real_blocked(summary: dict[str, Any]) -> bool:
    real_target_count = _safe_int(summary.get("real_target_count")) or 40
    return bool(
        _safe_int(summary.get("real_approved_count")) < real_target_count
        or _safe_int(summary.get("real_source_gap")) > 0
        or _safe_int(summary.get("real_standalone_ready_source_gap")) > 0
        or _safe_int(summary.get("real_placeholder_count")) > 0
        or _safe_int(summary.get("real_pending_resolution_count")) > 0
        or _safe_int(summary.get("real_approved_duplicate_question_count")) > 0
        or _safe_int(summary.get("real_context_bound_unique_question_count")) > 0
        or _safe_int(summary.get("real_invalid_derived_candidate_count")) > 0
        or _safe_int(summary.get("missing_session_export_dir_count")) > 0
    )


def _holdout_gap_expected_demo_blocked(summary: dict[str, Any]) -> bool:
    demo_target_count = _safe_int(summary.get("demo_target_count")) or 20
    return bool(
        _safe_int(summary.get("demo_approved_count")) < demo_target_count
        or _safe_int(summary.get("demo_approved_duplicate_question_count")) > 0
    )


def validate_holdout_gap_blocked_flag_consistency(
    *,
    holdout_gap_report_path: Path | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "holdout_gap_blocked_flag_consistency",
) -> dict[str, Any]:
    started_at = time.time()
    resolved_holdout_gap_report_path = holdout_gap_report_path or (
        root_dir / "modeling" / "reports" / "holdout-gap-report-latest.json"
    )
    if not resolved_holdout_gap_report_path.exists():
        duration_seconds = round(time.time() - started_at, 2)
        payload = {
            "skipped_reason": "missing_holdout_gap_report",
            "blocked_flag_mismatches": [],
        }
        return {
            "name": name,
            "command": ["internal", name],
            "resolved_command": ["internal", name],
            "cwd": _display_path(root_dir, root_dir),
            "returncode": 0,
            "duration_seconds": duration_seconds,
            "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
            "stderr": "",
            "ok": True,
            "skipped": True,
            **payload,
        }

    report = _read_json_payload(resolved_holdout_gap_report_path)
    summary = report.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    expected_real_blocked = _holdout_gap_expected_real_blocked(summary)
    actual_real_blocked = _safe_bool(summary.get("real_blocked"))
    expected_demo_blocked = _holdout_gap_expected_demo_blocked(summary)
    actual_demo_blocked = _safe_bool(summary.get("demo_blocked"))
    mismatch_specs = [
        (
            "real_blocked",
            expected_real_blocked,
            actual_real_blocked,
            "真实留出集存在阻断条件但 blocked flag 未置位",
            "真实留出集 blocked flag 已置位但未发现阻断条件",
        ),
        (
            "demo_blocked",
            expected_demo_blocked,
            actual_demo_blocked,
            "Demo 留出集存在阻断条件但 blocked flag 未置位",
            "Demo 留出集 blocked flag 已置位但未发现阻断条件",
        ),
    ]
    mismatches: list[dict[str, Any]] = []
    for flag, expected, actual, missing_reason, extra_reason in mismatch_specs:
        if expected == actual:
            continue
        mismatches.append(
            {
                "flag": flag,
                "expected": expected,
                "actual": actual,
                "reason": missing_reason if expected else extra_reason,
            }
        )

    duration_seconds = round(time.time() - started_at, 2)
    ok = not mismatches
    payload = {
        "expected_real_blocked": expected_real_blocked,
        "actual_real_blocked": actual_real_blocked,
        "expected_demo_blocked": expected_demo_blocked,
        "actual_demo_blocked": actual_demo_blocked,
        "blocked_flag_mismatches": mismatches,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else "Holdout gap report blocked flags do not match source blocker conditions.",
        "ok": ok,
        **payload,
    }


def _parse_json_payload(value: Any) -> dict[str, Any]:
    if not isinstance(value, str) or not value.strip():
        return {}
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _release_scorecard_recommended_actions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    actions = payload.get("recommended_actions")
    if not isinstance(actions, list):
        summary = payload.get("summary")
        if isinstance(summary, dict):
            actions = summary.get("recommended_actions")
    if not isinstance(actions, list):
        return []
    return [action for action in actions if isinstance(action, dict)]


def _sanitize_release_scorecard_recommended_actions(
    payload: dict[str, Any],
) -> list[dict[str, str]]:
    sanitized_actions: list[dict[str, str]] = []
    for action in _release_scorecard_recommended_actions(payload):
        label = _humanize_release_scorecard_diagnostic(action.get("label", ""))
        command = _sanitize_local_artifact_reference_text(
            redact_raw_secret_text(action.get("command", "")),
            root_dir=ROOT_DIR,
        ).strip()
        reason = _humanize_release_scorecard_diagnostic(action.get("reason", ""))
        if label and command:
            sanitized_actions.append(
                {
                    "label": label,
                    "command": command,
                    "reason": reason,
                }
            )
    return sanitized_actions


def _parse_make_targets(makefile_path: Path) -> set[str]:
    if not makefile_path.exists():
        return set()
    targets: set[str] = set()
    try:
        lines = makefile_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    for line in lines:
        if not line or line.startswith(("\t", " ")):
            continue
        if line.startswith("."):
            continue
        match = re.match(r"^([^:#=\s][^:#=]*):", line)
        if not match:
            continue
        for target in match.group(1).split():
            if target and not target.startswith("."):
                targets.add(target)
    return targets


def _find_command_token(tokens: list[str], command_name: str) -> int | None:
    for index, token in enumerate(tokens):
        if Path(token).name == command_name:
            return index
    return None


def _make_target_from_tokens(tokens: list[str]) -> str | None:
    make_index = _find_command_token(tokens, "make")
    if make_index is None:
        return None
    for token in tokens[make_index + 1 :]:
        if token.startswith("-") or "=" in token:
            continue
        return token
    return None


def _is_python_token(token: str) -> bool:
    name = Path(token).name
    return name == "python" or name == "python3" or bool(re.match(r"^python\d+(?:\.\d+)?$", name))


def _find_python_index(tokens: list[str]) -> int | None:
    for index, token in enumerate(tokens):
        if _is_python_token(token):
            return index
    return None


def _python_module_exists(module_name: str, *, root_dir: Path) -> bool:
    module_path = Path(*module_name.split("."))
    candidates = [
        root_dir / module_path.with_suffix(".py"),
        root_dir / module_path / "__init__.py",
        root_dir / "apps" / "api" / module_path.with_suffix(".py"),
        root_dir / "apps" / "api" / module_path / "__init__.py",
    ]
    return any(candidate.exists() for candidate in candidates)


def _python_script_exists(script_path: str, *, root_dir: Path) -> bool:
    path = Path(script_path)
    if not path.is_absolute():
        path = root_dir / path
    return path.exists() and path.is_file()


def _openapi_paths(openapi_path: Path | None) -> dict[str, Any]:
    if openapi_path is None:
        return {}
    payload = _read_json_payload(openapi_path)
    paths = payload.get("paths")
    return paths if isinstance(paths, dict) else {}


def _openapi_template_matches(template: str, concrete_path: str) -> bool:
    template_segments = template.strip("/").split("/")
    concrete_segments = concrete_path.strip("/").split("/")
    if len(template_segments) != len(concrete_segments):
        return False
    for template_segment, concrete_segment in zip(template_segments, concrete_segments):
        if template_segment.startswith("{") and template_segment.endswith("}"):
            if not concrete_segment:
                return False
            continue
        if template_segment != concrete_segment:
            return False
    return True


def _openapi_get_route_exists(path: str, *, openapi_path: Path | None) -> bool:
    for template, operation_map in _openapi_paths(openapi_path).items():
        if not _openapi_template_matches(str(template), path):
            continue
        if not isinstance(operation_map, dict):
            return False
        return any(str(method).lower() == "get" for method in operation_map)
    return False


def _recommended_action_command_issue(
    *,
    action: dict[str, Any],
    reason: str,
    detail: str,
) -> dict[str, str]:
    return {
        "label": str(action.get("label") or "").strip() or "未命名建议动作",
        "command": str(action.get("command") or "").strip(),
        "reason": reason,
        "detail": detail,
    }


def _validate_recommended_action_command(
    action: dict[str, Any],
    *,
    make_targets: set[str],
    makefile_path: Path,
    openapi_path: Path | None,
    root_dir: Path,
) -> dict[str, str] | None:
    command = str(action.get("command") or "").strip()
    if not command:
        return _recommended_action_command_issue(
            action=action,
            reason="missing_command",
            detail="建议动作缺少 command 字段。",
        )
    try:
        tokens = shlex.split(command)
    except ValueError as exc:
        return _recommended_action_command_issue(
            action=action,
            reason="invalid_shell_command",
            detail=f"命令无法按 shell 语法解析：{exc}",
        )
    if not tokens:
        return _recommended_action_command_issue(
            action=action,
            reason="missing_command",
            detail="建议动作 command 为空。",
        )

    if _find_command_token(tokens, "make") is not None:
        target = _make_target_from_tokens(tokens)
        if not makefile_path.exists():
            return _recommended_action_command_issue(
                action=action,
                reason="missing_makefile",
                detail=f"未找到 Makefile：{_display_path(makefile_path, root_dir)}。",
            )
        if not target or target not in make_targets:
            return _recommended_action_command_issue(
                action=action,
                reason="missing_make_target",
                detail=f"Make target `{target or '<empty>'}` 不存在。",
            )
        return None

    python_index = _find_python_index(tokens)
    if python_index is not None:
        if len(tokens) > python_index + 2 and tokens[python_index + 1] == "-m":
            module_name = tokens[python_index + 2]
            if not _python_module_exists(module_name, root_dir=root_dir):
                return _recommended_action_command_issue(
                    action=action,
                    reason="missing_python_module",
                    detail=f"Python module `{module_name}` 不存在。",
                )
            return None
        for token in tokens[python_index + 1 :]:
            if token.startswith("-"):
                continue
            if token.endswith(".py"):
                if not _python_script_exists(token, root_dir=root_dir):
                    return _recommended_action_command_issue(
                        action=action,
                        reason="missing_python_script",
                        detail=f"Python script `{token}` 不存在。",
                    )
                return None
            break
        return _recommended_action_command_issue(
            action=action,
            reason="unsupported_python_command",
            detail="Python 推荐动作必须使用 `python -m module` 或 `python script.py` 形式。",
        )

    if tokens[0].upper() == "GET":
        path = tokens[1] if len(tokens) > 1 else ""
        if not path or not _openapi_get_route_exists(path, openapi_path=openapi_path):
            return _recommended_action_command_issue(
                action=action,
                reason="missing_openapi_route",
                detail=f"OpenAPI 中未找到 GET `{path or '<empty>'}` 路由。",
            )
        return None

    if tokens[0].upper() == "EDIT":
        path = Path(tokens[1]) if len(tokens) > 1 else Path()
        target_path = path if path.is_absolute() else root_dir / path
        if not path or not target_path.exists() or not target_path.is_file():
            return _recommended_action_command_issue(
                action=action,
                reason="missing_edit_target",
                detail=f"EDIT 目标文件 `{tokens[1] if len(tokens) > 1 else '<empty>'}` 不存在。",
            )
        try:
            target_path.resolve().relative_to(root_dir.resolve())
        except ValueError:
            return _recommended_action_command_issue(
                action=action,
                reason="edit_target_outside_repository",
                detail="EDIT 目标文件必须位于仓库内。",
            )
        return None

    return _recommended_action_command_issue(
        action=action,
        reason="unsupported_recommended_action_command",
        detail="推荐动作命令不属于当前 full_verify 可解析的 Make、Python、GET API 或 EDIT 文件入口。",
    )


def validate_release_recommended_action_command_hygiene(
    *,
    release_scorecard_path: Path,
    makefile_path: Path | None = None,
    openapi_path: Path | None = None,
    root_dir: Path = ROOT_DIR,
    name: str = "release_recommended_action_command_hygiene",
) -> dict[str, Any]:
    started_at = time.time()
    makefile = makefile_path or root_dir / "Makefile"
    openapi = openapi_path or root_dir / "packages" / "contracts" / "openapi" / "openapi.json"
    payload = _read_json_payload(release_scorecard_path)
    actions = _release_scorecard_recommended_actions(payload)
    make_targets = _parse_make_targets(makefile)
    issues: list[dict[str, str]] = []
    checked_count = 0
    for action in actions:
        if not str(action.get("command") or "").strip():
            issue = _validate_recommended_action_command(
                action,
                make_targets=make_targets,
                makefile_path=makefile,
                openapi_path=openapi,
                root_dir=root_dir,
            )
            if issue:
                issues.append(issue)
            continue
        checked_count += 1
        issue = _validate_recommended_action_command(
            action,
            make_targets=make_targets,
            makefile_path=makefile,
            openapi_path=openapi,
            root_dir=root_dir,
        )
        if issue:
            issues.append(issue)

    issues = [
        sanitize_local_artifact_references(issue, root_dir=root_dir)
        for issue in issues
    ]
    duration_seconds = round(time.time() - started_at, 2)
    ok = not issues
    payload = {
        "checked_recommended_action_command_count": checked_count,
        "recommended_action_command_issue_count": len(issues),
        "recommended_action_command_issues": issues,
    }
    return {
        "name": name,
        "command": ["internal", name],
        "resolved_command": ["internal", name],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": 0 if ok else 1,
        "duration_seconds": duration_seconds,
        "stdout": json.dumps(payload, ensure_ascii=False, indent=2),
        "stderr": ""
        if ok
        else (
            "Release scorecard recommended action commands do not resolve. "
            "Keep Make targets, Python modules/scripts and OpenAPI routes aligned with scorecard advice."
        ),
        "ok": ok,
        **payload,
    }


def _release_scorecard_payload(
    release_scorecard_result: dict[str, Any],
    release_scorecard_output: Path,
) -> dict[str, Any]:
    payload = _read_json_payload(release_scorecard_output)
    if not payload:
        payload = _parse_json_payload(release_scorecard_result.get("stdout"))
    return payload


def _release_scorecard_summary_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary", payload)
    return summary if isinstance(summary, dict) else {}


def _release_scorecard_summary(
    release_scorecard_result: dict[str, Any],
    release_scorecard_output: Path,
) -> dict[str, Any]:
    return _release_scorecard_summary_from_payload(
        _release_scorecard_payload(
            release_scorecard_result,
            release_scorecard_output,
        )
    )


def _humanized_release_scorecard_diagnostic_list(value: Any) -> list[str]:
    return [_humanize_release_scorecard_diagnostic(item) for item in _safe_string_list(value)]


def _manifest_record_count(payload: dict[str, Any], key: str) -> int:
    manifest = payload.get(key)
    if not isinstance(manifest, dict):
        return 0
    return _safe_int(manifest.get("record_count"))


def _runtime_feedback_export_summary_fields(
    refresh_payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "runtime_feedback_export_db_refresh_ok": refresh_payload.get("db_refresh_ok"),
        "runtime_feedback_export_db_refresh_error_type": refresh_payload.get(
            "db_refresh_error_type"
        ),
        "runtime_feedback_export_db_refresh_message": str(
            refresh_payload.get("db_refresh_message") or ""
        ),
        "runtime_feedback_export_system_database_url_redacted": refresh_payload.get(
            "system_database_url_redacted"
        ),
        "runtime_feedback_export_system_database_driver": refresh_payload.get(
            "system_database_driver"
        ),
        "runtime_feedback_export_system_database_database": refresh_payload.get(
            "system_database_database"
        ),
        "runtime_feedback_export_record_count": _manifest_record_count(
            refresh_payload,
            "runtime_feedback_manifest",
        ),
        "runtime_feedback_export_preference_record_count": _manifest_record_count(
            refresh_payload,
            "preference_manifest",
        ),
        "runtime_feedback_export_revision_record_count": _manifest_record_count(
            refresh_payload,
            "revision_manifest",
        ),
    }


def annotate_training_ops_refresh_with_runtime_feedback_export(
    *,
    runtime_feedback_export_refresh_output: Path,
    training_ops_refresh_output: Path,
) -> bool:
    refresh_payload = _read_json_payload(runtime_feedback_export_refresh_output)
    if not refresh_payload:
        return False

    training_ops_refresh = _read_json_payload(training_ops_refresh_output)
    if not training_ops_refresh:
        return False

    summary = training_ops_refresh.get("summary")
    if not isinstance(summary, dict):
        summary = {}
        training_ops_refresh["summary"] = summary

    summary.update(_runtime_feedback_export_summary_fields(refresh_payload))
    training_ops_refresh_output.write_text(
        json.dumps(training_ops_refresh, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    stamp_report_metadata(
        training_ops_refresh_output,
        report_kind="training_ops_refresh_report",
    )
    return True


_RELEASE_SCORECARD_GATE_TRAINING_OPS_SUMMARY_FIELDS = {
    "runtime_feedback_collection_workbook_planned_feedback_record_count": (
        "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
    ),
    "runtime_feedback_collection_workbook_planned_preference_label_count": (
        "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
    ),
    "runtime_feedback_collection_workbook_planned_revision_label_count": (
        "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
    ),
}


def annotate_release_scorecard_gate_with_training_ops_refresh(
    *,
    release_scorecard_gate: dict[str, Any],
    training_ops_refresh_output: Path,
) -> bool:
    training_ops_refresh = _read_json_payload(training_ops_refresh_output)
    if not training_ops_refresh:
        return False
    summary = training_ops_refresh.get("summary")
    if not isinstance(summary, dict):
        return False

    annotated = False
    for gate_key, summary_key in _RELEASE_SCORECARD_GATE_TRAINING_OPS_SUMMARY_FIELDS.items():
        if summary_key not in summary:
            continue
        release_scorecard_gate[gate_key] = _safe_int(summary.get(summary_key))
        annotated = True
    return annotated


def build_release_scorecard_gate(
    release_scorecard_result: dict[str, Any],
    release_scorecard_output: Path,
) -> dict[str, Any]:
    release_scorecard_result = redact_command_result(release_scorecard_result)
    command_ok = bool(release_scorecard_result.get("ok"))
    payload = _release_scorecard_payload(
        release_scorecard_result,
        release_scorecard_output,
    )
    summary = _release_scorecard_summary_from_payload(payload)
    status = str(summary.get("scorecard_status") or "missing")
    blocker_count = _safe_int(summary.get("blocker_count"))
    review_note_count = _safe_int(summary.get("review_note_count"))
    blockers = _humanized_release_scorecard_diagnostic_list(
        payload.get("blockers", summary.get("blockers"))
    )
    review_notes = _humanized_release_scorecard_diagnostic_list(
        payload.get("review_notes", summary.get("review_notes"))
    )
    runtime_feedback_gap_blockers = _humanized_release_scorecard_diagnostic_list(
        summary.get("runtime_feedback_gap_blockers")
    )
    runtime_feedback_gap_blocker_count = _safe_int(
        summary.get("runtime_feedback_gap_blocker_count")
    )
    if runtime_feedback_gap_blocker_count == 0 and runtime_feedback_gap_blockers:
        runtime_feedback_gap_blocker_count = len(runtime_feedback_gap_blockers)
    ready = bool(
        command_ok
        and status == RELEASE_SCORECARD_READY_STATUS
        and blocker_count == 0
        and review_note_count == 0
    )
    return {
        "ok": command_ok,
        "ready": ready,
        "status": status,
        "blocker_count": blocker_count,
        "blockers": blockers,
        "review_note_count": review_note_count,
        "review_notes": review_notes,
        "recommended_actions": _sanitize_release_scorecard_recommended_actions(
            payload
        ),
        "real_holdout_source_sufficient": summary.get("real_holdout_source_sufficient"),
        "real_holdout_source_gap": _safe_int(summary.get("real_holdout_source_gap")),
        "real_approved_model_backed_unique_question_count": _safe_int(
            summary.get("real_approved_model_backed_unique_question_count")
        ),
        "model_backed_unique_question_count": _safe_int(
            summary.get("model_backed_unique_question_count")
        ),
        "real_standalone_ready_unique_question_count": _safe_int(
            summary.get("real_standalone_ready_unique_question_count")
        ),
        "real_standalone_ready_source_gap": _safe_int(
            summary.get("real_standalone_ready_source_gap")
        ),
        "real_holdout_collection_plan_target_model_backed_unique_question_count": _safe_int(
            summary.get(
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_current_model_backed_unique_question_count": _safe_int(
            summary.get(
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count": _safe_int(
            summary.get(
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_current_session_unique_question_count": _safe_int(
            summary.get("real_holdout_collection_plan_current_session_unique_question_count")
        ),
        "real_holdout_collection_plan_session_only_smoke_target_record_count": _safe_int(
            summary.get(
                "real_holdout_collection_plan_session_only_smoke_target_record_count"
            )
        ),
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": _safe_int(
            summary.get(
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            )
        ),
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": _safe_int(
            summary.get(
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            )
        ),
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": summary.get(
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ),
        "real_holdout_collection_plan_requires_model_backed_session_exports": summary.get(
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        ),
        "real_holdout_collection_plan_candidate_refresh_can_clear_gap": summary.get(
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        ),
        "runtime_feedback_record_count": _safe_int(
            summary.get("runtime_feedback_record_count")
        ),
        "runtime_feedback_provider_mix_ready": summary.get(
            "runtime_feedback_provider_mix_ready"
        ),
        "runtime_feedback_model_backed_record_count": _safe_int(
            summary.get("runtime_feedback_model_backed_record_count")
        ),
        "runtime_feedback_target_model_backed_record_count": _safe_int(
            summary.get("runtime_feedback_target_model_backed_record_count")
        ),
        "runtime_feedback_remaining_model_backed_record_count": _safe_int(
            summary.get("runtime_feedback_remaining_model_backed_record_count")
        ),
        "runtime_feedback_export_db_refresh_ok": summary.get(
            "runtime_feedback_export_db_refresh_ok"
        ),
        "runtime_feedback_export_db_refresh_error_type": (
            summary.get("runtime_feedback_export_db_refresh_error_type") or None
        ),
        "runtime_feedback_export_db_refresh_message": (
            _humanize_release_scorecard_diagnostic(
                summary.get("runtime_feedback_export_db_refresh_message")
            )
            or None
        ),
        "runtime_feedback_export_system_database_url_redacted": (
            summary.get("runtime_feedback_export_system_database_url_redacted") or None
        ),
        "runtime_feedback_export_system_database_driver": (
            summary.get("runtime_feedback_export_system_database_driver") or None
        ),
        "runtime_feedback_export_system_database_database": (
            summary.get("runtime_feedback_export_system_database_database") or None
        ),
        "runtime_feedback_export_record_count": _safe_int(
            summary.get("runtime_feedback_export_record_count")
        ),
        "runtime_feedback_export_preference_record_count": _safe_int(
            summary.get("runtime_feedback_export_preference_record_count")
        ),
        "runtime_feedback_export_revision_record_count": _safe_int(
            summary.get("runtime_feedback_export_revision_record_count")
        ),
        "runtime_feedback_collection_plan_requires_new_sessions": summary.get(
            "runtime_feedback_collection_plan_requires_new_sessions"
        ),
        "runtime_feedback_collection_plan_minimum_new_session_count": _safe_int(
            summary.get("runtime_feedback_collection_plan_minimum_new_session_count")
        ),
        "runtime_feedback_collection_plan_queued_session_candidate_count": _safe_int(
            summary.get("runtime_feedback_collection_plan_queued_session_candidate_count")
        ),
        "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": _safe_int(
            summary.get(
                "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
            )
        ),
        "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": _safe_int(
            summary.get(
                "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
            )
        ),
        "runtime_feedback_collection_plan_requires_model_backed_sessions": summary.get(
            "runtime_feedback_collection_plan_requires_model_backed_sessions"
        ),
        "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": _safe_int(
            summary.get(
                "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
            )
        ),
        "runtime_feedback_collection_plan_remaining_record_count": _safe_int(
            summary.get("runtime_feedback_collection_plan_remaining_record_count")
        ),
        "runtime_feedback_collection_plan_remaining_preference_count": _safe_int(
            summary.get("runtime_feedback_collection_plan_remaining_preference_count")
        ),
        "runtime_feedback_collection_plan_remaining_revision_count": _safe_int(
            summary.get("runtime_feedback_collection_plan_remaining_revision_count")
        ),
        "runtime_feedback_collection_workbook_planned_feedback_record_count": _safe_int(
            summary.get("runtime_feedback_collection_workbook_planned_feedback_record_count")
        ),
        "runtime_feedback_collection_workbook_planned_preference_label_count": _safe_int(
            summary.get(
                "runtime_feedback_collection_workbook_planned_preference_label_count"
            )
        ),
        "runtime_feedback_collection_workbook_planned_revision_label_count": _safe_int(
            summary.get("runtime_feedback_collection_workbook_planned_revision_label_count")
        ),
        "runtime_feedback_gap_blocker_count": runtime_feedback_gap_blocker_count,
        "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
        "runtime_feedback_model_backed_preflight_ready": summary.get(
            "runtime_feedback_model_backed_preflight_ready"
        ),
        "runtime_feedback_model_backed_preflight_backend_mode": summary.get(
            "runtime_feedback_model_backed_preflight_backend_mode"
        ),
        "runtime_feedback_model_backed_preflight_local_model": summary.get(
            "runtime_feedback_model_backed_preflight_local_model"
        ),
        "runtime_feedback_model_backed_preflight_local_selected_model_available": (
            summary.get(
                "runtime_feedback_model_backed_preflight_local_selected_model_available"
            )
        ),
        "runtime_feedback_model_backed_preflight_local_project_ready": summary.get(
            "runtime_feedback_model_backed_preflight_local_project_ready"
        ),
        "runtime_feedback_model_backed_preflight_local_supports_chat_completions": (
            summary.get(
                "runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            )
        ),
        "runtime_feedback_model_backed_preflight_remote_api_configured": summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_configured"
        ),
        "runtime_feedback_model_backed_preflight_remote_api_reachable": summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_reachable"
        ),
        "runtime_feedback_model_backed_preflight_remote_api_http_status_code": summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ),
        "runtime_feedback_model_backed_preflight_remote_api_error_code": summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        ),
        "runtime_feedback_model_backed_preflight_message": (
            _humanize_release_scorecard_diagnostic(
                summary.get("runtime_feedback_model_backed_preflight_message")
            )
            or None
        ),
        "runtime_feedback_model_backed_preflight_remediation_hint": (
            _humanize_release_scorecard_diagnostic(
                summary.get("runtime_feedback_model_backed_preflight_remediation_hint")
            )
            or None
        ),
        "training_runtime_preflight_ok": summary.get("training_runtime_preflight_ok"),
        "training_runtime_preflight_reason": summary.get(
            "training_runtime_preflight_reason"
        ),
        "training_runtime_preflight_executable": summary.get(
            "training_runtime_preflight_executable"
        ),
        "training_runtime_preflight_message": (
            _humanize_release_scorecard_diagnostic(
                summary.get("training_runtime_preflight_message")
            )
            or None
        ),
        "output": _sanitize_local_artifact_reference_text(
            release_scorecard_output,
            root_dir=ROOT_DIR,
        ),
        "stdout": _sanitize_release_scorecard_stdout(
            release_scorecard_result.get("stdout", ""),
            summary,
        ),
        "stderr": _humanize_release_scorecard_diagnostic(
            release_scorecard_result.get("stderr", "")
        ),
    }


def _human_report_raw_key_pattern_label(value: Any) -> str:
    pattern = str(value or "").strip()
    if not pattern:
        return "未知类别"
    return GOVERNANCE_HUMAN_REPORT_PATTERN_LABELS.get(
        pattern,
        pattern.replace("_", " "),
    )


def _render_governance_human_report_key_hygiene_failure(item: dict[str, Any]) -> str:
    payload = _parse_json_payload(item.get("stdout"))
    raw_hits = payload.get("raw_key_hits")
    hits = raw_hits if isinstance(raw_hits, list) else []
    hit_count = _safe_int(payload.get("raw_key_hit_count"))
    if hit_count == 0 and hits:
        hit_count = len(hits)
    lines = [f"发现 {hit_count} 处人读报告机器键泄漏。"]
    for hit in hits[:20]:
        if not isinstance(hit, dict):
            continue
        path = str(hit.get("path") or "unknown")
        line = _safe_int(hit.get("line"))
        pattern_label = _human_report_raw_key_pattern_label(hit.get("pattern"))
        lines.append(f"- {path}:{line}，类型：{pattern_label}")
    if len(hits) > 20:
        lines.append(f"- 其余 {len(hits) - 20} 处详见机器可读 JSON 报告。")
    stderr = str(item.get("stderr") or "").strip()
    if stderr:
        lines.append("请将人读报告中的机器键渲染为展示标签后重新生成报告。")
    return "\n".join(lines)


def _render_python_bytecode_artifact_hygiene_failure(item: dict[str, Any]) -> str:
    payload = _parse_json_payload(item.get("stdout"))
    artifact_count = _safe_int(payload.get("forbidden_bytecode_artifact_count"))
    return "\n".join(
        [
            f"发现 {artifact_count} 个禁止的 Python 字节码产物。",
            "请删除治理与离线目录中的 __pycache__、*.pyc 和 *.pyo 后重新验证；"
            "完整路径详见机器可读 JSON 报告。",
        ]
    )


def _render_failed_step_stdout(item: dict[str, Any]) -> str:
    step_name = str(item.get("name") or "")
    if step_name.endswith("governance_human_report_key_hygiene"):
        return _render_governance_human_report_key_hygiene_failure(item)
    if step_name.endswith("python_bytecode_artifact_hygiene"):
        return _render_python_bytecode_artifact_hygiene_failure(item)
    stdout = (item.get("stdout") or "").strip()
    stderr = (item.get("stderr") or "").strip()
    if stderr:
        return f"{stdout[:4000]}\n{stderr[:4000]}".strip()
    return stdout[:4000]


def render_markdown(report: dict[str, Any]) -> str:
    status = str(
        report.get("status") or ("passed" if report.get("ok") else "failed")
    )
    lines = [
        "# Full Verification Summary",
        "",
        f"- Generated at: `{report['generated_at']}`",
        f"- Overall status: `{governance_status_label(status)}`",
        f"- Incomplete: `{format_boolean_label(report.get('incomplete', False))}`",
        "",
        "| Step | Status | Duration (s) |",
        "|---|---|---:|",
    ]
    for item in report["steps"]:
        status = "skipped" if item.get("skipped") else ("passed" if item["ok"] else "failed")
        step_name = str(item["name"])
        step_label = full_verify_step_label(step_name)
        lines.append(
            f"| {step_label} | {status} | {item['duration_seconds']:.2f} |"
        )

    failed_steps = [item for item in report["steps"] if not item["ok"]]
    if failed_steps:
        lines.extend(["", "## Failed Steps", ""])
        for item in failed_steps:
            step_name = str(item["name"])
            step_label = full_verify_step_label(step_name)
            lines.append(f"### {step_label}")
            lines.append("")
            lines.append("```text")
            lines.append(_render_failed_step_stdout(item))
            lines.append("```")
            lines.append("")
    release_scorecard = report.get("release_scorecard")
    if isinstance(release_scorecard, dict) and not bool(
        release_scorecard.get("ready", release_scorecard.get("ok", False))
    ):
        lines.extend(["", "## 发布评分卡门禁", ""])
        lines.append(f"- 命令通过: `{format_boolean_label(release_scorecard.get('ok'))}`")
        lines.append(f"- 发布就绪: `{format_boolean_label(release_scorecard.get('ready'))}`")
        lines.append(
            f"- 状态: `{governance_status_label(release_scorecard.get('status', 'missing'))}`"
        )
        lines.append(f"- 阻塞项: `{release_scorecard.get('blocker_count', 0)}`")
        lines.append(f"- 复核说明: `{release_scorecard.get('review_note_count', 0)}`")
        blockers = release_scorecard.get("blockers")
        if isinstance(blockers, list) and blockers:
            lines.append("- 发布阻塞项明细:")
            for item in blockers:
                lines.append(f"  - {item}")
        review_notes = release_scorecard.get("review_notes")
        if isinstance(review_notes, list) and review_notes:
            lines.append("- 复核说明明细:")
            for item in review_notes:
                lines.append(f"  - {item}")
        lines.append(
            "- 真实留出集源缺口: "
            f"`{release_scorecard.get('real_holdout_source_gap', 0)}`"
        )
        lines.append(
            "- 独立可用源缺口: "
            f"`{release_scorecard.get('real_standalone_ready_source_gap', 0)}`"
        )
        lines.append(
            "- 已批准模型驱动真实问题: "
            f"`{release_scorecard.get('real_approved_model_backed_unique_question_count', 0)}`"
        )
        lines.append(
            "- 模型驱动唯一问题: "
            f"`{release_scorecard.get('model_backed_unique_question_count', 0)}`"
        )
        lines.append(
            "- 独立可用唯一问题: "
            f"`{release_scorecard.get('real_standalone_ready_unique_question_count', 0)}`"
        )
        real_holdout_plan_target = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_current = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_remaining = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_current_session_unique = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_current_session_unique_question_count"
            )
        )
        real_holdout_plan_smoke_target = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_session_only_smoke_target_record_count"
            )
        )
        real_holdout_plan_smoke_upper_bound = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            )
        )
        real_holdout_plan_best_case_gap = _safe_int(
            release_scorecard.get(
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            )
        )
        real_holdout_plan_requires_more_questions = release_scorecard.get(
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        )
        real_holdout_plan_requires_exports = release_scorecard.get(
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        )
        real_holdout_plan_refresh_can_clear = release_scorecard.get(
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        )
        if any(
            (
                real_holdout_plan_target,
                real_holdout_plan_current,
                real_holdout_plan_remaining,
                real_holdout_plan_current_session_unique,
                real_holdout_plan_smoke_target,
                real_holdout_plan_smoke_upper_bound,
                real_holdout_plan_best_case_gap,
                real_holdout_plan_requires_more_questions is True,
                real_holdout_plan_requires_exports is True,
                real_holdout_plan_refresh_can_clear is True,
            )
        ):
            lines.append(
                "- 真实源池采集计划: "
                f"`目标 {real_holdout_plan_target} / 当前 {real_holdout_plan_current} / "
                f"剩余 {real_holdout_plan_remaining}`"
            )
            lines.append(
                "- 真实源池会话探测: "
                f"`当前唯一问题 {real_holdout_plan_current_session_unique} / "
                f"探测目标 {real_holdout_plan_smoke_target} / "
                f"最多新增 {real_holdout_plan_smoke_upper_bound} / "
                f"最好仍缺 {real_holdout_plan_best_case_gap}`"
            )
            lines.append(
                "- 真实源池采集判断: "
                f"`需模型驱动会话导出 {format_boolean_label(real_holdout_plan_requires_exports)} / "
                f"需继续补题 {format_boolean_label(real_holdout_plan_requires_more_questions)} / "
                f"刷新候选可清除 {format_boolean_label(real_holdout_plan_refresh_can_clear)}`"
            )
        model_backed_feedback_count = _safe_int(
            release_scorecard.get("runtime_feedback_model_backed_record_count")
        )
        target_model_backed_feedback_count = _safe_int(
            release_scorecard.get("runtime_feedback_target_model_backed_record_count")
        )
        remaining_model_backed_feedback_count = _safe_int(
            release_scorecard.get("runtime_feedback_remaining_model_backed_record_count")
        )
        provider_mix_ready = release_scorecard.get("runtime_feedback_provider_mix_ready")
        if provider_mix_ready is True:
            provider_mix_label = "就绪"
        elif provider_mix_ready is False:
            provider_mix_label = "未就绪"
        else:
            provider_mix_label = "未记录"
        lines.append(
            "- 运行反馈总量: "
            f"`{release_scorecard.get('runtime_feedback_record_count', 0)}`"
        )
        lines.append(
            "- 运行反馈导出系统库刷新: "
            f"`{format_boolean_label(release_scorecard.get('runtime_feedback_export_db_refresh_ok'))}`"
        )
        export_error_type = str(
            release_scorecard.get("runtime_feedback_export_db_refresh_error_type")
            or ""
        ).strip()
        if export_error_type:
            lines.append(f"- 运行反馈导出刷新类型: `{export_error_type}`")
        export_message = str(
            release_scorecard.get("runtime_feedback_export_db_refresh_message") or ""
        ).strip()
        if export_message:
            lines.append(
                "- 运行反馈导出刷新消息: "
                f"{_humanize_release_scorecard_diagnostic(export_message)}"
            )
        export_source = str(
            release_scorecard.get(
                "runtime_feedback_export_system_database_url_redacted"
            )
            or ""
        ).strip()
        if export_source:
            lines.append(f"- 运行反馈导出数据源: `{export_source}`")
        lines.append(
            "- 运行反馈导出记录: "
            f"`{release_scorecard.get('runtime_feedback_export_record_count', 0)}` / "
            f"`偏好 {release_scorecard.get('runtime_feedback_export_preference_record_count', 0)}` / "
            f"`修订 {release_scorecard.get('runtime_feedback_export_revision_record_count', 0)}`"
        )
        lines.append(
            "- 模型驱动反馈: "
            f"`{model_backed_feedback_count} / {target_model_backed_feedback_count}`，"
            f"仍缺 `{remaining_model_backed_feedback_count}`"
        )
        lines.append(f"- 模型驱动反馈来源组合: `{provider_mix_label}`")
        lines.append(
            "- 采集队列候选: "
            f"`{release_scorecard.get('runtime_feedback_collection_plan_queued_session_candidate_count', 0)}`，"
            "模型驱动 "
            f"`{release_scorecard.get('runtime_feedback_collection_plan_model_backed_queued_session_candidate_count', 0)}`，"
            "非模型驱动 "
            f"`{release_scorecard.get('runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count', 0)}`"
        )
        lines.append(
            "- 需新增模型驱动会话: "
            f"`{format_boolean_label(release_scorecard.get('runtime_feedback_collection_plan_requires_model_backed_sessions'))}`，"
            "至少 "
            f"`{release_scorecard.get('runtime_feedback_collection_plan_minimum_new_model_backed_session_count', 0)}` 个"
        )
        preflight_backend_mode = str(
            release_scorecard.get("runtime_feedback_model_backed_preflight_backend_mode")
            or "unknown"
        )
        preflight_backend_label = RUNTIME_FEEDBACK_PROVIDER_LABELS.get(
            preflight_backend_mode,
            preflight_backend_mode,
        )
        lines.append(
            "- 模型驱动运行预检: "
            f"`{format_boolean_label(release_scorecard.get('runtime_feedback_model_backed_preflight_ready'))}` "
            f"(`{preflight_backend_label}`)"
        )
        preflight_message = str(
            release_scorecard.get("runtime_feedback_model_backed_preflight_message")
            or ""
        ).strip()
        if preflight_message:
            lines.append(
                "- 模型驱动运行预检说明: "
                f"{_humanize_release_scorecard_diagnostic(preflight_message)}"
            )
        preflight_http_status = release_scorecard.get(
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        )
        if preflight_http_status is not None:
            lines.append(
                "- 模型驱动运行预检 HTTP 状态码: "
                f"`{preflight_http_status}`"
            )
        preflight_error_code = release_scorecard.get(
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        )
        if preflight_error_code is not None:
            lines.append(
                "- 模型驱动运行预检错误码: "
                f"`{preflight_error_code}`"
            )
        preflight_remediation_hint = str(
            release_scorecard.get("runtime_feedback_model_backed_preflight_remediation_hint")
            or ""
        ).strip()
        if preflight_remediation_hint:
            lines.append(
                "- 模型驱动运行预检修复建议: "
                f"{_humanize_release_scorecard_diagnostic(preflight_remediation_hint)}"
            )
        training_preflight_executable = str(
            release_scorecard.get("training_runtime_preflight_executable") or ""
        ).strip()
        training_preflight_status_text = (
            f"`{format_boolean_label(release_scorecard.get('training_runtime_preflight_ok'))}`"
        )
        if training_preflight_executable and training_preflight_executable != "unknown":
            training_preflight_status_text = (
                f"{training_preflight_status_text} (`{training_preflight_executable}`)"
            )
        lines.append(
            "- 训练环境预检: "
            f"{training_preflight_status_text}"
        )
        training_preflight_message = str(
            release_scorecard.get("training_runtime_preflight_message") or ""
        ).strip()
        if training_preflight_message:
            lines.append(
                "- 训练环境预检说明: "
                f"{_humanize_release_scorecard_diagnostic(training_preflight_message)}"
            )
        runtime_feedback_gap_blockers = release_scorecard.get(
            "runtime_feedback_gap_blockers"
        )
        if isinstance(runtime_feedback_gap_blockers, list) and runtime_feedback_gap_blockers:
            lines.append("- 运行反馈阻塞项明细:")
            for item in runtime_feedback_gap_blockers:
                lines.append(f"  - {item}")
    return "\n".join(lines) + "\n"


def update_report_status(report: dict[str, Any], *, incomplete: bool) -> dict[str, Any]:
    failed_steps = [
        str(item.get("name", "unnamed_step"))
        for item in report.get("steps", [])
        if isinstance(item, dict) and not bool(item.get("ok"))
    ]
    failed_gates: list[str] = []
    release_scorecard = report.get("release_scorecard")
    if isinstance(release_scorecard, dict) and release_scorecard.get(
        "ready", release_scorecard.get("ok", False)
    ) is False:
        failed_gates.append("release_scorecard_ready")
    report["failed_steps"] = failed_steps
    report["failed_gates"] = failed_gates
    report["incomplete"] = incomplete
    if incomplete:
        report["status"] = "running"
    elif report.get("ok"):
        report["status"] = "passed"
    elif failed_steps:
        report["status"] = "failed"
    else:
        if (
            isinstance(release_scorecard, dict)
            and bool(release_scorecard.get("ok"))
            and release_scorecard.get("ready") is False
        ):
            release_status = str(release_scorecard.get("status") or "").strip()
            report["status"] = release_status or "attention"
        else:
            report["status"] = "failed"
    return report


def write_full_verify_report(
    output_path: Path,
    report: dict[str, Any],
    *,
    incomplete: bool,
) -> None:
    update_report_status(report, incomplete=incomplete)
    sanitized_report = sanitize_local_artifact_references(
        _sanitize_full_verify_report_diagnostics(report),
        root_dir=ROOT_DIR,
    )
    report.clear()
    report.update(sanitized_report)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    stamped_report = stamp_report_metadata(output_path, report_kind="full_verify_report")
    if stamped_report:
        report.clear()
        report.update(
            sanitize_local_artifact_references(
                _sanitize_full_verify_report_diagnostics(stamped_report),
                root_dir=ROOT_DIR,
            )
        )
    output_path.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    global VERIFY_SOURCE_REVISION
    VERIFY_SOURCE_REVISION = resolve_git_revision()
    parser = argparse.ArgumentParser(description="Run the full InsightSQL verification pipeline.")
    parser.add_argument(
        "--skip-docker",
        action="store_true",
        help="Skip docker-validate even if Docker is available.",
    )
    parser.add_argument(
        "--docker-build",
        action="store_true",
        help="Force docker validation to rebuild images before startup.",
    )
    parser.add_argument(
        "--defer-model-preflights",
        action="store_true",
        help=(
            "Record remote/local model and training runtime probes as not evaluated without "
            "calling them; all non-model verification steps still run."
        ),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT_DIR / "evaluation" / "reports" / "full-verify-latest.json"),
        help="Where to write JSON report.",
    )
    args = parser.parse_args()

    output_path = _repo_relative_path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bootstrap_generated_at = current_utc_iso()
    bootstrap_report = {
        "generated_at": bootstrap_generated_at,
        "ok": False,
        "steps": [],
    }
    write_full_verify_report(output_path, bootstrap_report, incomplete=True)

    steps: list[dict[str, Any]] = []
    planned_steps = build_planned_steps(
        skip_docker=args.skip_docker,
        docker_build=args.docker_build,
    )
    docker_skipped_step: dict[str, Any] | None = None
    if not args.skip_docker and not any(name == "docker_validate" for name, _, _ in planned_steps):
        container_available, container_unavailable_reason = container_runtime_available()
        if not container_available:
            docker_skipped_step = {
                "name": "docker_validate",
                "command": ["python", "tools/dev/validate_docker_stack.py", "--reset-data", "--no-build"],
                "resolved_command": ["python", "tools/dev/validate_docker_stack.py", "--reset-data", "--no-build"],
                "cwd": str(ROOT_DIR),
                "returncode": 0,
                "duration_seconds": 0.0,
                "stdout": "",
                "stderr": "",
                "ok": True,
                "skipped": True,
                "skip_reason": container_unavailable_reason or "container runtime unavailable",
            }

    overall_ok = True
    for name, command, cwd in planned_steps:
        preserved_snapshot = None
        if name == "backend_unit_tests":
            # Backend API tests exercise refresh endpoints; keep official latest reports stable.
            preserved_snapshot = snapshot_files(PRESERVED_ARTIFACTS_AFTER_TESTS)
        result = redact_command_result(run_command(command, cwd=cwd))
        if name == "backend_unit_tests" and is_windows_pytest_cleanup_flake(result):
            time.sleep(2.0)
            retry_result = redact_command_result(run_command(command, cwd=cwd))
            retry_result["retried_after_cleanup_flake"] = True
            retry_result["initial_failure_stdout"] = redact_raw_secrets(
                result.get("stdout", "")
            )
            retry_result["initial_failure_stderr"] = redact_raw_secrets(
                result.get("stderr", "")
            )
            result = retry_result
        if preserved_snapshot is not None:
            restore_files(preserved_snapshot)
        result["name"] = name
        steps.append(result)
        if not result["ok"]:
            overall_ok = False
            break

    if docker_skipped_step is not None:
        steps.append(docker_skipped_step)

    artifact_hygiene_result = validate_report_artifact_hygiene(root_dir=ROOT_DIR)
    steps.append(artifact_hygiene_result)
    if not artifact_hygiene_result["ok"]:
        overall_ok = False

    governance_secret_hygiene_result = validate_governance_secret_hygiene(
        root_dir=ROOT_DIR
    )
    steps.append(governance_secret_hygiene_result)
    if not governance_secret_hygiene_result["ok"]:
        overall_ok = False

    governance_human_report_key_hygiene_result = (
        validate_governance_human_report_key_hygiene(root_dir=ROOT_DIR)
    )
    steps.append(governance_human_report_key_hygiene_result)
    if not governance_human_report_key_hygiene_result["ok"]:
        overall_ok = False

    governance_artifact_noise_hygiene_result = (
        validate_governance_artifact_noise_hygiene(root_dir=ROOT_DIR)
    )
    steps.append(governance_artifact_noise_hygiene_result)
    if not governance_artifact_noise_hygiene_result["ok"]:
        overall_ok = False

    openapi_response_content_hygiene_result = (
        validate_openapi_response_content_hygiene(root_dir=ROOT_DIR)
    )
    steps.append(openapi_response_content_hygiene_result)
    if not openapi_response_content_hygiene_result["ok"]:
        overall_ok = False

    bootstrap_regenerated_governance_artifacts(
        root_dir=ROOT_DIR,
        generated_at=bootstrap_generated_at,
    )
    normalize_governance_local_artifact_references(root_dir=ROOT_DIR)

    governance_artifact_reference_hygiene_result = (
        validate_governance_artifact_reference_hygiene(root_dir=ROOT_DIR)
    )
    steps.append(governance_artifact_reference_hygiene_result)
    if not governance_artifact_reference_hygiene_result["ok"]:
        overall_ok = False

    artifact_location_hygiene_result = validate_artifact_location_hygiene(
        root_dir=ROOT_DIR
    )
    steps.append(artifact_location_hygiene_result)
    if not artifact_location_hygiene_result["ok"]:
        overall_ok = False

    python_bytecode_artifact_hygiene_result = (
        validate_python_bytecode_artifact_hygiene(root_dir=ROOT_DIR)
    )
    steps.append(python_bytecode_artifact_hygiene_result)
    if not python_bytecode_artifact_hygiene_result["ok"]:
        overall_ok = False

    report = {
        "generated_at": current_utc_iso(),
        "ok": overall_ok,
        "steps": steps,
        "model_preflights_deferred": bool(args.defer_model_preflights),
    }

    write_full_verify_report(output_path, report, incomplete=True)

    final_refresh_input_snapshot = snapshot_files(
        [ROOT_DIR / path for path in PRESERVED_FINAL_REFRESH_INPUTS]
    )
    runtime_feedback_export_refresh_output = (
        ROOT_DIR / "modeling" / "reports" / "runtime-feedback-export-refresh-latest.json"
    )
    runtime_feedback_export_refresh_result = redact_command_result(
        run_command(
            [
                "python",
                "-m",
                "evaluation.feedback.refresh_runtime_feedback_assets",
                "--full-verify-report",
                str(output_path),
                "--output",
                str(runtime_feedback_export_refresh_output),
            ],
            cwd=ROOT_DIR,
        )
    )
    runtime_feedback_export_refresh_result["name"] = "runtime_feedback_export_refresh"
    steps.append(runtime_feedback_export_refresh_result)
    if not runtime_feedback_export_refresh_result["ok"]:
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    report["system_steps_complete"] = True
    write_full_verify_report(output_path, report, incomplete=True)

    runtime_feedback_gap_trace_freshness_result = (
        validate_runtime_feedback_gap_trace_freshness(root_dir=ROOT_DIR)
    )
    steps.append(runtime_feedback_gap_trace_freshness_result)
    if not runtime_feedback_gap_trace_freshness_result["ok"]:
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    write_full_verify_report(output_path, report, incomplete=True)

    holdout_gap_blocked_flag_consistency_result = (
        validate_holdout_gap_blocked_flag_consistency(root_dir=ROOT_DIR)
    )
    steps.append(holdout_gap_blocked_flag_consistency_result)
    if not holdout_gap_blocked_flag_consistency_result["ok"]:
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    write_full_verify_report(output_path, report, incomplete=True)

    release_scorecard_output = ROOT_DIR / "modeling" / "reports" / "release-scorecard-latest.json"
    runtime_feedback_model_backed_preflight, training_runtime_preflight = (
        build_release_scorecard_preflights(
            defer_model_preflights=bool(args.defer_model_preflights)
        )
    )
    release_scorecard_result = redact_command_result(
        run_command(
            [
                "python",
                "-m",
                "evaluation.reporting.release_scorecard",
                "--full-verify-report",
                str(output_path),
                "--runtime-feedback-model-backed-preflight-json",
                json.dumps(
                    runtime_feedback_model_backed_preflight,
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "--training-runtime-preflight-json",
                json.dumps(
                    training_runtime_preflight,
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "--output",
                str(release_scorecard_output),
            ],
            cwd=ROOT_DIR,
        )
    )
    release_scorecard_gate = build_release_scorecard_gate(
        release_scorecard_result,
        release_scorecard_output,
    )
    if not bool(release_scorecard_gate["ready"]):
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    report["release_scorecard"] = release_scorecard_gate
    write_full_verify_report(output_path, report, incomplete=True)

    release_recommended_action_command_hygiene_result = (
        validate_release_recommended_action_command_hygiene(
            release_scorecard_path=release_scorecard_output,
            root_dir=ROOT_DIR,
        )
    )
    steps.append(release_recommended_action_command_hygiene_result)
    if not release_recommended_action_command_hygiene_result["ok"]:
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    report["release_scorecard"] = release_scorecard_gate
    write_full_verify_report(output_path, report, incomplete=True)

    final_training_ops_refresh_output = (
        ROOT_DIR / "modeling" / "reports" / "training-ops-refresh-latest.json"
    )
    final_training_ops_refresh_result = redact_command_result(
        run_command(
            [
                "python",
                "-m",
                "evaluation.workflows.refresh_training_ops_assets",
                "--full-verify-report",
                str(output_path),
                "--output",
                str(final_training_ops_refresh_output),
            ],
            cwd=ROOT_DIR,
        )
    )
    final_training_ops_refresh_result["name"] = "final_training_ops_refresh"
    steps.append(final_training_ops_refresh_result)
    if not final_training_ops_refresh_result["ok"]:
        overall_ok = False
    else:
        final_training_ops_refresh_result[
            "runtime_feedback_export_source_annotated"
        ] = annotate_training_ops_refresh_with_runtime_feedback_export(
            runtime_feedback_export_refresh_output=runtime_feedback_export_refresh_output,
            training_ops_refresh_output=final_training_ops_refresh_output,
        )
        release_scorecard_gate = build_release_scorecard_gate(
            release_scorecard_result,
            release_scorecard_output,
        )
        final_training_ops_refresh_result[
            "release_scorecard_gate_workbook_annotated"
        ] = annotate_release_scorecard_gate_with_training_ops_refresh(
            release_scorecard_gate=release_scorecard_gate,
            training_ops_refresh_output=final_training_ops_refresh_output,
        )
        if not bool(release_scorecard_gate["ready"]):
            overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    report["release_scorecard"] = release_scorecard_gate
    write_full_verify_report(output_path, report, incomplete=True)
    normalize_governance_local_artifact_references(root_dir=ROOT_DIR)

    post_release_runtime_feedback_gap_trace_freshness_result = (
        validate_runtime_feedback_gap_trace_freshness(
            root_dir=ROOT_DIR,
            name="post_release_runtime_feedback_gap_trace_freshness",
        )
    )
    steps.append(post_release_runtime_feedback_gap_trace_freshness_result)
    if not post_release_runtime_feedback_gap_trace_freshness_result["ok"]:
        overall_ok = False

    post_release_holdout_gap_blocked_flag_consistency_result = (
        validate_holdout_gap_blocked_flag_consistency(
            root_dir=ROOT_DIR,
            name="post_release_holdout_gap_blocked_flag_consistency",
        )
    )
    steps.append(post_release_holdout_gap_blocked_flag_consistency_result)
    if not post_release_holdout_gap_blocked_flag_consistency_result["ok"]:
        overall_ok = False

    post_release_artifact_hygiene_result = validate_report_artifact_hygiene(
        root_dir=ROOT_DIR,
        name="post_release_report_artifact_hygiene",
    )
    steps.append(post_release_artifact_hygiene_result)
    if not post_release_artifact_hygiene_result["ok"]:
        overall_ok = False
    post_release_artifact_location_hygiene_result = validate_artifact_location_hygiene(
        root_dir=ROOT_DIR,
        name="post_release_artifact_location_hygiene",
    )
    steps.append(post_release_artifact_location_hygiene_result)
    if not post_release_artifact_location_hygiene_result["ok"]:
        overall_ok = False
    post_release_python_bytecode_artifact_hygiene_result = (
        validate_python_bytecode_artifact_hygiene(
            root_dir=ROOT_DIR,
            name="post_release_python_bytecode_artifact_hygiene",
        )
    )
    steps.append(post_release_python_bytecode_artifact_hygiene_result)
    if not post_release_python_bytecode_artifact_hygiene_result["ok"]:
        overall_ok = False

    post_release_governance_secret_hygiene_result = validate_governance_secret_hygiene(
        root_dir=ROOT_DIR,
        name="post_release_governance_secret_hygiene",
    )
    steps.append(post_release_governance_secret_hygiene_result)
    if not post_release_governance_secret_hygiene_result["ok"]:
        overall_ok = False
    post_release_governance_human_report_key_hygiene_result = (
        validate_governance_human_report_key_hygiene(
            root_dir=ROOT_DIR,
            name="post_release_governance_human_report_key_hygiene",
        )
    )
    steps.append(post_release_governance_human_report_key_hygiene_result)
    if not post_release_governance_human_report_key_hygiene_result["ok"]:
        overall_ok = False
    post_release_governance_artifact_noise_hygiene_result = (
        validate_governance_artifact_noise_hygiene(
            root_dir=ROOT_DIR,
            name="post_release_governance_artifact_noise_hygiene",
        )
    )
    steps.append(post_release_governance_artifact_noise_hygiene_result)
    if not post_release_governance_artifact_noise_hygiene_result["ok"]:
        overall_ok = False
    post_release_openapi_response_content_hygiene_result = (
        validate_openapi_response_content_hygiene(
            root_dir=ROOT_DIR,
            name="post_release_openapi_response_content_hygiene",
        )
    )
    steps.append(post_release_openapi_response_content_hygiene_result)
    if not post_release_openapi_response_content_hygiene_result["ok"]:
        overall_ok = False
    post_release_governance_artifact_reference_hygiene_result = (
        validate_governance_artifact_reference_hygiene(
            root_dir=ROOT_DIR,
            name="post_release_governance_artifact_reference_hygiene",
        )
    )
    steps.append(post_release_governance_artifact_reference_hygiene_result)
    if not post_release_governance_artifact_reference_hygiene_result["ok"]:
        overall_ok = False
    report["ok"] = overall_ok
    report["steps"] = steps
    write_full_verify_report(output_path, report, incomplete=False)
    restore_files(final_refresh_input_snapshot)

    print(
        json.dumps(
            {
                "ok": overall_ok,
                "output": _sanitize_local_artifact_reference_text(
                    output_path,
                    root_dir=ROOT_DIR,
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
