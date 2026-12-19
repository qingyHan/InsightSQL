"""SQL 角色 scope 修复策略测试。

覆盖业务对象对齐、默认实体修复和 step/derived drift 诊断。"""

from __future__ import annotations

from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.models.schemas import (
    FilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


def _semantic(default_entity_table: str = "staging_ledger") -> SemanticConfig:
    return SemanticConfig(
        default_entity_table=default_entity_table,
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="customer_level",
                display_name="客户等级",
                column="customer_level",
                source_table="customers",
            )
        ],
    )


def test_role_scope_repair_realigns_business_object_and_default_entity() -> None:
    policy = SQLRoleScopeRepairPolicy()
    semantic = _semantic()
    request = StructuredQueryRequest(
        business_object="staging_ledger",
        metrics=["total_revenue"],
        scoped_filters=[
            FilterCondition(dimension_name="customer_level", operator="=", value="会员")
        ],
    )
    draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="drifted",
                target_tables=["finance_ledger"],
            )
        ]
    )

    strategies = policy.repair_role_scope_target_drift(
        request,
        semantic,
        {
            "join_path_candidates": [
                {"path": ["customers", "orders"]},
                {"path": ["customers", "orders", "finance_ledger"]},
            ]
        },
        draft,
    )

    assert request.business_object == "orders"
    assert semantic.default_entity_table == "orders"
    assert strategies == [
        "检测到角色范围下的主对象漂移，将业务主体回正到可解释主对象 orders",
        "同步将默认实体表回正到角色范围内的主对象 orders",
    ]


def test_role_scope_alignment_diagnostics_reports_resolved_step_and_derived_drifts() -> None:
    policy = SQLRoleScopeRepairPolicy()
    semantic = _semantic(default_entity_table="orders")
    request = StructuredQueryRequest(
        business_object="orders",
        metrics=["total_revenue"],
        scoped_filters=[
            FilterCondition(dimension_name="customer_level", operator="=", value="会员")
        ],
    )
    original_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="ok",
                target_tables=["orders"],
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 2",
                rationale="drifted",
                target_tables=["finance_ledger"],
            ),
            SqlDraftStep(
                step_id="rollup",
                sql="",
                rationale="derived",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                },
            ),
        ]
    )
    repaired_draft = original_draft.model_copy(deep=True)
    repaired_draft.steps[1].target_tables = ["orders"]

    diagnostics = policy.build_role_scope_alignment_diagnostics(
        original_request=request,
        repaired_request=request.model_copy(deep=True),
        original_semantic=semantic,
        repaired_semantic=semantic.model_copy(deep=True),
        original_draft=original_draft,
        repaired_draft=repaired_draft,
        grounded_context={"join_path_candidates": [{"path": ["customers", "orders"]}]},
    )

    assert diagnostics is not None
    assert diagnostics["alignment_target"] == "orders"
    assert diagnostics["drift_scopes"] == ["step", "derived"]
    assert diagnostics["repaired_step_ids"] == ["comparison"]
    assert diagnostics["repaired_derived_step_ids"] == ["rollup"]
    assert diagnostics["resolved"] is True
