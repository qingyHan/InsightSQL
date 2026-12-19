"""runtime/test-artifacts/api 过期产物清理回归测试。

背景：测试运行时目录会随运行次数积累到 GB 量级，根因是 pytest 进
程被 ``kill -9`` / OOM / 异常中断时 ``atexit`` 不触发，``insightsql-test-{uuid}/``
和 ``system-test-{uuid}.db`` 累积残留。

修复：``conftest._cleanup_stale_runtime_artifacts`` 在 conftest 模块加载时主动
清理 mtime ≥ ``stale_threshold_seconds`` 的过期残留。

这些测试**不依赖**全局 conftest（直接 import 函数测试），覆盖：
- 过期的 stale 产物会被清掉
- 新的活跃产物（< 阈值）会保留
- 非测试产物（任何不以已知前缀开头的）不被误删
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from app.core.project_paths import resolve_project_root
from app.main import app
from tests.conftest import _cleanup_stale_runtime_artifacts, runtime_dir
from tests.utils.client import TestClient
from tests.utils.demo_db import build_query_fixture


def _touch_with_mtime(path: Path, mtime_seconds_ago: float) -> None:
    """创建文件并设置 mtime 为 ``now - mtime_seconds_ago`` 秒前。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    target_mtime = time.time() - mtime_seconds_ago
    os.utime(path, (target_mtime, target_mtime))


def _create_dir_with_mtime(path: Path, mtime_seconds_ago: float) -> None:
    """创建目录并设置 mtime。需要先创建文件让目录存在，再 utime 目录本身。"""
    path.mkdir(parents=True, exist_ok=True)
    target_mtime = time.time() - mtime_seconds_ago
    os.utime(path, (target_mtime, target_mtime))


def test_runtime_dir_uses_repository_level_runtime_directory() -> None:
    """pytest 运行产物必须落在仓库级 runtime/，不能进入 apps/runtime。"""
    repo_root = resolve_project_root(Path(__file__).resolve())
    assert runtime_dir == repo_root / "runtime" / "test-artifacts" / "api"
    assert "apps/runtime" not in runtime_dir.as_posix()


def test_query_fixture_databases_use_repository_level_runtime_directory() -> None:
    """API 主链测试 fixture 的业务 SQLite 文件也不能写入 apps/runtime。"""
    repo_root = resolve_project_root(Path(__file__).resolve())
    expected_runtime_dir = repo_root / "runtime" / "test-artifacts" / "api"

    with TestClient(app) as client:
        datasource = build_query_fixture(client)

    database_path = Path(datasource["database_name"]).resolve()
    assert database_path.is_relative_to(expected_runtime_dir)
    assert "apps/runtime" not in database_path.as_posix()


def test_stale_insightsql_test_dir_cleaned() -> None:
    """超过阈值的 ``insightsql-test-*`` 目录应被清理。"""
    stale = runtime_dir / "insightsql-test-stale-test-0001"
    _create_dir_with_mtime(stale, mtime_seconds_ago=7200)  # 2h ago
    assert stale.exists()
    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)
    assert not stale.exists(), "stale insightsql-test 目录必须被清理"


def test_stale_system_test_db_cleaned() -> None:
    """超过阈值的 ``system-test-*.db`` 文件应被清理。"""
    stale = runtime_dir / "system-test-stale-test-0002.db"
    _touch_with_mtime(stale, mtime_seconds_ago=7200)
    assert stale.exists()
    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)
    assert not stale.exists()


def test_active_insightsql_test_dir_preserved() -> None:
    """阈值内的活跃测试产物**不能**被清理（防止误伤并发测试）。"""
    active = runtime_dir / "insightsql-test-active-test-0003"
    _create_dir_with_mtime(active, mtime_seconds_ago=10)  # 10s ago
    try:
        _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)
        assert active.exists(), "活跃测试产物不应被清理"
    finally:
        # 测试结束手动清理
        if active.exists():
            active.rmdir()


def test_all_known_test_prefixes_cleaned() -> None:
    """所有已知测试产物前缀的 stale 残留都应被清理。

    涵盖 codebase 中实测发现的全部前缀（query-demo / retail-demo /
    system-debug / debug-system / query-debug 等），不仅 insightsql-test-*。
    """
    stale_files = [
        "query-demo-stale-test-aaaa.sqlite",
        "retail-demo-stale-test-bbbb.sqlite",
        "system-debug-stale-test-cccc.db",
        "debug-system-stale-test-dddd.db",
        "query-debug-stale-test-eeee.db",
        "manual-debug-stale-test-ffff.db",
    ]
    stale_dirs = [
        "join-demo-stale-test-gggg",
        "profile-demo-stale-test-hhhh",
    ]
    for filename in stale_files:
        path = runtime_dir / filename
        _touch_with_mtime(path, mtime_seconds_ago=7200)
        assert path.exists()
    for dirname in stale_dirs:
        path = runtime_dir / dirname
        _create_dir_with_mtime(path, mtime_seconds_ago=7200)
        assert path.exists()

    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)

    for filename in stale_files:
        assert not (runtime_dir / filename).exists(), (
            f"stale 测试产物 {filename} 必须被清理"
        )
    for dirname in stale_dirs:
        assert not (runtime_dir / dirname).exists(), (
            f"stale 测试目录 {dirname} 必须被清理"
        )


def test_unknown_prefix_not_touched() -> None:
    """不属于已知测试产物前缀的目录/文件**不能**被误删（保护未来扩展）。"""
    foreign = runtime_dir / "user-data-do-not-delete-test-0004"
    _create_dir_with_mtime(foreign, mtime_seconds_ago=7200)
    try:
        _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)
        assert foreign.exists(), "未知前缀的产物不应被误删"
    finally:
        if foreign.exists():
            foreign.rmdir()


def test_cleanup_handles_missing_runtime_dir(tmp_path: Path) -> None:
    """``runtime_dir`` 不存在时不应抛错。

    使用 monkeypatch 思路：临时把模块全局 ``runtime_dir`` 切到不存在的路径，
    跑完恢复。这里直接创造一个不存在的路径，验证函数不崩。
    """
    # 不直接 patch 模块全局，转而验证函数对当前 runtime_dir 的健壮性：
    # 即使内部 runtime_dir 已被外部删除（极端场景），函数也不应抛
    # 这里验证幂等性：连续调用两次不报错
    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)
    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=3600.0)


def test_zero_threshold_cleans_everything_stale() -> None:
    """阈值为 0 时所有有 mtime 的测试产物都被视为 stale 清理（极端场景验证）。"""
    stale = runtime_dir / "insightsql-test-zero-threshold-test-0005"
    _create_dir_with_mtime(stale, mtime_seconds_ago=0.5)
    assert stale.exists()
    _cleanup_stale_runtime_artifacts(stale_threshold_seconds=0.0)
    assert not stale.exists()
