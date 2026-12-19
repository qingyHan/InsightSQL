"""Join inputs for logical SQL compiler steps."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
)


@dataclass(frozen=True)
class SQLCompilerJoinContext:
    mandatory_join_tables: list[str] = field(default_factory=list)
    join_paths: list[dict[str, Any]] = field(default_factory=list)


class SQLCompilerJoinContextResolver:
    def __init__(self, join_path_policy: JoinPathPolicy | None = None) -> None:
        self.join_path_policy = join_path_policy or JoinPathPolicy()

    def resolve(self, logical_node: LogicalPlanNode) -> SQLCompilerJoinContext:
        mandatory_join_tables = self.join_path_policy.normalize_table_set(
            logical_node.source_tables
        )
        join_paths: list[dict[str, Any]] = []
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        join_paths.extend(self.join_path_policy.normalize_payload(metadata.get("join_path")))
        join_paths.extend(
            self.join_path_policy.normalize_payload(metadata.get("join_path_candidates"))
        )
        path_table_set = self.join_path_policy.normalize_table_set(
            metadata.get("join_path_table_set")
        )
        if path_table_set:
            for table_name in path_table_set:
                if table_name not in mandatory_join_tables:
                    mandatory_join_tables.append(table_name)
        if isinstance(metadata.get("join_path"), list):
            for table_name in self.join_path_policy.normalize_table_set(
                sorted(
                    self.join_path_policy.table_set(
                        self.join_path_policy.normalize_payload(metadata.get("join_path"))
                    )
                )
            ):
                if table_name not in mandatory_join_tables:
                    mandatory_join_tables.append(table_name)
        return SQLCompilerJoinContext(
            mandatory_join_tables=mandatory_join_tables,
            join_paths=join_paths,
        )
