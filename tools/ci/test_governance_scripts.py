"""Script entry-point purpose checks for test governance."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS_ROOT = ROOT / "tools"

TEST_PURPOSE_KEYWORDS = (
    "覆盖",
    "验证",
    "回归",
    "契约",
    "边界",
)

SCRIPT_ENTRY_PREFIXES = (
    "verify_",
    "start_",
    "stop_",
    "run_",
    "setup_",
    "cleanup_",
)


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _has_chinese_text(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _describes_test_purpose(value: str) -> bool:
    return any(keyword in value for keyword in TEST_PURPOSE_KEYWORDS)


def _python_module_docstring(path: Path) -> str:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return ""
    return ast.get_docstring(tree) or ""


def _script_purpose_comment(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines()[:6]:
        stripped = line.strip()
        if (
            stripped.startswith("# ")
            and not stripped.startswith("#!")
            and set(stripped.replace("#", "").strip()) != {"="}
        ):
            return stripped
    return ""


def _script_purpose_comment_violations(path: Path) -> list[str]:
    purpose_comment = _script_purpose_comment(path)
    if not purpose_comment:
        return [f"missing script purpose comment: {_relative(path)}"]
    if not _has_chinese_text(purpose_comment):
        return [f"script purpose comment must be Chinese: {_relative(path)}"]
    if not _describes_test_purpose(purpose_comment):
        return [
            "script purpose comment must describe coverage/verification "
            f"scope: {_relative(path)}"
        ]
    return []


def _verification_python_scripts() -> list[Path]:
    scripts: list[Path] = []
    for path in sorted((TOOLS_ROOT / "ci").glob("*.py")):
        if path.name.startswith(("check_", "verify_", "validate_")):
            scripts.append(path)
    for path in sorted((TOOLS_ROOT / "dev").glob("*.py")):
        if path.name.startswith(("check_", "verify_", "validate_")) or path.name in {
            "full_verify.py",
            "run_runtime_feedback_smoke.py",
        }:
            scripts.append(path)
    return scripts


def verification_script_purpose_violations() -> list[str]:
    violations: list[str] = []
    for path in _verification_python_scripts():
        docstring = _python_module_docstring(path)
        if not docstring:
            violations.append(f"missing verification script purpose docstring: {_relative(path)}")
        elif not _has_chinese_text(docstring):
            violations.append(
                f"verification script purpose docstring must be Chinese: {_relative(path)}"
            )
        elif not _describes_test_purpose(docstring):
            violations.append(
                "verification script purpose docstring must describe coverage/verification "
                f"scope: {_relative(path)}"
            )
    return violations


def script_entry_purpose_violations() -> list[str]:
    violations: list[str] = []
    for pattern in ("*.sh", "*.ps1"):
        for path in sorted((TOOLS_ROOT / "dev").glob(pattern)):
            if path.name.startswith(SCRIPT_ENTRY_PREFIXES):
                violations.extend(_script_purpose_comment_violations(path))
    return violations


def dev_script_current_cleanup_naming_violations() -> list[str]:
    path = TOOLS_ROOT / "dev" / "validate_docker_stack.py"
    if not path.exists():
        return []
    retired_terms = (
        "旧 volume",
        "旧的 Docker",
    )
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if any(term in line for term in retired_terms):
            violations.append(
                f"{_relative(path)}:{line_number}: Docker cleanup script must describe "
                "reset targets as residual/stale resources, not old resources"
            )
    return violations
