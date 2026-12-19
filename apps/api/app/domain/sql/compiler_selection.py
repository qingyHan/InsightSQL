"""Build SELECT/GROUP BY field selections for SQL compiler stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class SQLCompilerSelection:
    select_parts: list[str] = field(default_factory=list)
    group_by_parts: list[str] = field(default_factory=list)
    selected_fields: list[str] = field(default_factory=list)
    sensitive_fields: list[str] = field(default_factory=list)
    skipped_sensitive_dimensions: list[str] = field(default_factory=list)
    skipped_unresolved_dimensions: list[str] = field(default_factory=list)
    metric_aliases: list[str] = field(default_factory=list)
    metric_source_tables: set[str] = field(default_factory=set)
    time_column: str | None = None

    @property
    def order_metric_alias(self) -> str:
        return self.metric_aliases[0] if self.metric_aliases else "record_count"


class SQLCompilerSelectionBuilder:
    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    def build(
        self,
        *,
        dimensions: list[str],
        requested_metrics: list[str],
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
        semantic: SemanticConfig,
        alias_map: dict[str, str],
        target_alias: str,
        target_table_columns: set[str],
    ) -> SQLCompilerSelection:
        select_parts: list[str] = []
        group_by_parts: list[str] = []
        selected_fields: list[str] = []
        sensitive_fields: list[str] = []
        skipped_sensitive_dimensions: list[str] = []
        skipped_unresolved_dimensions: list[str] = []

        for dimension_name in dimensions:
            dimension = dimension_map.get(dimension_name)
            if not dimension:
                continue
            dimension_alias = self._resolve_dimension_alias(
                dimension.source_table,
                dimension.column,
                alias_map,
                target_alias,
                target_table_columns,
            )
            if not dimension_alias:
                skipped_unresolved_dimensions.append(dimension_name)
                continue
            access = self._field_access(
                semantic,
                dimension.source_table,
                dimension.column,
            )
            if access == "deny":
                skipped_sensitive_dimensions.append(dimension_name)
                continue
            qualified_column = f"{dimension_alias}.{dimension.column}"
            select_parts.append(
                f"{qualified_column} AS {self.identifier_policy.safe_identifier(dimension.name)}"
            )
            group_by_parts.append(qualified_column)
            selected_fields.append(dimension.name)
            if access == "mask":
                sensitive_fields.append(dimension.name)

        metric_aliases: list[str] = []
        metric_source_tables = {
            metric_map[metric_name].source_table
            for metric_name in requested_metrics
            if metric_name in metric_map
        }
        time_column = None
        if requested_metrics:
            for metric_name in requested_metrics:
                metric = metric_map.get(metric_name)
                if metric is None:
                    continue
                qualified_expression = self.identifier_policy.qualify_expression(
                    metric.expression,
                    target_alias,
                    target_table_columns,
                )
                select_parts.append(
                    f"{qualified_expression} AS {self.identifier_policy.safe_identifier(metric.name)}"
                )
                selected_fields.append(metric.name)
                metric_aliases.append(metric.name)
                if time_column is None and metric.default_time_column:
                    time_column = f"{target_alias}.{metric.default_time_column}"
        else:
            select_parts.append("COUNT(*) AS record_count")
            selected_fields.append("record_count")
            metric_aliases.append("record_count")

        return SQLCompilerSelection(
            select_parts=select_parts,
            group_by_parts=group_by_parts,
            selected_fields=selected_fields,
            sensitive_fields=sensitive_fields,
            skipped_sensitive_dimensions=skipped_sensitive_dimensions,
            skipped_unresolved_dimensions=skipped_unresolved_dimensions,
            metric_aliases=metric_aliases,
            metric_source_tables=metric_source_tables,
            time_column=time_column,
        )

    @staticmethod
    def _resolve_dimension_alias(
        source_table: str,
        source_column: str,
        alias_map: dict[str, str],
        target_alias: str,
        target_table_columns: set[str],
    ) -> str | None:
        alias = alias_map.get(source_table)
        if alias:
            return alias
        if source_column in target_table_columns:
            return target_alias
        return None

    @staticmethod
    def _field_access(semantic: SemanticConfig, table: str, field: str) -> str | None:
        for policy in semantic.sensitive_fields:
            if policy.table == table and policy.field == field:
                return policy.access.lower()
        return None
