"""datasource application 韧性测试。

覆盖 schema sync 遇到瞬时失败时的重试和失败消息记录。
不覆盖所有数据库方言的 schema introspection 细节。
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.application.datasource.service import DatasourceService
from app.core.database import Base, SessionLocal, engine
from app.core.errors import DomainError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.models.db import DatasourceModel, SchemaSnapshotModel
from app.models.enums import DatasourceStatus, UserRole

Base.metadata.create_all(bind=engine)


def _create_datasource(*, name: str) -> str:
    with SessionLocal() as db:
        datasource = DatasourceModel(
            tenant_id="default",
            name=name,
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.PENDING.value,
            options_json={},
        )
        db.add(datasource)
        db.commit()
        return datasource.id


def _delete_datasource(datasource_id: str) -> None:
    with SessionLocal() as db:
        db.query(SchemaSnapshotModel).filter(SchemaSnapshotModel.datasource_id == datasource_id).delete()
        db.query(DatasourceModel).filter(DatasourceModel.id == datasource_id).delete()
        db.commit()


def test_sync_schema_retries_transient_failure(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    datasource_id = _create_datasource(name=f"datasource-retry-{uuid4().hex[:8]}")
    service = DatasourceService()
    service.SCHEMA_SYNC_RETRY_DELAYS_SECONDS = (0.0,)
    actor = RequestContext(user_id="retry-admin", user_role=UserRole.ADMIN)
    calls = {"count": 0}

    def fake_inspect_schema(_datasource):  # type: ignore[no-untyped-def]
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("")
        return {
            "dialect": "sqlite",
            "tables": [
                {
                    "name": "orders",
                    "object_type": "table",
                    "columns": [],
                    "foreign_keys": [],
                }
            ],
        }

    monkeypatch.setattr(service.external_db, "inspect_schema", fake_inspect_schema)
    monkeypatch.setattr("app.application.datasource.service.sleep", lambda _seconds: None)

    try:
        with SessionLocal() as db:
            snapshot = service.sync_schema(db, datasource_id, actor=actor)
            datasource = db.get(DatasourceModel, datasource_id)
            assert snapshot.version == 1
            assert snapshot.snapshot_json["tables"][0]["name"] == "orders"
            assert datasource is not None
            assert datasource.status == DatasourceStatus.ACTIVE.value
            assert datasource.last_sync_at is not None
        assert calls["count"] == 2
    finally:
        _delete_datasource(datasource_id)


def test_sync_schema_records_non_empty_failure_message(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    datasource_id = _create_datasource(name=f"datasource-failure-{uuid4().hex[:8]}")
    service = DatasourceService()
    service.SCHEMA_SYNC_RETRY_DELAYS_SECONDS = ()
    actor = RequestContext(user_id="retry-admin", user_role=UserRole.ADMIN)
    captured: dict[str, str] = {}

    def fake_inspect_schema(_datasource):  # type: ignore[no-untyped-def]
        raise RuntimeError("")

    def fake_record(_db, _actor, _action, _entity_type, _entity_id, *, datasource_id=None, detail=None):  # type: ignore[no-untyped-def]
        captured["datasource_id"] = str(datasource_id or "")
        captured["message"] = str((detail or {}).get("message") or "")

    monkeypatch.setattr(service.external_db, "inspect_schema", fake_inspect_schema)
    monkeypatch.setattr(service.audit_service, "record", fake_record)

    try:
        with SessionLocal() as db:
            with pytest.raises(DomainError) as exc_info:
                service.sync_schema(db, datasource_id, actor=actor)
            datasource = db.get(DatasourceModel, datasource_id)
            assert datasource is not None
            assert datasource.status == DatasourceStatus.FAILED.value

        assert exc_info.value.status_code == 400
        assert "Schema 同步失败" in exc_info.value.message
        assert "RuntimeError" in exc_info.value.message
        assert captured["datasource_id"] == datasource_id
        assert captured["message"]
        assert "RuntimeError" in captured["message"]
    finally:
        _delete_datasource(datasource_id)


def test_datasource_service_requires_actor_for_tenant_scoped_reads() -> None:
    service = DatasourceService()
    suffix = uuid4().hex[:8]
    tenant_a = RequestContext(
        user_id="admin-tenant-a",
        user_role=UserRole.ADMIN,
        tenant_id="tenant-a",
    )

    with SessionLocal() as db:
        datasource_a = DatasourceModel(
            tenant_id="tenant-a",
            name=f"tenant-a-datasource-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        datasource_b = DatasourceModel(
            tenant_id="tenant-b",
            name=f"tenant-b-datasource-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        db.add_all([datasource_a, datasource_b])
        db.commit()

        try:
            scoped = service.list(db, actor=tenant_a)
            scoped_ids = {item.id for item in scoped}
            assert datasource_a.id in scoped_ids
            assert datasource_b.id not in scoped_ids

            with pytest.raises(PermissionDeniedError):
                service.get(db, datasource_b.id, actor=tenant_a)

            with pytest.raises(AttributeError):
                service.list(db, actor=None)  # type: ignore[arg-type]
        finally:
            db.query(SchemaSnapshotModel).filter(
                SchemaSnapshotModel.datasource_id.in_([datasource_a.id, datasource_b.id])
            ).delete(synchronize_session=False)
            db.query(DatasourceModel).filter(
                DatasourceModel.id.in_([datasource_a.id, datasource_b.id])
            ).delete(synchronize_session=False)
            db.commit()
