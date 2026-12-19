"""系统库 schema 完整性测试。

覆盖缺失表自动创建、生产环境保护、强制创建覆盖以及后台任务列补齐等完整性保障逻辑。
不覆盖 Alembic 迁移链和真实数据库连接。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.core.system_schema import ensure_system_schema_integrity


def test_system_schema_auto_creates_missing_tables_in_non_production(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    created: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return False

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())

    def fake_create_all(*, bind, tables):  # type: ignore[no-untyped-def]
        created.extend(table.name for table in tables)

    monkeypatch.setattr("app.core.system_schema.Base.metadata.create_all", fake_create_all)

    settings = SimpleNamespace(app_env="development")
    engine = SimpleNamespace(url="postgresql+psycopg://demo:demo@localhost:5432/insightsql")
    result = ensure_system_schema_integrity(db_engine=engine, settings=settings)

    assert result["mode"] == "auto_created"
    assert "semantic_model_revisions" in result["created"]
    assert set(created) == {
        "semantic_model_revisions",
        "correction_repository",
        "query_session_result_datasets",
        "session_state_transitions",
        "session_repair_attempts",
    }


def test_system_schema_raises_when_production_postgres_has_missing_tables(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return False

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())
    settings = SimpleNamespace(app_env="production")
    engine = SimpleNamespace(url="postgresql+psycopg://demo:demo@localhost:5432/insightsql")

    try:
        ensure_system_schema_integrity(db_engine=engine, settings=settings)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "semantic_model_revisions" in message
    assert "python -m scripts.ensure_system_schema" in message


def test_system_schema_force_create_overrides_production_guard(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    created: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return False

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())

    def fake_create_all(*, bind, tables):  # type: ignore[no-untyped-def]
        created.extend(table.name for table in tables)

    monkeypatch.setattr("app.core.system_schema.Base.metadata.create_all", fake_create_all)

    settings = SimpleNamespace(app_env="production")
    engine = SimpleNamespace(url="postgresql+psycopg://demo:demo@localhost:5432/insightsql")
    result = ensure_system_schema_integrity(
        db_engine=engine, settings=settings, force_create=True
    )

    assert result["mode"] == "forced"
    assert set(created) == {
        "semantic_model_revisions",
        "correction_repository",
        "query_session_result_datasets",
        "session_state_transitions",
        "session_repair_attempts",
    }


def test_system_schema_adds_missing_background_task_columns(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    executed: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return name == "background_tasks"

        def get_columns(self, name: str):  # type: ignore[no-untyped-def]
            if name == "background_tasks":
                return [{"name": "id"}, {"name": "tenant_id"}]
            return [{"name": "id"}, {"name": "tenant_id"}]

    class FakeConnection:
        def execute(self, statement):  # type: ignore[no-untyped-def]
            executed.append(str(statement))

    class FakeBegin:
        def __enter__(self):  # type: ignore[no-untyped-def]
            return FakeConnection()

        def __exit__(self, exc_type, exc, tb):  # type: ignore[no-untyped-def]
            return False

    class FakeEngine:
        url = "sqlite:///demo.db"

        def begin(self):  # type: ignore[no-untyped-def]
            return FakeBegin()

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())
    monkeypatch.setattr("app.core.system_schema.REQUIRED_RUNTIME_TABLES", [])

    result = ensure_system_schema_integrity(
        db_engine=FakeEngine(), settings=SimpleNamespace(app_env="test")
    )

    assert result["mode"] == "auto_created"
    assert result["added_columns"] == {"background_tasks": ["idempotency_key", "owner_id"]}
    assert result["backfilled_columns"] == {}
    assert any("ADD COLUMN idempotency_key" in statement for statement in executed)
    assert any("ADD COLUMN owner_id" in statement for statement in executed)
    assert not any(
        "UPDATE background_tasks SET tenant_id = 'default' WHERE tenant_id IS NULL" in statement
        for statement in executed
    )


def test_system_schema_adds_missing_background_task_tenant_column(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    executed: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return name == "background_tasks"

        def get_columns(self, name: str):  # type: ignore[no-untyped-def]
            if name == "background_tasks":
                return [{"name": "id"}]
            return [{"name": "id"}]

    class FakeConnection:
        def execute(self, statement):  # type: ignore[no-untyped-def]
            executed.append(str(statement))

    class FakeBegin:
        def __enter__(self):  # type: ignore[no-untyped-def]
            return FakeConnection()

        def __exit__(self, exc_type, exc, tb):  # type: ignore[no-untyped-def]
            return False

    class FakeEngine:
        url = "postgresql+psycopg://demo:demo@localhost:5432/insightsql"

        def begin(self):  # type: ignore[no-untyped-def]
            return FakeBegin()

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())
    monkeypatch.setattr("app.core.system_schema.REQUIRED_RUNTIME_TABLES", [])

    result = ensure_system_schema_integrity(
        db_engine=FakeEngine(), settings=SimpleNamespace(app_env="development")
    )

    assert result["mode"] == "auto_created"
    assert result["added_columns"] == {
        "background_tasks": ["idempotency_key", "owner_id", "tenant_id"]
    }
    assert result["backfilled_columns"] == {"background_tasks": ["tenant_id"]}
    assert any(
        "ADD COLUMN tenant_id VARCHAR(64) DEFAULT 'default'" in statement for statement in executed
    )
    assert any(
        "UPDATE background_tasks SET tenant_id = 'default' WHERE tenant_id IS NULL" in statement
        for statement in executed
    )


def test_system_schema_skips_existing_tenant_columns_without_writes(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    executed: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return name == "datasources"

        def get_columns(self, name: str):  # type: ignore[no-untyped-def]
            return [{"name": "id"}, {"name": "tenant_id"}]

    class FakeConnection:
        def execute(self, statement):  # type: ignore[no-untyped-def]
            executed.append(str(statement))

    class FakeBegin:
        def __enter__(self):  # type: ignore[no-untyped-def]
            return FakeConnection()

        def __exit__(self, exc_type, exc, tb):  # type: ignore[no-untyped-def]
            return False

    class FakeEngine:
        url = "sqlite:///demo.db"

        def begin(self):  # type: ignore[no-untyped-def]
            return FakeBegin()

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())
    monkeypatch.setattr("app.core.system_schema.REQUIRED_RUNTIME_TABLES", [])

    result = ensure_system_schema_integrity(
        db_engine=FakeEngine(), settings=SimpleNamespace(app_env="test")
    )

    assert result["mode"] == "validated"
    assert result["added_columns"] == {}
    assert result["backfilled_columns"] == {}
    assert executed == []


def test_system_schema_adds_missing_query_session_version_column(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    executed: list[str] = []

    class FakeInspector:
        def has_table(self, name: str) -> bool:
            return name == "query_sessions"

        def get_columns(self, name: str):  # type: ignore[no-untyped-def]
            return [{"name": "id"}, {"name": "tenant_id"}]

    class FakeConnection:
        def execute(self, statement):  # type: ignore[no-untyped-def]
            executed.append(str(statement))

    class FakeBegin:
        def __enter__(self):  # type: ignore[no-untyped-def]
            return FakeConnection()

        def __exit__(self, exc_type, exc, tb):  # type: ignore[no-untyped-def]
            return False

    class FakeEngine:
        url = "sqlite:///evaluation-runtime.db"

        def begin(self):  # type: ignore[no-untyped-def]
            return FakeBegin()

    monkeypatch.setattr("app.core.system_schema.inspect", lambda _engine: FakeInspector())
    monkeypatch.setattr("app.core.system_schema.REQUIRED_RUNTIME_TABLES", [])

    result = ensure_system_schema_integrity(
        db_engine=FakeEngine(), settings=SimpleNamespace(app_env="test")
    )

    assert result["mode"] == "auto_created"
    assert result["added_columns"] == {"query_sessions": ["version"]}
    assert result["backfilled_columns"] == {}
    assert any("ADD COLUMN version INTEGER DEFAULT 1" in statement for statement in executed)
    assert not any(
        "UPDATE query_sessions SET tenant_id = 'default' WHERE tenant_id IS NULL" in statement
        for statement in executed
    )
