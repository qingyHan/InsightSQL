from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings
from app.core.encryption import decrypt_secret
from app.models.db import DatasourceModel


@dataclass(slots=True)
class _EngineCacheEntry:
    engine: Engine
    last_used_at: float


class ExternalDatabaseService:
    DEFAULT_POOL_SIZE = 5
    DEFAULT_MAX_OVERFLOW = 10
    DEFAULT_POOL_RECYCLE_SECONDS = 1800

    def __init__(self) -> None:
        # 仅缓存网络数据库（MySQL/PostgreSQL）的 Engine。
        # SQLite 是文件级锁，缓存会导致 Windows 上文件句柄不释放，
        # 重建或删除 SQLite 文件时触发 PermissionError。
        self._engine_cache: dict[str, _EngineCacheEntry] = {}
        self._lock = Lock()
        self._settings = get_settings()

    def build_url(self, datasource: DatasourceModel) -> str:
        if datasource.db_type == "sqlite":
            return f"sqlite:///{datasource.database_name}"

        password = quote_plus(decrypt_secret(datasource.encrypted_password) or "")
        username = quote_plus(datasource.username or "")
        host = datasource.host or "localhost"
        port = datasource.port or (3306 if datasource.db_type == "mysql" else 5432)
        if datasource.db_type == "mysql":
            return f"mysql+pymysql://{username}:{password}@{host}:{port}/{datasource.database_name}"
        return (
            f"postgresql+psycopg://{username}:{password}@{host}:{port}/{datasource.database_name}"
        )

    def get_engine(self, datasource: DatasourceModel) -> Engine:
        # SQLite 不缓存，每次创建新 Engine（调用方需自行 dispose）
        if datasource.db_type == "sqlite":
            return create_engine(
                self.build_url(datasource),
                future=True,
                connect_args={"check_same_thread": False},
            )

        # 网络数据库走受控缓存，所有 cache 读写统一放在同一把锁下，
        # 避免 last_used 更新时间和驱逐并发交错。
        cache_key = datasource.id
        now = monotonic()
        with self._lock:
            cached = self._engine_cache.get(cache_key)
            if cached is not None:
                if self._is_expired(cached.last_used_at, now):
                    self._pop_engine_locked(cache_key)
                else:
                    cached.last_used_at = now
                    return cached.engine

            engine = create_engine(
                self.build_url(datasource),
                future=True,
                **self._network_engine_options(datasource),
            )
            self._engine_cache[cache_key] = _EngineCacheEntry(engine=engine, last_used_at=now)
            self._prune_locked(now)
            return engine

    def invalidate_engine(self, datasource_id: str) -> None:
        """当数据源密码变更或连接异常时，清除缓存并销毁连接池。"""
        with self._lock:
            engine = self._pop_engine_locked(datasource_id)
        if engine is not None:
            engine.dispose()

    def test_connection(self, datasource: DatasourceModel) -> None:
        engine = self.get_engine(datasource)
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            self.invalidate_engine(datasource.id)
            raise
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

    def inspect_schema(self, datasource: DatasourceModel) -> dict[str, Any]:
        engine = self.get_engine(datasource)
        try:
            inspector = inspect(engine)
            snapshot: dict[str, Any] = {"dialect": datasource.db_type, "tables": []}

            table_names = [(table_name, "table") for table_name in inspector.get_table_names()]
            try:
                table_names.extend((view_name, "view") for view_name in inspector.get_view_names())
            except NotImplementedError:
                pass

            for table_name, object_type in table_names:
                columns = []
                for column in inspector.get_columns(table_name):
                    columns.append(
                        {
                            "name": column.get("name"),
                            "type": str(column.get("type")),
                            "nullable": bool(column.get("nullable", True)),
                            "default": column.get("default"),
                        }
                    )

                foreign_keys = []
                if object_type == "table":
                    for foreign_key in inspector.get_foreign_keys(table_name):
                        foreign_keys.append(
                            {
                                "constrained_columns": foreign_key.get("constrained_columns", []),
                                "referred_table": foreign_key.get("referred_table"),
                                "referred_columns": foreign_key.get("referred_columns", []),
                            }
                        )

                snapshot["tables"].append(
                    {
                        "name": table_name,
                        "object_type": object_type,
                        "columns": columns,
                        "foreign_keys": foreign_keys,
                    }
                )
            return snapshot
        except Exception:
            self.invalidate_engine(datasource.id)
            raise
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

    def _is_expired(self, last_used: float, now: float) -> bool:
        ttl_seconds = int(self._settings.external_engine_cache_idle_ttl_seconds or 0)
        if ttl_seconds <= 0:
            return False
        return (now - last_used) > ttl_seconds

    def _prune_locked(self, now: float) -> None:
        ttl_seconds = int(self._settings.external_engine_cache_idle_ttl_seconds or 0)
        if ttl_seconds > 0:
            expired_keys = [
                key
                for key, entry in self._engine_cache.items()
                if (now - entry.last_used_at) > ttl_seconds
            ]
            for key in expired_keys:
                engine = self._pop_engine_locked(key)
                if engine is not None:
                    engine.dispose()

        max_entries = int(self._settings.external_engine_cache_max_entries or 0)
        if max_entries <= 0:
            return
        if len(self._engine_cache) <= max_entries:
            return
        evict_count = len(self._engine_cache) - max_entries
        if evict_count <= 0:
            return
        oldest = sorted(self._engine_cache.items(), key=lambda item: item[1].last_used_at)[
            :evict_count
        ]
        for key, _entry in oldest:
            engine = self._pop_engine_locked(key)
            if engine is not None:
                engine.dispose()

    def _pop_engine_locked(self, datasource_id: str) -> Engine | None:
        entry = self._engine_cache.pop(datasource_id, None)
        return entry.engine if entry is not None else None

    def apply_statement_timeout(
        self, connection: Any, datasource: DatasourceModel, timeout_seconds: int
    ) -> bool:
        timeout_ms = max(int(timeout_seconds * 1000), 1)
        if datasource.db_type == "postgresql":
            connection.execute(
                text("SET statement_timeout = :timeout_ms"), {"timeout_ms": timeout_ms}
            )
            return True
        if datasource.db_type == "mysql":
            connection.execute(
                text("SET SESSION max_execution_time = :timeout_ms"), {"timeout_ms": timeout_ms}
            )
            return True
        return False

    def reset_statement_timeout(
        self, connection: Any, datasource: DatasourceModel, applied: bool
    ) -> None:
        if not applied:
            return
        try:
            if datasource.db_type == "postgresql":
                connection.execute(text("RESET statement_timeout"))
            elif datasource.db_type == "mysql":
                connection.execute(text("SET SESSION max_execution_time = 0"))
        except Exception:
            # 连接已失效时，忽略重置失败，避免覆盖原始执行异常。
            return

    def _network_engine_options(self, datasource: DatasourceModel) -> dict[str, Any]:
        options = datasource.options_json or {}
        pool_size = self._coerce_positive_int(options.get("pool_size"), self.DEFAULT_POOL_SIZE)
        max_overflow = self._coerce_non_negative_int(
            options.get("max_overflow"), self.DEFAULT_MAX_OVERFLOW
        )
        pool_recycle = self._coerce_positive_int(
            options.get("pool_recycle_seconds"),
            self.DEFAULT_POOL_RECYCLE_SECONDS,
        )
        pool_pre_ping = bool(options.get("pool_pre_ping", True))
        return {
            "pool_pre_ping": pool_pre_ping,
            "pool_recycle": pool_recycle,
            "pool_size": pool_size,
            "max_overflow": max_overflow,
        }

    def _coerce_positive_int(self, value: Any, default: int) -> int:
        try:
            normalized = int(value)
        except (TypeError, ValueError):
            return default
        return normalized if normalized > 0 else default

    def _coerce_non_negative_int(self, value: Any, default: int) -> int:
        try:
            normalized = int(value)
        except (TypeError, ValueError):
            return default
        return normalized if normalized >= 0 else default
