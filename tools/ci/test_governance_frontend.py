"""Frontend test purpose and comment checks for test governance."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_TEST_ROOT = ROOT / "apps" / "web" / "src"
FRONTEND_E2E_ROOT = ROOT / "apps" / "web" / "e2e"
FRONTEND_TEST_SUPPORT_FILES = (
    FRONTEND_TEST_ROOT / "test" / "setup.ts",
)

TEST_PURPOSE_KEYWORDS = (
    "覆盖",
    "验证",
    "回归",
    "契约",
    "边界",
)

FRONTEND_DISABLED_TEST_TOKENS = (
    "test.only",
    "test.describe.only",
    "test.describe.skip",
    "describe.only",
    "it.only",
    "test.skip",
    "describe.skip",
    "it.skip",
)

ENGLISH_FRONTEND_TEST_COMMENT_PREFIXES = (
    "// Test ",
    "// Helper ",
    "// Helper",
    "// Helpers ",
    "// Helpers",
    "// Verify ",
    "// Verify",
    "// Setup ",
    "// Setup",
    "// Mock ",
    "// Mock",
    "// Mocks ",
    "// Mocks",
)

IMPORT_SOURCE_PATTERN = re.compile(
    r"""(?:from\s+|import\s*\(?\s*)["']([^"']+)["']"""
)


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _has_chinese_text(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _describes_test_purpose(value: str) -> bool:
    return any(keyword in value for keyword in TEST_PURPOSE_KEYWORDS)


def _frontend_test_comment_language_violations(path: Path) -> list[str]:
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(ENGLISH_FRONTEND_TEST_COMMENT_PREFIXES):
            violations.append(
                f"{_relative(path)}:{line_number}: frontend test section comments must be Chinese"
            )
    return violations


def _frontend_cross_test_import_violations(path: Path) -> list[str]:
    violations: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for source in IMPORT_SOURCE_PATTERN.findall(line):
            source_leaf = source.rsplit("/", maxsplit=1)[-1].split("?", maxsplit=1)[0]
            if ".test" not in source_leaf and ".spec" not in source_leaf:
                continue
            violations.append(
                f"{_relative(path)}:{line_number}: frontend tests must share helpers "
                "through src/test support files, not another *.test.* or *.spec.* file"
            )
    return violations


def _frontend_test_purpose_comment(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _frontend_test_purpose_comment_violations(path: Path) -> list[str]:
    first_comment = _frontend_test_purpose_comment(path)
    if not (first_comment.startswith("//") and _has_chinese_text(first_comment)):
        return [f"frontend test purpose comment must be Chinese: {_relative(path)}"]
    if "覆盖" not in first_comment:
        return [
            "frontend test purpose comment must state coverage scope with `覆盖`: "
            f"{_relative(path)}"
        ]
    if not _describes_test_purpose(first_comment):
        return [
            "frontend test purpose comment must describe coverage/verification "
            f"scope: {_relative(path)}"
        ]
    return []


def frontend_test_governance_violations() -> list[str]:
    violations: list[str] = []
    for pattern in ("*.test.ts", "*.test.tsx"):
        for path in sorted(FRONTEND_TEST_ROOT.rglob(pattern)):
            violations.extend(_frontend_test_file_violations(path))

    if FRONTEND_E2E_ROOT.exists():
        for pattern in ("*.spec.ts", "*.spec.tsx"):
            for path in sorted(FRONTEND_E2E_ROOT.rglob(pattern)):
                violations.extend(_frontend_test_file_violations(path))

    for path in FRONTEND_TEST_SUPPORT_FILES:
        if path.exists():
            violations.extend(_frontend_test_file_violations(path, check_disabled_tokens=False))
    return violations


def _frontend_test_file_violations(
    path: Path,
    *,
    check_disabled_tokens: bool = True,
) -> list[str]:
    violations: list[str] = []
    text = path.read_text(encoding="utf-8")
    violations.extend(_frontend_test_purpose_comment_violations(path))
    if check_disabled_tokens:
        for token in FRONTEND_DISABLED_TEST_TOKENS:
            if token in text:
                violations.append(
                    f"frontend tests must not use focused or skipped test token `{token}`: "
                    f"{_relative(path)}"
                )
    violations.extend(_frontend_cross_test_import_violations(path))
    violations.extend(_frontend_test_comment_language_violations(path))
    return violations
