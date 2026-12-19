from __future__ import annotations

import re
from typing import Any, cast

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.derived_step_builder import SQLDerivedStepBuilder
from app.domain.sql.logical_plan_step_resolver import SQLLogicalPlanStepResolver
from app.domain.sql.order_policy import SQLOrderPolicy
from app.domain.sql.period_comparison_policy import SQLPeriodComparisonPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class MultiSourceSQLCompiler:
    """Compile multi-source metric SQL with domain-owned policies."""

    def __init__(self) -> None:
        self.contract_service = SQLCompilerContractService()
        self.derived_step_builder = SQLDerivedStepBuilder()
        self.identifier_policy = SQLCompilerIdentifierPolicy()
        self.logical_plan_step_resolver = SQLLogicalPlanStepResolver()
        self.node_policy = SQLCompilerNodePolicy()
        self.order_policy = SQLOrderPolicy()
        self.period_comparison_policy = SQLPeriodComparisonPolicy()
        self.runtime_policy = SQLCompilerRuntimePolicy()

    def compile_draft(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft | None:
        metric_map = {metric.name: metric for metric in semantic.metrics}
        requested_metrics = [name for name in request.metrics if name in metric_map]
        metric_source_tables = {
            metric_map[name].source_table
            for name in requested_metrics
            if metric_map[name].source_table
        }
        if len(requested_metrics) < 2 or len(metric_source_tables) < 2:
            return None

        draft_steps: list[SqlDraftStep] = []
        compiled_steps_by_id: dict[str, SqlDraftStep] = {}
        for step in plan.steps:
            if step.step_type in {"aggregate", "comparison_rollup"}:
                primary_metric_name = requested_metrics[0] if requested_metrics else "record_count"
                compiled_step = self.derived_step_builder.build(
                    step,
                    request,
                    primary_metric_name,
                    compiled_steps_by_id=compiled_steps_by_id,
                )
                draft_steps.append(compiled_step)
                compiled_steps_by_id[compiled_step.step_id] = compiled_step
                continue

            logical_node = None
            if plan.logical_plan is not None:
                logical_node = self.logical_plan_step_resolver.node_for_step(
                    plan.logical_plan, step.step_id
                )
            compiled_multi_source_step = self.compile_metric_step(
                request,
                step,
                logical_node,
                grounded_context,
                semantic,
                row_limit,
            )
            if compiled_multi_source_step is None:
                return None
            draft_steps.append(compiled_multi_source_step)
            compiled_steps_by_id[compiled_multi_source_step.step_id] = compiled_multi_source_step

        if not draft_steps:
            return None
        return SqlDraft(approval_required=True, steps=draft_steps)

    def compile_metric_step(
        self,
        request: StructuredQueryRequest,
        step: Any,
        logical_node: LogicalPlanNode | None,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraftStep | None:
        metric_map = {metric.name: metric for metric in semantic.metrics}
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        candidate_tables = grounded_context.get("candidate_tables", [])
        table_columns = self.candidate_table_columns(candidate_tables)
        available_tables = set(table_columns)

        requested_metrics = [
            metric_name
            for metric_name in (
                logical_node.metrics if logical_node and logical_node.metrics else request.metrics
            )
            if metric_name in metric_map
        ]
        if len(requested_metrics) < 2:
            return None

        source_to_metrics: dict[str, list[str]] = {}
        for metric_name in requested_metrics:
            metric = metric_map[metric_name]
            if metric.source_table not in available_tables:
                return None
            source_to_metrics.setdefault(metric.source_table, []).append(metric_name)
        if len(source_to_metrics) < 2:
            return None

        dimensions = list(
            logical_node.group_by
            if logical_node and logical_node.group_by
            else logical_node.dimensions
            if logical_node and logical_node.dimensions
            else request.dimensions
        )
        dimension_specs: list[tuple[str, str]] = []
        for dimension_name in dimensions:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                return None
            dimension_column = str(dimension.column or "").strip()
            if not dimension_column:
                return None
            for source_table in source_to_metrics:
                if dimension_column not in table_columns.get(source_table, set()):
                    return None
            dimension_specs.append((dimension_name, dimension_column))

        filter_conditions, filter_bind_params = self.build_filter_conditions(
            request,
            dimension_map,
            table_columns,
            source_to_metrics.keys(),
        )
        if filter_conditions is None:
            return None

        source_order = list(source_to_metrics)
        metric_internal_aliases = {
            metric_name: f"__m_{index}" for index, metric_name in enumerate(requested_metrics)
        }
        dimension_internal_aliases = {
            dimension_name: f"__d_{index}"
            for index, (dimension_name, _column) in enumerate(dimension_specs)
        }

        cte_sql_parts: list[str] = []
        bind_params: dict[str, Any] = dict(filter_bind_params)
        source_cte_names: dict[str, str] = {}
        metric_cte_aliases: dict[str, str] = {}
        time_range = (
            request.time_range
            or (logical_node.time_range if logical_node else None)
            or step.time_range
        )
        period_filter_specs = self.period_comparison_metric_filter_specs(
            request,
            logical_node,
            requested_metrics,
        )
        if period_filter_specs and time_range:
            period_step = self.compile_period_comparison_step(
                request=request,
                step=step,
                logical_node=logical_node,
                row_limit=row_limit,
                table_columns=table_columns,
                metric_map=metric_map,
                source_to_metrics=source_to_metrics,
                source_order=source_order,
                dimension_specs=dimension_specs,
                dimension_internal_aliases=dimension_internal_aliases,
                metric_internal_aliases=metric_internal_aliases,
                filter_conditions=filter_conditions,
                filter_bind_params=filter_bind_params,
                time_range=time_range,
                period_filter_specs=period_filter_specs,
            )
            if period_step is not None:
                return period_step

        for source_index, source_table in enumerate(source_order):
            cte_name = f"__metric_src_{source_index}"
            source_cte_names[source_table] = cte_name
            table_alias = "src"
            source_columns = table_columns[source_table]
            select_parts: list[str] = []
            group_by_parts: list[str] = []
            for dimension_name, dimension_column in dimension_specs:
                internal_alias = dimension_internal_aliases[dimension_name]
                select_parts.append(f"{table_alias}.{dimension_column} AS {internal_alias}")
                group_by_parts.append(f"{table_alias}.{dimension_column}")
            for metric_name in source_to_metrics[source_table]:
                metric = metric_map[metric_name]
                internal_alias = metric_internal_aliases[metric_name]
                metric_cte_aliases[metric_name] = f"a{source_index}"
                qualified_expression = self.identifier_policy.qualify_expression(
                    metric.expression, table_alias, source_columns
                )
                select_parts.append(f"{qualified_expression} AS {internal_alias}")

            where_parts: list[str] = []
            if time_range:
                for metric_name in source_to_metrics[source_table]:
                    metric = metric_map[metric_name]
                    time_column = str(metric.default_time_column or "").strip()
                    if time_column and time_column in source_columns:
                        start_param = f"ms_{step.step_id}_{source_index}_start"
                        end_param = f"ms_{step.step_id}_{source_index}_end"
                        where_parts.append(
                            f"{table_alias}.{time_column} >= :{start_param} "
                            f"AND {table_alias}.{time_column} < :{end_param}"
                        )
                        bind_params[start_param] = time_range["start"]
                        bind_params[end_param] = time_range["end"]
                        break
            where_parts.extend(
                clause for table_name, clause in filter_conditions if table_name == source_table
            )

            cte_lines = [
                f"{cte_name} AS (",
                f"  SELECT {', '.join(select_parts)}",
                f"  FROM {source_table} {table_alias}",
            ]
            if where_parts:
                cte_lines.append(f"  WHERE {' AND '.join(where_parts)}")
            if group_by_parts:
                cte_lines.append(f"  GROUP BY {', '.join(group_by_parts)}")
            cte_lines.append(")")
            cte_sql_parts.append("\n".join(cte_lines))

        selected_fields = [
            dimension_name for dimension_name, _ in dimension_specs
        ] + requested_metrics
        joined_select_parts: list[str] = []
        join_sql_lines: list[str] = []
        if dimension_specs:
            key_selects = [
                "SELECT "
                + ", ".join(
                    dimension_internal_aliases[dimension_name]
                    for dimension_name, _ in dimension_specs
                )
                + f" FROM {source_cte_names[source_table]}"
                for source_table in source_order
            ]
            cte_sql_parts.append(
                "__metric_keys AS (\n  " + "\n  UNION\n  ".join(key_selects) + "\n)"
            )
            for dimension_name, _dimension_column in dimension_specs:
                internal_alias = dimension_internal_aliases[dimension_name]
                joined_select_parts.append(
                    f"k.{internal_alias} AS {self.identifier_policy.safe_identifier(dimension_name)}"
                )
            join_sql_lines.append("FROM __metric_keys k")
            for source_index, source_table in enumerate(source_order):
                cte_name = source_cte_names[source_table]
                cte_alias = f"a{source_index}"
                predicates = [
                    f"k.{dimension_internal_aliases[dimension_name]} = "
                    f"{cte_alias}.{dimension_internal_aliases[dimension_name]}"
                    for dimension_name, _dimension_column in dimension_specs
                ]
                join_sql_lines.append(
                    f"LEFT JOIN {cte_name} {cte_alias} ON {' AND '.join(predicates)}"
                )
        else:
            first_source = source_order[0]
            join_sql_lines.append(f"FROM {source_cte_names[first_source]} a0")
            for source_index, source_table in enumerate(source_order[1:], start=1):
                join_sql_lines.append(
                    f"CROSS JOIN {source_cte_names[source_table]} a{source_index}"
                )

        for metric_name in requested_metrics:
            metric_alias = metric_cte_aliases.get(metric_name)
            if not metric_alias:
                return None
            internal_alias = metric_internal_aliases[metric_name]
            joined_select_parts.append(
                f"COALESCE({metric_alias}.{internal_alias}, 0) "
                f"AS {self.identifier_policy.safe_identifier(metric_name)}"
            )

        joined_cte_lines = [
            "__joined_metrics AS (",
            f"  SELECT {', '.join(joined_select_parts)}",
            *[f"  {line}" for line in join_sql_lines],
            ")",
        ]
        cte_sql_parts.append("\n".join(joined_cte_lines))

        metric_filter_clauses, metric_filter_params, unresolved_metric_filters = (
            self.build_joined_metric_filter_clauses(
                request,
                logical_node,
                requested_metrics,
                step.step_id,
            )
        )
        if unresolved_metric_filters:
            return None
        bind_params.update(metric_filter_params)

        source_relation = "__joined_metrics"
        if metric_filter_clauses:
            cte_sql_parts.append(
                "\n".join(
                    [
                        "__filtered_metrics AS (",
                        "  SELECT *",
                        "  FROM __joined_metrics",
                        f"  WHERE {' AND '.join(metric_filter_clauses)}",
                        ")",
                    ]
                )
            )
            source_relation = "__filtered_metrics"

        compiled_post_node_chain = (
            self.node_policy.compiler_post_nodes(logical_node) if logical_node is not None else []
        )
        should_apply_window = self.should_apply_window(
            request, logical_node, compiled_post_node_chain
        )
        if should_apply_window and not any(
            str(item.get("node_type") or "").strip().lower() == "window"
            for item in compiled_post_node_chain
        ):
            window_order_by = (
                self.order_policy.resolve_window_order_by_spec(
                    request,
                    logical_node,
                    selected_fields,
                )
                if logical_node is not None
                else [
                    {
                        "field": requested_metrics[0],
                        "direction": str(request.ranking_order or "desc").upper(),
                    }
                ]
            )
            compiled_post_node_chain = [
                {
                    "node_type": "window",
                    "order_by": window_order_by,
                    **({"limit": request.result_limit} if request.result_limit else {}),
                },
                *[
                    item
                    for item in compiled_post_node_chain
                    if not (
                        request.result_limit is not None
                        and str(item.get("node_type") or "").strip().lower() == "limit"
                    )
                ],
            ]
        limit_value = self.runtime_policy.effective_row_limit(request, row_limit)
        if (
            logical_node is not None
            and logical_node.limit is not None
            and request.result_limit is not None
        ):
            limit_value = max(1, min(logical_node.limit, row_limit))

        final_sql_parts: list[str]
        applied_order_by_parts: list[str] = []
        if should_apply_window:
            window_sql, window_params = self.build_window_select(
                request,
                logical_node,
                source_relation,
                selected_fields,
                requested_metrics,
                step.step_id,
                limit_value,
                compiled_post_node_chain,
            )
            if not window_sql:
                return None
            bind_params.update(window_params)
            final_sql_parts = [window_sql]
        else:
            order_by_parts = self.build_order_by_parts(
                request,
                logical_node,
                selected_fields,
                requested_metrics,
                has_group_by=bool(dimension_specs),
            )
            applied_order_by_parts = list(order_by_parts)
            final_sql_parts = [
                "SELECT *",
                f"FROM {source_relation}",
            ]
            if order_by_parts:
                final_sql_parts.append(f"ORDER BY {', '.join(order_by_parts)}")
            final_sql_parts.append(f"LIMIT {limit_value}")

        sql = "\n".join([f"WITH {',\n'.join(cte_sql_parts)}", *final_sql_parts])
        compiled_dependency_contract = self.contract_service.compiled_dependency_contract(
            logical_node or LogicalPlanNode(node_id="multi_source", node_type="join"),
            step,
        )
        compiled_dependency_signature = self.contract_service.compiled_dependency_signature(
            compiled_dependency_contract
        )
        compiled_cross_step_input_nodes = list(
            logical_node.metadata.get("_cross_step_input_nodes", [])
            if logical_node is not None and isinstance(logical_node.metadata, dict)
            else []
        )
        compiled_source_step_graph_contracts: list[dict[str, Any]] = []
        compiled_source_step_graph_signature = None
        compiled_terminal_node_type = (
            str(logical_node.node_type or "").strip()
            if logical_node is not None
            else "window"
            if should_apply_window
            else "join"
        )
        compiled_wrapper_chain = self.compiled_wrapper_chain(
            uses_window_subquery=should_apply_window,
        )
        final_compiled_post_node_chain = self.compiled_post_node_chain(
            compiled_post_node_chain,
            has_metric_filter=bool(metric_filter_clauses),
            has_order_by=should_apply_window or bool(applied_order_by_parts),
        )
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_wrapper_chain=compiled_wrapper_chain,
            compiled_post_node_chain=final_compiled_post_node_chain,
            compiled_dependency_contract=compiled_dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )
        compiled_plan_segment = self.contract_service.compiled_plan_segment_payload(
            step=step,
            logical_node=logical_node,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_dependency_contract=compiled_dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )

        risk_summary = [
            "当前 SQL 由 multi-source metric compiler 生成。",
            "系统先按各指标来源表独立聚合，再按公共维度合并结果，避免原始事实表 JOIN 造成重复计数。",
        ]
        if not time_range:
            risk_summary.append("未显式限制时间范围，请确认扫描范围是否符合分析预期")
        if metric_filter_clauses:
            risk_summary.append("当前 SQL 包含聚合后过滤，请确认阈值口径与指标定义一致。")
        if should_apply_window:
            if "排名" not in selected_fields:
                selected_fields = [*selected_fields, "排名"]
            risk_summary.append("当前 SQL 在多来源聚合结果上应用窗口函数完成分组排名。")
        if compiled_step_graph_signature:
            risk_summary.append(
                f"当前步骤保留的 step graph 合同：{compiled_step_graph_signature}。"
            )

        rationale = (
            f"针对 {step.name} 检测到多指标来自多个事实表，"
            "改用分表聚合 CTE + 公共维度合并，避免先 JOIN 明细后聚合导致的口径膨胀。"
        )
        return SqlDraftStep(
            step_id=step.step_id,
            sql=sql,
            rationale=rationale,
            execution_mode="sql",
            risk_summary=risk_summary,
            target_tables=source_order,
            target_fields=selected_fields,
            risk_level=self.runtime_policy.determine_risk_level(
                has_sensitive_fields=False,
                has_where=bool(time_range or filter_conditions),
                has_skipped_sensitive=False,
                requires_deeper_reasoning=True,
                has_focus_filters=bool(request.filters),
            ),
            estimated_scan_level=self.runtime_policy.estimate_scan_level(
                bool(time_range), bool(filter_conditions)
            ),
            sensitive_fields=[],
            runtime_bindings=[],
            derived_spec={
                "source": "logical_plan_compiler",
                "compiler_mode": "multi_source_metric_cte",
                "compiled_wrapper_chain": compiled_wrapper_chain,
                "compiled_post_node_chain": final_compiled_post_node_chain,
                "compiled_dependency_contract": compiled_dependency_contract,
                "compiled_dependency_signature": compiled_dependency_signature,
                "compiled_cross_step_input_nodes": compiled_cross_step_input_nodes,
                "compiled_source_step_graph_contracts": compiled_source_step_graph_contracts,
                "compiled_source_step_graph_signature": compiled_source_step_graph_signature,
                "compiled_terminal_node_type": compiled_terminal_node_type,
                "compiled_step_graph_signature": compiled_step_graph_signature,
                "compiled_plan_segment": compiled_plan_segment,
                **({"node_id": logical_node.node_id} if logical_node is not None else {}),
            },
            bind_params=bind_params,
        )

    @staticmethod
    def is_previous_period_threshold_value(value: Any) -> bool:
        return SQLPeriodComparisonPolicy.is_previous_period_threshold_value(value)

    def period_comparison_metric_filter_specs(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        selected_metrics: list[str],
    ) -> list[dict[str, str]]:
        return self.period_comparison_policy.metric_filter_specs(
            request,
            logical_node,
            selected_metrics,
        )

    @staticmethod
    def is_full_month_range(time_range: dict[str, str] | None) -> bool:
        return SQLPeriodComparisonPolicy.is_full_month_range(time_range)

    def period_comparison_metric_labels(
        self,
        metric_name: str,
        time_range: dict[str, str] | None,
        comparison_basis: str | None,
    ) -> tuple[str, str]:
        return self.period_comparison_policy.metric_labels(
            metric_name,
            time_range,
            comparison_basis,
        )

    def previous_comparison_time_range(
        self,
        time_range: dict[str, str] | None,
        comparison_basis: str | None,
    ) -> dict[str, str] | None:
        return self.period_comparison_policy.previous_time_range(
            time_range,
            comparison_basis,
        )

    def compile_period_comparison_step(
        self,
        *,
        request: StructuredQueryRequest,
        step: Any,
        logical_node: LogicalPlanNode | None,
        row_limit: int,
        table_columns: dict[str, set[str]],
        metric_map: dict[str, Any],
        source_to_metrics: dict[str, list[str]],
        source_order: list[str],
        dimension_specs: list[tuple[str, str]],
        dimension_internal_aliases: dict[str, str],
        metric_internal_aliases: dict[str, str],
        filter_conditions: list[tuple[str, str]],
        filter_bind_params: dict[str, Any],
        time_range: dict[str, str],
        period_filter_specs: list[dict[str, str]],
    ) -> SqlDraftStep | None:
        comparison_basis = (
            request.comparison_basis
            or (logical_node.comparison_basis if logical_node else None)
            or "period_over_period"
        )
        previous_time_range = self.previous_comparison_time_range(time_range, comparison_basis)
        if previous_time_range is None:
            return None

        period_filter_metric_names = {item["metric_name"] for item in period_filter_specs}
        cte_sql_parts: list[str] = []
        bind_params: dict[str, Any] = dict(filter_bind_params)
        key_source_ctes: list[str] = []
        join_sources: list[dict[str, str]] = []
        metric_outputs: list[dict[str, str]] = []
        selected_fields = [dimension_name for dimension_name, _ in dimension_specs]
        unsupported_period_filter_metrics: list[str] = []

        for source_index, source_table in enumerate(source_order):
            source_columns = table_columns.get(source_table, set())
            metrics = source_to_metrics[source_table]
            period_metrics: list[str] = []
            regular_metrics: list[str] = []
            for metric_name in metrics:
                metric = metric_map.get(metric_name)
                if metric is None:
                    return None
                time_column = str(metric.default_time_column or "").strip()
                if metric_name in period_filter_metric_names:
                    if time_column and time_column in source_columns:
                        period_metrics.append(metric_name)
                    else:
                        unsupported_period_filter_metrics.append(metric_name)
                        regular_metrics.append(metric_name)
                    continue
                regular_metrics.append(metric_name)

            for period_kind, period_range in [
                ("current", time_range),
                ("previous", previous_time_range),
            ]:
                if not period_metrics:
                    continue
                cte_name = f"__period_src_{source_index}_{period_kind}"
                key_source_ctes.append(cte_name)
                table_alias = "src"
                select_parts: list[str] = []
                group_by_parts: list[str] = []
                for dimension_name, dimension_column in dimension_specs:
                    internal_alias = dimension_internal_aliases[dimension_name]
                    select_parts.append(f"{table_alias}.{dimension_column} AS {internal_alias}")
                    group_by_parts.append(f"{table_alias}.{dimension_column}")
                where_parts = [
                    clause for table_name, clause in filter_conditions if table_name == source_table
                ]
                for metric_name in period_metrics:
                    metric = metric_map[metric_name]
                    time_column = str(metric.default_time_column or "").strip()
                    start_param = f"pc_{step.step_id}_{source_index}_{period_kind}_start"
                    end_param = f"pc_{step.step_id}_{source_index}_{period_kind}_end"
                    where_parts.append(
                        f"{table_alias}.{time_column} >= :{start_param} "
                        f"AND {table_alias}.{time_column} < :{end_param}"
                    )
                    bind_params[start_param] = period_range["start"]
                    bind_params[end_param] = period_range["end"]
                    internal_alias = f"{metric_internal_aliases[metric_name]}_{period_kind}"
                    qualified_expression = self.identifier_policy.qualify_expression(
                        metric.expression, table_alias, source_columns
                    )
                    select_parts.append(f"{qualified_expression} AS {internal_alias}")
                    current_label, previous_label = self.period_comparison_metric_labels(
                        metric_name,
                        time_range,
                        comparison_basis,
                    )
                    output_label = current_label if period_kind == "current" else previous_label
                    metric_outputs.append(
                        {
                            "metric_name": metric_name,
                            "period_kind": period_kind,
                            "source_alias": f"a{len(join_sources)}",
                            "internal_alias": internal_alias,
                            "output_label": output_label,
                        }
                    )
                    if output_label not in selected_fields:
                        selected_fields.append(output_label)
                cte_lines = [
                    f"{cte_name} AS (",
                    f"  SELECT {', '.join(select_parts)}",
                    f"  FROM {source_table} {table_alias}",
                ]
                if where_parts:
                    cte_lines.append(f"  WHERE {' AND '.join(where_parts)}")
                if group_by_parts:
                    cte_lines.append(f"  GROUP BY {', '.join(group_by_parts)}")
                cte_lines.append(")")
                cte_sql_parts.append("\n".join(cte_lines))
                join_sources.append(
                    {"cte_name": cte_name, "alias": metric_outputs[-1]["source_alias"]}
                )

            if regular_metrics:
                cte_name = f"__period_src_{source_index}_regular"
                key_source_ctes.append(cte_name)
                table_alias = "src"
                select_parts = []
                group_by_parts = []
                for dimension_name, dimension_column in dimension_specs:
                    internal_alias = dimension_internal_aliases[dimension_name]
                    select_parts.append(f"{table_alias}.{dimension_column} AS {internal_alias}")
                    group_by_parts.append(f"{table_alias}.{dimension_column}")
                where_parts = [
                    clause for table_name, clause in filter_conditions if table_name == source_table
                ]
                for metric_name in regular_metrics:
                    metric = metric_map[metric_name]
                    time_column = str(metric.default_time_column or "").strip()
                    if time_column and time_column in source_columns:
                        start_param = f"pc_{step.step_id}_{source_index}_regular_start"
                        end_param = f"pc_{step.step_id}_{source_index}_regular_end"
                        where_parts.append(
                            f"{table_alias}.{time_column} >= :{start_param} "
                            f"AND {table_alias}.{time_column} < :{end_param}"
                        )
                        bind_params[start_param] = time_range["start"]
                        bind_params[end_param] = time_range["end"]
                    internal_alias = metric_internal_aliases[metric_name]
                    qualified_expression = self.identifier_policy.qualify_expression(
                        metric.expression, table_alias, source_columns
                    )
                    select_parts.append(f"{qualified_expression} AS {internal_alias}")
                    metric_outputs.append(
                        {
                            "metric_name": metric_name,
                            "period_kind": "regular",
                            "source_alias": f"a{len(join_sources)}",
                            "internal_alias": internal_alias,
                            "output_label": metric_name,
                        }
                    )
                    if metric_name not in selected_fields:
                        selected_fields.append(metric_name)
                cte_lines = [
                    f"{cte_name} AS (",
                    f"  SELECT {', '.join(select_parts)}",
                    f"  FROM {source_table} {table_alias}",
                ]
                if where_parts:
                    cte_lines.append(f"  WHERE {' AND '.join(where_parts)}")
                if group_by_parts:
                    cte_lines.append(f"  GROUP BY {', '.join(group_by_parts)}")
                cte_lines.append(")")
                cte_sql_parts.append("\n".join(cte_lines))
                join_sources.append(
                    {"cte_name": cte_name, "alias": metric_outputs[-1]["source_alias"]}
                )

        supported_period_filter_specs = [
            item
            for item in period_filter_specs
            if item["metric_name"] not in unsupported_period_filter_metrics
        ]
        if not supported_period_filter_specs:
            return None
        if not cte_sql_parts or not key_source_ctes or not join_sources:
            return None

        key_selects = [
            "SELECT "
            + ", ".join(
                dimension_internal_aliases[dimension_name] for dimension_name, _ in dimension_specs
            )
            + f" FROM {cte_name}"
            for cte_name in key_source_ctes
        ]
        cte_sql_parts.append("__period_keys AS (\n  " + "\n  UNION\n  ".join(key_selects) + "\n)")
        joined_select_parts = [
            f"k.{dimension_internal_aliases[dimension_name]} "
            f"AS {self.identifier_policy.safe_identifier(dimension_name)}"
            for dimension_name, _ in dimension_specs
        ]
        for output in metric_outputs:
            joined_select_parts.append(
                f"COALESCE({output['source_alias']}.{output['internal_alias']}, 0) "
                f"AS {self.identifier_policy.safe_identifier(output['output_label'])}"
            )
        join_sql_lines = ["FROM __period_keys k"]
        for join_source in join_sources:
            predicates = [
                f"k.{dimension_internal_aliases[dimension_name]} = "
                f"{join_source['alias']}.{dimension_internal_aliases[dimension_name]}"
                for dimension_name, _dimension_column in dimension_specs
            ]
            join_sql_lines.append(
                f"LEFT JOIN {join_source['cte_name']} {join_source['alias']} "
                f"ON {' AND '.join(predicates)}"
            )
        cte_sql_parts.append(
            "\n".join(
                [
                    "__period_joined_metrics AS (",
                    f"  SELECT {', '.join(joined_select_parts)}",
                    *[f"  {line}" for line in join_sql_lines],
                    ")",
                ]
            )
        )

        comparison_clauses: list[str] = []
        change_select_parts: list[str] = []
        order_by_parts: list[str] = []
        emit_change_metric = self.should_emit_period_change_metric(request)
        for spec in supported_period_filter_specs:
            current_label, previous_label = self.period_comparison_metric_labels(
                spec["metric_name"],
                time_range,
                comparison_basis,
            )
            current_identifier = self.identifier_policy.safe_identifier(current_label)
            previous_identifier = self.identifier_policy.safe_identifier(previous_label)
            comparison_clauses.append(
                f"{current_identifier} {spec['operator']} {previous_identifier}"
            )
            change_label = f"{spec['metric_name']}变化"
            change_identifier = self.identifier_policy.safe_identifier(change_label)
            change_expression = f"({current_identifier} - {previous_identifier})"
            if emit_change_metric:
                change_select_parts.append(f"{change_expression} AS {change_identifier}")
                if change_label not in selected_fields:
                    selected_fields.append(change_label)
            if not order_by_parts:
                direction = "ASC" if spec["operator"] in {"<", "<="} else "DESC"
                order_by_field = change_identifier if emit_change_metric else current_identifier
                order_by_parts.append(f"{order_by_field} {direction}")

        limit_value = self.runtime_policy.effective_row_limit(request, row_limit)
        if (
            logical_node is not None
            and logical_node.limit is not None
            and request.result_limit is not None
        ):
            limit_value = max(1, min(logical_node.limit, row_limit))
        select_clause = "*" if not change_select_parts else "*, " + ", ".join(change_select_parts)
        final_sql_parts = [
            f"SELECT {select_clause}",
            "FROM __period_joined_metrics",
            f"WHERE {' AND '.join(comparison_clauses)}",
        ]
        if order_by_parts:
            final_sql_parts.append(f"ORDER BY {', '.join(order_by_parts)}")
        final_sql_parts.append(f"LIMIT {limit_value}")
        sql = "\n".join([f"WITH {',\n'.join(cte_sql_parts)}", *final_sql_parts])

        terminal_node = logical_node or LogicalPlanNode(
            node_id="multi_source_period_comparison", node_type="aggregate"
        )
        compiled_dependency_contract = self.contract_service.compiled_dependency_contract(
            terminal_node, step
        )
        compiled_dependency_signature = self.contract_service.compiled_dependency_signature(
            compiled_dependency_contract
        )
        compiled_cross_step_input_nodes = list(
            logical_node.metadata.get("_cross_step_input_nodes", [])
            if logical_node is not None and isinstance(logical_node.metadata, dict)
            else []
        )
        compiled_wrapper_chain = [{"node_type": "cte", "wrapper_name": "__period_joined_metrics"}]
        final_compiled_post_node_chain = self.compiled_post_node_chain(
            self.node_policy.compiler_post_nodes(logical_node) if logical_node is not None else [],
            has_metric_filter=True,
            has_order_by=bool(order_by_parts),
        )
        compiled_terminal_node_type = (
            str(logical_node.node_type or "aggregate").strip()
            if logical_node is not None
            else "aggregate"
        )
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_wrapper_chain=compiled_wrapper_chain,
            compiled_post_node_chain=final_compiled_post_node_chain,
            compiled_dependency_contract=compiled_dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )
        compiled_plan_segment = self.contract_service.compiled_plan_segment_payload(
            step=step,
            logical_node=terminal_node,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_dependency_contract=compiled_dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )
        risk_summary = [
            "当前 SQL 由 multi-source period comparison compiler 生成。",
            "系统先按当前期与基线期分别聚合可对比指标，再与快照/非时序指标按公共维度合并。",
        ]
        if unsupported_period_filter_metrics:
            risk_summary.append(
                "以下指标缺少可用时间列，无法执行上一周期方向过滤，已按当前快照指标输出："
                + "、".join(dict.fromkeys(unsupported_period_filter_metrics))
            )
        if compiled_step_graph_signature:
            risk_summary.append(
                f"当前步骤保留的 step graph 合同：{compiled_step_graph_signature}。"
            )

        return SqlDraftStep(
            step_id=step.step_id,
            sql=sql,
            rationale=(
                f"针对 {step.name} 检测到跨周期指标条件，"
                "改用当前期/基线期分表聚合 CTE，再按公共维度合并并筛选方向变化。"
            ),
            execution_mode="sql",
            risk_summary=risk_summary,
            target_tables=source_order,
            target_fields=selected_fields,
            risk_level=self.runtime_policy.determine_risk_level(
                has_sensitive_fields=False,
                has_where=True,
                has_skipped_sensitive=False,
                requires_deeper_reasoning=True,
                has_focus_filters=bool(request.filters),
            ),
            estimated_scan_level=self.runtime_policy.estimate_scan_level(
                True, bool(filter_conditions)
            ),
            sensitive_fields=[],
            runtime_bindings=[],
            derived_spec={
                "source": "logical_plan_compiler",
                "compiler_mode": "multi_source_period_comparison_cte",
                "compiled_wrapper_chain": compiled_wrapper_chain,
                "compiled_post_node_chain": final_compiled_post_node_chain,
                "compiled_dependency_contract": compiled_dependency_contract,
                "compiled_dependency_signature": compiled_dependency_signature,
                "compiled_cross_step_input_nodes": compiled_cross_step_input_nodes,
                "compiled_source_step_graph_contracts": [],
                "compiled_source_step_graph_signature": None,
                "compiled_terminal_node_type": compiled_terminal_node_type,
                "compiled_step_graph_signature": compiled_step_graph_signature,
                "compiled_plan_segment": compiled_plan_segment,
                **({"node_id": logical_node.node_id} if logical_node is not None else {}),
            },
            bind_params=bind_params,
        )

    @staticmethod
    def should_emit_period_change_metric(request: StructuredQueryRequest) -> bool:
        return SQLPeriodComparisonPolicy.should_emit_change_metric(request)

    @staticmethod
    def candidate_table_columns(candidate_tables: list[dict[str, Any]]) -> dict[str, set[str]]:
        table_columns: dict[str, set[str]] = {}
        for table in candidate_tables:
            if not isinstance(table, dict) or not table.get("name"):
                continue
            table_columns[str(table["name"])] = {
                str(column.get("name"))
                for column in table.get("columns", [])
                if isinstance(column, dict) and column.get("name")
            }
        return table_columns

    def build_filter_conditions(
        self,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
        table_columns: dict[str, set[str]],
        source_tables: Any,
    ) -> tuple[list[tuple[str, str]], dict[str, Any]] | tuple[None, dict[str, Any]]:
        conditions: list[tuple[str, str]] = []
        bind_params: dict[str, Any] = {}
        source_table_list = [str(table_name) for table_name in source_tables if str(table_name)]
        allowed_operators = {"=", "!=", ">", "<", ">=", "<=", "LIKE", "IN"}
        for filter_index, item in enumerate([*request.filters, *request.scoped_filters]):
            dimension = dimension_map.get(item.dimension_name)
            if dimension is None:
                return None, {}
            column = str(dimension.column or "").strip()
            if not column:
                return None, {}
            operator = str(item.operator or "=").strip()
            normalized_operator = (
                operator.upper() if operator.upper() in {"LIKE", "IN"} else operator
            )
            if normalized_operator not in allowed_operators:
                return None, {}
            for source_index, source_table in enumerate(source_table_list):
                if column not in table_columns.get(source_table, set()):
                    return None, {}
                param_prefix = f"ms_f_{filter_index}_{source_index}"
                if normalized_operator == "IN":
                    if not isinstance(item.value, list) or not item.value:
                        return None, {}
                    param_names: list[str] = []
                    for value_index, value in enumerate(item.value):
                        param_name = f"{param_prefix}_{value_index}"
                        bind_params[param_name] = value
                        param_names.append(f":{param_name}")
                    conditions.append((source_table, f"src.{column} IN ({', '.join(param_names)})"))
                else:
                    param_name = param_prefix
                    bind_params[param_name] = item.value
                    conditions.append(
                        (source_table, f"src.{column} {normalized_operator} :{param_name}")
                    )
        return conditions, bind_params

    def build_joined_metric_filter_clauses(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        selected_metrics: list[str],
        step_id: str,
    ) -> tuple[list[str], dict[str, Any], list[str]]:
        clauses: list[str] = []
        bind_params: dict[str, Any] = {}
        unresolved: list[str] = []
        allowed_operators = {"=", "!=", ">", "<", ">=", "<="}

        specs: list[dict[str, Any]] = [
            {
                "metric_name": item.metric_name,
                "operator": item.operator,
                "value": item.value,
            }
            for item in request.metric_filters
        ]
        if logical_node is not None:
            specs.extend(dict(item) for item in logical_node.having if isinstance(item, dict))

        for index, spec in enumerate(specs):
            metric_name = str(spec.get("metric_name") or spec.get("field") or "").strip()
            if metric_name not in selected_metrics:
                unresolved.append(metric_name or f"metric_filter_{index}")
                continue
            operator = str(spec.get("operator") or "=").strip().upper()
            if operator not in allowed_operators or spec.get("value") is None:
                unresolved.append(metric_name)
                continue
            param_name = f"ms_h_{step_id}_{index}"
            clauses.append(f"{self.identifier_policy.safe_identifier(metric_name)} {operator} :{param_name}")
            bind_params[param_name] = spec.get("value")
        return clauses, bind_params, unresolved

    def should_apply_window(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        compiled_post_node_chain: list[dict[str, Any]],
    ) -> bool:
        if self.ranking_output_requested(request):
            return True
        if (
            request.ranking_window_function
            and request.result_limit
            and (request.partition_dimensions or request.intent_type.value == "ranking")
        ):
            return True
        if logical_node is not None and logical_node.node_type == "window":
            return True
        return any(
            str(item.get("node_type") or "").strip().lower() == "window"
            for item in compiled_post_node_chain
        )

    @staticmethod
    def ranking_output_requested(request: StructuredQueryRequest) -> bool:
        intent_value = getattr(request.intent_type, "value", request.intent_type)
        if str(intent_value or "").lower() != "ranking":
            return False
        if request.result_limit or request.ranking_window_function:
            return True
        question = str(request.source_question or "")
        return bool(re.search(r"(?:排名|名次|排第|第\s*\d+\s*名)", question))

    def build_order_by_parts(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        selected_fields: list[str],
        requested_metrics: list[str],
        *,
        has_group_by: bool,
    ) -> list[str]:
        order_by_spec = logical_node.order_by if logical_node is not None else []
        order_parts = self.order_policy.build_compiler_order_by_parts(
            order_by_spec,
            selected_fields,
            requested_metrics[0] if requested_metrics else "",
            has_group_by=has_group_by,
        )
        question_order_parts = self.order_policy.question_order_by_for_metrics(
            request,
            requested_metrics,
            selected_fields,
        )
        if question_order_parts:
            return question_order_parts
        return order_parts

    @staticmethod
    def compiled_wrapper_chain(*, uses_window_subquery: bool) -> list[dict[str, Any]]:
        chain: list[dict[str, Any]] = [{"node_type": "cte", "wrapper_name": "__metric_sources"}]
        if uses_window_subquery:
            chain.append({"node_type": "subquery", "wrapper_name": "ranked_metrics"})
        return chain

    def compiled_post_node_chain(
        self,
        base_chain: list[dict[str, Any]],
        *,
        has_metric_filter: bool,
        has_order_by: bool,
    ) -> list[dict[str, Any]]:
        return cast(
            list[dict[str, Any]],
            self.node_policy.compiled_post_node_chain(
                base_chain,
                has_metric_filter=has_metric_filter,
                has_order_by=has_order_by,
            ),
        )

    def post_chain_sort_order_by_parts_for_ranking(
        self,
        request: StructuredQueryRequest,
        post_nodes: list[dict[str, Any]],
        selected_fields: list[str],
        requested_metrics: list[str],
    ) -> list[str]:
        primary_metric = requested_metrics[0] if requested_metrics else ""
        question_order_parts = self.order_policy.question_order_by_for_metrics(
            request,
            requested_metrics,
            selected_fields,
        )
        if question_order_parts:
            return self.order_policy.secondary_order_by_parts(
                question_order_parts,
                primary_metric,
            )
        post_order_parts = self.order_policy.post_chain_sort_order_by_parts(
            post_nodes,
            selected_fields,
            primary_metric,
        )
        if post_order_parts:
            return self.order_policy.secondary_order_by_parts(
                post_order_parts,
                primary_metric,
            )
        return []

    def build_window_select(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        source_relation: str,
        selected_fields: list[str],
        requested_metrics: list[str],
        step_id: str,
        limit_value: int,
        compiled_post_node_chain: list[dict[str, Any]],
    ) -> tuple[str | None, dict[str, Any]]:
        window_node, trailing_post_nodes = self.node_policy.window_post_chain_payload(
            compiled_post_node_chain
        )
        if window_node is None and self.ranking_output_requested(request):
            trailing_post_nodes = compiled_post_node_chain
        partition_fields = (
            request.partition_dimensions
            or (window_node or {}).get("partition_by")
            or (logical_node.partition_by if logical_node is not None else [])
            or []
        )
        safe_identifier = self.identifier_policy.safe_identifier
        partition_by_parts = [
            safe_identifier(field_name)
            for field_name in partition_fields
            if isinstance(field_name, str) and field_name in selected_fields
        ]
        order_by_spec = (
            self.order_policy.resolve_window_order_by_spec(request, logical_node, selected_fields)
            if logical_node is not None
            else [
                {
                    "field": requested_metrics[0],
                    "direction": str(request.ranking_order or "desc").upper(),
                }
            ]
        )
        window_order_by_parts = self.order_policy.build_compiler_order_by_parts(
            order_by_spec,
            selected_fields,
            requested_metrics[0] if requested_metrics else "",
            has_group_by=True,
        )
        if not window_order_by_parts:
            return None, {}
        window_function = (
            str(
                request.ranking_window_function
                or (window_node or {}).get("window_function")
                or (
                    logical_node.metadata.get("window_function")
                    if logical_node is not None and isinstance(logical_node.metadata, dict)
                    else None
                )
                or "rank"
            )
            .strip()
            .lower()
        )
        window_function_sql = {
            "row_number": "ROW_NUMBER",
            "rank": "RANK",
            "dense_rank": "DENSE_RANK",
        }.get(window_function)
        if not window_function_sql:
            return None, {}
        rank_limit = (
            (window_node or {}).get("limit")
            or (logical_node.limit if logical_node is not None else None)
            or request.result_limit
        )
        if request.result_limit is None:
            rank_limit = None
        rank_param_name = f"ms_w_{step_id}_rank_limit"
        over_clause = (
            f"PARTITION BY {', '.join(partition_by_parts)} ORDER BY {', '.join(window_order_by_parts)}"
            if partition_by_parts
            else f"ORDER BY {', '.join(window_order_by_parts)}"
        )
        outer_order_parts = self.post_chain_sort_order_by_parts_for_ranking(
            request,
            trailing_post_nodes,
            selected_fields,
            requested_metrics,
        )
        rank_identifier = safe_identifier("排名")
        if not outer_order_parts:
            outer_order_parts = [f"{rank_identifier} ASC"]
            for part in [*partition_by_parts, *window_order_by_parts]:
                if part not in outer_order_parts:
                    outer_order_parts.append(part)
        selected_sql = ", ".join(safe_identifier(field_name) for field_name in selected_fields)
        outer_fields = [*selected_fields, "排名"]
        outer_selected_sql = ", ".join(safe_identifier(field_name) for field_name in outer_fields)
        where_clause = f"WHERE {rank_identifier} <= :{rank_param_name}" if rank_limit is not None else ""
        sql = "\n".join(
            [
                line
                for line in [
                    f"SELECT {outer_selected_sql}",
                    "FROM (",
                    f"  SELECT {selected_sql}, {window_function_sql}() OVER ({over_clause}) AS {rank_identifier}",
                    f"  FROM {source_relation}",
                    ") ranked_metrics",
                    where_clause,
                    f"ORDER BY {', '.join(outer_order_parts)}",
                    f"LIMIT {limit_value}",
                ]
                if line
            ]
        )
        return sql, {rank_param_name: int(rank_limit)} if rank_limit is not None else {}
