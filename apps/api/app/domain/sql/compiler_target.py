"""Target table resolution for logical SQL compiler steps."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SQLCompilerTargetResolution:
    table_name: str
    fallback_note: str | None = None


class SQLCompilerTargetResolver:
    def resolve_logical_target(
        self,
        *,
        request_business_object: str | None,
        logical_source_tables: list[str],
        primary_metric: Any,
        candidate_table_names: list[str],
        available_table_names: set[str],
        default_entity_table: str | None,
    ) -> SQLCompilerTargetResolution:
        if request_business_object in available_table_names:
            return SQLCompilerTargetResolution(request_business_object)
        primary_metric_table = getattr(primary_metric, "source_table", None)
        if primary_metric_table in available_table_names:
            return SQLCompilerTargetResolution(str(primary_metric_table))
        for source_table in logical_source_tables:
            if source_table in available_table_names:
                return SQLCompilerTargetResolution(source_table)
        if default_entity_table in available_table_names:
            return SQLCompilerTargetResolution(str(default_entity_table))
        for table_name in candidate_table_names:
            if table_name in available_table_names:
                return SQLCompilerTargetResolution(table_name)
        return SQLCompilerTargetResolution(
            "unknown_table",
            "逻辑计划中的业务主体表不可用，当前 SQL 使用 unknown_table 仅用于暴露错误。",
        )
