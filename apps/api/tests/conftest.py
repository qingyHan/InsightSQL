"""覆盖后端 pytest 运行隔离、环境默认值和测试产物清理配置。"""

import atexit
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

# 不依赖业务模块的 utility，纯文件系统操作，可以在最早期 import
from app.utils.runtime_artifacts import cleanup_stale_test_artifacts
from tests.utils.runtime_paths import TEST_RUNTIME_DIR

runtime_dir = TEST_RUNTIME_DIR
runtime_dir.mkdir(parents=True, exist_ok=True)


def _cleanup_stale_runtime_artifacts(stale_threshold_seconds: float = 3600.0) -> None:
    """启动时清理早于阈值的残留测试产物（薄包装 → ``cleanup_stale_test_artifacts``）。

    根因：``TEST_DB_PATH`` 通过 ``atexit`` 清理，但 pytest 进程被 ``kill -9`` /
    异常中断 / OOM 杀死时 atexit 不触发，会造成 ``insightsql-test-*`` 目录与
    ``system-test-*.db`` 等文件随运行次数累积到 GB 量级。

    实际清理逻辑在 ``app.utils.runtime_artifacts``，与 ``evaluation/run.py`` 等共
    用同一套白名单 + mtime 阈值 stale-cleanup。本符号保留为已有测试的 import
    锚点。
    """
    cleanup_stale_test_artifacts(
        runtime_dir, stale_threshold_seconds=stale_threshold_seconds
    )


_cleanup_stale_runtime_artifacts()

TEST_DB_PATH = runtime_dir / f"system-test-{uuid4().hex}.db"
os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["INSIGHTSQL_APP_ENV"] = "test"
os.environ["INSIGHTSQL_DEFAULT_USER_ROLE"] = "admin"
os.environ["INSIGHTSQL_SCHEDULER_ENABLED"] = "false"
os.environ["INSIGHTSQL_LLM_BACKEND"] = "heuristic"
os.environ["INSIGHTSQL_EVENT_BROKER_BACKEND"] = "memory"
os.environ["INSIGHTSQL_SCHEDULER_MODE"] = "thread"
# 测试锚点日期：所有时间解析测试（"最近7天"/"上个月"）基于此日期推算。
# 选择 2026-03-10 是为了避开月初/月末边界和跨年问题。
os.environ["INSIGHTSQL_REFERENCE_DATE"] = "2026-03-10"


@pytest.fixture
def tmp_path() -> Path:
    """使用仓库内临时目录，规避系统 tempfile 在 Windows 上的 ACL 差异。"""
    session_temp_dir = runtime_dir / f"insightsql-test-{uuid4().hex}"
    session_temp_dir.mkdir(parents=True, exist_ok=False)
    try:
        yield session_temp_dir
    finally:
        shutil.rmtree(session_temp_dir, ignore_errors=True)


def _cleanup_test_db() -> None:
    """测试进程退出时清理当次创建的 SQLite 文件，避免 runtime 目录累积残留。"""
    try:
        if TEST_DB_PATH.exists():
            TEST_DB_PATH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_cleanup_test_db)
