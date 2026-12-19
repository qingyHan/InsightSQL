"""datasource 域 REST PUT/DELETE 端点回归测试。

验证用户可以补丁修改与软删除数据源（是 SaaS 上线的最低线能力：密码
改不了等于不可用），同时验证跨租户与 RBAC 隔离。

测试覆盖：
- PUT 半补丁：仅传 name → 仅 name 变；其它字段保留。
- PUT 改密码：不传 password 时 encrypted_password 不变；传 password 时密文更新。
- PUT 跨租户拒绝：tenant-a 改 tenant-b 数据源 → 403。
- PUT ARCHIVED 拒绝：已归档的数据源 PUT 报错。
- DELETE 软删：状态置 ARCHIVED + 列表过滤掉。
- DELETE 跨租户拒绝：tenant-a 删 tenant-b 数据源 → 403。
- DELETE 幂等：同一 id 连续 DELETE 不报错。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from app.models.db import DatasourceModel
from app.models.enums import DatasourceStatus
from tests.utils.client import TestClient

TENANT_A_HEADERS = {
    "X-User-Id": "admin-tenant-a-p04",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-a-p04",
}
TENANT_B_HEADERS = {
    "X-User-Id": "admin-tenant-b-p04",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-b-p04",
}
ANALYST_TENANT_A_HEADERS = {
    "X-User-Id": "analyst-tenant-a-p04",
    "X-User-Role": "analyst",
    "X-Tenant-Id": "tenant-a-p04",
}
BUSINESS_TENANT_A_HEADERS = {
    "X-User-Id": "business-tenant-a-p04",
    "X-User-Role": "business_user",
    "X-Tenant-Id": "tenant-a-p04",
}


def _seed_datasource(
    tenant_id: str,
    *,
    name: str | None = None,
    status: DatasourceStatus = DatasourceStatus.ACTIVE,
    encrypted_password: str | None = "encrypted-original-password",
) -> str:
    """直接通过 ORM 插入数据源，绕过 create() 的真实连接测试。

    Returns datasource id.
    """
    suffix = uuid4().hex[:8]
    actual_name = name or f"{tenant_id}-p04-probe-{suffix}"
    with SessionLocal() as db:
        ds = DatasourceModel(
            tenant_id=tenant_id,
            name=actual_name,
            db_type="sqlite",
            database_name=":memory:",
            host="127.0.0.1",
            port=3306,
            username="probe-user",
            encrypted_password=encrypted_password,
            status=status.value,
            options_json={"probe": True},
        )
        db.add(ds)
        db.commit()
        db.refresh(ds)
        return ds.id


def _read_datasource(datasource_id: str) -> DatasourceModel | None:
    with SessionLocal() as db:
        return db.get(DatasourceModel, datasource_id)


def test_put_datasource_partial_update_only_changes_provided_fields() -> None:
    """PUT 半补丁：仅传 name → 其它字段保持原值。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04", name="original-name")

        new_name = f"renamed-{uuid4().hex[:6]}"
        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"name": new_name},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["name"] == new_name
        assert payload["host"] == "127.0.0.1"  # 未传不变
        assert payload["port"] == 3306
        assert payload["username"] == "probe-user"
        assert payload["options"] == {"probe": True}

        list_response = client.get("/api/datasources", headers=TENANT_A_HEADERS)
        assert list_response.status_code == 200
        listed = next(item for item in list_response.json() if item["id"] == ds_id)
        assert listed["options"] == {"probe": True}


def test_source_datasource_cannot_create_query_session() -> None:
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04", name="raw-input")
        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"options": {"data_role": "source"}},
            headers=TENANT_A_HEADERS,
        )
        assert response.status_code == 200, response.text

        query_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": ds_id, "question": "最近一周营收是多少"},
            headers=ANALYST_TENANT_A_HEADERS,
        )

        assert query_response.status_code == 400, query_response.text
        assert "原始输入源仅用于数据准备" in query_response.json()["detail"]


def test_put_datasource_rejects_unknown_data_role() -> None:
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04", name="invalid-role-probe")

        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"options": {"data_role": "analytic"}},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code == 422, response.text
        persisted = _read_datasource(ds_id)
        assert persisted is not None
        assert persisted.options_json == {"probe": True}


def test_business_user_datasource_list_redacts_connection_metadata() -> None:
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04", name="business-visible-source")
        with SessionLocal() as db:
            model = db.get(DatasourceModel, ds_id)
            assert model is not None
            model.options_json = {"data_role": "source", "sslmode": "require"}
            db.commit()

        response = client.get("/api/datasources", headers=BUSINESS_TENANT_A_HEADERS)

        assert response.status_code == 200, response.text
        payload = next(item for item in response.json() if item["id"] == ds_id)
        assert payload["database_name"] == ":memory:"
        assert payload["host"] is None
        assert payload["port"] is None
        assert payload["username"] is None
        assert payload["options"] == {"data_role": "source"}


def test_put_datasource_password_field_preserves_when_omitted() -> None:
    """PUT 不传 password → encrypted_password 保持不变；传则更新密文。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource(
            "tenant-a-p04", encrypted_password="encrypted-OLDPASS"
        )

        # 1. 不传 password 改 name → encrypted_password 不变
        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"name": f"name-only-{uuid4().hex[:6]}"},
            headers=TENANT_A_HEADERS,
        )
        assert response.status_code == 200, response.text
        ds_after = _read_datasource(ds_id)
        assert ds_after is not None
        assert ds_after.encrypted_password == "encrypted-OLDPASS"

        # 2. 传 password → encrypted_password 必须改变（且新密文不等于明文）
        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"password": "newP@ssw0rd!"},
            headers=TENANT_A_HEADERS,
        )
        assert response.status_code == 200, response.text
        ds_after_pwd = _read_datasource(ds_id)
        assert ds_after_pwd is not None
        assert ds_after_pwd.encrypted_password != "encrypted-OLDPASS"
        assert ds_after_pwd.encrypted_password != "newP@ssw0rd!"  # 已加密


def test_put_datasource_rejects_cross_tenant() -> None:
    """跨租户隔离：tenant-a 不能改 tenant-b 的数据源。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_b_id = _seed_datasource("tenant-b-p04")

        response = client.put(
            f"/api/datasources/{ds_b_id}",
            json={"name": "hijacked"},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code == 403, (
            f"PUT 跨租户必须返回 403，实际 {response.status_code}: {response.text}"
        )
        # 数据未被改
        ds_after = _read_datasource(ds_b_id)
        assert ds_after is not None
        assert ds_after.name != "hijacked"


def test_put_datasource_requires_admin_role() -> None:
    """RBAC：analyst 不应该能改数据源。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04")

        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"name": "analyst-tries"},
            headers=ANALYST_TENANT_A_HEADERS,
        )

        assert response.status_code in (401, 403), (
            f"非 admin 应被拒，实际 {response.status_code}"
        )


def test_put_datasource_rejects_archived() -> None:
    """已归档的数据源不可修改，避免“僵尸数据源”被误唤醒。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04", status=DatasourceStatus.ARCHIVED)

        response = client.put(
            f"/api/datasources/{ds_id}",
            json={"name": "wake-up"},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code in (400, 409, 422), (
            f"ARCHIVED 数据源 PUT 应被拒，实际 {response.status_code}"
        )


def test_delete_datasource_soft_archives_and_hides_from_list() -> None:
    """DELETE 软删 → status=ARCHIVED + GET / 列表不再包含。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04")

        # 列表里能看到
        list_before = client.get("/api/datasources", headers=TENANT_A_HEADERS)
        assert list_before.status_code == 200
        assert ds_id in {row["id"] for row in list_before.json()}

        # DELETE
        response = client.delete(
            f"/api/datasources/{ds_id}", headers=TENANT_A_HEADERS
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == DatasourceStatus.ARCHIVED.value

        # 列表过滤掉 ARCHIVED
        list_after = client.get("/api/datasources", headers=TENANT_A_HEADERS)
        assert list_after.status_code == 200
        assert ds_id not in {row["id"] for row in list_after.json()}, (
            "DELETE 后 ARCHIVED 数据源仍出现在列表中——软删过滤失效"
        )

        # DB 物理记录仍在（软删，可审计）
        ds_after = _read_datasource(ds_id)
        assert ds_after is not None, "软删除应保留物理行用于审计"
        assert ds_after.status == DatasourceStatus.ARCHIVED.value


def test_delete_datasource_rejects_cross_tenant() -> None:
    """跨租户隔离：tenant-a 不能删 tenant-b 的数据源。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_b_id = _seed_datasource("tenant-b-p04")

        response = client.delete(
            f"/api/datasources/{ds_b_id}", headers=TENANT_A_HEADERS
        )

        assert response.status_code == 403, (
            f"DELETE 跨租户必须返回 403，实际 {response.status_code}: {response.text}"
        )
        ds_after = _read_datasource(ds_b_id)
        assert ds_after is not None
        assert ds_after.status != DatasourceStatus.ARCHIVED.value


def test_delete_datasource_is_idempotent() -> None:
    """已 ARCHIVED 的再次 DELETE 不报错（幂等）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id = _seed_datasource("tenant-a-p04")

        first = client.delete(f"/api/datasources/{ds_id}", headers=TENANT_A_HEADERS)
        assert first.status_code == 200

        second = client.delete(f"/api/datasources/{ds_id}", headers=TENANT_A_HEADERS)
        assert second.status_code == 200, (
            f"幂等 DELETE 应当继续返回 200，实际 {second.status_code}: {second.text}"
        )
        assert second.json()["status"] == DatasourceStatus.ARCHIVED.value


def test_datasource_openapi_uses_resource_runs_without_action_aliases() -> None:
    """OpenAPI 只暴露资源化运行入口，不再暴露裸 action path。"""
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/datasources/{datasource_id}/schema-sync-runs" in paths
        assert "/api/datasources/{datasource_id}/sync" not in paths
        assert "/api/datasources/demo-enterprise-bootstrap-runs" in paths
        assert "/api/datasources/bootstrap/demo-enterprise" not in paths
