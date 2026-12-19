"""Build share-of-total SQL draft steps for logical SQL compilation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelection
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder
from app.domain.sql.share_of_total_policy import SQLShareOfTotalPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    RuntimeBinding,
    SqlDraftStep,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLLogicalShareStepInput:
    request: StructuredQueryRequest
    step: Any
    logical_node: LogicalPlanNode
    row_limit: int
    primary_metric_name: str
    dimensions: list[str]
    select_parts: list[str]
    target_table: str
    target_alias: str
    join_clauses: list[str]
    where_parts: list[str]
    group_by_parts: list[str]
    order_by_parts: list[str]
    selection: SQLCompilerSelection
    sensitive_fields: list[str]
    skipped_sensitive_filters: list[str]
    compiler_filters: list[Any]
    filter_clauses: list[str]
    time_range: dict[str, str] | None
    runtime_bindings: list[RuntimeBinding]
    compiled_post_node_chain: list[dict[str, Any]]
    compiled_dependency_contract: list[dict[str, Any]]
    compiled_dependency_signature: str | None
    compiled_cross_step_input_nodes: list[dict[str, Any]]
    compiled_source_step_graph_contracts: list[dict[str, Any]]
    compiled_source_step_graph_signature: str | None
    compiled_terminal_node_type: str
    compiled_plan_segment: dict[str, Any]
    target_tables: list[str]
    filter_bind_params: dict[str, Any]
    time_bind_params: dict[str, Any]


class SQLLogicalShareStepBuilder:
    def __init__(
        self,
        *,
        contract_service: SQLCompilerContractService | None = None,
        runtime_policy: SQLCompilerRuntimePolicy | None = None,
        wrapper_builder: SQLCompilerWrapperBuilder | None = None,
        share_of_total_policy: SQLShareOfTotalPolicy | None = None,
        node_policy: SQLCompilerNodePolicy | None = None,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()
        self.contract_service = contract_service or SQLCompilerContractService()
        self.runtime_policy = runtime_policy or SQLCompilerRuntimePolicy()
        self.wrapper_builder = wrapper_builder or SQLCompilerWrapperBuilder(
            identifier_policy=self.identifier_policy
        )
        self.share_of_total_policy = share_of_total_policy or SQLShareOfTotalPolicy(
            identifier_policy=self.identifier_policy
        )
        self.node_policy = node_policy or SQLCompilerNodePolicy()

    def build(self, payload: SQLLogicalShareStepInput) -> SqlDraftStep:
        metric_identifier = self.identifier_policy.safe_identifier(payload.primary_metric_name)
        share_alias = self.identifier_policy.safe_identifier("占比")
        active_dimensions = self._active_dimensions(payload)
        share_partition_fields = self.share_of_total_policy.partition_fields(
            active_dimensions,
            payload.request.source_question,
        )
        base_sql = self.wrapper_builder.build_base_sql(
            select_parts=payload.select_parts,
            target_table=payload.target_table,
            target_alias=payload.target_alias,
            join_clauses=payload.join_clauses,
            where_parts=payload.where_parts,
            group_by_parts=payload.group_by_parts,
            having_clauses=[],
        )
        share_expression = f"b.{metric_identifier} * 1.0 / NULLIF(t.__total_metric, 0)"
        share_filter_specs = self.share_of_total_policy.filter_specs(
            [*payload.request.metric_filters, *payload.logical_node.having],
            payload.primary_metric_name,
        )
        share_filter_clauses, share_bind_params = self.share_of_total_policy.filter_clauses(
            share_filter_specs,
            share_expression=share_expression,
            step_id=payload.step.step_id,
        )
        limit_value = self.runtime_policy.effective_row_limit(payload.request, payload.row_limit)
        if payload.logical_node.limit is not None:
            limit_value = max(1, min(payload.logical_node.limit, payload.row_limit))
        share_order_by_parts = self._share_order_by_parts(
            payload,
            share_partition_fields=share_partition_fields,
            share_alias=share_alias,
            metric_identifier=metric_identifier,
        )
        final_compiled_post_node_chain = self.node_policy.compiled_post_node_chain(
            payload.compiled_post_node_chain,
            has_metric_filter=bool(share_filter_clauses),
            has_order_by=bool(share_order_by_parts),
        )
        compiled_wrapper_chain = [{"node_type": "cte", "wrapper_name": "__share_total"}]
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=payload.compiled_terminal_node_type,
            compiled_wrapper_chain=compiled_wrapper_chain,
            compiled_post_node_chain=final_compiled_post_node_chain,
            compiled_dependency_contract=payload.compiled_dependency_contract,
            compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
        )
        sql = self.share_of_total_policy.build_sql(
            base_sql=base_sql,
            metric_identifier=metric_identifier,
            selected_fields=payload.selection.selected_fields,
            share_alias=share_alias,
            share_expression=share_expression,
            share_partition_fields=share_partition_fields,
            share_filter_clauses=share_filter_clauses,
            share_order_by_parts=share_order_by_parts,
            limit_value=limit_value,
        )
        return SqlDraftStep(
            step_id=payload.step.step_id,
            sql=sql,
            rationale=self._build_rationale(
                payload,
                active_dimensions=active_dimensions,
                share_partition_fields=share_partition_fields,
            ),
            execution_mode="sql",
            risk_summary=self._build_risk_summary(
                payload,
                share_partition_fields=share_partition_fields,
                share_filter_clauses=share_filter_clauses,
            ),
            target_tables=payload.target_tables,
            target_fields=[*payload.selection.selected_fields, "占比"],
            risk_level=self.runtime_policy.determine_risk_level(
                has_sensitive_fields=bool(payload.sensitive_fields),
                has_where=bool(payload.where_parts),
                has_skipped_sensitive=bool(
                    payload.selection.skipped_sensitive_dimensions
                    or payload.skipped_sensitive_filters
                ),
                requires_deeper_reasoning=True,
                has_focus_filters=bool(payload.compiler_filters or share_filter_clauses),
            ),
            estimated_scan_level=self.runtime_policy.estimate_scan_level(
                bool(payload.time_range and payload.selection.time_column),
                bool(payload.filter_clauses),
            ),
            sensitive_fields=payload.sensitive_fields,
            runtime_bindings=payload.runtime_bindings,
            derived_spec=self.contract_service.logical_step_derived_spec(
                node_id=payload.logical_node.node_id,
                compiled_node_type="share_of_total",
                compiled_wrapper_chain=compiled_wrapper_chain,
                compiled_post_node_chain=final_compiled_post_node_chain,
                compiled_dependency_contract=payload.compiled_dependency_contract,
                compiled_dependency_signature=payload.compiled_dependency_signature,
                compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
                compiled_source_step_graph_contracts=payload.compiled_source_step_graph_contracts,
                compiled_source_step_graph_signature=payload.compiled_source_step_graph_signature,
                compiled_terminal_node_type=payload.compiled_terminal_node_type,
                compiled_step_graph_signature=compiled_step_graph_signature,
                compiled_plan_segment=payload.compiled_plan_segment,
            ),
            bind_params={
                **payload.filter_bind_params,
                **payload.time_bind_params,
                **share_bind_params,
            },
        )

    def _active_dimensions(self, payload: SQLLogicalShareStepInput) -> list[str]:
        return [
            dimension_name
            for dimension_name in payload.dimensions
            if dimension_name not in payload.selection.skipped_sensitive_dimensions
            and dimension_name not in payload.selection.skipped_unresolved_dimensions
            and dimension_name in payload.selection.selected_fields
        ]

    def _share_order_by_parts(
        self,
        payload: SQLLogicalShareStepInput,
        *,
        share_partition_fields: list[str],
        share_alias: str,
        metric_identifier: str,
    ) -> list[str]:
        if not share_partition_fields:
            return list(payload.order_by_parts)
        return [
            *[
                f"b.{self.identifier_policy.safe_identifier(field_name)} ASC"
                for field_name in share_partition_fields
            ],
            f"{share_alias} DESC",
            f"b.{metric_identifier} DESC",
        ]

    @staticmethod
    def _build_risk_summary(
        payload: SQLLogicalShareStepInput,
        *,
        share_partition_fields: list[str],
        share_filter_clauses: list[str],
    ) -> list[str]:
        risk_summary = [
            "当前 SQL 由 logical_plan compiler 生成。",
            "当前 SQL 使用 CTE 先计算分组指标和总指标，再计算占比并执行占比过滤。",
        ]
        if share_partition_fields:
            risk_summary.append(
                "当前 SQL 按 "
                + "、".join(share_partition_fields)
                + " 作为占比分母分区，避免把各层级构成误算为全局占比。"
            )
        if share_filter_clauses:
            risk_summary.append("当前 SQL 包含占比阈值过滤，请确认比例口径符合业务定义。")
        if not payload.where_parts:
            risk_summary.append("未显式限制时间范围，请确认扫描范围是否符合分析预期")
        if payload.compiled_plan_segment.get("segment_signature"):
            risk_summary.append(
                f"当前步骤对应的 plan segment：{payload.compiled_plan_segment['segment_signature']}。"
            )
        return risk_summary

    @staticmethod
    def _build_rationale(
        payload: SQLLogicalShareStepInput,
        *,
        active_dimensions: list[str],
        share_partition_fields: list[str],
    ) -> str:
        return (
            f"基于 logical_plan 节点 {payload.logical_node.node_id} 编译 {payload.step.name}，"
            f"先按 {', '.join(active_dimensions) or '分组维度'} 聚合"
            f"{payload.primary_metric_name}，再用"
            f"{'、'.join(share_partition_fields) + '内' if share_partition_fields else '总'}"
            f"{payload.primary_metric_name}计算占比。"
        )
