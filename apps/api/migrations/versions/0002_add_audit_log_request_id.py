"""add request_id column to audit_logs

把请求中间件设置的 ``X-Request-Id`` 持久化到 ``audit_logs.request_id``
列，让审计行能与结构化日志 / Prometheus metrics 通过同一标识反查，
便于全链路追踪定位故障范围。

字段：``audit_logs.request_id VARCHAR(32) NULL``，加普通索引便于按 request_id
反查审计行。

升级 / 回滚都用 SQLAlchemy alembic batch 模式，适配 SQLite 与 Postgres / MySQL。

Revision ID: 0002_audit_request_id
Revises: 0001_baseline
Create Date: 2026-05-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_audit_request_id"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """加 ``audit_logs.request_id`` 列 + 索引（NULL-able，平稳上线）。"""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {col["name"] for col in inspector.get_columns("audit_logs")}
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("audit_logs")}

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        if "request_id" not in existing_columns:
            batch_op.add_column(sa.Column("request_id", sa.String(length=32), nullable=True))
        if "ix_audit_logs_request_id" not in existing_indexes:
            batch_op.create_index(
                "ix_audit_logs_request_id", ["request_id"], unique=False
            )


def downgrade() -> None:
    """回滚：删除索引 + 列；不会丢弃其它字段。"""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {col["name"] for col in inspector.get_columns("audit_logs")}
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("audit_logs")}

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        if "ix_audit_logs_request_id" in existing_indexes:
            batch_op.drop_index("ix_audit_logs_request_id")
        if "request_id" in existing_columns:
            batch_op.drop_column("request_id")
