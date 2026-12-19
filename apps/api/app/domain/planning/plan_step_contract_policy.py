from __future__ import annotations

from typing import Any


class PlanningStepContractPolicy:
    """Build stable dependency contracts for rule-based and LLM materialized plan steps."""

    @staticmethod
    def default_step_dependency_contract(
        *,
        step_type: str,
        depends_on: list[str],
        binding_dimensions: list[str],
        target_dimension: str | None,
    ) -> list[dict[str, Any]]:
        if not depends_on:
            return []
        dependency_contract: list[dict[str, Any]] = []
        if step_type == "comparison_rollup":
            role_by_index = {0: "current", 1: "baseline"}
            binding_dimension = binding_dimensions[0] if binding_dimensions else target_dimension
            for index, source_step_id in enumerate(depends_on):
                payload: dict[str, Any] = {
                    "source_step_id": source_step_id,
                    "role": role_by_index.get(index, "source"),
                    "description": f"{source_step_id} 为 {step_type} 提供{'当前' if index == 0 else '对比基线' if index == 1 else '额外'}输入",
                }
                if binding_dimension:
                    payload["binding_dimension"] = binding_dimension
                dependency_contract.append(payload)
            return dependency_contract
        if step_type == "comparison":
            return [
                {
                    "source_step_id": source_step_id,
                    "role": "baseline",
                    "description": f"{source_step_id} 为 comparison 提供对比基线",
                }
                for source_step_id in depends_on
            ]
        if step_type == "drilldown":
            for index, source_step_id in enumerate(depends_on):
                binding_dimension = (
                    binding_dimensions[index] if index < len(binding_dimensions) else ""
                )
                drilldown_payload: dict[str, Any] = {
                    "source_step_id": source_step_id,
                    "role": "focus",
                    "description": f"{source_step_id} 为 drilldown 提供聚焦条件",
                }
                if binding_dimension:
                    drilldown_payload["binding_dimension"] = binding_dimension
                dependency_contract.append(drilldown_payload)
            return dependency_contract
        if step_type == "aggregate":
            binding_dimension = binding_dimensions[0] if binding_dimensions else target_dimension
            return [
                {
                    "source_step_id": source_step_id,
                    "role": "source",
                    **({"binding_dimension": binding_dimension} if binding_dimension else {}),
                    "description": f"{source_step_id} 为 aggregate 提供聚合来源",
                }
                for source_step_id in depends_on
            ]
        return [
            {
                "source_step_id": source_step_id,
                "role": "source",
                "description": f"{source_step_id} 为 {step_type} 提供前序结果",
            }
            for source_step_id in depends_on
        ]
