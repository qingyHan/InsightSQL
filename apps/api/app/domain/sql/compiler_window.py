from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.order_policy import SQLOrderPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLCompilerWindowSpec:
    partition_by_parts: list[str]
    order_by_parts: list[str]
    over_clause: str
    ranking_limit: Any
    window_function: str
    window_function_sql: str
    window_alias: str
    outer_order_parts: list[str]


class SQLCompilerWindowResolver:
    """Resolve logical compiler window operator settings without building SQL text."""

    _WINDOW_FUNCTION_SQL = {
        "row_number": "ROW_NUMBER",
        "rank": "RANK",
        "dense_rank": "DENSE_RANK",
    }

    def __init__(
        self,
        order_policy: SQLOrderPolicy,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.order_policy = order_policy
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    def resolve(
        self,
        *,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode,
        effective_window_node: dict[str, Any],
        trailing_post_nodes: list[dict[str, Any]],
        selected_fields: list[str],
        order_metric_alias: str,
        group_by_parts: list[str],
        dimensions: list[str],
    ) -> SQLCompilerWindowSpec | None:
        partition_by_parts = self._partition_by_parts(
            request=request,
            logical_node=logical_node,
            effective_window_node=effective_window_node,
            selected_fields=selected_fields,
        )
        window_order_by_spec = (
            self.order_policy.resolve_window_order_by_spec(
                request,
                logical_node,
                selected_fields,
            )
            or effective_window_node.get("order_by")
            or list(logical_node.order_by or [])
        )
        window_order_by_parts = self.order_policy.build_compiler_order_by_parts(
            window_order_by_spec,
            selected_fields,
            order_metric_alias,
            has_group_by=bool(group_by_parts),
        )
        if not window_order_by_parts:
            return None
        window_function = self._window_function(request, logical_node, effective_window_node)
        window_function_sql = self._WINDOW_FUNCTION_SQL.get(window_function)
        if not window_function_sql:
            return None
        window_alias = self.identifier_policy.safe_identifier(
            str(
                effective_window_node.get("window_alias")
                or self._metadata_value(logical_node, "window_alias")
                or "__rank"
            )
        )
        outer_order_parts = self.order_policy.post_chain_sort_order_by_parts(
            trailing_post_nodes,
            selected_fields,
            order_metric_alias,
        )
        if not outer_order_parts:
            outer_order_parts = self._default_outer_order_parts(
                partition_by_parts=partition_by_parts,
                window_alias=window_alias,
                window_order_by_parts=window_order_by_parts,
                dimensions=dimensions,
                selected_fields=selected_fields,
            )
        partition_clause = ", ".join(partition_by_parts)
        window_order_clause = ", ".join(window_order_by_parts)
        over_clause = (
            f"PARTITION BY {partition_clause} ORDER BY {window_order_clause}"
            if partition_by_parts
            else f"ORDER BY {window_order_clause}"
        )
        return SQLCompilerWindowSpec(
            partition_by_parts=partition_by_parts,
            order_by_parts=window_order_by_parts,
            over_clause=over_clause,
            ranking_limit=effective_window_node.get("limit") or request.result_limit,
            window_function=window_function,
            window_function_sql=window_function_sql,
            window_alias=window_alias,
            outer_order_parts=outer_order_parts,
        )

    def _partition_by_parts(
        self,
        *,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode,
        effective_window_node: dict[str, Any],
        selected_fields: list[str],
    ) -> list[str]:
        window_partition_fields = (
            request.partition_dimensions
            or effective_window_node.get("partition_by")
            or request.partition_dimensions
            or logical_node.partition_by
        )
        partition_by_parts = [
            self.identifier_policy.safe_identifier(field_name)
            for field_name in window_partition_fields
            if isinstance(field_name, str) and field_name in selected_fields
        ]
        if (
            partition_by_parts
            or not request.partition_dimensions
            or not logical_node.partition_by
        ):
            return partition_by_parts
        return [
            self.identifier_policy.safe_identifier(field_name)
            for field_name in logical_node.partition_by
            if isinstance(field_name, str) and field_name in selected_fields
        ]

    @classmethod
    def _window_function(
        cls,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode,
        effective_window_node: dict[str, Any],
    ) -> str:
        return (
            str(
                request.ranking_window_function
                or effective_window_node.get("window_function")
                or cls._metadata_value(logical_node, "window_function")
                or "row_number"
            )
            .strip()
            .lower()
        )

    @staticmethod
    def _metadata_value(logical_node: LogicalPlanNode, key: str) -> Any:
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        return metadata.get(key)

    def _default_outer_order_parts(
        self,
        *,
        partition_by_parts: list[str],
        window_alias: str,
        window_order_by_parts: list[str],
        dimensions: list[str],
        selected_fields: list[str],
    ) -> list[str]:
        outer_order_parts: list[str] = []
        for item in [*partition_by_parts, f"{window_alias} ASC", *window_order_by_parts]:
            if item not in outer_order_parts:
                outer_order_parts.append(item)
        for field_name in dimensions:
            safe_field_name = self.identifier_policy.safe_identifier(field_name)
            if safe_field_name in selected_fields and safe_field_name not in partition_by_parts:
                order_item = f"{safe_field_name} ASC"
                if order_item not in outer_order_parts:
                    outer_order_parts.append(order_item)
        return outer_order_parts
