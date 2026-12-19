from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.models.query_contracts import (
    LogicalPlanNode,
    SqlDraftStep,
    StructuredQueryRequest,
)


class SQLDerivedStepBuilder:
    def __init__(self, contract_service: SQLCompilerContractService | None = None) -> None:
        self.contract_service = contract_service or SQLCompilerContractService()

    def build(
        self,
        step: Any,
        request: StructuredQueryRequest,
        primary_metric_name: str,
        *,
        compiled_steps_by_id: dict[str, SqlDraftStep] | None = None,
    ) -> SqlDraftStep:
        dependency_contract = self.contract_service.compiled_dependency_contract(
            LogicalPlanNode(node_id="derived", node_type="aggregate"), step
        )
        dependency_signature = self.contract_service.compiled_dependency_signature(
            dependency_contract
        )
        compiled_cross_step_input_nodes = self.contract_service.derived_cross_step_input_nodes(
            dependency_contract
        )
        compiled_source_step_graph_contracts = (
            self.contract_service.compiled_source_step_graph_contracts(
                dependency_contract,
                compiled_steps_by_id or {},
            )
        )
        compiled_source_step_graph_signature = (
            self.contract_service.compiled_source_step_graph_contract_signature(
                compiled_source_step_graph_contracts
            )
        )
        compiled_terminal_node_type = "aggregate"
        compiled_step_graph_signature = self.contract_service.compiled_step_graph_signature(
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_wrapper_chain=[],
            compiled_post_node_chain=[],
            compiled_dependency_contract=dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
        )
        target_dimension = (
            step.target_dimension
            or (request.dimensions[0] if request.dimensions else None)
            or "维度"
        )
        if step.step_type == "aggregate":
            return self._build_share_of_total_step(
                step=step,
                target_dimension=target_dimension,
                primary_metric_name=primary_metric_name,
                dependency_contract=dependency_contract,
                dependency_signature=dependency_signature,
                compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
                compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                compiled_terminal_node_type=compiled_terminal_node_type,
                compiled_step_graph_signature=compiled_step_graph_signature,
            )
        return self._build_compare_datasets_step(
            step=step,
            target_dimension=target_dimension,
            primary_metric_name=primary_metric_name,
            dependency_contract=dependency_contract,
            dependency_signature=dependency_signature,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
            compiled_source_step_graph_signature=compiled_source_step_graph_signature,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_step_graph_signature=compiled_step_graph_signature,
        )

    def _build_share_of_total_step(
        self,
        *,
        step: Any,
        target_dimension: str,
        primary_metric_name: str,
        dependency_contract: list[dict[str, Any]],
        dependency_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_source_step_graph_contracts: list[dict[str, Any]],
        compiled_source_step_graph_signature: str | None,
        compiled_terminal_node_type: str,
        compiled_step_graph_signature: str | None,
    ) -> SqlDraftStep:
        source_step_id = step.depends_on[-1] if step.depends_on else "main"
        compiled_plan_segment = self.contract_service.compiled_plan_segment_payload(
            step=step,
            logical_node=None,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_dependency_contract=dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            operation="share_of_total",
        )
        derived_spec = self._derived_spec(
            operation="share_of_total",
            dependency_contract=dependency_contract,
            dependency_signature=dependency_signature,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
            compiled_source_step_graph_signature=compiled_source_step_graph_signature,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_step_graph_signature=compiled_step_graph_signature,
            compiled_plan_segment=compiled_plan_segment,
            source_step_id=source_step_id,
            dimension_field=target_dimension,
            metric_field=primary_metric_name,
        )
        return SqlDraftStep(
            step_id=step.step_id,
            sql=f"-- derived/share_of_total from {source_step_id} on {target_dimension} using {primary_metric_name}",
            rationale=(
                f"基于 {source_step_id} 的结果计算 {target_dimension} 对 {primary_metric_name} 的贡献占比。"
                + self._rationale_suffix(
                    dependency_signature=dependency_signature,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_plan_segment=compiled_plan_segment,
                )
            ),
            execution_mode="derived",
            risk_summary=self._risk_summary(
                "该步骤基于前序结果做派生汇总，不再直接访问数据库。",
                dependency_signature=dependency_signature,
                compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                compiled_plan_segment=compiled_plan_segment,
            ),
            target_tables=[],
            target_fields=[target_dimension, primary_metric_name, "贡献占比"],
            risk_level="low",
            estimated_scan_level="low",
            sensitive_fields=[],
            runtime_bindings=[],
            derived_spec=derived_spec,
        )

    def _build_compare_datasets_step(
        self,
        *,
        step: Any,
        target_dimension: str,
        primary_metric_name: str,
        dependency_contract: list[dict[str, Any]],
        dependency_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_source_step_graph_contracts: list[dict[str, Any]],
        compiled_source_step_graph_signature: str | None,
        compiled_terminal_node_type: str,
        compiled_step_graph_signature: str | None,
    ) -> SqlDraftStep:
        current_step_id = "main"
        baseline_step_id = "comparison"
        if step.depends_on:
            current_step_id = step.depends_on[0]
            if len(step.depends_on) > 1:
                baseline_step_id = step.depends_on[1]
        compiled_plan_segment = self.contract_service.compiled_plan_segment_payload(
            step=step,
            logical_node=None,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_dependency_contract=dependency_contract,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            operation="compare_datasets",
        )
        derived_spec = self._derived_spec(
            operation="compare_datasets",
            dependency_contract=dependency_contract,
            dependency_signature=dependency_signature,
            compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
            compiled_source_step_graph_contracts=compiled_source_step_graph_contracts,
            compiled_source_step_graph_signature=compiled_source_step_graph_signature,
            compiled_terminal_node_type=compiled_terminal_node_type,
            compiled_step_graph_signature=compiled_step_graph_signature,
            compiled_plan_segment=compiled_plan_segment,
            current_step_id=current_step_id,
            baseline_step_id=baseline_step_id,
            dimension_field=target_dimension,
            metric_field=primary_metric_name,
        )
        return SqlDraftStep(
            step_id=step.step_id,
            sql=(
                f"-- derived/compare_datasets current={current_step_id} "
                f"baseline={baseline_step_id} dimension={target_dimension} metric={primary_metric_name}"
            ),
            rationale=(
                f"基于 {current_step_id} 和 {baseline_step_id} 的结果计算 {target_dimension} "
                f"在 {primary_metric_name} 上的当前值、对比基线与变化幅度。"
                + self._rationale_suffix(
                    dependency_signature=dependency_signature,
                    compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                    compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                    compiled_plan_segment=compiled_plan_segment,
                )
            ),
            execution_mode="derived",
            risk_summary=self._risk_summary(
                "该步骤基于主查询与对比基线结果做差值和变化率拆解，不再直接访问数据库。",
                dependency_signature=dependency_signature,
                compiled_source_step_graph_signature=compiled_source_step_graph_signature,
                compiled_cross_step_input_nodes=compiled_cross_step_input_nodes,
                compiled_plan_segment=compiled_plan_segment,
            ),
            target_tables=[],
            target_fields=[
                target_dimension,
                primary_metric_name,
                "对比基线",
                "变化值",
                "变化率",
                "变化贡献",
            ],
            risk_level="low",
            estimated_scan_level="low",
            sensitive_fields=[],
            runtime_bindings=[],
            derived_spec=derived_spec,
        )

    @staticmethod
    def _derived_spec(
        *,
        operation: str,
        dependency_contract: list[dict[str, Any]],
        dependency_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_source_step_graph_contracts: list[dict[str, Any]],
        compiled_source_step_graph_signature: str | None,
        compiled_terminal_node_type: str,
        compiled_step_graph_signature: str | None,
        compiled_plan_segment: dict[str, Any],
        **operation_payload: Any,
    ) -> dict[str, Any]:
        return {
            "operation": operation,
            **operation_payload,
            "compiled_dependency_contract": dependency_contract,
            "compiled_dependency_signature": dependency_signature,
            "compiled_cross_step_input_nodes": compiled_cross_step_input_nodes,
            "compiled_source_step_graph_contracts": compiled_source_step_graph_contracts,
            "compiled_source_step_graph_signature": compiled_source_step_graph_signature,
            "compiled_terminal_node_type": compiled_terminal_node_type,
            "compiled_step_graph_signature": compiled_step_graph_signature,
            "compiled_plan_segment": compiled_plan_segment,
        }

    @classmethod
    def _rationale_suffix(
        cls,
        *,
        dependency_signature: str | None,
        compiled_source_step_graph_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_plan_segment: dict[str, Any],
    ) -> str:
        return (
            (f" 依赖链为 {dependency_signature}。" if dependency_signature else "")
            + (
                f" 上游步骤算子图合同为 {compiled_source_step_graph_signature}。"
                if compiled_source_step_graph_signature
                else ""
            )
            + (
                f" 跨步骤输入图为 {cls._cross_step_label(compiled_cross_step_input_nodes)}。"
                if compiled_cross_step_input_nodes
                else ""
            )
            + (
                f" 对应的计划片段为 {compiled_plan_segment['segment_signature']}。"
                if compiled_plan_segment.get("segment_signature")
                else ""
            )
        )

    @classmethod
    def _risk_summary(
        cls,
        base_message: str,
        *,
        dependency_signature: str | None,
        compiled_source_step_graph_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_plan_segment: dict[str, Any],
    ) -> list[str]:
        summary = [base_message]
        if dependency_signature:
            summary.append(f"当前步骤依赖前序步骤链：{dependency_signature}。")
        if compiled_source_step_graph_signature:
            summary.append(f"当前步骤记录的上游 step graph 合同：{compiled_source_step_graph_signature}。")
        if compiled_cross_step_input_nodes:
            summary.append(
                f"当前步骤直接消费的跨步骤输入节点：{cls._cross_step_label(compiled_cross_step_input_nodes)}。"
            )
        if compiled_plan_segment.get("segment_signature"):
            summary.append(f"当前步骤对应的 plan segment：{compiled_plan_segment['segment_signature']}。")
        return summary

    @staticmethod
    def _cross_step_label(compiled_cross_step_input_nodes: list[dict[str, Any]]) -> str:
        return "、".join(
            f"{item['node_id']}[{item['source_step_id']}]"
            for item in compiled_cross_step_input_nodes
            if isinstance(item, dict)
        )
