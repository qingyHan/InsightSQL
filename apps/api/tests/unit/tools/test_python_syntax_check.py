"""Python 语法检查工具测试。

覆盖 tools/ci/check_python_syntax.py 的成功、失败和缓存目录跳过行为。
不覆盖 Makefile 编排、完整仓库扫描和 Ruff/Mypy 类型质量检查。
"""

from __future__ import annotations

from pathlib import Path

from tools.ci.check_python_syntax import check_paths


def test_check_python_syntax_accepts_valid_file(tmp_path: Path) -> None:
    source = tmp_path / "valid.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")

    assert check_paths([source]) == []


def test_check_python_syntax_reports_syntax_error(tmp_path: Path) -> None:
    source = tmp_path / "broken.py"
    source.write_text("def broken(:\n    pass\n", encoding="utf-8")

    violations = check_paths([source])

    assert len(violations) == 1
    assert "broken.py:1" in violations[0]


def test_check_python_syntax_skips_pycache_directories(tmp_path: Path) -> None:
    pycache = tmp_path / "__pycache__"
    pycache.mkdir()
    (pycache / "stale.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    assert check_paths([tmp_path]) == []
