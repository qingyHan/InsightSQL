"""数据库连接池参数测试。

覆盖 ``app.core.database._build_engine_kwargs`` 在 SQLite、测试环境和
Postgres/MySQL 场景下的连接池参数选择。
不覆盖模块级 ``engine`` 初始化，避免 CI 环境变量和评测运行时数据库互相污染。
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.database import _build_engine_kwargs


@pytest.fixture
def base_settings() -> Settings:
    """为每个测试返回新的 ``Settings`` 实例，验证配置隔离。"""
    return Settings()


def test_sqlite_dev_uses_default_pool_without_p0_3_kwargs(
    base_settings: Settings,
) -> None:
    """SQLite 开发模式：不应注入 pool_pre_ping/recycle/size 等参数。"""
    base_settings.app_env = "development"
    engine_kwargs, connect_args = _build_engine_kwargs(
        "sqlite:///./test.db", base_settings
    )

    # SQLite-specific connect_args
    assert connect_args["check_same_thread"] is False
    assert connect_args["timeout"] == 30

    # Pool kwargs MUST NOT leak into SQLite path (incompatible with SQLite).
    for forbidden in (
        "pool_pre_ping",
        "pool_recycle",
        "pool_size",
        "max_overflow",
        "pool_timeout",
    ):
        assert forbidden not in engine_kwargs, (
            f"SQLite path leaked QueuePool kwarg {forbidden!r}: {engine_kwargs}"
        )

    # Dev mode should not force NullPool.
    assert "poolclass" not in engine_kwargs


def test_sqlite_test_mode_forces_null_pool(base_settings: Settings) -> None:
    """SQLite + ``app_env=test`` 必须强制 NullPool（避免共享连接）。"""
    base_settings.app_env = "test"
    engine_kwargs, _ = _build_engine_kwargs(
        "sqlite:///./test.db", base_settings
    )
    from sqlalchemy.pool import NullPool

    assert engine_kwargs.get("poolclass") is NullPool


def test_postgres_url_applies_full_p0_3_pool_protection(
    base_settings: Settings,
) -> None:
    """Postgres 后端必须应用全部 5 项连接池保护，使用 settings 默认值。"""
    base_settings.db_pool_pre_ping = True
    base_settings.db_pool_recycle_seconds = 3600
    base_settings.db_pool_size = 10
    base_settings.db_max_overflow = 20
    base_settings.db_pool_timeout_seconds = 10
    engine_kwargs, connect_args = _build_engine_kwargs(
        "postgresql+psycopg://insightsql:secret@db.internal:5432/prod",
        base_settings,
    )

    assert engine_kwargs["pool_pre_ping"] is True, (
        "pool_pre_ping must default to True so MySQL/PG long-idle connections "
        "are revalidated on borrow (prevents 'server has gone away' 500s)"
    )
    assert engine_kwargs["pool_recycle"] == 3600
    assert engine_kwargs["pool_size"] == 10
    assert engine_kwargs["max_overflow"] == 20
    assert engine_kwargs["pool_timeout"] == 10
    # SQLite-specific connect_args MUST NOT leak.
    assert "check_same_thread" not in connect_args


def test_mysql_url_applies_full_pool_protection(
    base_settings: Settings,
) -> None:
    """MySQL 后端同样应用 5 项连接池保护（预防 'gone away' 场景）。"""
    engine_kwargs, _ = _build_engine_kwargs(
        "mysql+pymysql://insightsql:secret@db.internal:3306/prod",
        base_settings,
    )
    assert engine_kwargs["pool_pre_ping"] is True
    assert engine_kwargs["pool_recycle"] > 0
    assert engine_kwargs["pool_size"] >= 1


def test_postgres_path_respects_explicit_overrides(base_settings: Settings) -> None:
    """允许通过 settings 显式覆盖默认值（例如压测时把 pool_size 调大）。"""
    base_settings.db_pool_pre_ping = False  # explicit opt-out (大流量场景)
    base_settings.db_pool_recycle_seconds = 1800
    base_settings.db_pool_size = 50
    base_settings.db_max_overflow = 100
    base_settings.db_pool_timeout_seconds = 5
    engine_kwargs, _ = _build_engine_kwargs(
        "postgresql+psycopg://insightsql:secret@db.internal:5432/prod",
        base_settings,
    )
    assert engine_kwargs["pool_pre_ping"] is False
    assert engine_kwargs["pool_recycle"] == 1800
    assert engine_kwargs["pool_size"] == 50
    assert engine_kwargs["max_overflow"] == 100
    assert engine_kwargs["pool_timeout"] == 5
