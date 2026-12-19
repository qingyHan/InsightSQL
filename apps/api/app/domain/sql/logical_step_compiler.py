"""Compile one logical-plan node into a SQL draft step."""

from __future__ import annotations

from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.domain.sql.average_threshold_policy import SQLAverageThresholdPolicy
from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_join_context import SQLCompilerJoinContextResolver
from app.domain.sql.compiler_narrative_policy import SQLCompilerNarrativeContext
from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.domain.sql.compiler_predicate_policy import SQLCompilerPredicatePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelectionBuilder
from app.domain.sql.compiler_target import SQLCompilerTargetResolver
from app.domain.sql.compiler_time_window import SQLCompilerTimeWindowResolver
from app.domain.sql.compiler_window import SQLCompilerWindowResolver
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder
from app.domain.sql.having_policy import SQLHavingPolicy
from app.domain.sql.join_planner import SQLJoinPlanner
from app.domain.sql.logical_average_step_builder import (
    SQLLogicalAverageStepBuilder,
    SQLLogicalAverageStepInput,
)
from app.domain.sql.logical_base_step_builder import (
    SQLLogicalBaseStepBuilder,
    SQLLogicalBaseStepInput,
)
from app.domain.sql.logical_parent_step_builder import (
    SQLLogicalParentStepBuilder,
    SQLLogicalParentStepInput,
)
from app.domain.sql.logical_share_step_builder import (
    SQLLogicalShareStepBuilder,
    SQLLogicalShareStepInput,
)
from app.domain.sql.logical_step_context import (
    SQLLogicalStepContextBuilder,
    SQLLogicalStepContextDependencies,
)
from app.domain.sql.logical_window_step_builder import (
    SQLLogicalWindowStepBuilder,
    SQLLogicalWindowStepInput,
)
from app.domain.sql.logical_wrapper_step_builder import (
    SQLLogicalWrapperStepBuilder,
    SQLLogicalWrapperStepInput,
)
from app.domain.sql.multi_source_sql_compiler import MultiSourceSQLCompiler
from app.domain.sql.order_policy import SQLOrderPolicy
from app.domain.sql.parent_breakdown_policy import SQLParentBreakdownPolicy
from app.domain.sql.share_of_total_policy import SQLShareOfTotalPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLLogicalStepCompiler:
    """Domain facade for logical-plan SQL step compilation."""

    def __init__(self) -> None:
        self.contract_service = SQLCompilerContractService()
        self.identifier_policy = SQLCompilerIdentifierPolicy()
        self.join_path_policy = JoinPathPolicy()
        self.join_planner = SQLJoinPlanner(self.join_path_policy)
        self.node_policy = SQLCompilerNodePolicy()
        self.order_policy = SQLOrderPolicy(identifier_policy=self.identifier_policy)
        self.predicate_policy = SQLCompilerPredicatePolicy()
        self.average_threshold_policy = SQLAverageThresholdPolicy(
            identifier_policy=self.identifier_policy
        )
        self.having_policy = SQLHavingPolicy(identifier_policy=self.identifier_policy)
        self.parent_breakdown_policy = SQLParentBreakdownPolicy(
            order_policy=self.order_policy,
            identifier_policy=self.identifier_policy,
        )
        self.share_of_total_policy = SQLShareOfTotalPolicy(
            identifier_policy=self.identifier_policy
        )
        self.wrapper_builder = SQLCompilerWrapperBuilder(
            identifier_policy=self.identifier_policy
        )
        self.target_resolver = SQLCompilerTargetResolver()
        self.selection_builder = SQLCompilerSelectionBuilder()
        self.time_window_resolver = SQLCompilerTimeWindowResolver()
        self.join_context_resolver = SQLCompilerJoinContextResolver(self.join_path_policy)
        self.window_resolver = SQLCompilerWindowResolver(
            self.order_policy,
            identifier_policy=self.identifier_policy,
        )
        self.multi_source_compiler = MultiSourceSQLCompiler()
        self.context_builder = SQLLogicalStepContextBuilder(
            SQLLogicalStepContextDependencies(
                join_path_policy=self.join_path_policy,
                target_resolver=self.target_resolver,
                join_context_resolver=self.join_context_resolver,
                join_planner=self.join_planner,
                selection_builder=self.selection_builder,
                time_window_resolver=self.time_window_resolver,
            )
        )
        self.base_step_builder = SQLLogicalBaseStepBuilder(
            contract_service=self.contract_service,
        )
        self.wrapper_step_builder = SQLLogicalWrapperStepBuilder(
            contract_service=self.contract_service,
            wrapper_builder=self.wrapper_builder,
            identifier_policy=self.identifier_policy,
        )
        self.window_step_builder = SQLLogicalWindowStepBuilder(
            contract_service=self.contract_service,
            wrapper_builder=self.wrapper_builder,
            node_policy=self.node_policy,
            identifier_policy=self.identifier_policy,
        )
        self.average_step_builder = SQLLogicalAverageStepBuilder(
            contract_service=self.contract_service,
            wrapper_builder=self.wrapper_builder,
            average_threshold_policy=self.average_threshold_policy,
            node_policy=self.node_policy,
            identifier_policy=self.identifier_policy,
        )
        self.share_step_builder = SQLLogicalShareStepBuilder(
            contract_service=self.contract_service,
            wrapper_builder=self.wrapper_builder,
            share_of_total_policy=self.share_of_total_policy,
            node_policy=self.node_policy,
            identifier_policy=self.identifier_policy,
        )
        self.parent_step_builder = SQLLogicalParentStepBuilder(
            contract_service=self.contract_service,
            wrapper_builder=self.wrapper_builder,
            parent_breakdown_policy=self.parent_breakdown_policy,
            node_policy=self.node_policy,
            identifier_policy=self.identifier_policy,
        )

    def compile(
        self,
        request: StructuredQueryRequest,
        step: Any,
        logical_node: LogicalPlanNode,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
        *,
        compiled_steps_by_id: dict[str, SqlDraftStep] | None = None,
    ) -> SqlDraftStep | None:
        context = self.context_builder.build(
            request=request,
            step=step,
            logical_node=logical_node,
            grounded_context=grounded_context,
            semantic=semantic,
        )
        if context is None:
            return None

        metric_map = context.metric_map
        dimension_map = context.dimension_map
        requested_metrics = context.requested_metrics
        primary_metric_name = context.primary_metric_name
        dimensions = context.dimensions
        runtime_bindings = context.runtime_bindings
        compiler_filters = context.compiler_filters
        alias_map = context.alias_map
        join_clauses = context.join_clauses
        target_alias = context.target_alias
        target_table_columns = context.target_table_columns
        target_tables = context.target_tables
        selection = context.selection
        select_parts = selection.select_parts
        group_by_parts = selection.group_by_parts
        selected_fields = selection.selected_fields
        sensitive_fields = list(selection.sensitive_fields)
        metric_source_tables = selection.metric_source_tables
        time_column = selection.time_column
        order_metric_alias = selection.order_metric_alias
        time_range = context.time_range

        period_filter_specs = self.multi_source_compiler.period_comparison_metric_filter_specs(
            request,
            logical_node,
            requested_metrics,
        )
        if period_filter_specs and time_range:
            return self._compile_period_comparison_step(
                request=request,
                step=step,
                logical_node=logical_node,
                row_limit=row_limit,
                candidate_tables=context.candidate_tables,
                metric_map=metric_map,
                dimension_map=dimension_map,
                target_table=context.target_table,
                target_table_columns=target_table_columns,
                requested_metrics=requested_metrics,
                dimensions=dimensions,
                time_range=time_range,
                period_filter_specs=period_filter_specs,
            )

        where_parts: list[str] = []
        time_filter = self.time_window_resolver.build_filter(
            time_range=time_range,
            time_column=time_column,
            param_prefix="t_range",
            param_suffix=step.step_id,
        )
        where_parts.extend(time_filter.clauses)
        time_bind_params = time_filter.bind_params

        filter_request = request.model_copy(deep=True)
        filter_request.filters = compiler_filters
        (
            filter_clauses,
            skipped_sensitive_filters,
            masked_sensitive_filters,
            unresolved_filter_dimensions,
            filter_bind_params,
        ) = self.predicate_policy.build_filter_clauses(
            filter_request,
            dimension_map,
            alias_map,
            semantic,
            target_alias,
            target_table_columns,
        )
        where_parts.extend(filter_clauses)
        where_parts.extend(
            self.predicate_policy.build_runtime_filter_clauses(
                runtime_bindings,
                dimension_map,
                alias_map,
                target_alias,
                target_table_columns,
            )
        )
        sensitive_fields.extend(masked_sensitive_filters)
        sensitive_fields = list(dict.fromkeys(sensitive_fields))
        having_clauses, having_bind_params, unresolved_having_metrics = (
            self.having_policy.build_clauses(
                logical_node.having,
                metric_map,
                target_alias,
                target_table_columns,
                step.step_id,
            )
        )
        if logical_node.having and unresolved_having_metrics:
            return None

        order_by_parts = self.order_policy.build_compiler_order_by_parts(
            logical_node.order_by,
            selected_fields,
            order_metric_alias,
            has_group_by=bool(group_by_parts),
        )

        understanding_guardrail = self.node_policy.understanding_guardrail_payload(logical_node)
        wrapper_nodes = self.node_policy.compiler_wrapper_nodes(logical_node)
        compiled_post_node_chain = self.node_policy.compiled_post_node_chain(
            self.node_policy.compiler_post_nodes(logical_node),
            has_metric_filter=bool(having_clauses),
            has_order_by=bool(order_by_parts),
        )
        compiled_dependency_contract = self.contract_service.compiled_dependency_contract(
            logical_node,
            step,
        )
        compiled_dependency_signature = self.contract_service.compiled_dependency_signature(
            compiled_dependency_contract
        )
        compiled_cross_step_input_nodes = list(
            logical_node.metadata.get("_cross_step_input_nodes", [])
            if isinstance(logical_node.metadata, dict)
            else []
        )
        compiled_source_step_graph_contracts = (
            self.contract_service.compiled_source_step_graph_contracts(
                compiled_dependency_contract,
                compiled_steps_by_id or {},
            )
        )
        compiled_source_step_graph_signature = (
            self.contract_service.compiled_source_step_graph_contract_signature(
                compiled_source_step_graph_contracts
            )
        )
        compiled_terminal_node_type = str(logical_node.node_type or "").strip()
        compiled_plan_segment = self.contract_service.compiled_plan_segment_payload(
            step=step,
            logical_node=logical_node,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_dependency_contract=compiled_dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )
        narrative_context = SQLCompilerNarrativeContext(
            where_parts=where_parts,
            compiler_filters=compiler_filters,
            having_clauses=having_clauses,
            metric_source_tables=metric_source_tables,
            sensitive_fields=sensitive_fields,
            skipped_sensitive_dimensions=selection.skipped_sensitive_dimensions,
            skipped_sensitive_filters=skipped_sensitive_filters,
            skipped_unresolved_dimensions=selection.skipped_unresolved_dimensions,
            unresolved_filter_dimensions=unresolved_filter_dimensions,
            table_fallback_note=context.table_fallback_note,
            runtime_bindings=runtime_bindings,
            compiled_dependency_signature=compiled_dependency_signature,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            compiled_source_step_graph_signature=compiled_source_step_graph_signature,
            compiled_plan_segment=compiled_plan_segment,
            understanding_guardrail=understanding_guardrail,
            compiled_post_node_chain=compiled_post_node_chain,
        )
        if logical_node.node_type in {"cte", "subquery"}:
            wrapper_nodes = [
                *wrapper_nodes,
                {
                    "node_id": logical_node.node_id,
                    "node_type": logical_node.node_type,
                    "metadata": dict(logical_node.metadata or {}),
                },
            ]
        window_post_node, trailing_post_nodes = self.node_policy.window_post_chain_payload(
            compiled_post_node_chain
        )
        average_filter_specs = self.average_threshold_policy.filter_specs(
            [*request.metric_filters, *logical_node.having],
            primary_metric_name,
        )

        if (
            wrapper_nodes
            and logical_node.node_type != "window"
            and window_post_node is None
            and not average_filter_specs
        ):
            return self.wrapper_step_builder.build(
                SQLLogicalWrapperStepInput(
                    request=request,
                    step=step,
                    logical_node=logical_node,
                    row_limit=row_limit,
                    select_parts=select_parts,
                    target_table=context.target_table,
                    target_alias=target_alias,
                    join_clauses=join_clauses,
                    where_parts=where_parts,
                    group_by_parts=group_by_parts,
                    having_clauses=having_clauses,
                    order_by_parts=order_by_parts,
                    wrapper_nodes=wrapper_nodes,
                    order_metric_alias=order_metric_alias,
                    selection=selection,
                    sensitive_fields=sensitive_fields,
                    skipped_sensitive_filters=skipped_sensitive_filters,
                    compiler_filters=compiler_filters,
                    filter_clauses=filter_clauses,
                    time_range=time_range,
                    runtime_bindings=runtime_bindings,
                    narrative_context=narrative_context,
                    compiled_post_node_chain=compiled_post_node_chain,
                    compiled_dependency_contract=compiled_dependency_contract,
                    compiled_dependency_signature=compiled_dependency_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_terminal_node_type=compiled_terminal_node_type,
                    compiled_plan_segment=compiled_plan_segment,
                    understanding_guardrail=understanding_guardrail,
                    target_tables=target_tables,
                    filter_bind_params=filter_bind_params,
                    time_bind_params=time_bind_params,
                    having_bind_params=having_bind_params,
                )
            )

        if logical_node.node_type == "window" or window_post_node is not None:
            effective_window_node = window_post_node or {
                "partition_by": list(logical_node.partition_by or []),
                "order_by": [dict(spec) for spec in logical_node.order_by or []],
                "limit": logical_node.limit,
                "window_function": logical_node.metadata.get("window_function")
                if isinstance(logical_node.metadata, dict)
                else None,
                "window_alias": logical_node.metadata.get("window_alias")
                if isinstance(logical_node.metadata, dict)
                else None,
            }
            window_spec = self.window_resolver.resolve(
                request=request,
                logical_node=logical_node,
                effective_window_node=effective_window_node,
                trailing_post_nodes=trailing_post_nodes,
                selected_fields=selected_fields,
                order_metric_alias=order_metric_alias,
                group_by_parts=group_by_parts,
                dimensions=list(logical_node.dimensions or request.dimensions),
            )
            if window_spec is None:
                return None
            return self.window_step_builder.build(
                SQLLogicalWindowStepInput(
                    request=request,
                    step=step,
                    logical_node=logical_node,
                    row_limit=row_limit,
                    select_parts=select_parts,
                    target_table=context.target_table,
                    target_alias=target_alias,
                    join_clauses=join_clauses,
                    where_parts=where_parts,
                    group_by_parts=group_by_parts,
                    having_clauses=having_clauses,
                    wrapper_nodes=wrapper_nodes,
                    trailing_post_nodes=trailing_post_nodes,
                    window_spec=window_spec,
                    selection=selection,
                    sensitive_fields=sensitive_fields,
                    skipped_sensitive_filters=skipped_sensitive_filters,
                    compiler_filters=compiler_filters,
                    filter_clauses=filter_clauses,
                    time_range=time_range,
                    runtime_bindings=runtime_bindings,
                    narrative_context=narrative_context,
                    compiled_post_node_chain=compiled_post_node_chain,
                    compiled_dependency_contract=compiled_dependency_contract,
                    compiled_dependency_signature=compiled_dependency_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_terminal_node_type=compiled_terminal_node_type,
                    compiled_plan_segment=compiled_plan_segment,
                    understanding_guardrail=understanding_guardrail,
                    target_tables=target_tables,
                    filter_bind_params=filter_bind_params,
                    time_bind_params=time_bind_params,
                    having_bind_params=having_bind_params,
                )
            )

        if average_filter_specs and requested_metrics and group_by_parts and selected_fields:
            return self.average_step_builder.build(
                SQLLogicalAverageStepInput(
                    request=request,
                    step=step,
                    logical_node=logical_node,
                    row_limit=row_limit,
                    primary_metric_name=primary_metric_name,
                    average_filter_specs=average_filter_specs,
                    select_parts=select_parts,
                    target_table=context.target_table,
                    target_alias=target_alias,
                    join_clauses=join_clauses,
                    where_parts=where_parts,
                    group_by_parts=group_by_parts,
                    order_by_parts=order_by_parts,
                    selection=selection,
                    sensitive_fields=sensitive_fields,
                    skipped_sensitive_filters=skipped_sensitive_filters,
                    compiler_filters=compiler_filters,
                    filter_clauses=filter_clauses,
                    time_range=time_range,
                    runtime_bindings=runtime_bindings,
                    compiled_post_node_chain=compiled_post_node_chain,
                    compiled_dependency_contract=compiled_dependency_contract,
                    compiled_dependency_signature=compiled_dependency_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_terminal_node_type=compiled_terminal_node_type,
                    compiled_plan_segment=compiled_plan_segment,
                    target_tables=target_tables,
                    filter_bind_params=filter_bind_params,
                    time_bind_params=time_bind_params,
                )
            )

        if (
            request.aggregation_mode == "share_of_total"
            and requested_metrics
            and group_by_parts
            and selected_fields
        ):
            return self.share_step_builder.build(
                SQLLogicalShareStepInput(
                    request=request,
                    step=step,
                    logical_node=logical_node,
                    row_limit=row_limit,
                    primary_metric_name=primary_metric_name,
                    dimensions=dimensions,
                    select_parts=select_parts,
                    target_table=context.target_table,
                    target_alias=target_alias,
                    join_clauses=join_clauses,
                    where_parts=where_parts,
                    group_by_parts=group_by_parts,
                    order_by_parts=order_by_parts,
                    selection=selection,
                    sensitive_fields=sensitive_fields,
                    skipped_sensitive_filters=skipped_sensitive_filters,
                    compiler_filters=compiler_filters,
                    filter_clauses=filter_clauses,
                    time_range=time_range,
                    runtime_bindings=runtime_bindings,
                    compiled_post_node_chain=compiled_post_node_chain,
                    compiled_dependency_contract=compiled_dependency_contract,
                    compiled_dependency_signature=compiled_dependency_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_terminal_node_type=compiled_terminal_node_type,
                    compiled_plan_segment=compiled_plan_segment,
                    target_tables=target_tables,
                    filter_bind_params=filter_bind_params,
                    time_bind_params=time_bind_params,
                )
            )

        parent_context = self._build_parent_field_context(
            request=request,
            logical_node=logical_node,
            dimensions=dimensions,
            requested_metrics=requested_metrics,
            metric_map=metric_map,
            dimension_map=dimension_map,
            alias_map=alias_map,
            target_alias=target_alias,
            target_table_columns=target_table_columns,
            group_by_parts=group_by_parts,
            selected_fields=selected_fields,
            having_clauses=having_clauses,
        )
        if parent_context is not None:
            return self.parent_step_builder.build(
                SQLLogicalParentStepInput(
                    request=request,
                    step=step,
                    logical_node=logical_node,
                    row_limit=row_limit,
                    primary_metric_name=primary_metric_name,
                    parent_dimension=parent_context["parent_dimension"],
                    dimensions=dimensions,
                    select_parts=select_parts,
                    parent_select_parts=parent_context["parent_select_parts"],
                    parent_group_by_parts=parent_context["parent_group_by_parts"],
                    target_table=context.target_table,
                    target_alias=target_alias,
                    join_clauses=join_clauses,
                    where_parts=where_parts,
                    group_by_parts=group_by_parts,
                    selection=selection,
                    sensitive_fields=sensitive_fields,
                    skipped_sensitive_filters=skipped_sensitive_filters,
                    compiler_filters=compiler_filters,
                    filter_clauses=filter_clauses,
                    time_range=time_range,
                    runtime_bindings=runtime_bindings,
                    compiled_post_node_chain=compiled_post_node_chain,
                    compiled_dependency_contract=compiled_dependency_contract,
                    compiled_dependency_signature=compiled_dependency_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_terminal_node_type=compiled_terminal_node_type,
                    compiled_plan_segment=compiled_plan_segment,
                    target_tables=target_tables,
                    filter_bind_params=filter_bind_params,
                    time_bind_params=time_bind_params,
                )
            )

        return self.base_step_builder.build(
            SQLLogicalBaseStepInput(
                request=request,
                step=step,
                logical_node=logical_node,
                row_limit=row_limit,
                select_parts=select_parts,
                target_table=context.target_table,
                target_alias=target_alias,
                join_clauses=join_clauses,
                where_parts=where_parts,
                group_by_parts=group_by_parts,
                having_clauses=having_clauses,
                order_by_parts=order_by_parts,
                dimensions=dimensions,
                selection=selection,
                sensitive_fields=sensitive_fields,
                skipped_sensitive_filters=skipped_sensitive_filters,
                compiler_filters=compiler_filters,
                filter_clauses=filter_clauses,
                time_range=time_range,
                runtime_bindings=runtime_bindings,
                narrative_context=narrative_context,
                compiled_post_node_chain=compiled_post_node_chain,
                compiled_dependency_contract=compiled_dependency_contract,
                compiled_dependency_signature=compiled_dependency_signature,
                compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                compiled_terminal_node_type=compiled_terminal_node_type,
                compiled_plan_segment=compiled_plan_segment,
                understanding_guardrail=understanding_guardrail,
                target_tables=target_tables,
                filter_bind_params=filter_bind_params,
                time_bind_params=time_bind_params,
                having_bind_params=having_bind_params,
            )
        )

    def _compile_period_comparison_step(
        self,
        *,
        request: StructuredQueryRequest,
        step: Any,
        logical_node: LogicalPlanNode,
        row_limit: int,
        candidate_tables: list[dict[str, Any]],
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
        target_table: str,
        target_table_columns: set[str],
        requested_metrics: list[str],
        dimensions: list[str],
        time_range: dict[str, str],
        period_filter_specs: list[dict[str, str]],
    ) -> SqlDraftStep | None:
        if not requested_metrics or not target_table_columns:
            return None
        table_columns = self.multi_source_compiler.candidate_table_columns(candidate_tables)
        source_columns = table_columns.get(target_table) or target_table_columns
        source_to_metrics: dict[str, list[str]] = {target_table: []}
        for metric_name in requested_metrics:
            metric = metric_map.get(metric_name)
            if metric is None or metric.source_table != target_table:
                return None
            source_to_metrics[target_table].append(metric_name)
        if not source_to_metrics[target_table]:
            return None

        dimension_specs: list[tuple[str, str]] = []
        for dimension_name in dimensions:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                return None
            dimension_column = str(dimension.column or "").strip()
            if not dimension_column or dimension_column not in source_columns:
                return None
            dimension_specs.append((dimension_name, dimension_column))

        filter_conditions, filter_bind_params = self.multi_source_compiler.build_filter_conditions(
            request,
            dimension_map,
            table_columns,
            [target_table],
        )
        if filter_conditions is None:
            return None
        metric_internal_aliases = {
            metric_name: f"__m_{index}" for index, metric_name in enumerate(requested_metrics)
        }
        dimension_internal_aliases = {
            dimension_name: f"__d_{index}"
            for index, (dimension_name, _column) in enumerate(dimension_specs)
        }
        return self.multi_source_compiler.compile_period_comparison_step(
            request=request,
            step=step,
            logical_node=logical_node,
            row_limit=row_limit,
            table_columns={**table_columns, target_table: source_columns},
            metric_map=metric_map,
            source_to_metrics=source_to_metrics,
            source_order=[target_table],
            dimension_specs=dimension_specs,
            dimension_internal_aliases=dimension_internal_aliases,
            metric_internal_aliases=metric_internal_aliases,
            filter_conditions=filter_conditions,
            filter_bind_params=filter_bind_params,
            time_range=time_range,
            period_filter_specs=period_filter_specs,
        )

    def _build_parent_field_context(
        self,
        *,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode,
        dimensions: list[str],
        requested_metrics: list[str],
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
        alias_map: dict[str, str],
        target_alias: str,
        target_table_columns: set[str],
        group_by_parts: list[str],
        selected_fields: list[str],
        having_clauses: list[str],
    ) -> dict[str, Any] | None:
        if not (
            self.parent_breakdown_policy.should_compile(
                request,
                dimensions,
                logical_node,
            )
            and requested_metrics
            and len(group_by_parts) >= 2
            and selected_fields
            and not having_clauses
        ):
            return None
        parent_dimension = dimensions[0]
        parent_dimension_def = dimension_map.get(parent_dimension)
        parent_select_parts: list[str] = []
        parent_group_by_parts: list[str] = []
        if parent_dimension_def is not None:
            parent_dimension_alias = self.predicate_policy.resolve_dimension_alias(
                parent_dimension_def.source_table,
                parent_dimension_def.column,
                alias_map,
                target_alias,
                target_table_columns,
            )
            if parent_dimension_alias:
                parent_column = f"{parent_dimension_alias}.{parent_dimension_def.column}"
                parent_select_parts.append(
                    f"{parent_column} AS {self.identifier_policy.safe_identifier(parent_dimension)}"
                )
                parent_group_by_parts.append(parent_column)
        for metric_name in requested_metrics:
            metric = metric_map.get(metric_name)
            if metric is None:
                continue
            qualified_expression = self.identifier_policy.qualify_expression(
                metric.expression,
                target_alias,
                target_table_columns,
            )
            parent_select_parts.append(
                f"{qualified_expression} AS {self.identifier_policy.safe_identifier(metric.name)}"
            )
        if not parent_select_parts or not parent_group_by_parts:
            return None
        return {
            "parent_dimension": parent_dimension,
            "parent_select_parts": parent_select_parts,
            "parent_group_by_parts": parent_group_by_parts,
        }
