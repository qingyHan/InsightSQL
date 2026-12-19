"""DiagBench 语义白名单范围：为调查查询工具提供 enriched 视图的字段级安全边界。

调查智能体只允许访问这里声明的视图与字段；SQLSafetyService 依据该配置执行
字段级白名单校验。范围保持最小：仅覆盖三个诊断 playbook 所需的视图列。
"""

from __future__ import annotations

from app.models.semantic_schemas import (
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
)

_SALES_VIEW = "vw_sales_order_item_enriched"
_REFUND_VIEW = "vw_refund_enriched"
_INVENTORY_VIEW = "vw_inventory_snapshot_enriched"


def build_diagbench_semantic_scope() -> SemanticConfig:
    dimensions = [
        SemanticDimensionDefinition(name="order_date", source_table=_SALES_VIEW, column="order_date"),
        SemanticDimensionDefinition(
            name="category_level_1", source_table=_SALES_VIEW, column="category_level_1"
        ),
        SemanticDimensionDefinition(
            name="category_level_2", source_table=_SALES_VIEW, column="category_level_2"
        ),
        SemanticDimensionDefinition(name="region_name", source_table=_SALES_VIEW, column="region_name"),
        SemanticDimensionDefinition(
            name="channel_name", source_table=_REFUND_VIEW, column="channel_name"
        ),
        SemanticDimensionDefinition(name="refund_date", source_table=_REFUND_VIEW, column="refund_date"),
        SemanticDimensionDefinition(
            name="snapshot_date", source_table=_INVENTORY_VIEW, column="snapshot_date"
        ),
    ]
    metrics = [
        SemanticMetricDefinition(
            name="net_sales",
            expression="SUM(item_net_sales_amount)",
            source_table=_SALES_VIEW,
            default_time_column="order_date",
        ),
        SemanticMetricDefinition(
            name="gross_profit",
            expression="SUM(gross_profit_amount)",
            source_table=_SALES_VIEW,
            default_time_column="order_date",
        ),
        SemanticMetricDefinition(
            name="purchase_cost",
            expression="SUM(purchase_cost_amount)",
            source_table=_SALES_VIEW,
            default_time_column="order_date",
        ),
        SemanticMetricDefinition(
            name="total_qty",
            expression="SUM(qty)",
            source_table=_SALES_VIEW,
            default_time_column="order_date",
        ),
        SemanticMetricDefinition(
            name="refund_amount",
            expression="SUM(refund_amount)",
            source_table=_REFUND_VIEW,
            default_time_column="refund_date",
        ),
        SemanticMetricDefinition(
            name="on_hand_total",
            expression="SUM(on_hand_qty)",
            source_table=_INVENTORY_VIEW,
            default_time_column="snapshot_date",
        ),
        SemanticMetricDefinition(
            name="stock_age_total",
            expression="SUM(stock_age_days)",
            source_table=_INVENTORY_VIEW,
            default_time_column="snapshot_date",
        ),
        SemanticMetricDefinition(
            name="snapshot_count",
            expression="COUNT(snapshot_id)",
            source_table=_INVENTORY_VIEW,
            default_time_column="snapshot_date",
        ),
    ]
    return SemanticConfig(metrics=metrics, dimensions=dimensions)
