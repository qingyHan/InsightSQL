"""Shared source context for SQL compiler stages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class SQLCompilerSourceContext:
    metric_map: dict[str, Any]
    dimension_map: dict[str, Any]
    candidate_tables: list[dict[str, Any]]
    candidate_table_names: list[str]
    table_map: dict[str, dict[str, Any]]
    join_graph: dict[str, list[dict[str, Any]]]
    available_table_names: set[str]

    @classmethod
    def from_inputs(
        cls,
        *,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        join_path_policy: JoinPathPolicy,
    ) -> SQLCompilerSourceContext:
        candidate_tables = (
            grounded_context.get("candidate_tables", [])
            if isinstance(grounded_context.get("candidate_tables"), list)
            else []
        )
        return cls(
            metric_map={metric.name: metric for metric in semantic.metrics},
            dimension_map={dimension.name: dimension for dimension in semantic.dimensions},
            candidate_tables=candidate_tables,
            candidate_table_names=[
                str(table.get("name"))
                for table in candidate_tables
                if isinstance(table, dict) and table.get("name")
            ],
            table_map={
                str(table.get("name")): table
                for table in candidate_tables
                if isinstance(table, dict) and table.get("name")
            },
            join_graph=join_path_policy.build_graph(candidate_tables),
            available_table_names={
                str(table.get("name"))
                for table in candidate_tables
                if isinstance(table, dict) and table.get("name")
            },
        )
