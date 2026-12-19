from __future__ import annotations

from app.domain.sql.ir import (
    SqlIRFilter,
    SqlIROrderBy,
    SqlIRQuery,
    SqlIRSelectItem,
    SqlIRSortDirection,
)
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class LogicalPlanSqlIRBuildError(ValueError):
    pass


class LogicalPlanSqlIRBuilder:
    """Build a conservative SqlIRQuery for single-table aggregate requests."""

    def build_aggregate_query(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        *,
        row_limit: int,
    ) -> SqlIRQuery:
        if self._uses_period_comparison_metric_filter(request):
            raise LogicalPlanSqlIRBuildError("period_comparison_preview_not_supported")
        metric_map = {metric.name: metric for metric in semantic.metrics}
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        if not request.metrics:
            raise LogicalPlanSqlIRBuildError("At least one metric is required.")
        metric_definitions = []
        source_table = ""
        for metric_name in request.metrics:
            metric = metric_map.get(metric_name)
            if metric is None:
                raise LogicalPlanSqlIRBuildError(f"Metric is not defined: {metric_name}")
            metric_source_table = str(metric.source_table or "").strip()
            if not metric_source_table:
                raise LogicalPlanSqlIRBuildError(f"Metric has no source_table: {metric_name}")
            if not source_table:
                source_table = metric_source_table
            elif metric_source_table != source_table:
                raise LogicalPlanSqlIRBuildError(
                    f"Metric {metric_name} is not on primary metric source table {source_table}."
                )
            metric_definitions.append(metric)

        select_items: list[SqlIRSelectItem] = []
        group_by: list[str] = []
        for dimension_name in request.dimensions:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                raise LogicalPlanSqlIRBuildError(f"Dimension is not defined: {dimension_name}")
            if dimension.source_table != source_table:
                raise LogicalPlanSqlIRBuildError(
                    f"Dimension {dimension_name} is not on metric source table {source_table}."
                )
            column = str(dimension.column or "").strip()
            if not column:
                raise LogicalPlanSqlIRBuildError(f"Dimension has no column: {dimension_name}")
            select_items.append(SqlIRSelectItem(expression=column, alias=dimension_name))
            group_by.append(column)

        for metric in metric_definitions:
            select_items.append(SqlIRSelectItem(expression=metric.expression, alias=metric.name))
        filters: list[SqlIRFilter] = []
        time_columns = {
            str(metric.default_time_column or "").strip()
            for metric in metric_definitions
            if str(metric.default_time_column or "").strip()
        }
        if len(time_columns) > 1:
            raise LogicalPlanSqlIRBuildError(
                f"Metrics use different time columns on source table {source_table}."
            )
        time_column = next(iter(time_columns), "")
        if request.time_range and time_column:
            filters.append(
                SqlIRFilter(
                    expression=(
                        f"{time_column} >= :time_start "
                        f"AND {time_column} < :time_end"
                    ),
                    params={
                        "time_start": request.time_range["start"],
                        "time_end": request.time_range["end"],
                    },
                )
            )
        for index, filter_condition in enumerate(request.filters):
            dimension = dimension_map.get(filter_condition.dimension_name)
            if dimension is None:
                raise LogicalPlanSqlIRBuildError(
                    f"Filter dimension is not defined: {filter_condition.dimension_name}"
                )
            if dimension.source_table != source_table:
                raise LogicalPlanSqlIRBuildError(
                    f"Filter dimension {dimension.name} is not on metric source table {source_table}."
                )
            param_name = f"filter_{index}"
            filters.append(
                SqlIRFilter(
                    expression=f"{dimension.column} {filter_condition.operator} :{param_name}",
                    params={param_name: filter_condition.value},
                )
            )

        order_by: list[SqlIROrderBy] = []
        if request.ranking_order or request.result_limit:
            direction: SqlIRSortDirection = "ASC" if request.ranking_order == "asc" else "DESC"
            order_by.append(SqlIROrderBy(expression=request.metrics[0], direction=direction))
        elif group_by and request.metrics:
            order_by.append(SqlIROrderBy(expression=request.metrics[0], direction="DESC"))
        return SqlIRQuery(
            source_table=source_table,
            select=select_items,
            filters=filters,
            group_by=group_by,
            order_by=order_by,
            limit=request.result_limit or row_limit,
        )

    @staticmethod
    def _uses_period_comparison_metric_filter(request: StructuredQueryRequest) -> bool:
        for item in request.metric_filters:
            if str(item.value or "").strip().lower() == "previous_period":
                return True
        return False
