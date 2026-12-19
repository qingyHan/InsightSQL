"""Compiler fallback and downgraded-node risk messages for planning."""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    LogicalPlan,
)


class PlanningCompilerRiskPolicy:
    """Build stable risk details for logical-plan compiler fallback states."""

    @staticmethod
    def fallback_message(reason: str) -> str:
        fallback_messages = {
            "logical_plan_unavailable": "当前问题尚未形成可编译的 logical_plan，系统已回退到确定性模板链。",
            "logical_plan_empty": "当前 logical_plan 为空，系统已回退到确定性模板链。",
            "logical_plan_validation_failed": "当前 logical_plan 存在校验错误，系统已回退到确定性模板链。",
            "unsupported_node_types": "当前 logical_plan 包含 compiler 尚不支持的节点类型，系统已回退到确定性模板链。",
            "grounding_incompatible": "当前 logical_plan 与 grounding 结果不一致，系统已回退到确定性模板链。",
            "step_node_missing": "当前步骤缺少对应的 logical_plan 节点，系统已回退到确定性模板链。",
            "logical_node_compile_failed": "当前 logical_plan 节点编译失败，系统已回退到确定性模板链。",
        }
        return fallback_messages.get(
            reason, "当前 logical_plan 无法稳定编译，系统已回退到确定性模板链。"
        )

    @staticmethod
    def downgraded_node_flag(
        payload: Any,
        *,
        logical_plan: LogicalPlan | None = None,
    ) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        node_id = str(payload.get("node_id") or "").strip()
        node_type = str(payload.get("node_type") or "").strip()
        step_id = str(payload.get("step_id") or "").strip()
        if not step_id and logical_plan is not None and node_id:
            node = next((item for item in logical_plan.nodes if item.node_id == node_id), None)
            node_metadata = (
                node.metadata if node is not None and isinstance(node.metadata, dict) else {}
            )
            step_id = str(node_metadata.get("step_id") or "").strip()
        reason = str(payload.get("reason") or "").strip()
        target_label = (
            f"节点 {node_id}"
            if node_id
            else (f"步骤 {step_id}" if step_id else "当前 logical_plan 节点")
        )
        if node_type:
            target_label = f"{target_label}（{node_type}）"
        if step_id and node_id:
            target_label = f"{target_label}，所属步骤 {step_id}"
        reason_message = {
            "unsupported_node_type": "使用了 compiler 尚不支持的 node_type",
            "compile_failed": "在 compiler 主链中编译失败",
            "step_node_missing": "在 logical_plan 中缺少可编译的终态节点",
        }.get(reason, "未进入 compiler 主链")
        severity = "high" if reason in {"compile_failed", "step_node_missing"} else "medium"
        flag: dict[str, Any] = {
            "code": "compiler_downgraded_node_detail",
            "severity": severity,
            "message": f"{target_label} {reason_message}，系统已回退到确定性模板链。",
        }
        if node_id:
            flag["node_id"] = node_id
        if node_type:
            flag["node_type"] = node_type
        if step_id:
            flag["step_id"] = step_id
        if reason:
            flag["reason"] = reason
        return flag
