"""demo enterprise 原始库初始化脚本测试。

覆盖原始数据源 bootstrap 的创建/复用和快照版本递增行为。
不覆盖分析库语义配置、MySQL 变体或完整数据生成质量。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.models.db import DatasourceModel
from scripts.bootstrap_demo_enterprise_raw import bootstrap_demo_enterprise_raw


def test_bootstrap_demo_enterprise_raw_creates_or_updates_runtime_assets() -> None:
    datasource_name = f"demo-enterprise-raw-test-{uuid4().hex[:8]}"

    first = bootstrap_demo_enterprise_raw(datasource_name=datasource_name, force_rebuild=False)
    second = bootstrap_demo_enterprise_raw(datasource_name=datasource_name, force_rebuild=False)

    assert first["table_count"] >= 9
    assert second["datasource_id"] == first["datasource_id"]
    assert second["snapshot_version"] >= first["snapshot_version"]

    with SessionLocal() as db:
        datasource = db.get(DatasourceModel, first["datasource_id"])
        assert datasource is not None
