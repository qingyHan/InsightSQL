"""外部数据库连接服务测试。

覆盖网络型数据库连接池参数透传，以及 SQLite 数据源忽略网络连接池参数的行为。
不覆盖真实外部数据库连接、密码解密或 SQL 执行结果。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.infrastructure.db.external_database import ExternalDatabaseService


def test_external_database_service_applies_network_pool_options(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    captured: dict[str, object] = {}

    def fake_create_engine(url: str, **kwargs):  # type: ignore[no-untyped-def]
        captured["url"] = url
        captured["kwargs"] = kwargs

        class DummyEngine:
            def dispose(self) -> None:
                return

        return DummyEngine()

    monkeypatch.setattr("app.infrastructure.db.external_database.create_engine", fake_create_engine)

    service = ExternalDatabaseService()
    datasource = SimpleNamespace(
        id="pg-ds",
        db_type="postgresql",
        host="localhost",
        port=5432,
        database_name="analytics",
        username="insightsql",
        encrypted_password=None,
        options_json={
            "pool_size": 7,
            "max_overflow": 4,
            "pool_recycle_seconds": 600,
            "pool_pre_ping": False,
        },
    )

    service.get_engine(datasource)

    assert captured["url"] == "postgresql+psycopg://insightsql:@localhost:5432/analytics"
    kwargs = captured["kwargs"]
    assert kwargs["future"] is True
    assert kwargs["pool_size"] == 7
    assert kwargs["max_overflow"] == 4
    assert kwargs["pool_recycle"] == 600
    assert kwargs["pool_pre_ping"] is False


def test_external_database_service_ignores_pool_options_for_sqlite(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    captured: dict[str, object] = {}

    def fake_create_engine(url: str, **kwargs):  # type: ignore[no-untyped-def]
        captured["url"] = url
        captured["kwargs"] = kwargs

        class DummyEngine:
            def dispose(self) -> None:
                return

        return DummyEngine()

    monkeypatch.setattr("app.infrastructure.db.external_database.create_engine", fake_create_engine)

    service = ExternalDatabaseService()
    datasource = SimpleNamespace(
        id="sqlite-ds",
        db_type="sqlite",
        database_name="demo.sqlite",
    )

    service.get_engine(datasource)

    assert captured["url"] == "sqlite:///demo.sqlite"
    kwargs = captured["kwargs"]
    assert kwargs["future"] is True
    assert kwargs["connect_args"] == {"check_same_thread": False}
    assert "pool_size" not in kwargs
    assert "max_overflow" not in kwargs
