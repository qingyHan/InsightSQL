"""Planning 编译风险文案策略测试。

覆盖 fallback reason、降级节点详情和非法 payload 忽略规则。"""

from __future__ import annotations

from app.domain.planning.compiler_risk_policy import PlanningCompilerRiskPolicy
from app.models.schemas import LogicalPlan, LogicalPlanNode


def test_compiler_risk_policy_returns_specific_and_default_fallback_messages() -> None:
    policy = PlanningCompilerRiskPolicy()

    assert "校验错误" in policy.fallback_message("logical_plan_validation_failed")
    assert "无法稳定编译" in policy.fallback_message("unknown_reason")


def test_compiler_risk_policy_builds_downgraded_node_detail_with_step_metadata() -> None:
    policy = PlanningCompilerRiskPolicy()
    logical_plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="aggregate_main",
        nodes=[
            LogicalPlanNode(
                node_id="aggregate_main",
                node_type="aggregate",
                metadata={"step_id": "main"},
            )
        ],
    )

    flag = policy.downgraded_node_flag(
        {
            "node_id": "aggregate_main",
            "node_type": "aggregate",
            "reason": "compile_failed",
        },
        logical_plan=logical_plan,
    )

    assert flag is not None
    assert flag["code"] == "compiler_downgraded_node_detail"
    assert flag["severity"] == "high"
    assert flag["step_id"] == "main"
    assert "编译失败" in flag["message"]


def test_compiler_risk_policy_ignores_invalid_payload() -> None:
    policy = PlanningCompilerRiskPolicy()

    assert policy.downgraded_node_flag("bad") is None
