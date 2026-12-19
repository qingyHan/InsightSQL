"""Build the plain/base SQL draft step for logical SQL compilation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_narrative_policy import (
    SQLCompilerNarrativeContext,
    SQLCompilerNarrativePolicy,
)
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelection
from app.models.query_contracts import (
    LogicalPlanNode,
    RuntimeBinding,
    SqlDraftStep,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLLogicalBaseStepInput:
    request: StructuredQueryRequest
    step: Any
    logical_node: LogicalPlanNode
    row_limit: int
    select_parts: list[str]
    target_table: str
    target_alias: str
    join_clauses: list[str]
    where_parts: list[str]
    group_by_parts: list[str]
    having_clauses: list[str]
    order_by_parts: list[str]
    dimensions: list[str]
    selection: SQLCompilerSelection
    sensitive_fields: list[str]
    skipped_sensitive_filters: list[str]
    compiler_filters: list[Any]
    filter_clauses: list[str]
    time_range: dict[str, str] | None
    runtime_bindings: list[RuntimeBinding]
    narrative_context: SQLCompilerNarrativeContext
    compiled_post_node_chain: list[dict[str, Any]]
    compiled_dependency_contract: list[dict[str, Any]]
    compiled_dependency_signature: str | None
    compiled_cross_step_input_nodes: list[dict[str, Any]]
    compiled_source_step_graph_contracts: list[dict[str, Any]]
    compiled_source_step_graph_signature: str | None
    compiled_terminal_node_type: str
    compiled_plan_segment: dict[str, Any]
    understanding_guardrail: dict[str, Any] | None
    target_tables: list[str]
    filter_bind_params: dict[str, Any]
    time_bind_params: dict[str, Any]
    having_bind_params: dict[str, Any]


class SQLLogicalBaseStepBuilder:
    def __init__(
        self,
        *,
        contract_service: SQLCompilerContractService | None = None,
        narrative_policy: SQLCompilerNarrativePolicy | None = None,
        runtime_policy: SQLCompilerRuntimePolicy | None = None,
    ) -> None:
        self.contract_service = contract_service or SQLCompilerContractService()
        self.narrative_policy = narrative_policy or SQLCompilerNarrativePolicy()
        self.runtime_policy = runtime_policy or SQLCompilerRuntimePolicy()

    def build(self, payload: SQLLogicalBaseStepInput) -> SqlDraftStep:
        limit_value = self.runtime_policy.effective_row_limit(payload.request, payload.row_limit)
        if payload.logical_node.limit is not None:
            limit_value = max(1, min(payload.logical_node.limit, payload.row_limit))

        sql = self._build_sql(payload, limit_value)
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=payload.compiled_terminal_node_type,
            compiled_wrapper_chain=[],
            compiled_post_node_chain=payload.compiled_post_node_chain,
            compiled_dependency_contract=payload.compiled_dependency_contract,
            compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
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
                requires_deeper_reasoning=(
                    (
                        not payload.group_by_parts
                        and payload.request.intent_type.value in {"ranking", "reason"}
                    )
                    or len(payload.selection.metric_source_tables) > 1
                ),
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
                compiled_post_node_chain=payload.compiled_post_node_chain,
                compiled_dependency_contract=payload.compiled_dependency_contract,
                compiled_dependency_signature=payload.compiled_dependency_signature,
                compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
                compiled_source_step_graph_contracts=payload.compiled_source_step_graph_contracts,
                compiled_source_step_graph_signature=payload.compiled_source_step_graph_signature,
                compiled_terminal_node_type=payload.compiled_terminal_node_type,
                compiled_step_graph_signature=compiled_step_graph_signature,
                compiled_plan_segment=payload.compiled_plan_segment,
                planning_guardrail=payload.understanding_guardrail,
            ),
            bind_params={
                **payload.filter_bind_params,
                **payload.time_bind_params,
                **payload.having_bind_params,
            },
        )

    @staticmethod
    def _build_sql(payload: SQLLogicalBaseStepInput, limit_value: int) -> str:
        sql_parts = [
            f"SELECT {', '.join(payload.select_parts)}",
            f"FROM {payload.target_table} {payload.target_alias}",
        ]
        sql_parts.extend(payload.join_clauses)
        if payload.where_parts:
            sql_parts.append(f"WHERE {' AND '.join(payload.where_parts)}")
        if payload.group_by_parts:
            sql_parts.append(f"GROUP BY {', '.join(payload.group_by_parts)}")
        if payload.having_clauses:
            sql_parts.append(f"HAVING {' AND '.join(payload.having_clauses)}")
        if payload.order_by_parts:
            sql_parts.append(f"ORDER BY {', '.join(payload.order_by_parts)}")
        sql_parts.append(f"LIMIT {limit_value}")
        return "\n".join(sql_parts)

    def _build_risk_summary(self, payload: SQLLogicalBaseStepInput) -> list[str]:
        risk_summary = ["当前 SQL 由 logical_plan compiler 生成。"]
        common_risk_messages = self.narrative_policy.common_risk_messages(
            payload.narrative_context,
            include_post_node_chain=False,
        )
        if common_risk_messages and common_risk_messages[0].startswith("未显式限制时间范围"):
            risk_summary.append(common_risk_messages.pop(0))
        if not payload.group_by_parts and payload.request.intent_type.value in {
            "ranking",
            "reason",
        }:
            risk_summary.append("当前问题缺少维度拆分，可能影响归因分析深度")
        risk_summary.extend(common_risk_messages)
        if payload.compiled_post_node_chain:
            risk_summary.append(
                "当前 SQL 保留了 logical_plan 的后置算子链："
                + self.narrative_policy.post_node_chain_label(payload.compiled_post_node_chain)
                + "。"
            )
        return risk_summary

    def _build_rationale(self, payload: SQLLogicalBaseStepInput) -> str:
        active_dimensions = [
            dimension_name
            for dimension_name in payload.dimensions
            if dimension_name not in payload.selection.skipped_sensitive_dimensions
            and dimension_name not in payload.selection.skipped_unresolved_dimensions
        ]
        return (
            f"基于 logical_plan 节点 {payload.logical_node.node_id} 编译 {payload.step.name}，"
            f"指标采用 {'、'.join(payload.selection.metric_aliases) or 'record_count'}，"
            f"维度为 {', '.join(active_dimensions) or '无'}。"
            + self.narrative_policy.rationale_suffix(
                payload.narrative_context,
                include_post_node_chain=True,
            )
        )
