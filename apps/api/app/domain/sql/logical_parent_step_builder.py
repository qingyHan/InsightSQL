"""Build parent-limited breakdown SQL draft steps for logical SQL compilation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelection
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder
from app.domain.sql.parent_breakdown_policy import SQLParentBreakdownPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    RuntimeBinding,
    SqlDraftStep,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLLogicalParentStepInput:
    request: StructuredQueryRequest
    step: Any
    logical_node: LogicalPlanNode
    row_limit: int
    primary_metric_name: str
    parent_dimension: str
    dimensions: list[str]
    select_parts: list[str]
    parent_select_parts: list[str]
    parent_group_by_parts: list[str]
    target_table: str
    target_alias: str
    join_clauses: list[str]
    where_parts: list[str]
    group_by_parts: list[str]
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


class SQLLogicalParentStepBuilder:
    def __init__(
        self,
        *,
        contract_service: SQLCompilerContractService | None = None,
        runtime_policy: SQLCompilerRuntimePolicy | None = None,
        wrapper_builder: SQLCompilerWrapperBuilder | None = None,
        parent_breakdown_policy: SQLParentBreakdownPolicy | None = None,
        node_policy: SQLCompilerNodePolicy | None = None,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()
        self.contract_service = contract_service or SQLCompilerContractService()
        self.runtime_policy = runtime_policy or SQLCompilerRuntimePolicy()
        self.wrapper_builder = wrapper_builder or SQLCompilerWrapperBuilder(
            identifier_policy=self.identifier_policy
        )
        self.parent_breakdown_policy = parent_breakdown_policy or SQLParentBreakdownPolicy(
            identifier_policy=self.identifier_policy
        )
        self.node_policy = node_policy or SQLCompilerNodePolicy()

    def build(self, payload: SQLLogicalParentStepInput) -> SqlDraftStep:
        metric_identifier = self.identifier_policy.safe_identifier(payload.primary_metric_name)
        parent_identifier = self.identifier_policy.safe_identifier(payload.parent_dimension)
        base_sql = self.wrapper_builder.build_base_sql(
            select_parts=payload.select_parts,
            target_table=payload.target_table,
            target_alias=payload.target_alias,
            join_clauses=payload.join_clauses,
            where_parts=payload.where_parts,
            group_by_parts=payload.group_by_parts,
            having_clauses=[],
        )
        parent_sql = self.wrapper_builder.build_base_sql(
            select_parts=payload.parent_select_parts,
            target_table=payload.target_table,
            target_alias=payload.target_alias,
            join_clauses=payload.join_clauses,
            where_parts=payload.where_parts,
            group_by_parts=payload.parent_group_by_parts,
            having_clauses=[],
        )
        parent_order_direction = self.parent_breakdown_policy.order_direction(payload.request)
        parent_limit_param = f"parent_limit_{payload.step.step_id}"
        outer_limit_value = self.runtime_policy.effective_row_limit(
            payload.request.model_copy(update={"result_limit": None}),
            payload.row_limit,
        )
        outer_order_parts = self.parent_breakdown_policy.outer_order_parts(
            parent_identifier=parent_identifier,
            metric_identifier=metric_identifier,
            dimensions=payload.dimensions,
            parent_order_direction=parent_order_direction,
        )
        compiled_wrapper_chain = [{"node_type": "cte", "wrapper_name": "__parent_selection"}]
        final_compiled_post_node_chain = self.node_policy.compiled_post_node_chain(
            payload.compiled_post_node_chain,
            has_metric_filter=False,
            has_order_by=True,
        )
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=payload.compiled_terminal_node_type,
            compiled_wrapper_chain=compiled_wrapper_chain,
            compiled_post_node_chain=final_compiled_post_node_chain,
            compiled_dependency_contract=payload.compiled_dependency_contract,
            compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
        )
        sql = self.parent_breakdown_policy.build_sql(
            base_sql=base_sql,
            parent_sql=parent_sql,
            parent_identifier=parent_identifier,
            metric_identifier=metric_identifier,
            selected_fields=payload.selection.selected_fields,
            outer_order_parts=outer_order_parts,
            parent_order_direction=parent_order_direction,
            parent_limit_param=parent_limit_param,
            outer_limit_value=outer_limit_value,
        )
        return SqlDraftStep(
            step_id=payload.step.step_id,
            sql=sql,
            rationale=self._build_rationale(payload),
            execution_mode="sql",
            risk_summary=self._build_risk_summary(payload),
            target_tables=payload.target_tables,
            target_fields=payload.selection.selected_fields,
            risk_level=self.runtime_policy.determine_risk_level(
                has_sensitive_fields=bool(payload.sensitive_fields),
                has_where=bool(payload.where_parts),
                has_skipped_sensitive=bool(
                    payload.selection.skipped_sensitive_dimensions
                    or payload.skipped_sensitive_filters
                ),
                requires_deeper_reasoning=True,
                has_focus_filters=bool(payload.compiler_filters),
            ),
            estimated_scan_level=self.runtime_policy.estimate_scan_level(
                bool(payload.time_range and payload.selection.time_column),
                bool(payload.filter_clauses),
            ),
            sensitive_fields=payload.sensitive_fields,
            runtime_bindings=payload.runtime_bindings,
            derived_spec=self.contract_service.logical_step_derived_spec(
                node_id=payload.logical_node.node_id,
                compiled_node_type="parent_limited_breakdown",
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
                parent_limit_param: payload.request.result_limit,
            },
        )

    @staticmethod
    def _build_risk_summary(payload: SQLLogicalParentStepInput) -> list[str]:
        risk_summary = [
            "当前 SQL 由 logical_plan compiler 生成。",
            (
                f"当前 SQL 先按父维度 {payload.parent_dimension} 选出 Top {payload.request.result_limit}，"
                "再展开其下级维度明细，避免把父级 TopN 误当作最终结果 LIMIT。"
            ),
        ]
        if not payload.where_parts:
            risk_summary.append("未显式限制时间范围，请确认扫描范围是否符合分析预期")
        if payload.compiled_plan_segment.get("segment_signature"):
            risk_summary.append(
                f"当前步骤对应的 plan segment：{payload.compiled_plan_segment['segment_signature']}。"
            )
        return risk_summary

    @staticmethod
    def _build_rationale(payload: SQLLogicalParentStepInput) -> str:
        return (
            f"基于 logical_plan 节点 {payload.logical_node.node_id} 编译父级 TopN 后展开明细，"
            f"先选择 {payload.parent_dimension} Top {payload.request.result_limit}，"
            f"再返回 {', '.join(payload.dimensions[1:])} 分布。"
        )
