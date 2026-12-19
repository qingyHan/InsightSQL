"""query-sessions 域 DELETE 端点回归测试。

验证用户能软删除查询会话（GDPR 数据留存最小化），同时验证跨租户与角色隔离：
business_user 仅能删自己的会话，admin / analyst 可删本租户所有会话。

测试覆盖：
- DELETE 软删：状态置 ARCHIVED + 列表过滤掉 + 物理记录保留可审计。
- DELETE 跨租户拒绝：tenant-a 不能删 tenant-b 的会话 → 403。
- DELETE business_user 隔离：业务用户不能删别人的会话 → 403。
- DELETE business_user 可删自己的：业务用户能删自己创建的会话 → 200。
- DELETE 幂等：连续 DELETE 不报错。
- DELETE 后包含 ARCHIVED 列表查询能看到（include_archived=true）。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.core.system_schema import ensure_system_schema_integrity
from app.main import app
from app.models.db import DatasourceModel, QuerySessionModel
from app.models.enums import DatasourceStatus, QuerySessionStatus
from tests.utils.client import TestClient

TENANT_A_ADMIN = {
    "X-User-Id": "admin-tenant-a-qs",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-a-qs",
}
TENANT_B_ADMIN = {
    "X-User-Id": "admin-tenant-b-qs",
    "X-User-Role": "admin",
    "X-Tenant-Id": "tenant-b-qs",
}
BUSINESS_USER_A_HEADERS = {
    "X-User-Id": "biz-user-a-qs",
    "X-User-Role": "business_user",
    "X-Tenant-Id": "tenant-a-qs",
}
BUSINESS_USER_B_OTHER_HEADERS = {
    "X-User-Id": "biz-user-other-qs",
    "X-User-Role": "business_user",
    "X-Tenant-Id": "tenant-a-qs",
}


def _seed_session(
    tenant_id: str,
    *,
    user_id: str = "session-owner",
    user_role: str = "analyst",
    status: QuerySessionStatus = QuerySessionStatus.COMPLETED,
) -> tuple[str, str]:
    """直接 ORM 插入 datasource + query session。

    Returns (datasource_id, session_id).
    """
    suffix = uuid4().hex[:8]
    with SessionLocal() as db:
        ds = DatasourceModel(
            tenant_id=tenant_id,
            name=f"{tenant_id}-qs-probe-{suffix}",
            db_type="sqlite",
            database_name=":memory:",
            status=DatasourceStatus.ACTIVE.value,
            options_json={},
        )
        db.add(ds)
        db.flush()
        session = QuerySessionModel(
            tenant_id=tenant_id,
            datasource_id=ds.id,
            user_id=user_id,
            user_role=user_role,
            raw_question=f"probe question {suffix}",
            status=status.value,
        )
        db.add(session)
        db.commit()
        db.refresh(session)
        return ds.id, session.id


def _read_session(session_id: str) -> QuerySessionModel | None:
    with SessionLocal() as db:
        return db.get(QuerySessionModel, session_id)


def test_delete_query_session_soft_archives_and_hides_from_list() -> None:
    """DELETE 软删 → status=ARCHIVED + 列表过滤掉，物理记录保留。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, session_id = _seed_session("tenant-a-qs")

        # 列表前能看到
        list_before = client.get("/api/query-sessions", headers=TENANT_A_ADMIN)
        assert list_before.status_code == 200
        assert session_id in {row["id"] for row in list_before.json()}

        # DELETE
        response = client.delete(
            f"/api/query-sessions/{session_id}", headers=TENANT_A_ADMIN
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == QuerySessionStatus.ARCHIVED.value

        # 列表后不再返回
        list_after = client.get("/api/query-sessions", headers=TENANT_A_ADMIN)
        assert list_after.status_code == 200
        assert session_id not in {row["id"] for row in list_after.json()}, (
            "DELETE 后 ARCHIVED 会话仍出现在列表中——软删过滤失效"
        )

        # 物理记录仍在
        sess = _read_session(session_id)
        assert sess is not None, "软删除应保留物理行用于审计 / GDPR 数据访问"
        assert sess.status == QuerySessionStatus.ARCHIVED.value


def test_delete_query_session_rejects_cross_tenant() -> None:
    """tenant-a 不能删 tenant-b 的查询会话。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, session_b_id = _seed_session("tenant-b-qs")

        response = client.delete(
            f"/api/query-sessions/{session_b_id}", headers=TENANT_A_ADMIN
        )

        assert response.status_code == 403
        sess = _read_session(session_b_id)
        assert sess is not None
        assert sess.status != QuerySessionStatus.ARCHIVED.value


def test_delete_query_session_business_user_cannot_delete_others() -> None:
    """business_user 不能删别人的会话（即使在同一 tenant）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        # session 由 biz-user-a 创建
        _, session_id = _seed_session(
            "tenant-a-qs", user_id="biz-user-a-qs", user_role="business_user"
        )

        # biz-user-other 试图删
        response = client.delete(
            f"/api/query-sessions/{session_id}",
            headers=BUSINESS_USER_B_OTHER_HEADERS,
        )

        assert response.status_code == 403, (
            f"business_user 不应能删别人的会话，实际 {response.status_code}"
        )
        sess = _read_session(session_id)
        assert sess is not None
        assert sess.status != QuerySessionStatus.ARCHIVED.value


def test_delete_query_session_business_user_can_delete_own() -> None:
    """business_user 可以删自己创建的会话（GDPR：用户对自己数据的控制）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, session_id = _seed_session(
            "tenant-a-qs", user_id="biz-user-a-qs", user_role="business_user"
        )

        response = client.delete(
            f"/api/query-sessions/{session_id}",
            headers=BUSINESS_USER_A_HEADERS,
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == QuerySessionStatus.ARCHIVED.value


def test_delete_query_session_is_idempotent() -> None:
    """已 ARCHIVED 的再次 DELETE 不报错（幂等）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, session_id = _seed_session("tenant-a-qs")

        first = client.delete(
            f"/api/query-sessions/{session_id}", headers=TENANT_A_ADMIN
        )
        assert first.status_code == 200

        second = client.delete(
            f"/api/query-sessions/{session_id}", headers=TENANT_A_ADMIN
        )
        assert second.status_code == 200, (
            f"重复 DELETE 应幂等返回 200，实际 {second.status_code}: {second.text}"
        )
        assert second.json()["status"] == QuerySessionStatus.ARCHIVED.value


def test_list_query_sessions_include_archived_returns_soft_deleted() -> None:
    """include_archived=true 时列表能看到软删会话（管理面板回收站用例）。"""
    with TestClient(app) as client:
        ensure_system_schema_integrity(force_create=True)
        _, session_id = _seed_session("tenant-a-qs")

        # 软删
        client.delete(f"/api/query-sessions/{session_id}", headers=TENANT_A_ADMIN)

        # include_archived=false（默认）：看不到
        list_default = client.get("/api/query-sessions", headers=TENANT_A_ADMIN)
        assert session_id not in {row["id"] for row in list_default.json()}

        # include_archived=true：能看到
        list_with_archived = client.get(
            "/api/query-sessions?include_archived=true", headers=TENANT_A_ADMIN
        )
        assert list_with_archived.status_code == 200
        assert session_id in {row["id"] for row in list_with_archived.json()}, (
            "include_archived=true 时回收站会话应出现在列表中"
        )
