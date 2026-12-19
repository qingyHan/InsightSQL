from __future__ import annotations


class ExecutionContractMessages:
    """Build user-facing runtime contract drift messages."""

    def dependency_contract_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        signature_suffix = (
            f"；compiled_dependency_contract={observed_signature}" if observed_signature else ""
        )
        return f"运行时依赖合同漂移：步骤 {step_id} 的跨步骤依赖链与执行规格不一致，{detail}{signature_suffix}"

    def cross_step_input_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        signature_suffix = (
            f"；compiled_cross_step_input_nodes={observed_signature}" if observed_signature else ""
        )
        return f"运行时依赖合同漂移：步骤 {step_id} 的跨步骤输入图与执行规格不一致，{detail}{signature_suffix}"

    def step_graph_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        expected_signature: str | None,
        detail: str,
    ) -> str:
        observed_suffix = (
            f"；compiled_step_graph_signature={observed_signature}" if observed_signature else ""
        )
        expected_suffix = (
            f"；expected_step_graph_signature={expected_signature}" if expected_signature else ""
        )
        return (
            f"运行时依赖合同漂移：步骤 {step_id} 的 step graph 合同与执行规格不一致，"
            f"{detail}{expected_suffix}{observed_suffix}"
        )

    def source_step_graph_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        observed_suffix = (
            f"；compiled_source_step_graph_contracts={observed_signature}"
            if observed_signature
            else ""
        )
        return (
            f"运行时依赖合同漂移：步骤 {step_id} 依赖的上游 step graph 合同与执行规格不一致，"
            f"{detail}{observed_suffix}"
        )

    def plan_segment_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        observed_suffix = (
            f"；compiled_plan_segment={observed_signature}" if observed_signature else ""
        )
        return (
            f"运行时依赖合同漂移：步骤 {step_id} 的计划片段映射与执行规格不一致，"
            f"{detail}{observed_suffix}"
        )
