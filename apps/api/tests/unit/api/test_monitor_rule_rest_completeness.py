"""monitor-rules 域 PUT/DELETE 端点回归测试。

验证用户能修改监控规则阈值、停用 / 软删过期规则，同时验证跨租户与 RBAC 隔离。

测试覆盖：
- PUT 半补丁：仅传 threshold_ratio → 仅 threshold_ratio 变。
- PUT 改 status=PAUSED → 暂停巡检；改 status=ARCHIVED 拒绝（应走 DELETE）。
- PUT 跨租户拒绝：tenant-a 改 tenant-b 规则 → 403。
- PUT 非 ADMIN 拒绝：analyst 不可改规则。
- PUT ARCHIVED 拒绝：已归档规则不可修改。
- DELETE 软删：状态置 ARCHIVED + list 过滤掉 + 物理记录保留可审计。
- DELETE 跨租户拒绝。
- DELETE 幂等：连续 DELETE 不报错。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from app.models.db import DatasourceModel, MonitorRuleModel, SemanticModel
from app.models.enums import DatasourceStatus, MonitorRuleStatus
from tests.utils.client import TestClient

TENANT_A_HEADERS = {
    "X-User-Id": "admin-tenant-a-mr",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-a-mr",
}
TENANT_B_HEADERS = {
    "X-User-Id": "admin-tenant-b-mr",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-b-mr",
}
ANALYST_TENANT_A_HEADERS = {
    "X-User-Id": "analyst-tenant-a-mr",
    "X-User-Role": "analyst",
    "X-Tenant-Id": "tenant-a-mr",
}


def _seed_datasource_and_rule(
    tenant_id: str,
    *,
    status: MonitorRuleStatus = MonitorRuleStatus.ACTIVE,
    threshold_ratio: float = 0.15,
) -> tuple[str, str]:
    """直接 ORM 插入数据源 + 监控规则；绕过 create() 的 SQL 校验路径。

    Returns (datasource_id, rule_id).
    """
    suffix = uuid4().hex[:8]
    with SessionLocal() as db:
        ds = DatasourceModel(
            tenant_id=tenant_id,
            name=f"{tenant_id}-mr-probe-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        db.add(ds)
        db.flush()
        db.add(
            SemanticModel(
                tenant_id=tenant_id,
                datasource_id=ds.id,
                config_json={
                    "metrics": [
                        {
                            "name": "revenue",
                            "expression": "SUM(amount)",
                            "source_table": "sales_orders",
                        }
                    ],
                    "dimensions": [
                        {
                            "name": "store_id",
                            "source_table": "sales_orders",
                            "column": "store_id",
                        }
                    ],
                },
            )
        )
        rule = MonitorRuleModel(
            tenant_id=tenant_id,
            datasource_id=ds.id,
            name=f"probe-rule-{suffix}",
            metric_name="revenue",
            dimension_name="store_id",
            comparison_basis="period_over_period",
            period_days=30,
            threshold_ratio=threshold_ratio,
            top_n=5,
            schedule_minutes=60,
            dedup_window_minutes=180,
            min_consecutive_runs=1,
            forecast_window_count=3,
            status=status.value,
            config_json={},
        )
        db.add(rule)
        db.commit()
        db.refresh(rule)
        return ds.id, rule.id


def _read_rule(rule_id: str) -> MonitorRuleModel | None:
    with SessionLocal() as db:
        return db.get(MonitorRuleModel, rule_id)


def test_put_monitor_rule_partial_update_only_changes_provided_fields() -> None:
    """PUT 半补丁：仅传 threshold_ratio → 其它字段保持原值。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule("tenant-a-mr", threshold_ratio=0.10)

        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"threshold_ratio": 0.25},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["threshold_ratio"] == 0.25
        # 未传字段保持原值
        assert payload["metric_name"] == "revenue"
        assert payload["period_days"] == 30
        assert payload["top_n"] == 5


def test_put_monitor_rule_can_pause_via_status() -> None:
    """PUT status=PAUSED 让规则暂停（保留可恢复，不进 ARCHIVED）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule("tenant-a-mr")

        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"status": "paused"},
            headers=TENANT_A_HEADERS,
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == MonitorRuleStatus.PAUSED.value

        # 还能恢复 ACTIVE
        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"status": "active"},
            headers=TENANT_A_HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["status"] == MonitorRuleStatus.ACTIVE.value


def test_put_monitor_rule_rejects_status_archived() -> None:
    """PUT status=ARCHIVED 应被拒绝（避免双删除路径；用 DELETE 端点归档）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule("tenant-a-mr")

        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"status": "archived"},
            headers=TENANT_A_HEADERS,
        )
        # PUT status=ARCHIVED 必须报 400/409，不能成功
        assert response.status_code in (400, 409, 422), (
            f"PUT status=ARCHIVED 应被拒，实际 {response.status_code}: {response.text}"
        )
        # 数据未变
        rule = _read_rule(rule_id)
        assert rule is not None
        assert rule.status == MonitorRuleStatus.ACTIVE.value


def test_put_monitor_rule_rejects_cross_tenant() -> None:
    """跨租户隔离：tenant-a 不能改 tenant-b 的规则。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_b_id = _seed_datasource_and_rule("tenant-b-mr")

        response = client.put(
            f"/api/monitor-rules/{rule_b_id}",
            json={"threshold_ratio": 0.99},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code == 403
        rule = _read_rule(rule_b_id)
        assert rule is not None
        assert rule.threshold_ratio != 0.99


def test_put_monitor_rule_requires_admin_role() -> None:
    """analyst 不可改监控规则。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule("tenant-a-mr")

        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"threshold_ratio": 0.5},
            headers=ANALYST_TENANT_A_HEADERS,
        )

        assert response.status_code in (401, 403), (
            f"非 admin 应被拒，实际 {response.status_code}"
        )


def test_put_monitor_rule_rejects_archived() -> None:
    """已归档的规则不可修改。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule(
            "tenant-a-mr", status=MonitorRuleStatus.ARCHIVED
        )

        response = client.put(
            f"/api/monitor-rules/{rule_id}",
            json={"name": "wake-up"},
            headers=TENANT_A_HEADERS,
        )

        assert response.status_code in (400, 409, 422), (
            f"ARCHIVED 规则 PUT 应被拒，实际 {response.status_code}"
        )


def test_delete_monitor_rule_soft_archives_and_hides_from_list() -> None:
    """DELETE 软删 → status=ARCHIVED + 列表不再返回。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        ds_id, rule_id = _seed_datasource_and_rule("tenant-a-mr")

        # 列表能看到
        list_before = client.get(
            f"/api/monitor-rules?datasource_id={ds_id}", headers=TENANT_A_HEADERS
        )
        assert list_before.status_code == 200
        assert rule_id in {row["id"] for row in list_before.json()}

        # DELETE
        response = client.delete(
            f"/api/monitor-rules/{rule_id}", headers=TENANT_A_HEADERS
        )
        assert response.status_code == 200
        assert response.json()["status"] == MonitorRuleStatus.ARCHIVED.value

        # 列表过滤
        list_after = client.get(
            f"/api/monitor-rules?datasource_id={ds_id}", headers=TENANT_A_HEADERS
        )
        assert list_after.status_code == 200
        assert rule_id not in {row["id"] for row in list_after.json()}, (
            "DELETE 后 ARCHIVED 规则不应在 list 中出现"
        )

        # 物理记录保留
        rule = _read_rule(rule_id)
        assert rule is not None
        assert rule.status == MonitorRuleStatus.ARCHIVED.value


def test_delete_monitor_rule_rejects_cross_tenant() -> None:
    """tenant-a 不能删 tenant-b 的规则。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_b_id = _seed_datasource_and_rule("tenant-b-mr")

        response = client.delete(
            f"/api/monitor-rules/{rule_b_id}", headers=TENANT_A_HEADERS
        )

        assert response.status_code == 403
        rule = _read_rule(rule_b_id)
        assert rule is not None
        assert rule.status != MonitorRuleStatus.ARCHIVED.value


def test_delete_monitor_rule_is_idempotent() -> None:
    """已 ARCHIVED 的再次 DELETE 不报错（幂等）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, rule_id = _seed_datasource_and_rule("tenant-a-mr")

        first = client.delete(
            f"/api/monitor-rules/{rule_id}", headers=TENANT_A_HEADERS
        )
        assert first.status_code == 200

        second = client.delete(
            f"/api/monitor-rules/{rule_id}", headers=TENANT_A_HEADERS
        )
        assert second.status_code == 200
        assert second.json()["status"] == MonitorRuleStatus.ARCHIVED.value
