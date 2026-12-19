"""本地依赖服务启动脚本治理测试。

覆盖本地 PostgreSQL/Redis 启动入口的配置来源、失败显式化和 Redis locale 契约。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
START_LOCAL_SERVICES = ROOT / "tools" / "dev" / "start_local_services.sh"


def test_start_local_services_uses_configurable_local_service_paths_and_db_password() -> None:
    script = START_LOCAL_SERVICES.read_text(encoding="utf-8")

    assert "INSIGHTSQL_LOCAL_RUNTIME_DIR" in script
    assert "INSIGHTSQL_LOCAL_PG_BIN" in script
    assert "INSIGHTSQL_LOCAL_REDIS_BIN" in script
    assert "INSIGHTSQL_LOCAL_PG_PASSWORD" in script
    assert "INSIGHTSQL_TEST_POSTGRES_PASSWORD" in script
    assert "INSIGHTSQL_SYSTEM_DATABASE_URL" in script
    assert 'export PGPASSWORD="$PG_PASSWORD"' in script
    assert "ALTER USER" in script


def test_start_local_services_starts_redis_with_stable_c_locale() -> None:
    script = START_LOCAL_SERVICES.read_text(encoding="utf-8")

    assert 'LANG=C LC_ALL=C "$REDIS_BIN/redis-cli"' in script
    assert 'LANG=C LC_ALL=C "$REDIS_BIN/redis-server"' in script


def test_start_local_services_does_not_mask_postgres_auth_or_create_failures() -> None:
    script = START_LOCAL_SERVICES.read_text(encoding="utf-8")

    assert "无法使用当前 PostgreSQL 配置连接 postgres 数据库" in script
    assert "无法创建或连接 PostgreSQL 数据库" in script
