from __future__ import annotations

from typing import Any

from app.domain.execution.contract_messages import ExecutionContractMessages
from app.domain.execution.contract_reader import ExecutionContractReader
from app.domain.execution.errors import DependencyContractDriftError
from app.models.result_schemas import (
    ExecutionDataset,
)


class ExecutionContractValidator:
    """Validate compiled execution contracts before runtime data is consumed."""

    def __init__(
        self,
        reader: ExecutionContractReader | None = None,
        messages: ExecutionContractMessages | None = None,
    ) -> None:
        self.reader = reader or ExecutionContractReader()
        self.messages = messages or ExecutionContractMessages()

    def validate_compiled_plan_segment(self, step: Any) -> None:
        derived_spec = (
            step.derived_spec if isinstance(getattr(step, "derived_spec", None), dict) else {}
        )
        payload = self.reader.compiled_plan_segment_payload(derived_spec)
        if not payload:
            return

        step_id = str(getattr(step, "step_id", "") or "").strip()
        observed_signature = str(payload.get("segment_signature") or "").strip()
        expected_signature = self.reader.compiled_plan_segment_signature(payload)
        payload_step_id = str(payload.get("step_id") or "").strip()
        if payload_step_id and payload_step_id != step_id:
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature or None,
                    detail=f"compiled_plan_segment.step_id 与当前步骤不一致：期望 {step_id}，实际 {payload_step_id}",
                )
            )
        if observed_signature and expected_signature and observed_signature != expected_signature:
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature,
                    detail=(
                        "compiled_plan_segment 的 segment_signature 与当前计划片段字段不一致："
                        f"期望 {expected_signature}，实际 {observed_signature}"
                    ),
                )
            )

        self._validate_plan_segment_terminal(
            step_id=step_id,
            derived_spec=derived_spec,
            payload=payload,
            observed_signature=observed_signature,
            expected_signature=expected_signature,
        )
        self._validate_plan_segment_sources(
            step_id=step_id,
            derived_spec=derived_spec,
            payload=payload,
            observed_signature=observed_signature,
            expected_signature=expected_signature,
        )
        self._validate_plan_segment_cross_step_inputs(
            step_id=step_id,
            derived_spec=derived_spec,
            payload=payload,
            observed_signature=observed_signature,
            expected_signature=expected_signature,
        )

    def validate_compiled_step_graph_signature(self, step: Any) -> None:
        if str(getattr(step, "execution_mode", "") or "").strip().lower() == "derived":
            return
        derived_spec = step.derived_spec or {}
        observed_signature = str(derived_spec.get("compiled_step_graph_signature") or "").strip()
        if not observed_signature:
            return
        expected_signature = self.reader.compiled_step_graph_signature(derived_spec)
        if expected_signature == observed_signature:
            return
        raise DependencyContractDriftError(
            self.messages.step_graph_drift_message(
                step_id=str(getattr(step, "step_id", "") or "").strip(),
                observed_signature=observed_signature,
                expected_signature=expected_signature,
                detail="compiled_step_graph_signature 与当前 wrapper/post/dependency/cross-step 合同不一致",
            )
        )

    def validate_compiled_source_step_graph_contracts(
        self,
        step: Any,
        draft_step_map: dict[str, Any],
    ) -> None:
        derived_spec = step.derived_spec or {}
        contracts = self.reader.compiled_source_step_graph_contracts(derived_spec)
        if not contracts:
            return
        step_id = str(getattr(step, "step_id", "") or "").strip()
        observed_signature = self.reader.compiled_source_step_graph_contract_signature(
            derived_spec
        )
        for item in contracts:
            source_step_id = item["source_step_id"]
            source_step = draft_step_map.get(source_step_id)
            if source_step is None:
                raise DependencyContractDriftError(
                    self.messages.source_step_graph_drift_message(
                        step_id=step_id,
                        observed_signature=observed_signature,
                        detail=f"compiled_source_step_graph_contracts 依赖缺少前置步骤 {source_step_id} 的算子图合同",
                    )
                )
            self._validate_source_step_graph_contract(
                step_id=step_id,
                observed_signature=observed_signature,
                source_step_id=source_step_id,
                expected_source_signature=item["step_graph_signature"],
                source_step=source_step,
            )

    def validate_compiled_cross_step_inputs(
        self,
        step: Any,
        dataset_map: dict[str, ExecutionDataset],
    ) -> None:
        derived_spec = step.derived_spec or {}
        compiled_cross_step_inputs = self.reader.compiled_cross_step_input_nodes(derived_spec)
        if not compiled_cross_step_inputs:
            return

        step_id = str(getattr(step, "step_id", "") or "").strip()
        compiled_signature = self.reader.compiled_cross_step_input_signature(derived_spec)
        dependency_contract = self.reader.compiled_dependency_contract(derived_spec)
        contract_source_step_ids = {
            str(item.get("source_step_id") or "").strip()
            for item in dependency_contract
            if isinstance(item, dict) and str(item.get("source_step_id") or "").strip()
        }
        cross_step_source_step_ids = [
            str(item.get("source_step_id") or "").strip()
            for item in compiled_cross_step_inputs
            if isinstance(item, dict)
        ]

        for source_step_id in cross_step_source_step_ids:
            if not source_step_id:
                continue
            if source_step_id == step_id:
                raise DependencyContractDriftError(
                    self.messages.cross_step_input_drift_message(
                        step_id=step_id,
                        observed_signature=compiled_signature,
                        detail="compiled_cross_step_input_nodes 引用了当前步骤自身，无法形成合法的跨步骤输入图",
                    )
                )
            if source_step_id not in dataset_map:
                raise DependencyContractDriftError(
                    self.messages.cross_step_input_drift_message(
                        step_id=step_id,
                        observed_signature=compiled_signature,
                        detail=f"compiled_cross_step_input_nodes 依赖缺少前置步骤 {source_step_id} 的结果",
                    )
                )

        if not contract_source_step_ids:
            return
        unexpected_source_step_ids = [
            source_step_id
            for source_step_id in cross_step_source_step_ids
            if source_step_id and source_step_id not in contract_source_step_ids
        ]
        if unexpected_source_step_ids:
            raise DependencyContractDriftError(
                self.messages.cross_step_input_drift_message(
                    step_id=step_id,
                    observed_signature=compiled_signature,
                    detail=(
                        "compiled_cross_step_input_nodes 引用了未出现在 compiled_dependency_contract 中的上游步骤："
                        + "、".join(dict.fromkeys(unexpected_source_step_ids))
                    ),
                )
            )

    def raise_dependency_contract_drift(
        self,
        step: Any,
        derived_spec: dict[str, Any],
        *,
        expected_value: str,
        observed_value: str,
        field_name: str,
    ) -> None:
        if not expected_value or not observed_value or expected_value == observed_value:
            return
        raise DependencyContractDriftError(
            self.messages.dependency_contract_drift_message(
                step_id=str(getattr(step, "step_id", "") or ""),
                observed_signature=self.reader.dependency_contract_signature(derived_spec),
                detail=f"{field_name} 与 compiled_dependency_contract 不一致：期望 {expected_value}，实际 {observed_value}",
            )
        )

    def _validate_plan_segment_terminal(
        self,
        *,
        step_id: str,
        derived_spec: dict[str, Any],
        payload: dict[str, Any],
        observed_signature: str,
        expected_signature: str | None,
    ) -> None:
        expected_terminal_node_type = str(
            derived_spec.get("compiled_terminal_node_type") or ""
        ).strip()
        payload_terminal_node_type = str(payload.get("terminal_node_type") or "").strip()
        if (
            expected_terminal_node_type
            and payload_terminal_node_type
            and expected_terminal_node_type != payload_terminal_node_type
        ):
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature or expected_signature,
                    detail=(
                        "compiled_plan_segment.terminal_node_type 与当前执行规格不一致："
                        f"期望 {expected_terminal_node_type}，实际 {payload_terminal_node_type}"
                    ),
                )
            )

        operation = str(derived_spec.get("operation") or "").strip()
        payload_operation = str(payload.get("operation") or "").strip()
        if operation and payload_operation and operation != payload_operation:
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature or expected_signature,
                    detail=f"compiled_plan_segment.operation 与当前执行规格不一致：期望 {operation}，实际 {payload_operation}",
                )
            )

    def _validate_plan_segment_sources(
        self,
        *,
        step_id: str,
        derived_spec: dict[str, Any],
        payload: dict[str, Any],
        observed_signature: str,
        expected_signature: str | None,
    ) -> None:
        dependency_contract = self.reader.compiled_dependency_contract(derived_spec)
        expected_source_step_ids = [
            item["source_step_id"]
            for item in dependency_contract
            if isinstance(item, dict) and str(item.get("source_step_id") or "").strip()
        ]
        payload_source_step_ids = [
            str(item).strip() for item in payload.get("source_step_ids", []) if str(item).strip()
        ]
        if expected_source_step_ids and payload_source_step_ids != expected_source_step_ids:
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature or expected_signature,
                    detail=(
                        "compiled_plan_segment.source_step_ids 与 compiled_dependency_contract 不一致："
                        f"期望 {' -> '.join(expected_source_step_ids)}，实际 {' -> '.join(payload_source_step_ids) or 'none'}"
                    ),
                )
            )

    def _validate_plan_segment_cross_step_inputs(
        self,
        *,
        step_id: str,
        derived_spec: dict[str, Any],
        payload: dict[str, Any],
        observed_signature: str,
        expected_signature: str | None,
    ) -> None:
        compiled_cross_step_inputs = self.reader.compiled_cross_step_input_nodes(derived_spec)
        expected_cross_step_input_node_ids = [
            item["node_id"] for item in compiled_cross_step_inputs if item.get("node_id")
        ]
        payload_cross_step_input_node_ids = [
            str(item).strip()
            for item in payload.get("cross_step_input_node_ids", [])
            if str(item).strip()
        ]
        if (
            expected_cross_step_input_node_ids
            and payload_cross_step_input_node_ids != expected_cross_step_input_node_ids
        ):
            raise DependencyContractDriftError(
                self.messages.plan_segment_drift_message(
                    step_id=step_id,
                    observed_signature=observed_signature or expected_signature,
                    detail=(
                        "compiled_plan_segment.cross_step_input_node_ids 与 compiled_cross_step_input_nodes 不一致："
                        f"期望 {' -> '.join(expected_cross_step_input_node_ids)}，"
                        f"实际 {' -> '.join(payload_cross_step_input_node_ids) or 'none'}"
                    ),
                )
            )

    def _validate_source_step_graph_contract(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        source_step_id: str,
        expected_source_signature: str,
        source_step: Any,
    ) -> None:
        source_derived_spec = (
            source_step.derived_spec
            if isinstance(getattr(source_step, "derived_spec", None), dict)
            else {}
        )
        current_source_signature = (
            str(source_derived_spec.get("compiled_step_graph_signature") or "").strip()
            or self.reader.compiled_step_graph_signature(source_derived_spec)
            or ""
        )
        if self.reader.normalize_source_step_graph_signature(
            current_source_signature
        ) == self.reader.normalize_source_step_graph_signature(expected_source_signature):
            return
        raise DependencyContractDriftError(
            self.messages.source_step_graph_drift_message(
                step_id=step_id,
                observed_signature=observed_signature,
                detail=(
                    f"上游步骤 {source_step_id} 的 step graph 合同已漂移："
                    f"期望 {expected_source_signature}，实际 {current_source_signature or 'none'}"
                ),
            )
        )

    def compiled_dependency_contract(self, derived_spec: dict[str, Any]) -> list[dict[str, Any]]:
        return self.reader.compiled_dependency_contract(derived_spec)

    def compiled_cross_step_input_nodes(
        self, derived_spec: dict[str, Any]
    ) -> list[dict[str, str]]:
        return self.reader.compiled_cross_step_input_nodes(derived_spec)

    def compiled_cross_step_input_signature(self, derived_spec: dict[str, Any]) -> str | None:
        return self.reader.compiled_cross_step_input_signature(derived_spec)

    def compiled_chain_signature(self, payload: Any) -> str | None:
        return self.reader.compiled_chain_signature(payload)

    def compiled_plan_segment_payload(self, derived_spec: dict[str, Any]) -> dict[str, Any] | None:
        return self.reader.compiled_plan_segment_payload(derived_spec)

    def compiled_plan_segment_signature(self, payload: dict[str, Any]) -> str | None:
        return self.reader.compiled_plan_segment_signature(payload)

    def compiled_step_graph_signature(self, derived_spec: dict[str, Any]) -> str | None:
        return self.reader.compiled_step_graph_signature(derived_spec)

    def compiled_source_step_graph_contracts(
        self, derived_spec: dict[str, Any]
    ) -> list[dict[str, str]]:
        return self.reader.compiled_source_step_graph_contracts(derived_spec)

    def compiled_source_step_graph_contract_signature(
        self, derived_spec: dict[str, Any]
    ) -> str | None:
        return self.reader.compiled_source_step_graph_contract_signature(derived_spec)

    def normalize_source_step_graph_signature(self, signature: str | None) -> str:
        return self.reader.normalize_source_step_graph_signature(signature)

    def dependency_contract_signature(self, derived_spec: dict[str, Any]) -> str | None:
        return self.reader.dependency_contract_signature(derived_spec)

    def dependency_contract_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        return self.messages.dependency_contract_drift_message(
            step_id=step_id,
            observed_signature=observed_signature,
            detail=detail,
        )

    def cross_step_input_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        return self.messages.cross_step_input_drift_message(
            step_id=step_id,
            observed_signature=observed_signature,
            detail=detail,
        )

    def step_graph_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        expected_signature: str | None,
        detail: str,
    ) -> str:
        return self.messages.step_graph_drift_message(
            step_id=step_id,
            observed_signature=observed_signature,
            expected_signature=expected_signature,
            detail=detail,
        )

    def source_step_graph_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        return self.messages.source_step_graph_drift_message(
            step_id=step_id,
            observed_signature=observed_signature,
            detail=detail,
        )

    def plan_segment_drift_message(
        self,
        *,
        step_id: str,
        observed_signature: str | None,
        detail: str,
    ) -> str:
        return self.messages.plan_segment_drift_message(
            step_id=step_id,
            observed_signature=observed_signature,
            detail=detail,
        )
