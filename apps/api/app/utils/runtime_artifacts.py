"""Runtime 临时产物清理工具。

背景：测试 runtime 目录与 ``evaluation/.runtime/`` 由测试 / 评测进程动态创建临时
SQLite 数据库与目录。pytest / evaluation 进程被 ``kill -9`` / OOM / Ctrl-C
中断时，``atexit`` finalizer 不触发，残留产物按运行次数累积（实测 3.6GB / 45807 文件
+ 1.6GB / 2078 文件）。

本模块提供共享的"启动时主动清理 stale 残留"工具，被 ``tests/conftest.py``
和 ``evaluation/*.py`` 共同复用。设计原则：

1. **白名单清理**：仅清理已知前缀，永不误删用户数据。
2. **mtime 阈值**：默认仅清理 1h 前的产物，不影响并发运行的活跃测试。
3. **静默容错**：所有 OSError 兜底，cleanup 失败不阻断主流程。

无业务依赖（无 ``app.services`` / ``app.models`` 等 import），可以在任何启动路径
最早期被调用，包括 sys.path 设置之前。
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterable
from pathlib import Path

# backend pytest runtime 已知测试产物前缀（grep 全 backend codebase 后归纳）
TEST_RUNTIME_ARTIFACT_PREFIXES: tuple[str, ...] = (
    "insightsql-test-",
    "system-test-",
    "query-demo-",
    "retail-demo-",
    "system-debug-",
    "debug-system",
    "join-demo",
    "profile-demo",
    "manual-debug",
    "query-debug",
)
TEST_RUNTIME_ARTIFACT_NAMES: frozenset[str] = frozenset({"nl-ir-debug"})

# evaluation/.runtime/ 已知评测产物前缀
EVALUATION_RUNTIME_ARTIFACT_PREFIXES: tuple[str, ...] = (
    "evaluation-demo-",
    "system-",  # system-{pid}-{hash}.db 评测进程私有 system db
)
EVALUATION_RUNTIME_ARTIFACT_NAMES: frozenset[str] = frozenset()


def cleanup_stale_runtime_artifacts(
    runtime_dir: Path,
    *,
    stale_threshold_seconds: float = 3600.0,
    artifact_prefixes: Iterable[str] = (),
    artifact_names: Iterable[str] = (),
) -> int:
    """删除 ``runtime_dir`` 中 mtime 早于阈值且名字匹配白名单的残留产物。

    Args:
        runtime_dir: 待扫描的运行时目录（如 ``tests/.runtime``）。
        stale_threshold_seconds: 阈值秒数，mtime ≥ 此值的产物才会清理。默认 1h。
        artifact_prefixes: 允许清理的前缀（``startswith`` 匹配）。
        artifact_names: 允许清理的精确名字（完全匹配）。

    Returns:
        实际清理的产物数量。

    Notes:
        - 任意 OSError 静默吞掉，不阻断主流程。
        - 永不删除：1h 内的活跃产物 / 不在白名单的目录文件。
    """
    if not runtime_dir.exists():
        return 0
    cutoff = time.time() - stale_threshold_seconds
    prefixes = tuple(artifact_prefixes)
    name_set = frozenset(artifact_names)

    try:
        entries = list(runtime_dir.iterdir())
    except OSError:
        return 0

    cleaned = 0
    for entry in entries:
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            continue
        if mtime >= cutoff:
            continue  # 阈值内的活跃产物保留

        name = entry.name
        is_prefix_match = any(name.startswith(prefix) for prefix in prefixes) if prefixes else False
        is_name_match = name in name_set
        if not (is_prefix_match or is_name_match):
            continue

        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
            cleaned += 1
        except OSError:
            pass
    return cleaned


def cleanup_stale_test_artifacts(
    runtime_dir: Path, *, stale_threshold_seconds: float = 3600.0
) -> int:
    """便捷入口：清理 backend pytest runtime 测试产物（使用预置白名单）。"""
    return cleanup_stale_runtime_artifacts(
        runtime_dir,
        stale_threshold_seconds=stale_threshold_seconds,
        artifact_prefixes=TEST_RUNTIME_ARTIFACT_PREFIXES,
        artifact_names=TEST_RUNTIME_ARTIFACT_NAMES,
    )


def cleanup_stale_evaluation_artifacts(
    runtime_dir: Path, *, stale_threshold_seconds: float = 3600.0
) -> int:
    """便捷入口：清理 ``evaluation/.runtime/`` 评测产物（使用预置白名单）。"""
    return cleanup_stale_runtime_artifacts(
        runtime_dir,
        stale_threshold_seconds=stale_threshold_seconds,
        artifact_prefixes=EVALUATION_RUNTIME_ARTIFACT_PREFIXES,
        artifact_names=EVALUATION_RUNTIME_ARTIFACT_NAMES,
    )
