"""Alembic 迁移环境配置（InsightSQL 集成版）。

设计要点：
  1. 自动从应用 Settings 读取 system_database_url，避免与运行时环境分裂
  2. 引入 Base.metadata 支持 autogenerate
  3. SQLite 启用 batch 模式以支持 ALTER TABLE
  4. 既有部署：通过 `alembic stamp head` 标记基线，避免 0001 重新尝试创建已有表
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# 把 apps/api 加入 sys.path，使得可以 import app.*
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

# 必须在 sys.path 修改后导入项目模块
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base  # noqa: E402

# 加载所有 model 以注册 metadata
from app.models import db as _db_models  # noqa: E402,F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 优先使用环境变量 / Settings 中的 URL，覆盖 ini 中可能的占位符
_settings = get_settings()
_runtime_url = os.environ.get("INSIGHTSQL_SYSTEM_DATABASE_URL") or _settings.system_database_url
# alembic.ini 走 ConfigParser，会把 `%` 当字符串插值符（`%(key)s`）。
# percent-encoded 密码（如 `%40` 表示 `@`）会触发 `ValueError: invalid
# interpolation syntax`。把 `%` 双写为 `%%` 让 ConfigParser 取字面量；
# SQLAlchemy 拿到 url 时再用 `%` 解析回 percent-encoding。
config.set_main_option("sqlalchemy.url", _runtime_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Offline 模式：直接生成 SQL，不连接 DB。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Online 模式：连接 DB 执行迁移。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        is_sqlite = connection.engine.url.get_backend_name() == "sqlite"
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=is_sqlite,  # SQLite 必须 batch 模式才支持 ALTER
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
