"""租户隔离端点回归测试。

覆盖 access-control、delivery-center 和 datasource 列表在多租户场景下的跨租户泄漏风险。
这些用例作为永久回归守卫，确保端点必须显式携带 RequestContext。
不覆盖 application service 的租户过滤策略。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from app.models.db import AuditLogModel, DatasourceModel
from app.models.enums import DatasourceStatus
from tests.utils.client import TestClient

TENANT_A_HEADERS = {
    "X-User-Id": "admin-tenant-a",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-a",
}
TENANT_B_HEADERS = {
    "X-User-Id": "admin-tenant-b",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-b",
}


def _seed_two_tenant_datasources() -> tuple[str, str]:
    """为两个租户各插入一个 ACTIVE 数据源，并返回它们的 id。"""
    suffix = uuid4().hex[:8]
    with SessionLocal() as db:
        ds_a = DatasourceModel(
            tenant_id="tenant-a",
            name=f"tenant-a-leak-probe-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        ds_b = DatasourceModel(
            tenant_id="tenant-b",
            name=f"tenant-b-leak-probe-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        db.add_all([ds_a, ds_b])
        db.flush()
        audit_a = AuditLogModel(
            tenant_id="tenant-a",
            datasource_id=ds_a.id,
            actor_user_id="admin-tenant-a",
            actor_role="admin",
            action="datasource.created",
            entity_type="datasource",
            entity_id=ds_a.id,
            detail_json={"probe": "tenant-a"},
        )
        audit_b = AuditLogModel(
            tenant_id="tenant-b",
            datasource_id=ds_b.id,
            actor_user_id="admin-tenant-b",
            actor_role="admin",
            action="datasource.created",
            entity_type="datasource",
            entity_id=ds_b.id,
            detail_json={"probe": "tenant-b"},
        )
        db.add_all([audit_a, audit_b])
        db.commit()
        return ds_a.id, ds_b.id


def test_access_control_summary_does_not_leak_other_tenants_datasources() -> None:
    """验证租户 A 读取 access-control summary 时不能看到租户 B 数据源。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_a_id, ds_b_id = _seed_two_tenant_datasources()

        # 直接从 DB 计算每个租户的真实数量，避免测试顺序和持久 DB 干扰。
        with SessionLocal() as db:
            tenant_a_count = (
                db.query(DatasourceModel)
                .filter(DatasourceModel.tenant_id == "tenant-a")
                .count()
            )
            tenant_b_count = (
                db.query(DatasourceModel)
                .filter(DatasourceModel.tenant_id == "tenant-b")
                .count()
            )
        assert tenant_a_count >= 1
        assert tenant_b_count >= 1

        response = client.get("/api/access-control/summary", headers=TENANT_A_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["current_actor"]["user_role"] == "admin"
        visible_ids = {item["datasource_id"] for item in payload["datasource_policies"]}
        assert ds_a_id in visible_ids, "tenant A should see its own datasource"
        assert ds_b_id not in visible_ids, (
            "cross-tenant leak: tenant A unexpectedly sees tenant B datasource via "
            "_build_access_control_summary (datasource_policies)"
        )

        assert payload["overview"]["datasource_count"] == tenant_a_count, (
            f"cross-tenant leak: overview.datasource_count is {payload['overview']['datasource_count']}, "
            f"expected {tenant_a_count} (tenant A only). "
            f"Tenant B contributes {tenant_b_count} extra rows that must not leak."
        )


def test_delivery_center_summary_does_not_leak_other_tenants_datasources() -> None:
    """验证租户 A 读取 delivery summary 时只聚合本租户数据源。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _seed_two_tenant_datasources()

        # 直接从 DB 计算每个租户的真实 ACTIVE 数量。
        with SessionLocal() as db:
            tenant_a_active = (
                db.query(DatasourceModel)
                .filter(DatasourceModel.tenant_id == "tenant-a")
                .filter(DatasourceModel.status == DatasourceStatus.ACTIVE.value)
                .count()
            )
            tenant_b_active = (
                db.query(DatasourceModel)
                .filter(DatasourceModel.tenant_id == "tenant-b")
                .filter(DatasourceModel.status == DatasourceStatus.ACTIVE.value)
                .count()
            )
        assert tenant_a_active >= 1
        assert tenant_b_active >= 1

        response = client.get("/api/delivery-center/summary", headers=TENANT_A_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        # active_datasource_count 来自 security_baseline_service.build()，
        # 输入数据源由 _build_delivery_summary 的 ORM 查询提供。
        active_count = (
            payload.get("security_baseline", {}).get("summary", {}).get("active_datasource_count")
        )
        assert active_count is not None, (
            "security_baseline.summary.active_datasource_count missing in delivery summary payload"
        )
        assert active_count == tenant_a_active, (
            f"cross-tenant leak: delivery summary's active_datasource_count is {active_count}, "
            f"expected {tenant_a_active} (tenant A only). "
            f"Tenant B contributes {tenant_b_active} extra rows that must not leak."
        )
