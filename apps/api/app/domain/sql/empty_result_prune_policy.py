"""Empty-result repair policy for SQL recovery."""

from __future__ import annotations

from app.domain.sql.schema_repair_policy import SQLSchemaRepairPolicy
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLEmptyResultPrunePolicy:
    """Adjust request and semantic references away from tables known to be empty."""

    def __init__(self, schema_policy: SQLSchemaRepairPolicy | None = None) -> None:
        self.schema_policy = schema_policy or SQLSchemaRepairPolicy()

    def prune_empty_tables_for_empty_result(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        *,
        table_columns: dict[str, set[str]],
        table_presence: dict[str, bool],
    ) -> list[str]:
        non_empty_tables = {
            table_name for table_name, has_rows in table_presence.items() if has_rows
        }
        if not non_empty_tables:
            return []

        strategies: list[str] = []
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        involved_dimension_names = list(
            dict.fromkeys([*request.dimensions, *[item.dimension_name for item in request.filters]])
        )

        if (
            request.business_object
            and request.business_object in table_presence
            and not table_presence[request.business_object]
        ):
            replacement_table = self.schema_policy.primary_metric_table(
                request, semantic, non_empty_tables
            )
            if replacement_table and replacement_table != request.business_object:
                previous = request.business_object
                request.business_object = replacement_table
                strategies.append(
                    f"检测到主体表 {previous} 为空，将业务主体切换到非空表 {replacement_table}"
                )

        if (
            semantic.default_entity_table
            and semantic.default_entity_table in table_presence
            and not table_presence[semantic.default_entity_table]
        ):
            replacement_table = self.schema_policy.primary_metric_table(
                request, semantic, non_empty_tables
            )
            if replacement_table and replacement_table != semantic.default_entity_table:
                previous = semantic.default_entity_table
                semantic.default_entity_table = replacement_table
                strategies.append(
                    f"检测到默认实体表 {previous} 为空，将默认实体表切换到非空表 {replacement_table}"
                )

        for dimension_name in involved_dimension_names:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                continue
            if table_presence.get(dimension.source_table) is not False:
                continue
            fallback_table = request.business_object or semantic.default_entity_table
            fallback_columns = table_columns.get(fallback_table or "", set())
            if (
                fallback_table
                and dimension.column in fallback_columns
                and fallback_table in non_empty_tables
            ):
                previous_reference = f"{dimension.source_table}.{dimension.column}"
                dimension.source_table = fallback_table
                strategies.append(
                    f"检测到维度 {dimension.name} 的来源表为空，将来源从 {previous_reference} 调整到 {fallback_table}.{dimension.column}"
                )
                continue
            if dimension_name in request.dimensions:
                request.dimensions = [item for item in request.dimensions if item != dimension_name]
                strategies.append(f"检测到维度 {dimension.name} 依赖空表，先从查询维度中剪除")
            original_filter_count = len(request.filters)
            request.filters = [
                item for item in request.filters if item.dimension_name != dimension_name
            ]
            if len(request.filters) != original_filter_count:
                strategies.append(f"移除依赖空表维度 {dimension.name} 的过滤条件")

        return list(dict.fromkeys(strategies))
