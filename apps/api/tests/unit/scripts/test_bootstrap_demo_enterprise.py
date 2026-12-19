"""demo enterprise 分析库初始化脚本测试。

覆盖初始化脚本创建或复用数据源、语义模型和快照版本的幂等行为。
不覆盖原始库初始化、完整数据质量校验或 API bootstrap 入口。
"""

from __future__ import annotations

from uuid import uuid4

from app.core.database import SessionLocal
from app.models.db import DatasourceModel, SemanticModel
from scripts.bootstrap_demo_enterprise import bootstrap_demo_enterprise


def test_bootstrap_demo_enterprise_creates_or_updates_runtime_assets() -> None:
    datasource_name = f"demo-enterprise-test-{uuid4().hex[:8]}"

    first = bootstrap_demo_enterprise(datasource_name=datasource_name, force_rebuild=False)
    second = bootstrap_demo_enterprise(datasource_name=datasource_name, force_rebuild=False)

    assert first["table_count"] >= 10
    assert first["metric_count"] >= 5
    assert second["datasource_id"] == first["datasource_id"]
    assert second["snapshot_version"] >= first["snapshot_version"]

    with SessionLocal() as db:
        datasource = db.get(DatasourceModel, first["datasource_id"])
        semantic = db.query(SemanticModel).filter_by(datasource_id=first["datasource_id"]).first()
        assert datasource is not None
        assert semantic is not None
