"""Prepare context for compiling one logical SQL step."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.domain.sql.compiler_context import SQLCompilerSourceContext
from app.domain.sql.compiler_filter_policy import SQLCompilerFilterPolicy
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_join_context import SQLCompilerJoinContextResolver
from app.domain.sql.compiler_selection import SQLCompilerSelection, SQLCompilerSelectionBuilder
from app.domain.sql.compiler_target import SQLCompilerTargetResolver
from app.domain.sql.compiler_time_window import SQLCompilerTimeWindowResolver
from app.domain.sql.drilldown_context_policy import SQLDrilldownContextPolicy
from app.domain.sql.join_planner import SQLJoinPlanner
from app.models.query_contracts import (
    FilterCondition,
    LogicalPlanNode,
    RuntimeBinding,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class SQLLogicalStepContextDependencies:
    join_path_policy: JoinPathPolicy
    target_resolver: SQLCompilerTargetResolver
    join_context_resolver: SQLCompilerJoinContextResolver
    join_planner: SQLJoinPlanner
    selection_builder: SQLCompilerSelectionBuilder
    time_window_resolver: SQLCompilerTimeWindowResolver


@dataclass(frozen=True)
class SQLLogicalStepContext:
    source_context: SQLCompilerSourceContext
    metric_map: dict[str, Any]
    dimension_map: dict[str, Any]
    candidate_tables: list[dict[str, Any]]
    table_map: dict[str, dict[str, Any]]
    join_graph: dict[str, list[dict[str, Any]]]
    requested_metrics: list[str]
    primary_metric_name: str
    target_table: str
    table_fallback_note: str | None
    dimensions: list[str]
    runtime_bindings: list[RuntimeBinding]
    compiler_filters: list[FilterCondition]
    alias_map: dict[str, str]
    join_clauses: list[str]
    target_alias: str
    target_table_columns: set[str]
    target_tables: list[str]
    selection: SQLCompilerSelection
    comparison_basis: str | None
    time_range: dict[str, str] | None


class SQLLogicalStepContextBuilder:
    """Owns the non-SQL-text preparation phase for one logical compiler step."""

    def __init__(self, dependencies: SQLLogicalStepContextDependencies) -> None:
        self.deps = dependencies
        self.drilldown_policy = SQLDrilldownContextPolicy()
        self.filter_policy = SQLCompilerFilterPolicy()
        self.identifier_policy = SQLCompilerIdentifierPolicy()

    def build(
        self,
        *,
        request: StructuredQueryRequest,
        step: Any,
        logical_node: LogicalPlanNode,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> SQLLogicalStepContext | None:
        source_context = SQLCompilerSourceContext.from_inputs(
            semantic=semantic,
            grounded_context=grounded_context,
            join_path_policy=self.deps.join_path_policy,
        )
        metric_map = source_context.metric_map
        dimension_map = source_context.dimension_map
        requested_metrics = [
            metric_name
            for metric_name in (logical_node.metrics or request.metrics)
            if metric_name in metric_map
        ]
        primary_metric_name = requested_metrics[0] if requested_metrics else "record_count"
        primary_metric = metric_map.get(primary_metric_name)
        target_resolution = self.deps.target_resolver.resolve_logical_target(
            request_business_object=request.business_object,
            logical_source_tables=list(logical_node.source_tables),
            primary_metric=primary_metric,
            candidate_table_names=source_context.candidate_table_names,
            available_table_names=source_context.available_table_names,
            default_entity_table=semantic.default_entity_table,
        )
        target_table = self.identifier_policy.safe_identifier(target_resolution.table_name)

        dimensions = list(logical_node.group_by or logical_node.dimensions or request.dimensions)
        runtime_bindings: list[RuntimeBinding] = []
        if step.step_type == "drilldown":
            drilldown_dimension = step.target_dimension or self.drilldown_policy.resolve_dimension(
                request,
                semantic,
            )
            if drilldown_dimension and drilldown_dimension not in dimensions:
                dimensions = [drilldown_dimension]
            runtime_bindings = self.drilldown_policy.build_runtime_bindings(step, request)

        compiler_filters = self.filter_policy.coerce_filter_conditions(logical_node.filters) or [
            item.model_copy(deep=True) for item in request.filters
        ]
        filter_dimension_names = [
            item.dimension_name for item in compiler_filters if item.dimension_name
        ]
        filter_dimension_names.extend(binding.target_dimension_name for binding in runtime_bindings)
        scope_dimension_names = {
            item.dimension_name for item in request.scoped_filters if item.dimension_name
        }
        scoped_filter_dim_names = [
            item.dimension_name for item in request.scoped_filters if item.dimension_name
        ]
        join_context = self.deps.join_context_resolver.resolve(logical_node)
        alias_map, join_clauses = self.deps.join_planner.prepare_joins(
            target_table,
            [*dimensions, *filter_dimension_names, *scoped_filter_dim_names],
            dimension_map,
            source_context.join_graph,
            scope_dimension_names=scope_dimension_names,
            mandatory_tables=join_context.mandatory_join_tables,
            join_paths=join_context.join_paths,
        )
        target_alias = alias_map.get(target_table, "t0")
        target_table_info = source_context.table_map.get(target_table, {})
        target_table_columns = {
            column.get("name")
            for column in target_table_info.get("columns", [])
            if column.get("name")
        }
        selection = self.deps.selection_builder.build(
            dimensions=dimensions,
            requested_metrics=requested_metrics,
            metric_map=metric_map,
            dimension_map=dimension_map,
            semantic=semantic,
            alias_map=alias_map,
            target_alias=target_alias,
            target_table_columns=target_table_columns,
        )

        comparison_basis = logical_node.comparison_basis or request.comparison_basis
        resolved_time_window = self.deps.time_window_resolver.resolve(
            request_time_range=request.time_range,
            logical_time_range=logical_node.time_range,
            step_time_range=step.time_range,
            step_type=step.step_type,
            comparison_basis=comparison_basis,
        )
        if not resolved_time_window.valid:
            return None

        return SQLLogicalStepContext(
            source_context=source_context,
            metric_map=metric_map,
            dimension_map=dimension_map,
            candidate_tables=source_context.candidate_tables,
            table_map=source_context.table_map,
            join_graph=source_context.join_graph,
            requested_metrics=requested_metrics,
            primary_metric_name=primary_metric_name,
            target_table=target_table,
            table_fallback_note=target_resolution.fallback_note,
            dimensions=dimensions,
            runtime_bindings=runtime_bindings,
            compiler_filters=compiler_filters,
            alias_map=alias_map,
            join_clauses=join_clauses,
            target_alias=target_alias,
            target_table_columns=target_table_columns,
            target_tables=list(alias_map.keys()),
            selection=selection,
            comparison_basis=comparison_basis,
            time_range=resolved_time_window.time_range,
        )
