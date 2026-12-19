"""测试运行时产物路径工具，覆盖 pytest 临时文件统一落点契约。"""

from __future__ import annotations

from pathlib import Path

from app.core.project_paths import resolve_project_root

TEST_RUNTIME_DIR = (
    resolve_project_root(Path(__file__).resolve()) / "runtime" / "test-artifacts" / "api"
)
