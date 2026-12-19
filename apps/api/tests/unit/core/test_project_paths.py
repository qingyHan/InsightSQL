"""项目根路径解析测试。

覆盖宿主仓库布局和容器内应用布局下的 `resolve_project_root()` 识别规则。
不覆盖实际文件系统部署、Docker 启动或运行时配置加载。
"""

from __future__ import annotations

from pathlib import Path

from app.core.project_paths import resolve_project_root


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


def test_resolve_project_root_supports_host_repo_layout(tmp_path: Path) -> None:
    repo_root = tmp_path / "InsightSQL"
    _touch(repo_root / "backend" / "app" / "api" / "routes" / "training_ops.py")
    (repo_root / "configs").mkdir(parents=True, exist_ok=True)
    (repo_root / "modeling").mkdir(parents=True, exist_ok=True)
    (repo_root / "doc").mkdir(parents=True, exist_ok=True)

    current_file = repo_root / "backend" / "app" / "api" / "routes" / "training_ops.py"
    assert resolve_project_root(current_file) == repo_root


def test_resolve_project_root_supports_container_layout(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    _touch(app_root / "app" / "api" / "routes" / "training_ops.py")
    (app_root / "configs").mkdir(parents=True, exist_ok=True)
    (app_root / "modeling").mkdir(parents=True, exist_ok=True)
    (app_root / "doc").mkdir(parents=True, exist_ok=True)

    current_file = app_root / "app" / "api" / "routes" / "training_ops.py"
    assert resolve_project_root(current_file) == app_root
