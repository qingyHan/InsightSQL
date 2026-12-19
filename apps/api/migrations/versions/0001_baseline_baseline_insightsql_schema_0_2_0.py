"""baseline: insightsql schema 0.2.0

这是一个 baseline 迁移。它本身不创建任何 schema —— 实际 schema 已经由
`app.core.database.Base.metadata.create_all()` 以及
`app.core.system_schema.ensure_system_schema_compatibility()` 在运行时确保。

在既有部署（无论是 SQLite、PostgreSQL 还是经历 ensure_system_schema 打补丁的数据库）上
首次启用 Alembic 的步骤：

    alembic stamp 0001_baseline

这只会写入 alembic_version 表，不会触碰现有表。之后的所有 schema 变更都通过 Alembic
revision 正式管理，`ensure_system_schema_compatibility` 会被逐步收敛为只读卫士。

Revision ID: 0001_baseline
Revises:
Create Date: 2026-05-07
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Baseline: no-op. Schema 由 ensure_system_schema_compatibility 在运行时保证。"""
    pass


def downgrade() -> None:
    """Baseline: no-op。"""
    pass
