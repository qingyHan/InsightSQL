"""Alembic 迁移基础设施 smoke 测试。

覆盖：
  1. Alembic 配置文件存在且结构正确
  2. baseline revision 文件存在且语法有效（script 能被 Alembic 扫描到）
  3. env.py 能正确引用项目 Base.metadata（autogenerate 准备就绪）
"""

from __future__ import annotations

from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[4]


def test_alembic_ini_exists() -> None:
    ini = _BACKEND_DIR / "alembic.ini"
    assert ini.exists(), "apps/api/alembic.ini 不存在，Alembic 未正确初始化"
    content = ini.read_text()
    assert "[alembic]" in content
    assert "script_location" in content


def test_migrations_env_references_project_metadata() -> None:
    env_py = _BACKEND_DIR / "migrations" / "env.py"
    assert env_py.exists(), "migrations/env.py 不存在"
    content = env_py.read_text()
    assert "from app.core.database import Base" in content, \
        "env.py 未导入项目 Base.metadata（autogenerate 无法工作）"
    assert "target_metadata = Base.metadata" in content


def test_baseline_revision_present() -> None:
    versions_dir = _BACKEND_DIR / "migrations" / "versions"
    assert versions_dir.exists(), "migrations/versions 目录不存在"
    baselines = list(versions_dir.glob("0001_baseline*.py"))
    assert baselines, "baseline revision 0001_baseline 缺失"


def test_alembic_script_directory_scans_cleanly() -> None:
    """确保所有 revision 文件语法有效，可被 Alembic ScriptDirectory 扫描，
    且 baseline (``0001_baseline``) 一定在 revision 链路上。

    head 已推进到 ``0002_audit_request_id`` 之后；不再硬编码 head 名称，
    只确保 1) 链路可遍历 2) 0001_baseline 仍在链路上 3) 单 head 不分叉。
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions())
    assert len(revisions) >= 1
    revision_ids = {r.revision for r in revisions}
    # baseline 始终在链路上（否则历史部署 alembic stamp 失效）
    assert "0001_baseline" in revision_ids, (
        f"0001_baseline 应在 revision 链路上，实际: {revision_ids}"
    )
    # head 必须有且唯一（避免分叉）
    heads = script.get_heads()
    assert len(heads) == 1, f"alembic 不应有分叉 head，实际 heads: {heads}"
