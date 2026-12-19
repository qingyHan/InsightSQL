"""Derive PlanStep contracts from LLM logical plans."""

from __future__ import annotations

from typing import Any

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
    PlanStep,
    StructuredQueryRequest,
)


class PlanningLLMLogicalStepDeriver:
    """Derive stable planning steps from logical plan node metadata."""

    _ALLOWED_STEP_TYPES = {"main", "comparison", "comparison_rollup", "drilldown", "aggregate"}
    _ALLOWED_PLAN_STEP_NODE_HINTS = {"group_by", "aggregate", "compare", "sort", "limit", "window"}

    def __init__(self, normalizer: PlanningLLMCandidateNormalizer) -> None:
        self.normalizer = normalizer

    def derive(
        self,
        logical_plan: LogicalPlan,
        *,
        request: StructuredQueryRequest,
    ) -> tuple[list[PlanStep], list[str]]:
        node_by_id = {node.node_id: node for node in logical_plan.nodes}
        step_node_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_node_map.setdefault(step_id, []).append(node)
        if not step_node_map:
            return [], ["LLM logical_plan 未提供可用于反推 step 的 metadata.step_id。"]

        step_specs: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        for step_id, step_nodes in step_node_map.items():
            terminal_nodes = self.logical_terminal_nodes_for_step(step_nodes)
            if len(terminal_nodes) != 1:
                errors.append(
                    f"LLM logical_plan 中步骤 {step_id} 无法唯一确定终态节点，无法稳定反推 step。"
                )
                continue
            terminal_node = terminal_nodes[0]
            metadata = terminal_node.metadata if isinstance(terminal_node.metadata, dict) else {}
            dependency_contract = self.normalizer.normalize_dependency_contract(
                metadata.get("dependency_contract")
            )
            depends_on = self._derive_depends_on(
                step_nodes,
                node_by_id=node_by_id,
                current_step_id=step_id,
                dependency_contract=dependency_contract,
            )
            binding_dimensions = [
                str(item.get("binding_dimension") or "").strip()
                for item in dependency_contract
                if str(item.get("binding_dimension") or "").strip()
            ]
            step_type = self.infer_step_type_from_logical_step(
                terminal_node, dependency_contract
            )
            target_dimension = self.infer_step_target_dimension_from_logical_step(
                terminal_node,
                request=request,
                binding_dimensions=binding_dimensions,
                step_type=step_type,
            )
            step_metadata = self._derive_step_metadata(
                step_nodes,
                terminal_node=terminal_node,
                dependency_contract=dependency_contract,
            )
            step_specs[step_id] = {
                "step_id": step_id,
                "name": self.derive_step_name_from_logical_step(
                    step_id, step_type, terminal_node
                ),
                "goal": self.derive_step_goal_from_logical_step(step_type, terminal_node),
                "step_type": step_type,
                "depends_on": depends_on,
                "binding_dimensions": binding_dimensions,
                "target_dimension": target_dimension,
                "time_range": terminal_node.time_range or request.time_range,
                "metadata": step_metadata,
            }
        if errors:
            return [], errors

        ordered_step_ids = self.order_derived_step_ids(step_specs)
        steps = [
            PlanStep(
                step_id=step_specs[step_id]["step_id"],
                name=step_specs[step_id]["name"],
                goal=step_specs[step_id]["goal"],
                step_type=step_specs[step_id]["step_type"],
                depends_on=step_specs[step_id]["depends_on"],
                binding_dimensions=step_specs[step_id]["binding_dimensions"],
                target_dimension=step_specs[step_id]["target_dimension"],
                time_range=step_specs[step_id]["time_range"],
                metadata=step_specs[step_id]["metadata"],
            )
            for step_id in ordered_step_ids
        ]
        if not steps:
            return [], ["LLM logical_plan 未生成可用 step。"]
        first_step = steps[0]
        if first_step.step_id != "main" or first_step.step_type != "main":
            return [], ["LLM logical_plan 反推出的首个步骤必须是 main/main。"]
        return steps, []

    @staticmethod
    def logical_terminal_nodes_for_step(
        step_nodes: list[LogicalPlanNode],
    ) -> list[LogicalPlanNode]:
        if not step_nodes:
            return []
        step_node_ids = {node.node_id for node in step_nodes}
        referenced_inputs = {
            input_id for node in step_nodes for input_id in node.inputs if input_id in step_node_ids
        }
        return [node for node in step_nodes if node.node_id not in referenced_inputs]

    def infer_step_type_from_logical_step(
        self,
        terminal_node: LogicalPlanNode,
        dependency_contract: list[dict[str, Any]],
    ) -> str:
        metadata = terminal_node.metadata if isinstance(terminal_node.metadata, dict) else {}
        explicit_step_type = str(metadata.get("step_type") or "").strip().lower()
        if explicit_step_type in self._ALLOWED_STEP_TYPES:
            return explicit_step_type
        if terminal_node.node_type == "compare" or terminal_node.comparison_basis:
            return "comparison"
        dependency_roles = {
            str(item.get("role") or "").strip().lower()
            for item in dependency_contract
            if str(item.get("role") or "").strip()
        }
        if "focus" in dependency_roles:
            return "drilldown"
        if dependency_roles & {"source", "current", "baseline"}:
            return "aggregate"
        return "main"

    @staticmethod
    def infer_step_target_dimension_from_logical_step(
        terminal_node: LogicalPlanNode,
        *,
        request: StructuredQueryRequest,
        binding_dimensions: list[str],
        step_type: str,
    ) -> str | None:
        if step_type != "drilldown":
            return None
        dimension_candidates = [*terminal_node.group_by, *terminal_node.dimensions]
        for dimension_name in dimension_candidates:
            if dimension_name not in binding_dimensions:
                return dimension_name
        for dimension_name in dimension_candidates:
            if dimension_name not in request.dimensions:
                return dimension_name
        return dimension_candidates[-1] if dimension_candidates else None

    @staticmethod
    def derive_step_wrapper_chain_from_logical_nodes(
        step_nodes: list[LogicalPlanNode],
        terminal_node_id: str,
    ) -> list[dict[str, str]]:
        node_by_id = {node.node_id: node for node in step_nodes}
        wrapper_chain: list[dict[str, str]] = []
        current_node = node_by_id.get(terminal_node_id)
        while current_node is not None:
            if current_node.node_type in {"cte", "subquery"}:
                metadata = current_node.metadata if isinstance(current_node.metadata, dict) else {}
                payload: dict[str, str] = {"wrapper_node_type": current_node.node_type}
                wrapper_name_key = (
                    "cte_name" if current_node.node_type == "cte" else "subquery_alias"
                )
                wrapper_name = str(metadata.get(wrapper_name_key) or "").strip()
                if wrapper_name:
                    payload["wrapper_name"] = wrapper_name
                wrapper_chain.append(payload)
            next_input = next(
                (input_id for input_id in current_node.inputs if input_id in node_by_id), None
            )
            current_node = node_by_id.get(next_input) if next_input else None
        wrapper_chain.reverse()
        return wrapper_chain

    @staticmethod
    def derive_step_post_chain_from_logical_nodes(
        step_nodes: list[LogicalPlanNode],
    ) -> list[dict[str, Any]]:
        post_nodes: list[dict[str, Any]] = []
        for node in step_nodes:
            if node.node_type == "having":
                post_nodes.append(
                    {"node_type": "having", "having": [dict(item) for item in node.having]}
                )
            elif node.node_type == "sort":
                post_nodes.append(
                    {"node_type": "sort", "order_by": [dict(item) for item in node.order_by]}
                )
            elif node.node_type == "limit":
                post_nodes.append({"node_type": "limit", "limit": node.limit})
            elif node.node_type == "window":
                metadata = node.metadata if isinstance(node.metadata, dict) else {}
                payload: dict[str, Any] = {
                    "node_type": "window",
                    "partition_by": list(node.partition_by),
                    "order_by": [dict(item) for item in node.order_by],
                    "limit": node.limit,
                }
                window_function = str(metadata.get("window_function") or "").strip()
                if window_function:
                    payload["window_function"] = window_function
                window_alias = str(metadata.get("window_alias") or "").strip()
                if window_alias:
                    payload["window_alias"] = window_alias
                post_nodes.append(payload)
        return post_nodes

    @staticmethod
    def derive_step_name_from_logical_step(
        step_id: str,
        step_type: str,
        terminal_node: LogicalPlanNode,
    ) -> str:
        if step_id == "main":
            return "主查询"
        if terminal_node.description:
            return terminal_node.description
        default_names = {
            "comparison": "对比查询",
            "drilldown": "归因下钻",
            "aggregate": "聚合步骤",
            "comparison_rollup": "对比汇总",
        }
        return default_names.get(step_type, step_id)

    @staticmethod
    def derive_step_goal_from_logical_step(
        step_type: str,
        terminal_node: LogicalPlanNode,
    ) -> str:
        if terminal_node.description:
            return terminal_node.description
        default_goals = {
            "main": "返回核心结果",
            "comparison": "生成对比基线",
            "drilldown": "按更细维度继续分析",
            "aggregate": "生成聚合结果",
            "comparison_rollup": "汇总对比结果",
        }
        return default_goals.get(step_type, f"执行 {step_type} 步骤")

    @staticmethod
    def order_derived_step_ids(step_specs: dict[str, dict[str, Any]]) -> list[str]:
        pending = {
            step_id: set(spec.get("depends_on") or []) for step_id, spec in step_specs.items()
        }
        ordered: list[str] = []
        resolved: set[str] = set()
        while pending:
            ready = sorted(
                step_id
                for step_id, deps in pending.items()
                if not {dep for dep in deps if dep in step_specs} - resolved
            )
            if not ready:
                ready = sorted(pending)
            next_step_id = "main" if "main" in ready else ready[0]
            ordered.append(next_step_id)
            resolved.add(next_step_id)
            pending.pop(next_step_id, None)
        return ordered

    @staticmethod
    def _derive_depends_on(
        step_nodes: list[LogicalPlanNode],
        *,
        node_by_id: dict[str, LogicalPlanNode],
        current_step_id: str,
        dependency_contract: list[dict[str, Any]],
    ) -> list[str]:
        depends_on: list[str] = []
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            if source_step_id and source_step_id not in depends_on:
                depends_on.append(source_step_id)
        for node in step_nodes:
            for input_id in node.inputs:
                input_node = node_by_id.get(input_id)
                if input_node is None:
                    continue
                input_metadata = input_node.metadata if isinstance(input_node.metadata, dict) else {}
                input_step_id = str(input_metadata.get("step_id") or "").strip()
                if (
                    input_step_id
                    and input_step_id != current_step_id
                    and input_step_id not in depends_on
                ):
                    depends_on.append(input_step_id)
        return depends_on

    def _derive_step_metadata(
        self,
        step_nodes: list[LogicalPlanNode],
        *,
        terminal_node: LogicalPlanNode,
        dependency_contract: list[dict[str, Any]],
    ) -> dict[str, Any]:
        step_metadata: dict[str, Any] = {}
        if dependency_contract:
            step_metadata["dependency_contract"] = dependency_contract
        wrapper_chain = self.derive_step_wrapper_chain_from_logical_nodes(
            step_nodes, terminal_node.node_id
        )
        if wrapper_chain:
            step_metadata["wrapper_node_chain"] = wrapper_chain
            if len(wrapper_chain) == 1:
                step_metadata["wrapper_node_type"] = wrapper_chain[0]["wrapper_node_type"]
                if wrapper_chain[0].get("wrapper_name"):
                    step_metadata["wrapper_name"] = wrapper_chain[0]["wrapper_name"]
        post_node_chain = self.derive_step_post_chain_from_logical_nodes(step_nodes)
        if post_node_chain:
            step_metadata["post_node_chain"] = post_node_chain
        if terminal_node.node_type in self._ALLOWED_PLAN_STEP_NODE_HINTS:
            step_metadata["node_type_hint"] = terminal_node.node_type
        return step_metadata
