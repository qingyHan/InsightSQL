"""Build window-function SQL draft steps for logical SQL compilation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.compiler_narrative_policy import (
    SQLCompilerNarrativeContext,
    SQLCompilerNarrativePolicy,
)
from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.domain.sql.compiler_runtime_policy import SQLCompilerRuntimePolicy
from app.domain.sql.compiler_selection import SQLCompilerSelection
from app.domain.sql.compiler_window import SQLCompilerWindowSpec
from app.domain.sql.compiler_wrapper_builder import SQLCompilerWrapperBuilder
from app.models.query_contracts import (
    LogicalPlanNode,
    RuntimeBinding,
    SqlDraftStep,
    StructuredQueryRequest,
)


@dataclass(frozen=True)
class SQLLogicalWindowStepInput:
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
    wrapper_nodes: list[dict[str, Any]]
    trailing_post_nodes: list[dict[str, Any]]
    window_spec: SQLCompilerWindowSpec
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


class SQLLogicalWindowStepBuilder:
    def __init__(
        self,
        *,
        contract_service: SQLCompilerContractService | None = None,
        narrative_policy: SQLCompilerNarrativePolicy | None = None,
        runtime_policy: SQLCompilerRuntimePolicy | None = None,
        wrapper_builder: SQLCompilerWrapperBuilder | None = None,
        node_policy: SQLCompilerNodePolicy | None = None,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()
        self.contract_service = contract_service or SQLCompilerContractService()
        self.narrative_policy = narrative_policy or SQLCompilerNarrativePolicy()
        self.runtime_policy = runtime_policy or SQLCompilerRuntimePolicy()
        self.wrapper_builder = wrapper_builder or SQLCompilerWrapperBuilder(
            identifier_policy=self.identifier_policy
        )
        self.node_policy = node_policy or SQLCompilerNodePolicy()

    def build(self, payload: SQLLogicalWindowStepInput) -> SqlDraftStep:
        sql_parts_payload = self._build_sql(payload)
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=payload.compiled_terminal_node_type,
            compiled_wrapper_chain=sql_parts_payload["compiled_wrapper_chain"],
            compiled_post_node_chain=payload.compiled_post_node_chain,
            compiled_dependency_contract=payload.compiled_dependency_contract,
            compiled_cross_step_input_nodes=payload.compiled_cross_step_input_nodes,
        )
        return SqlDraftStep(
            step_id=payload.step.step_id,
            sql=str(sql_parts_payload["sql"]),
            rationale=self._build_rationale(
                payload,
                compiled_wrapper_type=str(sql_parts_payload["compiled_wrapper_type"]),
            ),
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
                compiled_node_type="window",
                compiled_wrapper_chain=sql_parts_payload["compiled_wrapper_chain"],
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
                extra={
                    "window_function": payload.window_spec.window_function,
                    "window_alias": payload.window_spec.window_alias,
                },
            ),
            bind_params={
                **payload.filter_bind_params,
                **payload.time_bind_params,
                **payload.having_bind_params,
                **sql_parts_payload["rank_bind_params"],
            },
        )

    def _build_sql(self, payload: SQLLogicalWindowStepInput) -> dict[str, Any]:
        ranked_alias = "ranked_main"
        base_sql = self.wrapper_builder.build_base_sql(
            select_parts=payload.select_parts,
            target_table=payload.target_table,
            target_alias=payload.target_alias,
            join_clauses=payload.join_clauses,
            where_parts=payload.where_parts,
            group_by_parts=payload.group_by_parts,
            having_clauses=payload.having_clauses,
        )
        window_source_sql, wrapper_payload, compiled_wrapper_type = (
            self.wrapper_builder.build_wrapped_select_sql(
                base_sql=base_sql,
                selected_fields=payload.selection.selected_fields,
                wrapper_nodes=payload.wrapper_nodes,
            )
        )
        compiled_wrapper_chain = self._compiled_wrapper_chain(wrapper_payload)
        if not compiled_wrapper_chain:
            compiled_wrapper_chain = [{"node_type": "subquery", "wrapper_name": ranked_alias}]

        outer_select_fields = self._safe_select_fields(payload)
        window_source_fields = self._safe_select_fields(payload)
        rank_param_name = f"w_{payload.step.step_id}_rank_limit"
        ranking_limit = payload.window_spec.ranking_limit
        rank_filter_clause = (
            f"WHERE {payload.window_spec.window_alias} <= :{rank_param_name}"
            if ranking_limit is not None
            else None
        )
        outer_limit_value = self.node_policy.post_chain_limit(payload.trailing_post_nodes) or max(
            1,
            payload.row_limit,
        )

        sql_parts: list[str] = []
        cte_clauses = wrapper_payload.get("cte_clauses", [])
        if isinstance(cte_clauses, list) and cte_clauses:
            sql_parts.append(f"WITH {',\n'.join(str(item) for item in cte_clauses)}")
        sql_parts.extend(
            [
                f"SELECT {outer_select_fields}",
                "FROM (",
                (
                    f"  SELECT {window_source_fields}, "
                    f"{payload.window_spec.window_function_sql}() "
                    f"OVER ({payload.window_spec.over_clause}) AS {payload.window_spec.window_alias}"
                ),
                "  FROM (",
                "\n".join(f"    {line}" for line in window_source_sql.splitlines()),
                "  ) base_result",
                f") {ranked_alias}",
            ]
        )
        if rank_filter_clause:
            sql_parts.append(rank_filter_clause)
        sql_parts.extend(
            [
                f"ORDER BY {', '.join(payload.window_spec.outer_order_parts)}",
                f"LIMIT {outer_limit_value}",
            ]
        )
        return {
            "sql": "\n".join(sql_parts),
            "compiled_wrapper_type": compiled_wrapper_type,
            "compiled_wrapper_chain": compiled_wrapper_chain,
            "rank_bind_params": (
                {rank_param_name: ranking_limit} if ranking_limit is not None else {}
            ),
        }

    def _build_risk_summary(self, payload: SQLLogicalWindowStepInput) -> list[str]:
        risk_summary = [
            "当前 SQL 由 logical_plan compiler 生成。",
            "当前 SQL 使用窗口函数完成排名。",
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
        payload: SQLLogicalWindowStepInput,
        *,
        compiled_wrapper_type: str,
    ) -> str:
        partition_prefix = (
            f"按 {'、'.join(payload.window_spec.partition_by_parts)} 分组后"
            if payload.window_spec.partition_by_parts
            else ""
        )
        return (
            f"基于 logical_plan 节点 {payload.logical_node.node_id} 编译 {payload.step.name}，"
            + (
                f"先通过 {compiled_wrapper_type} wrapper 收敛中间结果，再{partition_prefix}用窗口函数生成排名。"
                if compiled_wrapper_type in {"cte", "subquery"}
                else f"{partition_prefix}用窗口函数生成排名。"
            )
            + self.narrative_policy.rationale_suffix(
                payload.narrative_context,
                include_post_node_chain=True,
            )
        )

    def _safe_select_fields(self, payload: SQLLogicalWindowStepInput) -> str:
        return ", ".join(
            self.identifier_policy.safe_identifier(field_name)
            for field_name in payload.selection.selected_fields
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
