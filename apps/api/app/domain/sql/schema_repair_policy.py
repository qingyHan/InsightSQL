"""Schema drift repair policy for SQL generation recovery."""

from __future__ import annotations

import re
from collections import deque
from difflib import get_close_matches
from typing import Any

from app.models.query_contracts import (
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLSchemaRepairPolicy:
    """Repair request and semantic references when schema objects drift."""

    def repair_missing_column(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        table_columns: dict[str, set[str]],
        error_message: str,
    ) -> list[str]:
        missing_identifier = self.extract_missing_identifier(error_message)
        if not missing_identifier:
            return []

        strategies: list[str] = []
        involved_dimension_names = set(request.dimensions)
        involved_dimension_names.update(
            item.dimension_name for item in request.filters if item.dimension_name
        )

        for dimension in semantic.dimensions:
            if dimension.name not in involved_dimension_names:
                continue
            if not self.is_related_identifier(missing_identifier, dimension.column):
                continue
            replacement = self.match_column_name(
                missing_identifier,
                dimension.column,
                table_columns.get(dimension.source_table, set()),
            )
            if replacement and replacement != dimension.column:
                strategies.append(
                    f"将维度 {dimension.name} 的字段从 {dimension.column} 映射为 {replacement}"
                )
                dimension.column = replacement

        requested_metric_names = set(request.metrics)
        for metric in semantic.metrics:
            if metric.name not in requested_metric_names:
                continue
            expression_fields = self.extract_expression_fields(metric.expression)
            for source_field in expression_fields:
                if not self.is_related_identifier(missing_identifier, source_field):
                    continue
                replacement = self.match_column_name(
                    missing_identifier, source_field, table_columns.get(metric.source_table, set())
                )
                if replacement and replacement != source_field:
                    metric.expression = self.replace_expression_field(
                        metric.expression, source_field, replacement
                    )
                    strategies.append(
                        f"将指标 {metric.name} 的表达式字段从 {source_field} 映射为 {replacement}"
                    )
                    break
            if metric.default_time_column and self.is_related_identifier(
                missing_identifier, metric.default_time_column
            ):
                replacement = self.match_column_name(
                    missing_identifier,
                    metric.default_time_column,
                    table_columns.get(metric.source_table, set()),
                )
                if replacement and replacement != metric.default_time_column:
                    metric.default_time_column = replacement
                    strategies.append(
                        f"将指标 {metric.name} 的时间字段从 {request.business_object or metric.source_table}.{missing_identifier} 映射到 {replacement}"
                    )

        return list(dict.fromkeys(strategies))

    def repair_join_paths(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        table_columns: dict[str, set[str]],
    ) -> list[str]:
        candidate_tables = [
            table
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        ]
        if not candidate_tables:
            return []

        table_names = {str(table.get("name")) for table in candidate_tables if table.get("name")}
        if not table_names:
            return []

        join_graph = self.build_join_graph(candidate_tables)
        strategies: list[str] = []
        primary_metric_table = self.primary_metric_table(request, semantic, table_names)
        current_base = (
            request.business_object
            or primary_metric_table
            or semantic.default_entity_table
            or next(iter(table_names))
        )

        if primary_metric_table and primary_metric_table != current_base:
            current_reach = self.reachable_dimension_count(
                request, semantic, current_base, join_graph
            )
            metric_reach = self.reachable_dimension_count(
                request, semantic, primary_metric_table, join_graph
            )
            if metric_reach > current_reach:
                request.business_object = primary_metric_table
                current_base = primary_metric_table
                strategies.append(f"将业务主体切换到更适合关联维度的事实表 {primary_metric_table}")
        elif current_base not in table_names and primary_metric_table:
            request.business_object = primary_metric_table
            current_base = primary_metric_table
            strategies.append(f"将业务主体切换到可执行的事实表 {primary_metric_table}")

        reachable_tables = self.reachable_tables(current_base, join_graph)
        reachable_tables.add(current_base)
        involved_dimension_names = set(request.dimensions)
        involved_dimension_names.update(
            item.dimension_name for item in request.filters if item.dimension_name
        )

        for dimension in semantic.dimensions:
            if dimension.name not in involved_dimension_names:
                continue
            current_columns = table_columns.get(dimension.source_table, set())
            if dimension.source_table in reachable_tables and dimension.column in current_columns:
                continue

            replacement = self.find_reachable_dimension_mapping(
                dimension.source_table,
                dimension.column,
                current_base,
                reachable_tables,
                table_columns,
            )
            if replacement is None:
                continue

            target_table, target_column = replacement
            old_reference = f"{dimension.source_table}.{dimension.column}"
            dimension.source_table = target_table
            dimension.column = target_column
            strategies.append(
                f"将维度 {dimension.name} 的关联路径从 {old_reference} 调整到 {target_table}.{target_column}"
            )

        return list(dict.fromkeys(strategies))

    @staticmethod
    def repair_missing_table(
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        candidate_tables: list[str],
        table_columns: dict[str, set[str]],
    ) -> list[str]:
        strategies: list[str] = []
        if not candidate_tables:
            return strategies

        target_table = semantic.default_entity_table or candidate_tables[0]
        if request.business_object != target_table:
            request.business_object = target_table
            strategies.append(f"将业务主体切换到可用表 {target_table}")

        allowed_dimensions: list[str] = []
        allowed_columns = table_columns.get(request.business_object or "", set())
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        for name in request.dimensions:
            dimension = dimension_map.get(name)
            if not dimension:
                continue
            if (
                dimension.source_table == request.business_object
                and dimension.column in allowed_columns
            ):
                allowed_dimensions.append(name)
        if allowed_dimensions != request.dimensions and allowed_dimensions:
            request.dimensions = allowed_dimensions
            strategies.append("移除与当前表不匹配的维度字段")
        if request.filters:
            original_filter_count = len(request.filters)
            request.filters = [
                item for item in request.filters if item.dimension_name in request.dimensions
            ]
            if len(request.filters) != original_filter_count:
                strategies.append("移除无法映射的追问过滤条件")
        return strategies

    @staticmethod
    def primary_metric_table(
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        available_tables: set[str],
    ) -> str | None:
        requested_metric_names = set(request.metrics)
        for metric in semantic.metrics:
            if metric.name in requested_metric_names and metric.source_table in available_tables:
                return metric.source_table
        if semantic.default_entity_table in available_tables:
            return semantic.default_entity_table
        return next(iter(available_tables), None)

    def reachable_dimension_count(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        base_table: str,
        join_graph: dict[str, set[str]],
    ) -> int:
        reachable_tables = self.reachable_tables(base_table, join_graph)
        reachable_tables.add(base_table)
        involved_dimension_names = set(request.dimensions)
        involved_dimension_names.update(
            item.dimension_name for item in request.filters if item.dimension_name
        )
        count = 0
        for dimension in semantic.dimensions:
            if (
                dimension.name in involved_dimension_names
                and dimension.source_table in reachable_tables
            ):
                count += 1
        return count

    def find_reachable_dimension_mapping(
        self,
        source_table: str,
        source_column: str,
        base_table: str,
        reachable_tables: set[str],
        table_columns: dict[str, set[str]],
    ) -> tuple[str, str] | None:
        preferred_tables = [
            base_table,
            *sorted(table for table in reachable_tables if table != base_table),
        ]

        for table_name in preferred_tables:
            columns = table_columns.get(table_name, set())
            if source_column in columns:
                return table_name, source_column

        for table_name in preferred_tables:
            replacement = self.match_column_name(
                source_column, source_column, table_columns.get(table_name, set())
            )
            if replacement:
                return table_name, replacement

        return None

    @staticmethod
    def extract_missing_identifier(error_message: str) -> str | None:
        patterns = [
            r"no such column: ([A-Za-z0-9_\.]+)",
            r"unknown column '([^']+)'",
            r'column "?([A-Za-z0-9_\.]+)"? does not exist',
        ]
        for pattern in patterns:
            match = re.search(pattern, error_message, flags=re.IGNORECASE)
            if match:
                return match.group(1).split(".")[-1]
        return None

    def match_column_name(
        self, missing_identifier: str, source_field: str, available_columns: set[str]
    ) -> str | None:
        candidates = sorted(column for column in available_columns if column)
        if not candidates:
            return None
        if source_field in candidates:
            return source_field
        normalized_map = {self.normalize_identifier(column): column for column in candidates}
        missing_normalized = self.normalize_identifier(missing_identifier)
        source_normalized = self.normalize_identifier(source_field)
        if missing_normalized in normalized_map:
            return normalized_map[missing_normalized]
        if missing_normalized == source_normalized and source_normalized in normalized_map:
            return normalized_map[source_normalized]
        for normalized_candidate, candidate in normalized_map.items():
            if len(normalized_candidate) < 4:
                continue
            if source_normalized.endswith(normalized_candidate) or missing_normalized.endswith(
                normalized_candidate
            ):
                return candidate
        missing_matches = get_close_matches(missing_identifier, candidates, n=1, cutoff=0.75)
        if missing_matches:
            return missing_matches[0]
        if self.is_related_identifier(missing_identifier, source_field):
            source_matches = get_close_matches(source_field, candidates, n=1, cutoff=0.75)
            if source_matches:
                return source_matches[0]
        return None

    def is_related_identifier(self, left: str, right: str) -> bool:
        left_normalized = self.normalize_identifier(left)
        right_normalized = self.normalize_identifier(right)
        if not left_normalized or not right_normalized:
            return False
        if left_normalized == right_normalized:
            return True
        return bool(get_close_matches(left, [right], n=1, cutoff=0.75))

    @staticmethod
    def normalize_identifier(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", value.lower())

    @staticmethod
    def has_missing_table_reference(
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        candidate_tables: list[str],
    ) -> bool:
        available_tables = set(candidate_tables)
        if not available_tables:
            return False
        if request.business_object and request.business_object not in available_tables:
            return True
        requested_metric_names = set(request.metrics)
        return any(
            metric.name in requested_metric_names and metric.source_table not in available_tables
            for metric in semantic.metrics
        )

    def collect_missing_columns(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        table_columns: dict[str, set[str]],
    ) -> list[str]:
        missing_identifiers: list[str] = []
        involved_dimension_names = set(request.dimensions)
        involved_dimension_names.update(
            item.dimension_name for item in request.filters if item.dimension_name
        )

        for dimension in semantic.dimensions:
            if dimension.name not in involved_dimension_names:
                continue
            if dimension.column not in table_columns.get(dimension.source_table, set()):
                missing_identifiers.append(dimension.column)

        requested_metric_names = set(request.metrics)
        for metric in semantic.metrics:
            if metric.name not in requested_metric_names:
                continue
            available_columns = table_columns.get(metric.source_table, set())
            for field in self.extract_expression_fields(metric.expression):
                if field not in available_columns:
                    missing_identifiers.append(field)
            if metric.default_time_column and metric.default_time_column not in available_columns:
                missing_identifiers.append(metric.default_time_column)

        deduplicated: list[str] = []
        for identifier in missing_identifiers:
            if identifier and identifier not in deduplicated:
                deduplicated.append(identifier)
        return deduplicated

    @staticmethod
    def has_unresolved_join_path(draft: SqlDraft) -> bool:
        return any(
            "未找到可用关联路径" in risk for step in draft.steps for risk in step.risk_summary
        )

    @staticmethod
    def build_join_graph(candidate_tables: list[dict[str, Any]]) -> dict[str, set[str]]:
        graph: dict[str, set[str]] = {}
        for table in candidate_tables:
            table_name = table.get("name")
            if not table_name:
                continue
            table_name = str(table_name)
            graph.setdefault(table_name, set())
            for foreign_key in table.get("foreign_keys", []):
                if not isinstance(foreign_key, dict):
                    continue
                referred_table = foreign_key.get("referred_table")
                if not referred_table:
                    continue
                referred_table = str(referred_table)
                graph.setdefault(referred_table, set())
                graph[table_name].add(referred_table)
                graph[referred_table].add(table_name)
        return graph

    @staticmethod
    def reachable_tables(
        start_table: str, join_graph: dict[str, set[str]], *, max_depth: int = 3
    ) -> set[str]:
        """Find reachable tables with a bounded BFS to avoid unreliable indirect joins."""
        if not start_table:
            return set()
        visited = {start_table}
        queue: deque[tuple[str, int]] = deque([(start_table, 0)])
        while queue:
            current, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for related in join_graph.get(current, set()):
                if related in visited:
                    continue
                visited.add(related)
                queue.append((related, depth + 1))
        return visited - {start_table}

    @staticmethod
    def replace_expression_field(expression: str, source_field: str, replacement: str) -> str:
        return re.sub(rf"\b{re.escape(source_field)}\b", replacement, expression)

    @staticmethod
    def extract_expression_fields(expression: str) -> set[str]:
        keywords = {
            "sum",
            "count",
            "avg",
            "min",
            "max",
            "distinct",
            "case",
            "when",
            "then",
            "else",
            "end",
            "as",
        }
        matches = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expression or "")
        return {match for match in matches if match.lower() not in keywords}
