"""Alembic incremental migration 回归测试 (audit_logs.request_id)。

覆盖：

1. ``alembic upgrade head`` 能跑通（含从 baseline 到 head的全部 revisions）
2. ``alembic downgrade -1`` 能回滚上一个 revision（drop column + index）
3. 升级后 ``audit_logs.request_id`` 列存在
4. 回滚后 ``audit_logs.request_id`` 列消失
5. 来回 upgrade / downgrade / upgrade 幂等

为隔离测试，用 fresh SQLite tmp 文件作为目标 DB（每个 test 一个新 DB）。

并验证：AuditService.record() 调用时从请求上下文 ContextVar 读取
request_id 并写入 audit_logs 表。
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig

BACKEND_DIR = Path(__file__).resolve().parents[4]


def _build_alembic_config(database_url: str) -> AlembicConfig:
    """构造一个指向给定 DB 的 alembic Config（不污染全局 settings）。"""
    cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    # alembic.ini 的 script_location 默认指向 %(here)s/migrations，仍然可用
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


@pytest.fixture
def fresh_sqlite_db(monkeypatch):
    """每测试一个新 SQLite DB，避免污染。"""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    db_path = tmp.name
    db_url = f"sqlite:///{db_path}"
    # 让 alembic env.py 用这个 URL（它会优先读 INSIGHTSQL_SYSTEM_DATABASE_URL）
    monkeypatch.setenv("INSIGHTSQL_SYSTEM_DATABASE_URL", db_url)
    yield db_url
    try:
        os.unlink(db_path)
    except OSError:
        pass


def _audit_logs_columns(db_path: str) -> set[str]:
    """直接读 SQLite schema，返回 audit_logs 表的所有列名。"""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute("PRAGMA table_info(audit_logs)")
        return {row[1] for row in cursor.fetchall()}
    finally:
        conn.close()


def _audit_logs_indexes(db_path: str) -> set[str]:
    """直接读 SQLite schema，返回 audit_logs 表的所有索引名。"""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='audit_logs'"
        )
        return {row[0] for row in cursor.fetchall() if row[0] is not None}
    finally:
        conn.close()


def _bootstrap_baseline_schema(db_url: str) -> None:
    """跳过 0001 baseline 的 stamp 阶段：用 Base.metadata.create_all 建表，
    再 alembic stamp 0001_baseline。这是 README 指导的既有部署接入流程。"""
    from app.core.database import Base
    from app.models import db as _db_models  # noqa: F401  side-effect: register metadata

    engine = sa.create_engine(db_url)
    try:
        Base.metadata.create_all(engine)
        # 显式连接验证 audit_logs 已建（防 SQLite 跨连接可见性时序问题）
        with engine.connect() as conn:
            inspector = sa.inspect(conn)
            assert inspector.has_table("audit_logs"), (
                f"create_all 后 audit_logs 表未建，已建表: {inspector.get_table_names()[:10]}"
            )
    finally:
        engine.dispose()

    cfg = _build_alembic_config(db_url)
    alembic_command.stamp(cfg, "0001_baseline")


def test_alembic_upgrade_to_head_adds_request_id_column(fresh_sqlite_db) -> None:
    """``alembic upgrade head`` 应当从 baseline 推进到 0002 并加上 request_id 列。"""
    db_url = fresh_sqlite_db
    db_path = db_url.replace("sqlite:///", "")
    _bootstrap_baseline_schema(db_url)

    # baseline stamp 之后，request_id 列由 Base.metadata.create_all 已经直接建好
    # （因为 model 包含此列），所以这里能看到。重点是 alembic upgrade 不应破坏。
    cols_after_baseline = _audit_logs_columns(db_path)
    assert "request_id" in cols_after_baseline, (
        "Base.metadata.create_all 应当依据当前 model 建好 request_id 列"
    )

    # 跑 alembic upgrade head（推进到 0002），应当幂等成功
    cfg = _build_alembic_config(db_url)
    alembic_command.upgrade(cfg, "head")

    cols_after_upgrade = _audit_logs_columns(db_path)
    assert "request_id" in cols_after_upgrade
    indexes = _audit_logs_indexes(db_path)
    assert "ix_audit_logs_request_id" in indexes, (
        "0002 migration 应当创建 ix_audit_logs_request_id 索引"
    )


def test_alembic_downgrade_drops_request_id_column(fresh_sqlite_db) -> None:
    """``alembic downgrade -1`` 应当回滚 0002（drop column + index）。"""
    db_url = fresh_sqlite_db
    db_path = db_url.replace("sqlite:///", "")
    _bootstrap_baseline_schema(db_url)

    cfg = _build_alembic_config(db_url)
    # 先 upgrade 到 head
    alembic_command.upgrade(cfg, "head")
    assert "request_id" in _audit_logs_columns(db_path)
    assert "ix_audit_logs_request_id" in _audit_logs_indexes(db_path)

    # 回滚 1 步（0002 → 0001）
    alembic_command.downgrade(cfg, "-1")

    cols_after_down = _audit_logs_columns(db_path)
    assert "request_id" not in cols_after_down, (
        "downgrade 应当 drop request_id 列"
    )
    indexes_after_down = _audit_logs_indexes(db_path)
    assert "ix_audit_logs_request_id" not in indexes_after_down


def test_alembic_upgrade_then_downgrade_then_upgrade_is_idempotent(
    fresh_sqlite_db,
) -> None:
    """upgrade → downgrade → upgrade 来回跑 schema 应保持一致。"""
    db_url = fresh_sqlite_db
    db_path = db_url.replace("sqlite:///", "")
    _bootstrap_baseline_schema(db_url)
    cfg = _build_alembic_config(db_url)

    alembic_command.upgrade(cfg, "head")
    alembic_command.downgrade(cfg, "-1")
    alembic_command.upgrade(cfg, "head")

    cols = _audit_logs_columns(db_path)
    assert "request_id" in cols
    indexes = _audit_logs_indexes(db_path)
    assert "ix_audit_logs_request_id" in indexes


# ── audit_service 注入 request_id（与请求上下文 / 结构化日志串联）───────


def test_audit_service_record_writes_request_id_from_contextvar() -> None:
    """``AuditService.record(...)`` 在 ContextVar 已绑定时应写入 ``request_id``。"""
    from app.application.audit.service import AuditService
    from app.core.database import SessionLocal
    from app.core.logging_config import bind_request_context, reset_request_context
    from app.core.system_schema import ensure_system_schema_integrity
    from app.main import app
    from app.models.db import AuditLogModel
    from app.models.enums import AuditEntityType, UserRole
    from tests.utils.client import TestClient

    # 用 TestClient 触发应用 lifespan，确保 Base.metadata.create_all 建好 audit_logs 表
    with TestClient(app):
        ensure_system_schema_integrity(force_create=True)
        audit = AuditService()

        class _Actor:
            user_id = "test-user-p05"
            user_role = UserRole.ADMIN
            tenant_id = "tenant-p05-audit"

        tokens = bind_request_context(request_id="rid-p05-12345")
        try:
            with SessionLocal() as db:
                log = audit.record(
                    db,
                    _Actor(),  # type: ignore[arg-type]
                    "p05.test_action",
                    AuditEntityType.DATASOURCE,
                    "entity-id-test-p05",
                )
                db.commit()
                log_id = log.id
        finally:
            reset_request_context(tokens)

        # 重新读出来验证 request_id 持久化
        with SessionLocal() as db:
            persisted = db.get(AuditLogModel, log_id)
            assert persisted is not None
            assert persisted.request_id == "rid-p05-12345", (
                f"audit_logs.request_id 应来自 ContextVar，实际 {persisted.request_id!r}"
            )
            assert persisted.action == "p05.test_action"


def test_audit_service_record_without_contextvar_writes_null_request_id() -> None:
    """未绑定 ContextVar 时 ``request_id`` 按当前审计契约写 NULL。"""
    from app.application.audit.service import AuditService
    from app.core.database import SessionLocal
    from app.core.logging_config import current_request_id
    from app.core.system_schema import ensure_system_schema_integrity
    from app.main import app
    from app.models.db import AuditLogModel
    from app.models.enums import AuditEntityType, UserRole
    from tests.utils.client import TestClient

    with TestClient(app):
        ensure_system_schema_integrity(force_create=True)
        assert current_request_id() is None, "测试前置：ContextVar 应未绑定"

        audit = AuditService()

        class _Actor:
            user_id = "test-user-p05-noctx"
            user_role = UserRole.ADMIN
            tenant_id = "tenant-p05-audit-noctx"

        with SessionLocal() as db:
            log = audit.record(
                db,
                _Actor(),  # type: ignore[arg-type]
                "p05.no_ctx_action",
                AuditEntityType.DATASOURCE,
                "entity-id-noctx",
            )
            db.commit()
            log_id = log.id

        with SessionLocal() as db:
            persisted = db.get(AuditLogModel, log_id)
            assert persisted is not None
            assert persisted.request_id is None, (
                "ContextVar 未绑定时 request_id 应为 NULL"
            )
