from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    LogicalPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLLogicalPlanSupportPolicy:
    SUPPORTED_NODE_TYPES = {
        "scan",
        "join",
        "filter",
        "aggregate",
        "group_by",
        "having",
        "compare",
        "sort",
        "limit",
        "window",
        "cte",
        "subquery",
    }

    def is_supported(self, logical_plan: LogicalPlan) -> bool:
        return all(node.node_type in self.SUPPORTED_NODE_TYPES for node in logical_plan.nodes)

    def unsupported_nodes(self, logical_plan: LogicalPlan) -> list[dict[str, Any]]:
        return [
            {
                "node_id": node.node_id,
                "node_type": node.node_type,
                **(
                    {"step_id": str(node.metadata.get("step_id") or "").strip()}
                    if isinstance(node.metadata, dict)
                    and str(node.metadata.get("step_id") or "").strip()
                    else {}
                ),
                "reason": "unsupported_node_type",
            }
            for node in logical_plan.nodes
            if node.node_type not in self.SUPPORTED_NODE_TYPES
        ]

    def is_compatible_with_grounding(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> bool:
        available_tables = {
            str(table.get("name"))
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        }
        metric_map = {metric.name: metric for metric in semantic.metrics}
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}

        for metric_name in request.metrics:
            metric = metric_map.get(metric_name)
            if metric is not None and metric.source_table not in available_tables:
                return False
        for metric_filter in request.metric_filters:
            metric = metric_map.get(metric_filter.metric_name)
            if metric is not None and metric.source_table not in available_tables:
                return False
        referenced_dimensions = [
            *request.dimensions,
            *request.partition_dimensions,
            *[item.dimension_name for item in request.filters if item.dimension_name],
            *[item.dimension_name for item in request.scoped_filters if item.dimension_name],
        ]
        for dimension_name in referenced_dimensions:
            dimension = dimension_map.get(dimension_name)
            if dimension is not None and dimension.source_table not in available_tables:
                return False
        return True
