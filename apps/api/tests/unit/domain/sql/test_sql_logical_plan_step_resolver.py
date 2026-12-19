"""SQL logical plan step 解析测试。

覆盖 step chain context 合并和 compiler status 标记规则。"""

from __future__ import annotations

from app.domain.sql.logical_plan_step_resolver import SQLLogicalPlanStepResolver
from app.models.schemas import LogicalPlan, LogicalPlanNode, PlanStep, QueryPlan


def test_logical_plan_step_resolver_merges_step_chain_context() -> None:
    resolver = SQLLogicalPlanStepResolver()
    logical_plan = LogicalPlan(
        root_node_id="sort_breakdown",
        nodes=[
            LogicalPlanNode(
                node_id="main_result",
                node_type="aggregate",
                metadata={"step_id": "main"},
            ),
            LogicalPlanNode(
                node_id="cte_breakdown",
                node_type="cte",
                inputs=["main_result"],
                metadata={"step_id": "breakdown", "cte_name": "__breakdown_base"},
            ),
            LogicalPlanNode(
                node_id="aggregate_breakdown",
                node_type="aggregate",
                inputs=["cte_breakdown", "main_result"],
                source_tables=["sales_orders"],
                metrics=["营收"],
                dimensions=["门店"],
                group_by=["门店"],
                time_range={"start": "2026-01-01", "end": "2026-02-01"},
                metadata={"step_id": "breakdown"},
            ),
            LogicalPlanNode(
                node_id="sort_breakdown",
                node_type="sort",
                inputs=["aggregate_breakdown"],
                order_by=[{"field": "营收", "direction": "DESC"}],
                metadata={"step_id": "breakdown"},
            ),
        ],
    )

    resolved = resolver.node_for_step(logical_plan, "breakdown")

    assert resolved is not None
    assert resolved.node_id == "sort_breakdown"
    assert resolved.source_tables == ["sales_orders"]
    assert resolved.metrics == ["营收"]
    assert resolved.group_by == ["门店"]
    assert resolved.time_range == {"start": "2026-01-01", "end": "2026-02-01"}
    assert resolved.metadata["_wrapper_nodes"] == [
        {
            "node_id": "cte_breakdown",
            "node_type": "cte",
            "metadata": {"step_id": "breakdown", "cte_name": "__breakdown_base"},
        }
    ]
    assert resolved.metadata["_post_nodes"][0]["node_id"] == "sort_breakdown"
    assert resolved.metadata["_step_node_chain"] == [
        {"node_id": "cte_breakdown", "node_type": "cte"},
        {"node_id": "aggregate_breakdown", "node_type": "aggregate"},
        {"node_id": "sort_breakdown", "node_type": "sort"},
    ]
    assert resolved.metadata["_cross_step_input_nodes"] == [
        {
            "node_id": "main_result",
            "node_type": "aggregate",
            "source_step_id": "main",
        }
    ]


def test_logical_plan_step_resolver_marks_compiler_status() -> None:
    resolver = SQLLogicalPlanStepResolver()
    logical_plan = LogicalPlan(
        root_node_id="main",
        nodes=[
            LogicalPlanNode(
                node_id="main",
                node_type="scan",
                metadata={"step_id": "main"},
            )
        ],
    )
    plan = QueryPlan(
        steps=[PlanStep(step_id="main", name="主查询", goal="查询", step_type="query")],
        logical_plan=logical_plan,
    )

    resolver.mark_compiler_status(
        plan,
        supported=False,
        fallback_reason="unsupported_node_types",
        downgraded_nodes=[{"node_id": "main", "reason": "unsupported_node_type"}],
    )

    assert logical_plan.compiler_supported is False
    assert logical_plan.fallback_reason == "unsupported_node_types"
    assert logical_plan.downgraded_nodes == [
        {"node_id": "main", "reason": "unsupported_node_type"}
    ]
