"""Demo enterprise schema 测试。

覆盖 analytics views 暴露和 demo schema 结构契约。"""

from __future__ import annotations

from evaluation.datasets.enterprise_demo_environment import ensure_demo_enterprise_sqlite

from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.db import DatasourceModel


def test_demo_enterprise_schema_includes_analytics_views() -> None:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)
    datasource = DatasourceModel(
        name="demo-enterprise-probe",
        db_type="sqlite",
        database_name=str(sqlite_path),
    )

    snapshot = ExternalDatabaseService().inspect_schema(datasource)
    table_map = {item["name"]: item for item in snapshot["tables"]}

    assert "vw_sales_order_item_enriched" in table_map
    assert table_map["vw_sales_order_item_enriched"]["object_type"] == "view"
    assert any(column["name"] == "region_name" for column in table_map["vw_sales_order_item_enriched"]["columns"])
