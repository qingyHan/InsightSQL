"""Build CTE/subquery wrapped SQL draft steps for logical SQL compilation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_narrative_policy import (
    SQLCompilerNarrativeContext,
    SQLCompilerNarrativePolicy,
)
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelection
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder
from app.models.query_contracts import (
    LogicalPlanNode,
    RuntimeBinding,
    SqlDraftStep,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLLogicalWrapperStepInput:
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
    wrapper_nodes: list[dict[str, Any]]
    order_metric_alias: str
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


class SQLLogicalWrapperStepBuilder:
    def __init__(
        self,
        *,
        contract_service: SQLCompilerContractService | None = None,
        narrative_policy: SQLCompilerNarrativePolicy | None = None,
        runtime_policy: SQLCompilerRuntimePolicy | None = None,
        wrapper_builder: SQLCompilerWrapperBuilder | None = None,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()
        self.contract_service = contract_service or SQLCompilerContractService()
        self.narrative_policy = narrative_policy or SQLCompilerNarrativePolicy()
        self.runtime_policy = runtime_policy or SQLCompilerRuntimePolicy()
        self.wrapper_builder = wrapper_builder or SQLCompilerWrapperBuilder(
            identifier_policy=self.identifier_policy
        )

    def build(self, payload: SQLLogicalWrapperStepInput) -> SqlDraftStep:
        base_sql = self.wrapper_builder.build_base_sql(
            select_parts=payload.select_parts,
            target_table=payload.target_table,
            target_alias=payload.target_alias,
            join_clauses=payload.join_clauses,
            where_parts=payload.where_parts,
            group_by_parts=payload.group_by_parts,
            having_clauses=payload.having_clauses,
        )
        limit_value = payload.logical_node.limit or self.runtime_policy.effective_row_limit(
            payload.request,
            payload.row_limit,
        )
        sql, wrapper_payload, compiled_wrapper_type = self.wrapper_builder.wrap_sql(
            base_sql=base_sql,
            selected_fields=payload.selection.selected_fields,
            order_by_parts=payload.order_by_parts,
            order_metric_alias=payload.order_metric_alias,
            wrapper_nodes=payload.wrapper_nodes,
            limit_value=limit_value,
        )
        compiled_wrapper_chain = self._compiled_wrapper_chain(wrapper_payload)
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=payload.compiled_terminal_node_type,
            compiled_wrapper_chain=compiled_wrapper_chain,
            compiled_post_node_chain=payload.compiled_post_node_chain,
            compiled_dependency_contract=payload.compiled_dependency_contract,
            compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
        )

        return SqlDraftStep(
            step_id=payload.step.step_id,
            sql=sql,
            rationale=self._build_rationale(
                payload,
                compiled_wrapper_type=compiled_wrapper_type,
                wrapper_name=self._wrapper_name(wrapper_payload),
            ),
            execution_mode="sql",
            risk_summary=self._build_risk_summary(
                payload,
                compiled_wrapper_type=compiled_wrapper_type,
            ),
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
                    bool(payload.having_clauses)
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
                compiled_node_type=compiled_wrapper_type,
                compiled_wrapper_chain=compiled_wrapper_chain,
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
                extra=self._wrapper_derived_spec_extra(
                    compiled_wrapper_type,
                    self._wrapper_name(wrapper_payload),
                ),
            ),
            bind_params={
                **payload.filter_bind_params,
                **payload.time_bind_params,
                **payload.having_bind_params,
            },
        )

    def _build_risk_summary(
        self,
        payload: SQLLogicalWrapperStepInput,
        *,
        compiled_wrapper_type: str,
    ) -> list[str]:
        risk_summary = [
            "当前 SQL 由 logical_plan compiler 生成。",
            (
                "当前 SQL 通过 CTE 包装聚合结果，便于后续扩展更复杂的逻辑节点。"
                if compiled_wrapper_type == "cte"
                else "当前 SQL 通过子查询包装聚合结果，便于后续扩展更复杂的逻辑节点。"
            ),
        ]
        risk_summary.extend(
            self.narrative_policy.common_risk_messages(
                payload.narrative_context,
                include_post_node_chain=True,
            )
        )
        return risk_summary

    def _build_rationale(
        self,
        payload: SQLLogicalWrapperStepInput,
        *,
        compiled_wrapper_type: str,
        wrapper_name: str,
    ) -> str:
        return (
            f"基于 logical_plan 节点 {payload.logical_node.node_id} 编译 {payload.step.name}，"
            + (
                f"先在 CTE {wrapper_name} 中收敛明细与聚合，再在外层返回最终结果。"
                if compiled_wrapper_type == "cte"
                else f"先在子查询 {wrapper_name} 中收敛明细与聚合，再在外层返回最终结果。"
            )
            + self.narrative_policy.rationale_suffix(
                payload.narrative_context,
                include_post_node_chain=True,
            )
        )

    @staticmethod
    def _compiled_wrapper_chain(wrapper_payload: dict[str, Any]) -> list[dict[str, Any]]:
        compiled_wrapper_chain = wrapper_payload.get("compiled_wrapper_chain", [])
        if not isinstance(compiled_wrapper_chain, list):
            return []
        return [
            dict(item)
            for item in compiled_wrapper_chain
            if isinstance(item, dict)
        ]

    @staticmethod
    def _wrapper_name(wrapper_payload: dict[str, Any]) -> str:
        return str(wrapper_payload.get("wrapper_name") or "")

    @staticmethod
    def _wrapper_derived_spec_extra(
        compiled_wrapper_type: str,
        wrapper_name: str,
    ) -> dict[str, Any]:
        if compiled_wrapper_type == "cte":
            return {"cte_name": wrapper_name}
        return {"subquery_alias": wrapper_name}
