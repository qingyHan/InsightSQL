#!/usr/bin/env python3
"""验证 Python 源码语法，不生成 __pycache__ 产物。

覆盖 Makefile api-compile 所需的仓库语法检查入口，避免 compileall 在当前源码目录
写入字节码缓存并触发结构治理失败。
"""

from __future__ import annotations

import argparse
import ast
from collections.abc import Sequence
from pathlib import Path

SKIPPED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".uv-cache",
    ".venv",
    "__pycache__",
    "node_modules",
}


def _iter_python_files(paths: Sequence[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if not path.exists():
            files.append(path)
            continue
        if path.is_file():
            if path.suffix == ".py":
                files.append(path)
            continue
        for candidate in sorted(path.rglob("*.py")):
            if any(part in SKIPPED_DIRECTORIES for part in candidate.parts):
                continue
            files.append(candidate)
    return files


def check_paths(paths: Sequence[Path]) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(paths):
        if not path.exists():
            violations.append(f"{path}: path does not exist")
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            line = exc.lineno or 0
            offset = exc.offset or 0
            violations.append(f"{path}:{line}:{offset}: {exc.msg}")
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Python source syntax.")
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args(argv)

    violations = check_paths(args.paths)
    if violations:
        print("[python-syntax] FAIL")
        for violation in violations:
            print(f"- {violation}")
        return 1

    print("[python-syntax] OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
