from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
    QueryPlan,
)


class SQLLogicalPlanStepResolver:
    def node_for_step(self, logical_plan: LogicalPlan, step_id: str) -> LogicalPlanNode | None:
        step_nodes = self.step_nodes(logical_plan, step_id)
        if not step_nodes:
            return None
        terminal_node_id = self.terminal_node_id(logical_plan, step_nodes)
        if not terminal_node_id:
            return None
        step_node_chain = self.node_chain(step_nodes, terminal_node_id)
        terminal_node = step_nodes[terminal_node_id].model_copy(deep=True)
        wrapper_nodes = [
            {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "metadata": dict(node.metadata or {}),
            }
            for node in step_node_chain[:-1]
            if node.node_type in {"cte", "subquery"}
        ]
        post_nodes = [
            {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "having": [dict(item) for item in node.having],
                "order_by": [dict(item) for item in node.order_by],
                "partition_by": list(node.partition_by),
                "limit": node.limit,
                "metadata": dict(node.metadata or {}),
            }
            for node in step_node_chain
            if node.node_type in {"having", "sort", "limit", "window"}
        ]
        for node in reversed(step_node_chain):
            if not terminal_node.inputs and node.inputs:
                terminal_node.inputs = list(node.inputs)
            if not terminal_node.source_tables and node.source_tables:
                terminal_node.source_tables = list(node.source_tables)
            if not terminal_node.metrics and node.metrics:
                terminal_node.metrics = list(node.metrics)
            if not terminal_node.dimensions and node.dimensions:
                terminal_node.dimensions = list(node.dimensions)
            if not terminal_node.filters and node.filters:
                terminal_node.filters = [dict(item) for item in node.filters]
            if not terminal_node.having and node.having:
                terminal_node.having = [dict(item) for item in node.having]
            if not terminal_node.group_by and node.group_by:
                terminal_node.group_by = list(node.group_by)
            if not terminal_node.partition_by and node.partition_by:
                terminal_node.partition_by = list(node.partition_by)
            if not terminal_node.order_by and node.order_by:
                terminal_node.order_by = [dict(item) for item in node.order_by]
            if terminal_node.time_range is None and node.time_range is not None:
                terminal_node.time_range = dict(node.time_range)
            if terminal_node.comparison_basis is None and node.comparison_basis is not None:
                terminal_node.comparison_basis = node.comparison_basis
            if terminal_node.limit is None and node.limit is not None:
                terminal_node.limit = node.limit
            if node.metadata:
                terminal_node.metadata = {**node.metadata, **terminal_node.metadata}
        if wrapper_nodes:
            terminal_node.metadata = {
                **terminal_node.metadata,
                "_wrapper_nodes": wrapper_nodes,
            }
        if post_nodes:
            terminal_node.metadata = {
                **terminal_node.metadata,
                "_post_nodes": post_nodes,
            }
        step_node_chain_payload = [
            {
                "node_id": node.node_id,
                "node_type": node.node_type,
            }
            for node in step_node_chain
            if node.node_id
        ]
        if step_node_chain_payload:
            terminal_node.metadata = {
                **terminal_node.metadata,
                "_step_node_chain": step_node_chain_payload,
            }
        cross_step_input_nodes = self.cross_step_inputs(
            logical_plan, step_nodes, step_node_chain
        )
        if cross_step_input_nodes:
            terminal_node.metadata = {
                **terminal_node.metadata,
                "_cross_step_input_nodes": cross_step_input_nodes,
            }
        return terminal_node

    def step_nodes(self, logical_plan: LogicalPlan, step_id: str) -> dict[str, LogicalPlanNode]:
        step_nodes: dict[str, LogicalPlanNode] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            if str(metadata.get("step_id", "")).strip() == step_id:
                step_nodes[node.node_id] = node
        return step_nodes

    def terminal_node_id(
        self,
        logical_plan: LogicalPlan,
        step_nodes: dict[str, LogicalPlanNode],
    ) -> str | None:
        if not step_nodes:
            return None
        step_node_ids = set(step_nodes)
        referenced_inputs = {
            input_id
            for node in step_nodes.values()
            for input_id in node.inputs
            if input_id in step_node_ids
        }
        terminal_node_ids = [node_id for node_id in step_nodes if node_id not in referenced_inputs]
        if len(terminal_node_ids) == 1:
            return terminal_node_ids[0]
        if logical_plan.root_node_id and logical_plan.root_node_id in terminal_node_ids:
            return logical_plan.root_node_id
        return None

    def node_chain(
        self,
        step_nodes: dict[str, LogicalPlanNode],
        terminal_node_id: str,
    ) -> list[LogicalPlanNode]:
        ordered_ids: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node_id: str) -> None:
            if node_id in visited or node_id not in step_nodes:
                return
            if node_id in visiting:
                return
            visiting.add(node_id)
            node = step_nodes[node_id]
            for input_id in node.inputs:
                if input_id in step_nodes:
                    visit(input_id)
            visiting.remove(node_id)
            visited.add(node_id)
            ordered_ids.append(node_id)

        visit(terminal_node_id)
        return [step_nodes[node_id] for node_id in ordered_ids if node_id in step_nodes]

    def cross_step_inputs(
        self,
        logical_plan: LogicalPlan,
        step_nodes: dict[str, LogicalPlanNode],
        step_node_chain: list[LogicalPlanNode],
    ) -> list[dict[str, Any]]:
        node_by_id = {node.node_id: node for node in logical_plan.nodes if node.node_id}
        step_node_ids = set(step_nodes)
        cross_step_inputs: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()
        for node in step_node_chain:
            for input_id in node.inputs:
                if input_id in step_node_ids:
                    continue
                input_node = node_by_id.get(input_id)
                if input_node is None:
                    continue
                input_metadata = input_node.metadata if isinstance(input_node.metadata, dict) else {}
                source_step_id = str(input_metadata.get("step_id") or "").strip()
                if not source_step_id:
                    continue
                key = (input_id, source_step_id)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                cross_step_inputs.append(
                    {
                        "node_id": input_id,
                        "node_type": input_node.node_type,
                        "source_step_id": source_step_id,
                    }
                )
        return cross_step_inputs

    def mark_compiler_status(
        self,
        plan: QueryPlan,
        *,
        supported: bool,
        fallback_reason: str | None = None,
        downgraded_nodes: list[dict[str, Any]] | None = None,
    ) -> None:
        logical_plan = plan.logical_plan
        if logical_plan is None:
            return
        logical_plan.compiler_supported = supported
        logical_plan.fallback_reason = fallback_reason
        logical_plan.downgraded_nodes = list(downgraded_nodes or [])
