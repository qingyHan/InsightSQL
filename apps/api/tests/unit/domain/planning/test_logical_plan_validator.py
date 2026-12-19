"""逻辑计划校验测试。

覆盖空计划、重复节点、循环依赖、跨 step 契约和 window 投影约束。"""

from __future__ import annotations

from app.application.planning.service import PlanningService
from app.domain.planning.logical_plan_join_validator import PlanningLogicalPlanJoinValidator
from app.domain.planning.logical_plan_validator import (
    LogicalPlanValidator,
    LogicalPlanValidatorDependencies,
)
from app.models.schemas import LogicalPlan, LogicalPlanNode


class _FailingJoinValidator(PlanningLogicalPlanJoinValidator):
    def validate_node(
        self,
        node: LogicalPlanNode,
        *,
        node_label: str = "logical node",
    ) -> list[str]:
        return ["join requirement failed"]


def test_validator_rejects_empty_logical_plan() -> None:
    service = PlanningService()

    errors = service.logical_plan_validator.validate(LogicalPlan(strategy="single_sql"))

    assert errors == ["当前 logical_plan 为空，不可用于编译。"]


def test_validator_can_use_explicit_join_validator_without_owner_callback() -> None:
    validator = LogicalPlanValidator(
        dependencies=LogicalPlanValidatorDependencies(
            allowed_node_types={"scan", "join"},
            join_validator=_FailingJoinValidator(),
        )
    )
    plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="join_main",
        nodes=[
            LogicalPlanNode(
                node_id="join_main",
                node_type="join",
                metadata={"step_id": "main"},
            )
        ],
    )

    errors = validator.validate(plan)

    assert "join requirement failed" in errors


def test_validator_detects_duplicate_node_id() -> None:
    service = PlanningService()
    plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="a",
        nodes=[
            LogicalPlanNode(
                node_id="a",
                node_type="aggregate",
                metadata={"step_id": "main"},
            ),
            LogicalPlanNode(
                node_id="a",
                node_type="aggregate",
                metadata={"step_id": "main"},
            ),
        ],
    )

    errors = service.logical_plan_validator.validate(plan)

    assert "当前 logical_plan 存在重复节点 ID：a。" in errors


def test_validator_detects_cycle() -> None:
    service = PlanningService()
    plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="a",
        nodes=[
            LogicalPlanNode(
                node_id="a",
                node_type="aggregate",
                inputs=["b"],
                metadata={"step_id": "main"},
            ),
            LogicalPlanNode(
                node_id="b",
                node_type="aggregate",
                inputs=["a"],
                metadata={"step_id": "main"},
            ),
        ],
    )

    errors = service.logical_plan_validator.validate(plan)

    assert "当前 logical_plan 存在循环依赖：a -> b -> a。" in errors


def test_validator_detects_cross_step_input_without_dependency_contract() -> None:
    service = PlanningService()
    plan = LogicalPlan(
        strategy="multi_step",
        root_node_id="compare",
        nodes=[
            LogicalPlanNode(
                node_id="main",
                node_type="aggregate",
                metadata={"step_id": "main"},
            ),
            LogicalPlanNode(
                node_id="compare",
                node_type="compare",
                inputs=["main"],
                metadata={"step_id": "comparison"},
            ),
        ],
    )

    errors = service.logical_plan_validator.validate(plan)

    assert (
        "节点 compare 通过跨步骤输入依赖上游步骤：main，但 metadata 未声明 dependency_contract。"
        in errors
    )


def test_validator_detects_window_order_and_partition_projection_errors() -> None:
    service = PlanningService()
    plan = LogicalPlan(
        strategy="single_sql",
        root_node_id="window_main",
        nodes=[
            LogicalPlanNode(
                node_id="window_main",
                node_type="window",
                dimensions=["门店"],
                group_by=["门店"],
                partition_by=["区域"],
                metadata={"step_id": "main"},
            ),
        ],
    )

    errors = service.logical_plan_validator.validate(plan)

    assert "窗口节点 window_main 缺少 ORDER BY 配置。" in errors
    assert "窗口节点 window_main 的 PARTITION BY 字段 区域 未出现在维度或分组列中。" in errors
