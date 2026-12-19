"""结果数据集领域服务测试。

覆盖跨指标派生列、comparison 结构信号和结果数据集摘要构建。"""

from app.core.request_context import RequestContext
from app.domain.result.result_service import ResultService
from app.models.enums import IntentType, UserRole
from app.models.schemas import (
    ExecutionDataset,
    ExecutionResult,
    QueryPlan,
    SemanticConfig,
    StructuredQueryRequest,
)


def build_semantic() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            {
                "name": "营收",
                "expression": "SUM(order_amount)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            },
            {
                "name": "毛利",
                "expression": "SUM(gross_profit)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            },
            {
                "name": "订单数",
                "expression": "COUNT(order_id)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            },
            {
                "name": "毛利率",
                "expression": "SUM(gross_profit) / NULLIF(SUM(order_amount), 0)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            },
            {
                "name": "客单价",
                "expression": "SUM(order_amount) / NULLIF(COUNT(order_id), 0)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            },
        ]
    )


def test_result_service_auto_derives_cross_metric_columns() -> None:
    service = ResultService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店经营概览",
                columns=["门店", "营收", "毛利", "订单数"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "订单数": 112},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "订单数": 105},
                ],
                row_count=2,
            )
        ],
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    enriched = service.enrich(
        result,
        QueryPlan(strategy="single_sql"),
        request,
        build_semantic(),
        RequestContext(user_id="tester", user_role=UserRole.ADMIN),
    )

    dataset = enriched.datasets[0]
    assert dataset.columns == ["门店", "营收", "毛利", "订单数", "毛利率", "客单价"]
    assert dataset.rows[0]["毛利率"] == 0.2633
    assert dataset.rows[0]["客单价"] == 284.8214
    assert enriched.derived_metrics["auto_derived_columns"]["main"] == ["毛利率", "客单价"]
    assert enriched.derived_metrics["auto_derived_averages"]["毛利率"] > 0
    assert any("自动补充关联指标" in warning for warning in enriched.warnings)


def test_result_service_builds_structural_signals_for_comparison_dataset() -> None:
    service = ResultService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="当前门店经营概览",
                columns=["门店", "营收", "毛利", "订单数"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "订单数": 4},
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "订单数": 3},
                ],
                row_count=2,
            ),
            ExecutionDataset(
                step_id="comparison",
                title="对比基线",
                columns=["门店", "营收", "毛利", "订单数"],
                rows=[
                    {"门店": "朝阳店", "营收": 20800.0, "毛利": 6000.0, "订单数": 2},
                    {"门店": "海淀店", "营收": 24100.0, "毛利": 6800.0, "订单数": 2},
                ],
                row_count=2,
            ),
        ],
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="previous_period",
    )

    enriched = service.enrich(
        result,
        QueryPlan(strategy="multi_step"),
        request,
        build_semantic(),
        RequestContext(user_id="tester", user_role=UserRole.ADMIN),
    )

    structural_signals = enriched.derived_metrics["structural_signals"]
    signal_types = {signal["signal_type"] for signal in structural_signals}
    assert "增收不增利" in signal_types
    assert "订单涨但客单价跌" in signal_types
    assert "利润增速跑输营收" in signal_types
    assert enriched.derived_metrics["structural_signal_summary"]["增收不增利"] >= 1
