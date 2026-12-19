"""治理仓库骨架、正式文档和生成产物边界。"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ALLOWED_ROOTS = {
    ".dockerignore",
    ".env.example",
    ".gitattributes",
    ".github",
    ".gitignore",
    "Makefile",
    "README.md",
    "apps",
    "packages",
    "configs",
    "datasets",
    "evaluation",
    "modeling",
    "infra",
    "tools",
    "docs",
    "plan",
}

FORBIDDEN_PREFIXES = (
    ".agents/",
    ".claude/",
    ".codex/",
    ".cursor/",
    ".joycode/",
    ".runtime/",
    "backend/",
    "data/",
    "docker/",
    "frontend/",
    "learn/",
    "old/",
    "outputs/",
    "plandoc/",
    "runtime/",
    "scripts/",
    "作业/",
)

FORBIDDEN_SEGMENTS = (
    "/.git/",
    "/.mypy_cache/",
    "/.pytest_cache/",
    "/.ruff_cache/",
    "/.venv/",
    "/__pycache__/",
    "/node_modules/",
    "/playwright-report/",
    "/test-results/",
)

FORBIDDEN_SUFFIXES = (
    ".DS_Store",
    ".db",
    ".log",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
)

REQUIRED_FILES = (
    ".dockerignore",
    ".env.example",
    ".gitattributes",
    ".gitignore",
    "README.md",
    "Makefile",
    "apps/api/README.md",
    "apps/api/API.md",
    "apps/api/pyproject.toml",
    "apps/web/README.md",
    "apps/web/package.json",
    "packages/contracts/README.md",
    "packages/contracts/openapi/openapi.json",
    "packages/contracts/schemas/structured_query_request.ir-v1.schema.json",
    "tools/ci/check_repository_structure.py",
    "tools/ci/repository_structure_api.py",
    "tools/ci/repository_structure_application.py",
    "tools/ci/repository_structure_backend.py",
    "tools/ci/repository_structure_core.py",
    "tools/ci/repository_structure_evaluation.py",
    "tools/ci/repository_structure_frontend.py",
    "tools/ci/repository_structure_sql.py",
    "tools/ci/repository_structure_tests.py",
    "tools/ci/test_governance_backend.py",
    "tools/ci/test_governance_frontend.py",
    "tools/ci/test_governance_scripts.py",
    "docs/architecture/architecture.md",
    "docs/decisions/README.md",
    "plan/0.用户需求.md",
    "plan/1.架构治理与API治理执行计划.md",
)

FORMAL_DOC_ROOTS = (
    "docs/architecture/",
    "docs/decisions/",
    "docs/onboarding/",
    "docs/operations/",
    "docs/evaluation/",
)

EXECUTION_PLAN_MAX_LINES = 320


def _git_candidate_files() -> list[str] | None:
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip() and (ROOT / line.strip()).exists()
    ]


def _filesystem_candidate_files() -> list[str]:
    skipped_roots = {
        ".git",
        ".agents",
        ".claude",
        ".codex",
        ".cursor",
        ".joycode",
        ".runtime",
        "old",
        "outputs",
        "runtime",
        "作业",
    }
    paths: list[str] = []
    for path in ROOT.rglob("*"):
        relative_parts = path.relative_to(ROOT).parts
        if not relative_parts or relative_parts[0] in skipped_roots:
            continue
        if path.is_file():
            paths.append(path.relative_to(ROOT).as_posix())
    return sorted(paths)


def _candidate_files() -> list[str]:
    return _git_candidate_files() or _filesystem_candidate_files()


def _root_name(path: str) -> str:
    return path.split("/", 1)[0]


def _is_forbidden(path: str) -> bool:
    if path.startswith(FORBIDDEN_PREFIXES):
        return True
    wrapped = f"/{path}"
    if any(segment in wrapped for segment in FORBIDDEN_SEGMENTS):
        return True
    return path.endswith(FORBIDDEN_SUFFIXES)


def _formal_doc_violations(paths: list[str]) -> list[str]:
    violations: list[str] = []
    for path in paths:
        if not path.startswith("docs/"):
            continue
        if path == "docs/README.md":
            continue
        if path.startswith(FORMAL_DOC_ROOTS):
            continue
        violations.append(path)
    return violations


def _architecture_doc_violations() -> list[str]:
    architecture_root = ROOT / "docs" / "architecture"
    if not architecture_root.exists():
        return []

    violations: list[str] = []
    for path in sorted(architecture_root.glob("*.md")):
        if path.name != "architecture.md":
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: docs/architecture only keeps "
                "the current architecture reference architecture.md"
            )
    architecture_path = architecture_root / "architecture.md"
    if architecture_path.exists():
        text = architecture_path.read_text(encoding="utf-8")
        process_doc_terms = {
            "审查": "architecture reference must describe the current architecture, not review notes",
            "审计": "architecture reference must describe the current architecture, not audit notes",
            "过去": "architecture reference must not use past-work framing",
            "过往": "architecture reference must not use past-work framing",
            "迁移前": "architecture reference must not carry pre-migration notes",
            "重构前": "architecture reference must not carry pre-refactor notes",
            "验证记录": "architecture reference must not keep verification logs",
            "差距计划": "architecture reference must not keep gap plans",
            "过程稿": "architecture reference must not keep process drafts",
        }
        for term, reason in process_doc_terms.items():
            if term in text:
                violations.append(
                    f"{architecture_path.relative_to(ROOT).as_posix()}: {reason}"
                )
    return violations


def _plan_doc_violations() -> list[str]:
    plan_root = ROOT / "plan"
    if not plan_root.exists():
        return []

    allowed_plan_docs = {
        "0.用户需求.md",
        "1.架构治理与API治理执行计划.md",
    }
    violations: list[str] = []
    for path in sorted(plan_root.glob("*.md")):
        if path.name not in allowed_plan_docs:
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: plan/ only keeps the "
                "user requirements note and the single execution plan"
            )
    execution_plan = plan_root / "1.架构治理与API治理执行计划.md"
    if execution_plan.exists():
        text = execution_plan.read_text(encoding="utf-8")
        line_count = sum(1 for _ in execution_plan.open(encoding="utf-8"))
        if line_count > EXECUTION_PLAN_MAX_LINES:
            violations.append(
                f"{execution_plan.relative_to(ROOT).as_posix()}: execution plan has "
                f"{line_count} lines; keep it within {EXECUTION_PLAN_MAX_LINES} lines "
                "by retaining current facts, active queue, and recent verification only"
            )
        required_openapi_check = (
            "cd apps/api && PYTHONDONTWRITEBYTECODE=1 uv run python "
            "-m scripts.export_openapi --check"
        )
        if required_openapi_check not in text:
            violations.append(
                f"{execution_plan.relative_to(ROOT).as_posix()}: API validation must use "
                "`python -m scripts.export_openapi --check`"
            )
        retired_openapi_check = "uv run python scripts/export_openapi.py --check"
        if retired_openapi_check in text:
            violations.append(
                f"{execution_plan.relative_to(ROOT).as_posix()}: API validation command "
                "must not use the retired script path form"
            )
    return violations


def _execution_plan_current_summary_violations() -> list[str]:
    plan_path = ROOT / "plan" / "1.架构治理与API治理执行计划.md"
    if not plan_path.exists():
        return [f"{plan_path.relative_to(ROOT).as_posix()}: execution plan is missing"]

    text = plan_path.read_text(encoding="utf-8")
    start_marker = "## 3. 当前事实"
    end_marker = "## 4. 文档治理状态"
    try:
        current_summary = text.split(start_marker, 1)[1].split(end_marker, 1)[0]
    except IndexError:
        return [
            f"{plan_path.relative_to(ROOT).as_posix()}: current facts section is missing "
            "or no longer bounded by section 4"
        ]

    retired_terms = {
        "兼容空包": "retired app.services summary must use current retired/transition wording",
        "公开旧路径 alias": "API summary must use retired path alias wording",
        "旧路径 alias": "API summary must use retired path alias wording",
        "legacy path aliases": "API summary must use retired path alias wording",
        "长期可评估": "current facts must describe the current architecture, not future naming options",
        "apps/backend/src/insightsql/interfaces/http": (
            "current facts must not cite non-current target paths"
        ),
        "命名演进": "current facts must not include speculative naming evolution",
    }
    violations: list[str] = []
    for term, reason in retired_terms.items():
        if term in current_summary:
            violations.append(
                f"{plan_path.relative_to(ROOT).as_posix()}: current facts section {reason}"
            )
    return violations


def _apps_generated_artifact_boundary_violations() -> list[str]:
    """Block generated runtime artifacts from polluting deployable app roots."""

    violations: list[str] = []
    forbidden_dirs = (
        ROOT / "apps" / "runtime",
        ROOT / "apps" / "test-artifacts",
    )
    for path in forbidden_dirs:
        if path.exists():
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: generated runtime artifacts "
                "belong under the repository-level runtime/ directory, not apps/"
            )
    for path in (ROOT / "apps").glob("*/test-artifacts"):
        if path.exists():
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: test artifacts must not live "
                "inside deployable app directories"
            )
    apps_root = ROOT / "apps"
    generated_names = {
        "__pycache__",
        "playwright-report",
        "test-results",
    }
    pruned_dirs = {"node_modules", ".venv", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
    if apps_root.exists():
        pending_dirs = [apps_root]
        while pending_dirs:
            current = pending_dirs.pop()
            for child in current.iterdir():
                if child.name in pruned_dirs:
                    continue
                if child.is_dir():
                    if child.name in generated_names:
                        violations.append(
                            f"{child.relative_to(ROOT).as_posix()}: generated artifacts "
                            "must not live inside deployable app directories"
                        )
                        continue
                    pending_dirs.append(child)
                elif child.suffix in {".pyc", ".pyo"}:
                    violations.append(
                        f"{child.relative_to(ROOT).as_posix()}: generated Python bytecode "
                        "must not live inside deployable app directories"
                    )
    return sorted(set(violations))
