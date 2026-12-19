from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from app.domain.planning.logical_plan_join_validator import PlanningLogicalPlanJoinValidator
from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
)


@dataclass(frozen=True)
class LogicalPlanValidatorDependencies:
    allowed_node_types: set[str]
    join_validator: PlanningLogicalPlanJoinValidator


class LogicalPlanValidator:
    """Validate LogicalPlan structure before compiler/risk stages consume it."""

    def __init__(
        self,
        *,
        dependencies: LogicalPlanValidatorDependencies,
    ) -> None:
        self.deps = dependencies

    def validate(
        self,
        logical_plan: LogicalPlan,
        grounded_context: dict[str, Any] | None = None,
    ) -> list[str]:
        validation_errors: list[str] = []
        node_ids = [node.node_id for node in logical_plan.nodes if node.node_id]
        node_id_set = set(node_ids)
        node_by_id = {node.node_id: node for node in logical_plan.nodes if node.node_id}
        if not node_ids:
            validation_errors.append("当前 logical_plan 为空，不可用于编译。")
            return validation_errors
        _ = grounded_context or {}
        allowed_node_types = set(self.deps.allowed_node_types)
        if logical_plan.root_node_id and logical_plan.root_node_id not in node_id_set:
            validation_errors.append(
                "当前 logical_plan 的 root_node_id 未命中实际节点，后续 compiler 无法稳定定位终态节点。"
            )
        duplicate_node_ids = sorted(
            {node_id for node_id in node_ids if node_ids.count(node_id) > 1}
        )
        if duplicate_node_ids:
            validation_errors.append(
                f"当前 logical_plan 存在重复节点 ID：{'、'.join(duplicate_node_ids)}。"
            )

        step_node_ids: dict[str, list[str]] = defaultdict(list)
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if step_id:
                step_node_ids[step_id].append(node.node_id)
            else:
                validation_errors.append(
                    f"节点 {node.node_id} 缺少 metadata.step_id，逻辑计划无法完成 step 级归因。"
                )
            if node.node_type not in allowed_node_types:
                validation_errors.append(
                    f"节点 {node.node_id} 使用了不支持的 node_type：{node.node_type}。"
                )

        cycle_errors = self._detect_cycle_errors(node_ids, node_by_id)
        validation_errors.extend(cycle_errors)
        if not cycle_errors:
            validation_errors.extend(self._detect_reachability_errors(logical_plan, node_ids, node_by_id))

        for node in logical_plan.nodes:
            missing_inputs = [item for item in node.inputs if item not in node_id_set]
            if missing_inputs:
                validation_errors.append(
                    f"节点 {node.node_id} 依赖了不存在的输入节点：{'、'.join(missing_inputs)}。"
                )
            if node.node_type == "join":
                validation_errors.extend(
                    self.deps.join_validator.validate_node(
                        node,
                        node_label="logical node",
                    )
                )
            validation_errors.extend(self._validate_cross_step_inputs(node, node_by_id))
            validation_errors.extend(self._validate_window_node(node))

        validation_errors.extend(self._validate_step_terminal_nodes(logical_plan, step_node_ids))
        return list(dict.fromkeys(validation_errors))

    def _detect_cycle_errors(
        self,
        node_ids: list[str],
        node_by_id: dict[str, LogicalPlanNode],
    ) -> list[str]:
        def dfs(
            node_id: str,
            visiting: set[str],
            visited: set[str],
            path: list[str],
        ) -> list[str]:
            if node_id in visited:
                return []
            if node_id in visiting:
                cycle_start = path.index(node_id)
                cycle_path = " -> ".join(path[cycle_start:] + [node_id])
                return [f"当前 logical_plan 存在循环依赖：{cycle_path}。"]
            if node_id not in node_by_id:
                return []
            visiting.add(node_id)
            path.append(node_id)
            node = node_by_id[node_id]
            for input_id in node.inputs:
                cycle_detected = dfs(input_id, visiting, visited, path)
                if cycle_detected:
                    return cycle_detected
            path.pop()
            visiting.remove(node_id)
            visited.add(node_id)
            return []

        visited_nodes: set[str] = set()
        for node_id in node_ids:
            cycle_errors = dfs(node_id, set(), visited_nodes, [])
            if cycle_errors:
                return cycle_errors
        return []

    def _detect_reachability_errors(
        self,
        logical_plan: LogicalPlan,
        node_ids: list[str],
        node_by_id: dict[str, LogicalPlanNode],
    ) -> list[str]:
        if not logical_plan.root_node_id or logical_plan.root_node_id not in node_by_id:
            return []
        reachable: set[str] = set()
        stack = [logical_plan.root_node_id]
        while stack:
            current = stack.pop()
            if current in reachable:
                continue
            if current not in node_by_id:
                continue
            reachable.add(current)
            current_node = node_by_id[current]
            for input_id in current_node.inputs:
                if input_id in node_by_id:
                    stack.append(input_id)
        return [
            f"当前 logical_plan 存在断链：节点 {node_id} 与 root_node_id {logical_plan.root_node_id} 不可达。"
            for node_id in node_ids
            if node_id not in reachable
        ]

    def _validate_cross_step_inputs(
        self,
        node: LogicalPlanNode,
        node_by_id: dict[str, LogicalPlanNode],
    ) -> list[str]:
        errors: list[str] = []
        node_metadata = node.metadata if isinstance(node.metadata, dict) else {}
        node_step_id = str(node_metadata.get("step_id") or "").strip()
        dependency_contract = node_metadata.get("dependency_contract")
        allowed_source_steps = (
            {
                str(item.get("source_step_id") or "").strip()
                for item in dependency_contract
                if isinstance(item, dict) and str(item.get("source_step_id") or "").strip()
            }
            if isinstance(dependency_contract, list)
            else set()
        )
        if not node_step_id:
            return errors
        cross_step_inputs = []
        for input_id in node.inputs:
            input_node = node_by_id.get(input_id)
            if input_node is None:
                continue
            input_metadata = input_node.metadata if isinstance(input_node.metadata, dict) else {}
            input_step_id = str(input_metadata.get("step_id") or "").strip()
            if input_step_id and input_step_id != node_step_id:
                cross_step_inputs.append((input_id, input_step_id))
        if not cross_step_inputs:
            return errors
        if not allowed_source_steps:
            sources = "、".join(sorted({input_step_id for _, input_step_id in cross_step_inputs}))
            errors.append(
                f"节点 {node.node_id} 通过跨步骤输入依赖上游步骤：{sources}，但 metadata 未声明 dependency_contract。"
            )
            return errors
        for input_id, input_step_id in cross_step_inputs:
            if input_step_id not in allowed_source_steps:
                errors.append(
                    f"节点 {node.node_id} 通过输入 {input_id} 引用了未声明在 dependency_contract 中的上游步骤：{input_step_id}。"
                )
        return errors

    def _validate_window_node(self, node: LogicalPlanNode) -> list[str]:
        if node.node_type != "window":
            return []
        errors: list[str] = []
        if not node.order_by:
            errors.append(f"窗口节点 {node.node_id} 缺少 ORDER BY 配置。")
        partition_missing_dimensions = [
            field_name
            for field_name in node.partition_by
            if field_name not in node.dimensions and field_name not in node.group_by
        ]
        if partition_missing_dimensions:
            errors.append(
                f"窗口节点 {node.node_id} 的 PARTITION BY 字段 {'、'.join(partition_missing_dimensions)} 未出现在维度或分组列中。"
            )
        return errors

    def _validate_step_terminal_nodes(
        self,
        logical_plan: LogicalPlan,
        step_node_ids: dict[str, list[str]],
    ) -> list[str]:
        errors: list[str] = []
        for step_id, step_ids in step_node_ids.items():
            step_id_set = set(step_ids)
            step_input_ids = {
                input_id
                for node in logical_plan.nodes
                if node.node_id in step_id_set
                for input_id in node.inputs
                if input_id in step_id_set
            }
            terminal_node_ids = [node_id for node_id in step_ids if node_id not in step_input_ids]
            if not terminal_node_ids:
                errors.append(
                    f"步骤 {step_id} 在 logical_plan 中没有可识别的终态节点，compiler 无法稳定收束该 step 的 operator graph。"
                )
            elif len(terminal_node_ids) > 1:
                errors.append(
                    f"步骤 {step_id} 在 logical_plan 中存在多个终态节点：{'、'.join(terminal_node_ids)}。"
                )
        return errors
