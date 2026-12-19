"""外部数据库集成测试。

覆盖 MySQL 数据源创建与 schema 同步、PostgreSQL 连接探测与 schema inspection。
"""

from __future__ import annotations

import os
import time
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.application.datasource.service import DatasourceService
from app.core.database import Base, SessionLocal, engine
from app.core.encryption import encrypt_secret
from app.core.request_context import RequestContext
from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.datasource_schemas import DatasourceCreate
from app.models.db import DatasourceModel
from app.models.enums import DatasourceType, UserRole

MYSQL_TEST_CONFIG = {
    "host": os.getenv("INSIGHTSQL_TEST_MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("INSIGHTSQL_TEST_MYSQL_PORT", "3306")),
    "database_name": os.getenv("INSIGHTSQL_TEST_MYSQL_DATABASE", "retail_demo"),
    "username": os.getenv("INSIGHTSQL_TEST_MYSQL_USERNAME", "readonly_user"),
    "password": os.getenv("INSIGHTSQL_TEST_MYSQL_PASSWORD", "readonly_password"),
}

POSTGRES_TEST_CONFIG = {
    "host": os.getenv("INSIGHTSQL_TEST_POSTGRES_HOST", "127.0.0.1"),
    "port": int(os.getenv("INSIGHTSQL_TEST_POSTGRES_PORT", "5432")),
    "database_name": os.getenv("INSIGHTSQL_TEST_POSTGRES_DATABASE", "insightsql"),
    "username": os.getenv("INSIGHTSQL_TEST_POSTGRES_USERNAME", "insightsql"),
    "password": os.getenv("INSIGHTSQL_TEST_POSTGRES_PASSWORD", "insightsql"),
}


@pytest.fixture(scope="module")
def system_db_session() -> Session:
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_mysql_datasource_service_create_and_sync_schema(system_db_session: Session) -> None:
    external_service = ExternalDatabaseService()
    probe = _build_probe_datasource(DatasourceType.MYSQL, MYSQL_TEST_CONFIG)
    try:
        _wait_for_connection(external_service, probe)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MySQL integration environment unavailable: {exc}")

    service = DatasourceService()
    actor = RequestContext(user_id="integration-admin", user_role=UserRole.ADMIN)
    datasource = service.create(
        system_db_session,
        DatasourceCreate(
            name=f"mysql-it-{uuid4().hex[:8]}",
            db_type=DatasourceType.MYSQL,
            host=MYSQL_TEST_CONFIG["host"],
            port=MYSQL_TEST_CONFIG["port"],
            database_name=MYSQL_TEST_CONFIG["database_name"],
            username=MYSQL_TEST_CONFIG["username"],
            password=MYSQL_TEST_CONFIG["password"],
        ),
        actor=actor,
    )

    snapshot = service.latest_snapshot(system_db_session, datasource.id)
    table_names = {table["name"] for table in snapshot.snapshot_json.get("tables", [])}
    assert datasource.status == "active"
    assert "sales_orders" in table_names
    sales_orders = next(table for table in snapshot.snapshot_json["tables"] if table["name"] == "sales_orders")
    assert {column["name"] for column in sales_orders["columns"]} >= {"order_amount", "store_name", "order_date"}


def test_postgresql_external_database_service_can_connect_and_inspect_schema() -> None:
    external_service = ExternalDatabaseService()
    probe = _build_probe_datasource(DatasourceType.POSTGRESQL, POSTGRES_TEST_CONFIG)
    try:
        _wait_for_connection(external_service, probe)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL integration environment unavailable: {exc}")

    snapshot = external_service.inspect_schema(probe)
    assert snapshot["dialect"] == "postgresql"
    assert snapshot["tables"]


def _build_probe_datasource(db_type: DatasourceType, config: dict[str, object]) -> DatasourceModel:
    return DatasourceModel(
        name=f"probe-{db_type.value}",
        db_type=db_type.value,
        host=str(config["host"]),
        port=int(config["port"]),
        database_name=str(config["database_name"]),
        username=str(config["username"]),
        encrypted_password=encrypt_secret(str(config["password"])),
    )


def _wait_for_connection(
    external_service: ExternalDatabaseService,
    datasource: DatasourceModel,
    *,
    attempts: int = 15,
    delay_seconds: float = 2.0,
) -> None:
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            external_service.test_connection(datasource)
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(delay_seconds)

    if last_error is not None:
        raise last_error
