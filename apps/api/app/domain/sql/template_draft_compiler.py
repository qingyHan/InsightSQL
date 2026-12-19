from __future__ import annotations

from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.domain.sql.compiler_context import SQLCompilerSourceContext
from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_predicate_policy import SQLCompilerPredicatePolicy
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelectionBuilder
from app.domain.sql.compiler_time_window import SQLCompilerTimeWindowResolver
from app.domain.sql.derived_step_builder import SQLDerivedStepBuilder
from app.domain.sql.drilldown_context_policy import SQLDrilldownContextPolicy
from app.domain.sql.join_planner import SQLJoinPlanner
from app.models.query_contracts import (
    LogicalPlanNode,
    QueryPlan,
    RuntimeBinding,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLTemplateDraftCompiler:
    """Deterministic template fallback compiler for SQL draft generation."""

    def __init__(self) -> None:
        self.join_path_policy = JoinPathPolicy()
        self.join_planner = SQLJoinPlanner(self.join_path_policy)
        self.compiler_contract_service = SQLCompilerContractService()
        self.compiler_selection_builder = SQLCompilerSelectionBuilder()
        self.compiler_time_window_resolver = SQLCompilerTimeWindowResolver()
        self.derived_step_builder = SQLDerivedStepBuilder(self.compiler_contract_service)
        self.drilldown_context_policy = SQLDrilldownContextPolicy()
        self.predicate_policy = SQLCompilerPredicatePolicy()
        self.runtime_policy = SQLCompilerRuntimePolicy()

    def compile_draft(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft:
        compiler_context = SQLCompilerSourceContext.from_inputs(
            semantic=semantic,
            grounded_context=grounded_context,
            join_path_policy=self.join_path_policy,
        )
        metric_map = compiler_context.metric_map
        dimension_map = compiler_context.dimension_map
        candidate_tables = compiler_context.candidate_tables
        table_map = compiler_context.table_map
        join_graph = compiler_context.join_graph
        draft_steps: list[SqlDraftStep] = []
        compiled_steps_by_id: dict[str, SqlDraftStep] = {}

        for step in plan.steps:
            requested_metrics = [
                metric_name for metric_name in request.metrics if metric_name in metric_map
            ]
            primary_metric_name = requested_metrics[0] if requested_metrics else "record_count"
            primary_metric = metric_map.get(primary_metric_name)
            target_table: str | None = request.business_object or (
                primary_metric.source_table if primary_metric else None
            )
            if not target_table and candidate_tables:
                target_table = str(candidate_tables[0].get("name") or "")
            table_fallback_note: str | None = None
            available_table_names = {str(t.get("name")) for t in candidate_tables if t.get("name")}
            if target_table not in available_table_names:
                fallback_table = (
                    semantic.default_entity_table
                    if semantic.default_entity_table in available_table_names
                    else None
                )
                if not fallback_table and candidate_tables:
                    fallback_table = str(candidate_tables[0].get("name") or "")
                target_table = fallback_table or "unknown_table"
                table_fallback_note = (
                    f"业务主体表不可用，已自动回退到 {target_table}。"
                    if fallback_table
                    else "业务主体表不可用，当前 SQL 使用 unknown_table 仅用于暴露错误。"
                )
            target_table = SQLCompilerIdentifierPolicy.safe_identifier(target_table)

            if step.step_type in {"aggregate", "comparison_rollup"}:
                compiled_step = self.derived_step_builder.build(
                    step,
                    request,
                    primary_metric_name,
                    compiled_steps_by_id=compiled_steps_by_id,
                )
                draft_steps.append(compiled_step)
                compiled_steps_by_id[compiled_step.step_id] = compiled_step
                continue

            dimensions = list(request.dimensions)
            runtime_bindings: list[RuntimeBinding] = []
            if step.step_type == "drilldown":
                drilldown_dimension = (
                    step.target_dimension
                    or self.drilldown_context_policy.resolve_dimension(request, semantic)
                )
                if drilldown_dimension:
                    dimensions = [drilldown_dimension]
                runtime_bindings = self.drilldown_context_policy.build_runtime_bindings(
                    step, request
                )
            compiled_dependency_contract = (
                self.compiler_contract_service.compiled_dependency_contract(
                    LogicalPlanNode(node_id="template", node_type="aggregate"), step
                )
            )
            compiled_dependency_signature = (
                self.compiler_contract_service.compiled_dependency_signature(
                    compiled_dependency_contract
                )
            )

            filter_dimension_names = [
                item.dimension_name for item in request.filters if item.dimension_name
            ]
            filter_dimension_names.extend(
                binding.target_dimension_name for binding in runtime_bindings
            )
            scope_dimension_names = {
                item.dimension_name for item in request.scoped_filters if item.dimension_name
            }
            scoped_filter_dim_names = [
                item.dimension_name for item in request.scoped_filters if item.dimension_name
            ]
            alias_map, join_clauses = self.join_planner.prepare_joins(
                target_table,
                [*dimensions, *filter_dimension_names, *scoped_filter_dim_names],
                dimension_map,
                join_graph,
                scope_dimension_names=scope_dimension_names,
            )
            target_alias = alias_map.get(target_table, "t0")
            target_table_info = table_map.get(target_table, {})
            target_table_columns = {
                column.get("name")
                for column in target_table_info.get("columns", [])
                if column.get("name")
            }

            target_tables = list(alias_map.keys())
            selection = self.compiler_selection_builder.build(
                dimensions=dimensions,
                requested_metrics=requested_metrics,
                metric_map=metric_map,
                dimension_map=dimension_map,
                semantic=semantic,
                alias_map=alias_map,
                target_alias=target_alias,
                target_table_columns=target_table_columns,
            )
            select_parts = selection.select_parts
            group_by_parts = selection.group_by_parts
            selected_fields = selection.selected_fields
            sensitive_fields = list(selection.sensitive_fields)
            skipped_sensitive_dimensions = selection.skipped_sensitive_dimensions
            skipped_unresolved_dimensions = selection.skipped_unresolved_dimensions
            metric_aliases = selection.metric_aliases
            metric_source_tables = selection.metric_source_tables
            time_column = selection.time_column
            order_metric_alias = selection.order_metric_alias

            resolved_time_window = self.compiler_time_window_resolver.resolve(
                request_time_range=request.time_range,
                step_type=step.step_type,
                comparison_basis=request.comparison_basis,
            )
            time_range = resolved_time_window.time_range

            where_parts: list[str] = []
            time_filter = self.compiler_time_window_resolver.build_filter(
                time_range=time_range,
                time_column=time_column,
                param_prefix="t_range",
                param_suffix=step.step_id,
            )
            where_parts.extend(time_filter.clauses)
            time_bind_params = time_filter.bind_params
            (
                filter_clauses,
                skipped_sensitive_filters,
                masked_sensitive_filters,
                unresolved_filter_dimensions,
                filter_bind_params,
            ) = self.predicate_policy.build_filter_clauses(
                request,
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

            sql_parts = [f"SELECT {', '.join(select_parts)}", f"FROM {target_table} {target_alias}"]
            sql_parts.extend(join_clauses)
            if where_parts:
                sql_parts.append(f"WHERE {' AND '.join(where_parts)}")
            if group_by_parts:
                sql_parts.append(f"GROUP BY {', '.join(group_by_parts)}")
                sql_parts.append(f"ORDER BY {order_metric_alias} DESC")
            sql_parts.append(f"LIMIT {self.runtime_policy.effective_row_limit(request, row_limit)}")
            sql = "\n".join(sql_parts)

            risk_summary = []
            if not where_parts:
                risk_summary.append("未显式限制时间范围，请确认扫描范围是否符合分析预期")
            if not group_by_parts and request.intent_type.value in {"ranking", "reason"}:
                risk_summary.append("当前问题缺少维度拆分，可能影响归因分析深度")
            if request.filters:
                risk_summary.append("当前 SQL 已附带追问/下钻过滤条件，请确认聚焦对象正确")
            if len(metric_source_tables) > 1:
                risk_summary.append(
                    "当前多指标来自不同事实表，系统优先按主指标事实表生成 SQL，建议确认口径一致性。"
                )
            if sensitive_fields:
                risk_summary.append(f"查询命中需脱敏字段：{'、'.join(sensitive_fields)}")
            if skipped_sensitive_dimensions:
                risk_summary.append(f"已移除敏感维度：{'、'.join(skipped_sensitive_dimensions)}")
            if skipped_sensitive_filters:
                risk_summary.append(f"已忽略敏感过滤条件：{'、'.join(skipped_sensitive_filters)}")
            if skipped_unresolved_dimensions:
                risk_summary.append(
                    f"以下维度未找到可用关联路径：{'、'.join(skipped_unresolved_dimensions)}"
                )
            if unresolved_filter_dimensions:
                risk_summary.append(
                    f"以下过滤条件未找到可用关联路径：{'、'.join(unresolved_filter_dimensions)}"
                )
            if table_fallback_note:
                risk_summary.append(table_fallback_note)
            if runtime_bindings:
                risk_summary.append(
                    "该步骤依赖前序结果自动绑定过滤条件，执行时会按上一阶段的顶部对象完成聚焦。"
                )
            if compiled_dependency_signature:
                risk_summary.append(f"当前步骤依赖前序步骤链：{compiled_dependency_signature}。")

            rationale = (
                f"围绕 {target_table} 构建 {step.name}，"
                f"指标采用 {'、'.join(metric_aliases) or 'record_count'}，"
                f"维度为 {', '.join([d for d in dimensions if d not in skipped_sensitive_dimensions and d not in skipped_unresolved_dimensions]) or '无'}。"
                + (
                    f" 依赖链为 {compiled_dependency_signature}。"
                    if compiled_dependency_signature
                    else ""
                )
            )
            draft_steps.append(
                SqlDraftStep(
                    step_id=step.step_id,
                    sql=sql,
                    rationale=rationale,
                    execution_mode="sql",
                    risk_summary=risk_summary,
                    target_tables=target_tables,
                    target_fields=selected_fields,
                    risk_level=self.runtime_policy.determine_risk_level(
                        has_sensitive_fields=bool(sensitive_fields),
                        has_where=bool(where_parts),
                        has_skipped_sensitive=bool(
                            skipped_sensitive_dimensions or skipped_sensitive_filters
                        ),
                        requires_deeper_reasoning=(
                            (
                                not group_by_parts
                                and request.intent_type.value in {"ranking", "reason"}
                            )
                            or len(metric_source_tables) > 1
                        ),
                        has_focus_filters=bool(request.filters),
                    ),
                    estimated_scan_level=self.runtime_policy.estimate_scan_level(
                        bool(time_range and time_column), bool(filter_clauses)
                    ),
                    sensitive_fields=sensitive_fields,
                    runtime_bindings=runtime_bindings,
                    derived_spec={
                        "source": "template_generation",
                        **(
                            {
                                "compiled_dependency_contract": compiled_dependency_contract,
                                "compiled_dependency_signature": compiled_dependency_signature,
                            }
                            if compiled_dependency_contract or compiled_dependency_signature
                            else {}
                        ),
                    },
                    bind_params={**filter_bind_params, **time_bind_params},
                )
            )
            compiled_steps_by_id[draft_steps[-1].step_id] = draft_steps[-1]

        return SqlDraft(approval_required=True, steps=draft_steps)
