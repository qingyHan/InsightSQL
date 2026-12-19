"""SQL IR preview 服务测试。

覆盖单表请求可预览构建和跨表 metric 请求跳过规则。"""

from __future__ import annotations

from app.domain.sql.ir_preview_service import SQLIRPreviewService
from app.models.enums import IntentType
from app.models.schemas import (
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
)


def _semantic_config() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="库存量",
                expression="SUM(stock_qty)",
                source_table="inventory_snapshots",
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
            )
        ],
    )


def test_sql_ir_preview_service_builds_available_preview_for_single_table_request() -> None:
    preview = SQLIRPreviewService().build_preview(
        StructuredQueryRequest(
            intent_type=IntentType.OVERVIEW,
            source_question="上个月各门店营收是多少？",
            metrics=["营收"],
            dimensions=["门店"],
            time_range={"start": "2026-03-01", "end": "2026-04-01"},
        ),
        _semantic_config(),
        row_limit=50,
    )

    assert preview["status"] == "available"
    assert preview["mode"] == "single_table_aggregate_preview"
    assert preview["bind_params"] == {
        "time_start": "2026-03-01",
        "time_end": "2026-04-01",
    }
    assert 'SUM(order_amount) AS "营收"' in preview["sql"]
    assert "ORDER BY 营收 DESC" in preview["sql"]


def test_sql_ir_preview_service_skips_cross_table_metric_request() -> None:
    preview = SQLIRPreviewService().build_preview(
        StructuredQueryRequest(
            intent_type=IntentType.OVERVIEW,
            source_question="各门店营收和库存量是多少？",
            metrics=["营收", "库存量"],
            dimensions=["门店"],
        ),
        _semantic_config(),
        row_limit=50,
    )

    assert preview["status"] == "skipped"
    assert preview["mode"] == "single_table_aggregate_preview"
    assert "primary metric source table sales_orders" in preview["reason"]


def test_sql_ir_preview_service_skips_period_comparison_metric_filter() -> None:
    preview = SQLIRPreviewService().build_preview(
        StructuredQueryRequest(
            intent_type=IntentType.ANOMALY,
            source_question="上个月哪个门店营收下滑最明显？",
            metrics=["营收"],
            dimensions=["门店"],
            time_range={"start": "2026-03-01", "end": "2026-04-01"},
            metric_filters=[
                {"metric_name": "营收", "operator": "<", "value": "previous_period"}
            ],
        ),
        _semantic_config(),
        row_limit=50,
    )

    assert preview["status"] == "skipped"
    assert preview["mode"] == "single_table_aggregate_preview"
    assert preview["reason"] == "period_comparison_preview_not_supported"
