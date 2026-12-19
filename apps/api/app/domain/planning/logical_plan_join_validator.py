"""Join-node validation rules for logical planning graphs."""

from __future__ import annotations

from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
)


class PlanningLogicalPlanJoinValidator:
    """Validate join nodes against source tables, inputs, and join-path evidence."""

    def __init__(self, join_path_policy: JoinPathPolicy | None = None) -> None:
        self.join_path_policy = join_path_policy or JoinPathPolicy()

    def validate_node(
        self,
        node: LogicalPlanNode,
        *,
        node_label: str = "logical node",
    ) -> list[str]:
        metadata = node.metadata if isinstance(node.metadata, dict) else {}
        return self.validate(
            node_id=node.node_id,
            node_type=node.node_type,
            source_tables=list(node.source_tables),
            inputs=list(node.inputs),
            metadata=metadata,
            node_label=node_label,
        )

    def validate(
        self,
        *,
        node_id: str,
        node_type: str,
        source_tables: list[str],
        inputs: list[str],
        metadata: dict[str, Any],
        node_label: str = "logical node",
    ) -> list[str]:
        if node_type != "join":
            return []
        errors: list[str] = []
        source_table_set = {
            str(table_name).strip() for table_name in source_tables if str(table_name).strip()
        }
        if len(source_table_set) < 2:
            errors.append(f"{node_label} {node_id} 为 join，需要至少两个 source_tables。")
            return errors
        if len(inputs) < 2:
            errors.append(f"{node_label} {node_id} 为 join，通常需要至少两个输入节点。")
        join_path_evidence = self.join_path_policy.collect_evidence(metadata)
        if not join_path_evidence:
            errors.append(f"{node_label} {node_id} 为 join，但未提供可解释的 join_path 元数据。")
            return errors
        if not self.join_path_policy.tables_connected(list(source_table_set), join_path_evidence):
            errors.append(
                f"{node_label} {node_id} 的 join 无法基于可解释 join_path "
                f"连接所有 source_tables（{'、'.join(sorted(source_table_set))}）。"
            )
        return errors
