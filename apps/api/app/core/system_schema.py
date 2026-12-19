from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings
from app.core.database import Base, engine
from app.models.db import (
    CorrectionRepositoryModel,
    QuerySessionResultDatasetModel,
    SemanticModelRevision,
    SessionRepairAttemptModel,
    SessionStateTransitionModel,
)

REQUIRED_RUNTIME_TABLES: list[Any] = [
    SemanticModelRevision.__table__,
    CorrectionRepositoryModel.__table__,
    QuerySessionResultDatasetModel.__table__,
    SessionStateTransitionModel.__table__,
    SessionRepairAttemptModel.__table__,
]


REQUIRED_RUNTIME_COLUMNS: dict[str, dict[str, str]] = {
    "background_tasks": {
        "idempotency_key": "VARCHAR(160)",
        "owner_id": "VARCHAR(128)",
        "tenant_id": "VARCHAR(64) DEFAULT 'default'",
    },
    "datasources": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "schema_snapshots": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "semantic_models": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "semantic_model_revisions": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "query_sessions": {
        "version": "INTEGER DEFAULT 1",
        "tenant_id": "VARCHAR(64) DEFAULT 'default'",
    },
    "query_session_feedback": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "monitor_rules": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "monitor_run_records": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    "alert_records": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
    # request_id 列同时在 alembic incremental migration 中正式落地；
    # 运行时 schema 完整性保障会补齐既有部署 / SQLite 测试 create_all 后缺失的列，
    # 避免 audit 写入因列缺失而崩。
    "audit_logs": {
        "tenant_id": "VARCHAR(64) DEFAULT 'default'",
        "request_id": "VARCHAR(32)",
    },
    "correction_repository": {"tenant_id": "VARCHAR(64) DEFAULT 'default'"},
}


@contextmanager
def _schema_inspector(db_engine: Engine):
    connect = getattr(db_engine, "connect", None)
    if callable(connect):
        with db_engine.connect() as connection:
            yield inspect(connection)
        return
    yield inspect(db_engine)


def _needs_tenant_backfill(connection: Any, table_name: str) -> bool:
    # 安全说明：`table_name` 只来自模块级常量 `REQUIRED_RUNTIME_COLUMNS` 的 key（硬编码白名单），
    # 不接受任何外部/用户输入；因此此处的 f-string 拼接不构成 SQL 注入面。
    # 如未来引入动态来源的表名，必须改用 dialect 的 identifier_preparer.quote_identifier。
    try:
        result = connection.execute(
            text(f"SELECT 1 FROM {table_name} WHERE tenant_id IS NULL LIMIT 1")
        )
        first = getattr(result, "first", None)
        if callable(first):
            return first() is not None
        fetchone = getattr(result, "fetchone", None)
        if callable(fetchone):
            return fetchone() is not None
        return True
    except Exception:  # noqa: BLE001 - fake test connections may not implement SELECT results.
        return True


def ensure_system_schema_integrity(
    *,
    db_engine: Engine | None = None,
    settings: Settings | None = None,
    force_create: bool = False,
) -> dict[str, Any]:
    current_engine = db_engine or engine
    current_settings = settings or get_settings()
    with _schema_inspector(current_engine) as inspector:
        missing_tables = [
            table for table in REQUIRED_RUNTIME_TABLES if not inspector.has_table(table.name)
        ]
    db_url = str(current_engine.url)
    allow_auto_create = (
        force_create or db_url.startswith("sqlite") or current_settings.app_env != "production"
    )
    missing_names = [table.name for table in missing_tables]
    if missing_tables and not allow_auto_create:
        raise RuntimeError(
            "系统库缺少必需表："
            + ", ".join(missing_names)
            + "。请运行 `cd apps/api && python -m scripts.ensure_system_schema` 完成补表。"
        )

    if missing_tables:
        Base.metadata.create_all(bind=current_engine, tables=missing_tables)

    added_columns: dict[str, list[str]] = {}
    backfilled_columns: dict[str, list[str]] = {}
    table_columns: dict[str, set[str]] = {}
    with _schema_inspector(current_engine) as inspector:
        for table_name in REQUIRED_RUNTIME_COLUMNS:
            if not inspector.has_table(table_name):
                continue
            table_columns[table_name] = {
                column["name"] for column in inspector.get_columns(table_name)
            }
    for table_name, column_specs in REQUIRED_RUNTIME_COLUMNS.items():
        if table_name not in table_columns:
            continue
        existing_columns = table_columns[table_name]
        missing_column_specs = {
            column_name: column_type
            for column_name, column_type in column_specs.items()
            if column_name not in existing_columns
        }
        if missing_column_specs and not allow_auto_create:
            raise RuntimeError(
                "系统库表 "
                + table_name
                + " 缺少必需列："
                + ", ".join(missing_column_specs)
                + "。请运行 `cd apps/api && python -m scripts.ensure_system_schema` 完成补列。"
            )
        should_backfill_tenant = allow_auto_create and "tenant_id" in missing_column_specs
        if not missing_column_specs and not should_backfill_tenant:
            continue
        with current_engine.begin() as connection:
            # 安全说明：以下 ALTER/UPDATE 语句中的 `table_name`、`column_name`、`column_type`
            # 均来自模块级常量 `REQUIRED_RUNTIME_COLUMNS`（硬编码白名单），不接受任何外部输入。
            # 这是 schema migration 的一次性内部操作，f-string 拼接在此场景下安全可控。
            # 如未来引入动态来源的标识符，必须改用 dialect identifier_preparer.quote_identifier。
            for column_name, column_type in missing_column_specs.items():
                connection.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
                )
            if should_backfill_tenant:
                if _needs_tenant_backfill(connection, table_name):
                    connection.execute(
                        text(
                            f"UPDATE {table_name} SET tenant_id = 'default' WHERE tenant_id IS NULL"
                        )
                    )
                    backfilled_columns[table_name] = ["tenant_id"]
        if missing_column_specs:
            added_columns[table_name] = list(missing_column_specs)

    return {
        "created": missing_names,
        "missing": missing_names,
        "added_columns": added_columns,
        "backfilled_columns": backfilled_columns,
        "mode": (
            "forced"
            if force_create
            else (
                "auto_created"
                if missing_tables or added_columns or backfilled_columns
                else "validated"
            )
        ),
    }
