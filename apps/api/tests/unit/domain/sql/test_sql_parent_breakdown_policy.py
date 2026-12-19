"""SQL parent breakdown 策略测试。

覆盖限量 breakdown cue、extrema 约束以及 share/single-dimension 跳过规则。"""

from __future__ import annotations

from app.domain.sql.parent_breakdown_policy import SQLParentBreakdownPolicy
from app.models.schemas import LogicalPlanNode, StructuredQueryRequest


def test_parent_breakdown_policy_requires_limit_breakdown_cue_and_extrema() -> None:
    policy = SQLParentBreakdownPolicy()
    request = StructuredQueryRequest(
        source_question="Top 3 区域展开门店营收分布",
        result_limit=3,
    )
    logical_node = LogicalPlanNode(node_id="main", node_type="aggregate")

    assert policy.should_compile(
        request,
        ["区域", "门店"],
        logical_node,
    )
    assert not policy.should_compile(
        request.model_copy(update={"source_question": "各区域门店营收"}),
        ["区域", "门店"],
        logical_node,
    )


def test_parent_breakdown_policy_skips_share_of_total_and_single_dimension() -> None:
    policy = SQLParentBreakdownPolicy()
    logical_node = LogicalPlanNode(node_id="main", node_type="aggregate")

    assert not policy.should_compile(
        StructuredQueryRequest(
            source_question="Top 3 区域展开门店营收分布",
            result_limit=3,
            aggregation_mode="share_of_total",
        ),
        ["区域", "门店"],
        logical_node,
    )
    assert not policy.should_compile(
        StructuredQueryRequest(source_question="Top 3 区域营收分布", result_limit=3),
        ["区域"],
        logical_node,
    )
