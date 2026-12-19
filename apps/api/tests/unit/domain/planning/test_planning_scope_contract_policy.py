"""Planning scope 契约策略测试。

覆盖角色过滤冲突、join path 可达表扩展和 SQL 目标表漂移诊断。"""

from __future__ import annotations

from app.domain.planning.scope_contract_policy import PlanScopeContractPolicy
from app.models.enums import IntentType
from app.models.schemas import (
    FilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        default_entity_table="sales_orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                display_name="总营收",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="region_name",
                source_table="dim_region",
                column="region_name",
                display_name="区域",
            ),
            SemanticDimensionDefinition(
                name="store_name",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
            ),
        ],
    )


def test_scope_policy_detects_conflicting_user_and_role_filters() -> None:
    policy = PlanScopeContractPolicy()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        filters=[FilterCondition(dimension_name="region_name", operator="=", value="华东")],
        scoped_filters=[
            FilterCondition(dimension_name="region_name", operator="IN", value=["华北"])
        ],
    )

    assert policy.conflicting_scope_dimensions(request) == ["region_name"]


def test_scope_policy_expands_reachable_tables_from_join_paths() -> None:
    policy = PlanScopeContractPolicy()
    request = StructuredQueryRequest(
        business_object="sales_orders",
        metrics=["total_revenue"],
        scoped_filters=[FilterCondition(dimension_name="region_name", operator="=", value="华东")],
    )
    semantic = _semantic()
    dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
    join_paths = [{"path": ["dim_region", "dim_store", "sales_orders"]}]

    assert policy.scope_business_object_unreachable(request, join_paths, dimension_map) is False
    assert policy.scope_allowed_primary_tables(
        request,
        semantic,
        join_paths,
        dimension_map,
    ) == ["sales_orders"]


def test_scope_policy_reports_primary_sql_target_table_drift() -> None:
    policy = PlanScopeContractPolicy()
    request = StructuredQueryRequest(
        business_object="sales_orders",
        metrics=["total_revenue"],
        scoped_filters=[FilterCondition(dimension_name="region_name", operator="=", value="华东")],
    )
    semantic = _semantic()
    dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="drifted",
                target_tables=["inventory"],
            )
        ]
    )

    drift = policy.scope_primary_sql_target_table_drift(
        request,
        semantic,
        sql_draft,
        [{"path": ["dim_region", "sales_orders"]}],
        dimension_map,
    )

    assert drift == {"table": "inventory", "expected_tables": ["sales_orders"]}


def test_scope_policy_detects_derived_source_step_drift() -> None:
    policy = PlanScopeContractPolicy()
    request = StructuredQueryRequest(
        business_object="sales_orders",
        metrics=["total_revenue"],
        scoped_filters=[FilterCondition(dimension_name="region_name", operator="=", value="华东")],
    )
    semantic = _semantic()
    dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="ok",
                target_tables=["inventory"],
            ),
            SqlDraftStep(
                step_id="share",
                sql="",
                rationale="derived",
                execution_mode="derived",
                derived_spec={"operation": "share_of_total", "source_step_id": "main"},
            ),
        ]
    )

    assert policy.scope_derived_source_step_drifts(
        request,
        semantic,
        sql_draft,
        join_path_candidates=[{"path": ["dim_region", "sales_orders"]}],
        dimension_map=dimension_map,
    ) == [{"step_id": "share", "source_step_ids": "main"}]
