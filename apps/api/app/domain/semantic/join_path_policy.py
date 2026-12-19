from __future__ import annotations

from typing import Any


class JoinPathPolicy:
    """Normalize and evaluate explainable join path evidence."""

    def build_graph(self, candidate_tables: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        graph: dict[str, list[dict[str, Any]]] = {}
        for table in candidate_tables:
            table_name = table.get("name")
            if not table_name:
                continue
            for foreign_key in table.get("foreign_keys", []):
                referred_table = foreign_key.get("referred_table")
                constrained_columns = foreign_key.get("constrained_columns", []) or []
                referred_columns = foreign_key.get("referred_columns", []) or []
                if (
                    not referred_table
                    or not constrained_columns
                    or len(constrained_columns) != len(referred_columns)
                ):
                    continue
                graph.setdefault(table_name, []).append(
                    {
                        "from_table": table_name,
                        "to_table": referred_table,
                        "from_columns": constrained_columns,
                        "to_columns": referred_columns,
                    }
                )
                graph.setdefault(referred_table, []).append(
                    {
                        "from_table": referred_table,
                        "to_table": table_name,
                        "from_columns": referred_columns,
                        "to_columns": constrained_columns,
                    }
                )
        return graph

    def normalize_payload(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, dict):
            return [dict(payload)]
        if not isinstance(payload, list):
            return []
        return [dict(item) for item in payload if isinstance(item, dict)]

    def normalize_table_set(self, payload: Any) -> list[str]:
        if isinstance(payload, set):
            payload = list(payload)
        if not isinstance(payload, list):
            return []
        tables: list[str] = []
        for table_name in payload:
            normalized = str(table_name).strip()
            if normalized and normalized not in tables:
                tables.append(normalized)
        return tables

    def path_sets(self, join_path_candidates: Any) -> list[set[str]]:
        path_sets: list[set[str]] = []
        if not isinstance(join_path_candidates, list):
            return path_sets
        for item in join_path_candidates:
            if not isinstance(item, dict):
                continue
            path_tables: set[str] = set()
            for key in ("from_table", "to_table"):
                table_name = str(item.get(key) or "").strip()
                if table_name:
                    path_tables.add(table_name)
            path = item.get("path", [])
            if isinstance(path, list):
                path_tables.update(
                    str(table_name).strip()
                    for table_name in path
                    if isinstance(table_name, str) and str(table_name).strip()
                )
            if path_tables:
                path_sets.append(path_tables)
        return path_sets

    def table_set(self, join_path_candidates: Any) -> set[str]:
        table_names: set[str] = set()
        for path_tables in self.path_sets(join_path_candidates):
            table_names.update(path_tables)
        return table_names

    @staticmethod
    def find_graph_edge(
        join_graph: dict[str, list[dict[str, Any]]],
        from_table: str,
        to_table: str,
    ) -> dict[str, Any] | None:
        for edge in join_graph.get(from_table, []):
            if edge.get("to_table") != to_table:
                continue
            from_columns = edge.get("from_columns")
            to_columns = edge.get("to_columns")
            if (
                isinstance(from_columns, list)
                and isinstance(to_columns, list)
                and len(from_columns) == len(to_columns)
                and from_columns
            ):
                return dict(edge)
        return None

    def normalize_payload_to_edges(
        self,
        payload: list[dict[str, Any]],
        join_graph: dict[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        edges: list[dict[str, Any]] = []
        seen: set[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = set()

        def add_edge(
            from_table: str,
            to_table: str,
            from_columns: list[str],
            to_columns: list[str],
        ) -> None:
            key = (
                from_table,
                to_table,
                tuple(from_columns),
                tuple(to_columns),
            )
            if key in seen:
                return
            seen.add(key)
            edges.append(
                {
                    "from_table": from_table,
                    "to_table": to_table,
                    "from_columns": from_columns,
                    "to_columns": to_columns,
                }
            )

        for item in payload:
            from_table = str(item.get("from_table") or "").strip()
            to_table = str(item.get("to_table") or "").strip()
            if from_table and to_table:
                from_columns = [
                    str(column).strip()
                    for column in (item.get("from_columns") or [])
                    if str(column).strip()
                ]
                to_columns = [
                    str(column).strip()
                    for column in (item.get("to_columns") or [])
                    if str(column).strip()
                ]
                if len(from_columns) == len(to_columns) and len(from_columns) > 0:
                    add_edge(from_table, to_table, from_columns, to_columns)
                    add_edge(to_table, from_table, to_columns, from_columns)
                    continue

                candidate_edge = self.find_graph_edge(join_graph, from_table, to_table)
                if candidate_edge:
                    candidate_from = [
                        str(item).strip()
                        for item in candidate_edge.get("from_columns", [])
                        if str(item).strip()
                    ]
                    candidate_to = [
                        str(item).strip()
                        for item in candidate_edge.get("to_columns", [])
                        if str(item).strip()
                    ]
                    if len(candidate_from) == len(candidate_to) and len(candidate_from) > 0:
                        add_edge(from_table, to_table, candidate_from, candidate_to)
                        add_edge(to_table, from_table, candidate_to, candidate_from)
                continue

            path = item.get("path")
            if not isinstance(path, list):
                continue
            normalized_path = [
                str(table_name).strip() for table_name in path if str(table_name).strip()
            ]
            if len(normalized_path) < 2:
                continue
            for source_table, target_table in zip(normalized_path, normalized_path[1:]):
                candidate_edge = self.find_graph_edge(join_graph, source_table, target_table)
                if not candidate_edge:
                    continue
                source_columns = [
                    str(item).strip()
                    for item in candidate_edge.get("from_columns", [])
                    if str(item).strip()
                ]
                target_columns = [
                    str(item).strip()
                    for item in candidate_edge.get("to_columns", [])
                    if str(item).strip()
                ]
                if len(source_columns) != len(target_columns) or len(source_columns) == 0:
                    continue
                add_edge(source_table, target_table, source_columns, target_columns)
                add_edge(target_table, source_table, target_columns, source_columns)

        return edges

    @staticmethod
    def merge_join_graph(
        join_graph: dict[str, list[dict[str, Any]]],
        join_path_edges: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        merged_graph = {table: list(edges) for table, edges in join_graph.items()}
        for edge in join_path_edges:
            from_table = str(edge.get("from_table") or "").strip()
            to_table = str(edge.get("to_table") or "").strip()
            from_columns = [
                str(item).strip() for item in (edge.get("from_columns") or []) if str(item).strip()
            ]
            to_columns = [
                str(item).strip() for item in (edge.get("to_columns") or []) if str(item).strip()
            ]
            if (
                not from_table
                or not to_table
                or len(from_columns) != len(to_columns)
                or len(from_columns) == 0
            ):
                continue
            normalized_forward = {
                "from_table": from_table,
                "to_table": to_table,
                "from_columns": from_columns,
                "to_columns": to_columns,
            }
            normalized_backward = {
                "from_table": to_table,
                "to_table": from_table,
                "from_columns": to_columns,
                "to_columns": from_columns,
            }
            merged_graph.setdefault(from_table, [])
            merged_graph.setdefault(to_table, [])
            if not any(
                candidate.get("to_table") == to_table
                and candidate.get("from_columns") == from_columns
                and candidate.get("to_columns") == to_columns
                for candidate in merged_graph.get(from_table, [])
            ):
                merged_graph[from_table].append(normalized_forward)
            if not any(
                candidate.get("to_table") == from_table
                and candidate.get("from_columns") == to_columns
                and candidate.get("to_columns") == from_columns
                for candidate in merged_graph.get(to_table, [])
            ):
                merged_graph[to_table].append(normalized_backward)
        return merged_graph

    def collect_evidence(self, metadata: dict[str, Any]) -> list[set[str]]:
        evidence: list[set[str]] = []
        evidence.extend(self.path_sets(self.normalize_payload(metadata.get("join_path"))))
        evidence.extend(
            self.path_sets(self.normalize_payload(metadata.get("join_path_candidates")))
        )
        join_path_table_set = self.normalize_table_set(metadata.get("join_path_table_set"))
        if join_path_table_set:
            evidence.append(set(join_path_table_set))
        return evidence

    def tables_connected(
        self,
        source_tables: list[str],
        join_path_evidence: list[set[str]],
    ) -> bool:
        source_table_set = {table for table in source_tables if table}
        if len(source_table_set) <= 1:
            return True
        if not join_path_evidence:
            return False
        graph: dict[str, set[str]] = {}
        for path_tables in join_path_evidence:
            normalized_path = {
                str(table_name).strip() for table_name in path_tables if str(table_name).strip()
            }
            if len(normalized_path) <= 1:
                continue
            table_names = sorted(normalized_path)
            for source in table_names:
                graph.setdefault(source, set())
            for index, source in enumerate(table_names):
                for target in table_names[index + 1 :]:
                    graph[source].add(target)
                    graph[target].add(source)
        if not graph:
            return False
        start_table = next(iter(source_table_set))
        if start_table not in graph:
            return False
        visited: set[str] = set()
        stack: list[str] = [start_table]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            for neighbor in graph.get(current, set()):
                if neighbor not in visited:
                    stack.append(neighbor)
        return source_table_set.issubset(visited)
