"""Join planning for SQL generation."""

from __future__ import annotations

from collections import deque
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy


class SQLJoinPlanner:
    """Build alias maps and join clauses from semantic table relationships."""

    def __init__(self, join_path_policy: JoinPathPolicy | None = None) -> None:
        self.join_path_policy = join_path_policy or JoinPathPolicy()

    def prepare_joins(
        self,
        target_table: str,
        referenced_dimensions: list[str | None],
        dimension_map: dict[str, Any],
        join_graph: dict[str, list[dict[str, Any]]],
        *,
        scope_dimension_names: set[str] | None = None,
        mandatory_tables: list[str] | None = None,
        join_paths: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, str], list[str]]:
        alias_map: dict[str, str] = {target_table: "t0"}
        join_clauses: list[str] = []
        alias_counter = 1
        mandatory_join_tables = self.join_path_policy.normalize_table_set(mandatory_tables)
        join_path_edges = self.join_path_policy.normalize_payload_to_edges(
            self.join_path_policy.normalize_payload(join_paths),
            join_graph,
        )
        if join_path_edges:
            join_graph = self.join_path_policy.merge_join_graph(join_graph, join_path_edges)

        scope_source_tables = self._scope_source_tables(
            target_table,
            dimension_map,
            scope_dimension_names,
        )
        needed_tables = self._needed_join_tables(
            target_table,
            referenced_dimensions,
            dimension_map,
            mandatory_join_tables,
        )

        for source_table in needed_tables:
            path = self.resolve_join_path(target_table, source_table, join_graph)
            if not path:
                continue
            for edge in path:
                from_table = edge["from_table"]
                to_table = edge["to_table"]
                if to_table in alias_map:
                    continue
                left_columns = edge.get("from_columns")
                right_columns = edge.get("to_columns")
                if not isinstance(left_columns, list) or not isinstance(right_columns, list):
                    continue
                if len(left_columns) != len(right_columns) or not left_columns:
                    continue
                alias_map[to_table] = f"t{alias_counter}"
                alias_counter += 1
                if from_table not in alias_map:
                    continue
                current_alias = alias_map[from_table]
                join_alias = alias_map[to_table]
                predicates = [
                    f"{current_alias}.{left_column} = {join_alias}.{right_column}"
                    for left_column, right_column in zip(
                        left_columns,
                        right_columns,
                        strict=False,
                    )
                ]
                if not predicates:
                    continue
                join_type = "INNER JOIN" if to_table in scope_source_tables else "LEFT JOIN"
                join_clauses.append(
                    f"{join_type} {to_table} {join_alias} ON {' AND '.join(predicates)}"
                )
        return alias_map, join_clauses

    @staticmethod
    def resolve_join_path(
        start_table: str,
        target_table: str,
        join_graph: dict[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        if start_table == target_table:
            return []
        queue: deque[tuple[str, list[dict[str, Any]]]] = deque([(start_table, [])])
        visited = {start_table}
        while queue:
            current_table, path = queue.popleft()
            for edge in join_graph.get(current_table, []):
                next_table = edge["to_table"]
                if next_table in visited:
                    continue
                next_path = [*path, edge]
                if next_table == target_table:
                    return next_path
                visited.add(next_table)
                queue.append((next_table, next_path))
        return []

    @staticmethod
    def _scope_source_tables(
        target_table: str,
        dimension_map: dict[str, Any],
        scope_dimension_names: set[str] | None,
    ) -> set[str]:
        source_tables: set[str] = set()
        if not scope_dimension_names:
            return source_tables
        for dimension_name in scope_dimension_names:
            dimension = dimension_map.get(dimension_name or "")
            if dimension and dimension.source_table != target_table:
                source_tables.add(dimension.source_table)
        return source_tables

    @staticmethod
    def _needed_join_tables(
        target_table: str,
        referenced_dimensions: list[str | None],
        dimension_map: dict[str, Any],
        mandatory_join_tables: list[str],
    ) -> list[str]:
        needed_tables: list[str] = []
        for source_table in mandatory_join_tables:
            if source_table != target_table and source_table not in needed_tables:
                needed_tables.append(source_table)
        for dimension_name in referenced_dimensions:
            dimension = dimension_map.get(dimension_name or "")
            if not dimension or dimension.source_table == target_table:
                continue
            if dimension.source_table not in needed_tables:
                needed_tables.append(dimension.source_table)
        return needed_tables
