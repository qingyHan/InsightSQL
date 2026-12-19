"""逻辑计划 guard flag 构建测试。

覆盖权限、扫描量、join path 和 window semantic gap 等规划风险标记。"""

from __future__ import annotations

from app.application.planning.service import PlanningService
from app.domain.planning.logical_plan_guard_flag_builder import (
    LogicalPlanGuardFlagBuilder,
    LogicalPlanGuardFlagDependencies,
)
from app.domain.planning.plan_contract import PlanContractService
from app.models.enums import IntentType
from app.models.schemas import (
    LogicalPlan,
    LogicalPlanNode,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SensitiveFieldDefinition,
    StructuredQueryRequest,
)


def _semantic_config() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales_orders",
                display_name="营收",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="客户等级",
                source_table="dim_customers",
                column="customer_level",
                display_name="客户等级",
            )
        ],
        sensitive_fields=[
            SensitiveFieldDefinition(
                table="dim_customers",
                field="customer_level",
                access="deny",
            )
        ],
    )


def _guard_dependencies(
    *,
    compiler_supported_node_types: set[str] | None = None,
) -> LogicalPlanGuardFlagDependencies:
    return LogicalPlanGuardFlagDependencies(
        compiler_supported_node_types=compiler_supported_node_types or {"aggregate", "window"},
        contract_service=PlanContractService(),
    )


def test_guard_builder_can_use_explicit_dependencies_without_owner() -> None:
    builder = LogicalPlanGuardFlagBuilder(
        dependencies=_guard_dependencies(compiler_supported_node_types={"aggregate"})
    )
    flags = builder.build(
        StructuredQueryRequest(time_range={"start": "2026-03-01", "end": "2026-04-01"}),
        {"required_tables": ["sales_orders"], "join_path_candidates": [{"path": []}]},
        LogicalPlan(
            root_node_id="window_main",
            nodes=[
                LogicalPlanNode(
                    node_id="window_main",
                    node_type="window",
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    assert any(item["code"] == "unsupported_logical_node_type" for item in flags)


def test_guard_builder_flags_denied_sensitive_dimension_access() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    logical_plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="aggregate_main",
        nodes=[
            LogicalPlanNode(
                node_id="aggregate_main",
                node_type="aggregate",
                source_tables=["sales_orders", "dim_customers"],
                metrics=["营收"],
                dimensions=["客户等级"],
                metadata={"step_id": "main"},
            )
        ],
    )

    flags = service.logical_plan_guard_flag_builder.build(
        request,
        {"candidate_tables": [{"name": "sales_orders"}, {"name": "dim_customers"}]},
        logical_plan,
        semantic=_semantic_config(),
    )

    assert any(item["code"] == "denied_sensitive_field_access" for item in flags)


def test_guard_builder_flags_high_scan_and_missing_join_path() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
    )
    logical_plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="join_main",
        nodes=[
            LogicalPlanNode(
                node_id="join_main",
                node_type="join",
                source_tables=["sales_orders", "dim_customers"],
                metadata={"step_id": "main"},
            )
        ],
    )

    flags = service.logical_plan_guard_flag_builder.build(
        request,
        {"required_tables": ["sales_orders", "dim_customers"], "join_path_candidates": []},
        logical_plan,
        semantic=_semantic_config(),
    )
    codes = {item["code"] for item in flags}

    assert "high_scan_without_time_range" in codes
    assert "join_path_missing_for_multitable_plan" in codes
    assert "multi_table_scan_without_focus" in codes


def test_guard_builder_flags_window_semantic_gaps() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
    )
    logical_plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="window_main",
        nodes=[
            LogicalPlanNode(
                node_id="window_main",
                node_type="window",
                dimensions=["客户等级"],
                group_by=["客户等级"],
                partition_by=["区域"],
                metadata={"step_id": "main"},
            )
        ],
    )

    flags = service.logical_plan_guard_flag_builder.build(
        request,
        {"required_tables": ["sales_orders"]},
        logical_plan,
        semantic=_semantic_config(),
    )
    codes = {item["code"] for item in flags}

    assert "window_partition_not_projected" in codes
    assert "window_order_missing" in codes
