from __future__ import annotations

from typing import Any

from app.domain.planning.compiler_risk_policy import PlanningCompilerRiskPolicy
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)


class PlanningRiskFlagBuilder:
    """Build planning risk flags from grounding, planning, and compiler metadata."""

    def __init__(
        self,
        compiler_risk_policy: PlanningCompilerRiskPolicy | None = None,
    ) -> None:
        self.compiler_risk_policy = compiler_risk_policy or PlanningCompilerRiskPolicy()

    def build(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        query_plan: QueryPlan,
    ) -> list[dict[str, Any]]:
        flags: list[dict[str, Any]] = []
        token_stats = (
            grounded_context.get("token_stats", {}) if isinstance(grounded_context, dict) else {}
        )
        required_tables = (
            grounded_context.get("required_tables", [])
            if isinstance(grounded_context, dict)
            else []
        )
        join_path_candidates = (
            grounded_context.get("join_path_candidates", [])
            if isinstance(grounded_context, dict)
            else []
        )
        low_confidence_slots = (
            grounded_context.get("understanding_low_confidence_slots", [])
            if isinstance(grounded_context, dict)
            else []
        )

        if token_stats.get("trimmed"):
            flags.append(
                {
                    "code": "grounding_trimmed",
                    "severity": "medium",
                    "message": "Schema grounding 为适应 token budget 裁剪了候选表或字段。",
                }
            )
        if token_stats.get("budget_overflow_for_required"):
            flags.append(
                {
                    "code": "required_table_budget_overflow",
                    "severity": "high",
                    "message": "必选表超过 grounding budget，当前上下文可能不完整。",
                }
            )
        if required_tables and token_stats.get("required_tables_preserved") is False:
            flags.append(
                {
                    "code": "required_tables_missing",
                    "severity": "high",
                    "message": "部分必选表未能保留在最终 grounding 结果中。",
                }
            )
        if len(required_tables) > 1 and not join_path_candidates:
            flags.append(
                {
                    "code": "join_path_unresolved",
                    "severity": "high",
                    "message": "多表需求存在，但当前未找到可解释的关联路径候选。",
                }
            )
        if request.requires_clarification:
            flags.append(
                {
                    "code": "request_requires_clarification",
                    "severity": "medium",
                    "message": "请求仍存在澄清需求，当前计划可能受未决歧义影响。",
                }
            )
        if query_plan.strategy == "single_sql" and query_plan.decomposition_score >= 2:
            flags.append(
                {
                    "code": "complex_question_single_sql",
                    "severity": "medium",
                    "message": "问题复杂度较高但当前仍走 single_sql，存在模板天花板风险。",
                }
            )
        self._append_planning_signal_flags(flags, query_plan)
        self._append_understanding_confidence_flags(flags, low_confidence_slots)
        logical_plan = query_plan.logical_plan
        if (
            logical_plan is not None
            and logical_plan.validation_errors
            and not logical_plan.fallback_reason
        ):
            for validation_error in list(dict.fromkeys(logical_plan.validation_errors)):
                message = str(validation_error or "").strip()
                if not message:
                    continue
                flags.append(
                    {
                        "code": self._logical_plan_validation_risk_code(message),
                        "severity": "high",
                        "message": message,
                    }
                )
            flags.append(
                {
                    "code": "logical_plan_validation_pending",
                    "severity": "high",
                    "message": logical_plan.validation_errors[0],
                }
            )
        if logical_plan is not None and logical_plan.guard_flags:
            flags.extend(
                flag
                for flag in logical_plan.guard_flags
                if isinstance(flag, dict) and flag.get("code") and flag.get("message")
            )
        if logical_plan is not None and logical_plan.fallback_reason:
            flags.append(
                {
                    "code": "compiler_fallback",
                    "severity": "high"
                    if logical_plan.fallback_reason
                    in {"grounding_incompatible", "logical_plan_validation_failed"}
                    else "medium",
                    "message": self.compiler_risk_policy.fallback_message(
                        logical_plan.fallback_reason
                    ),
                }
            )
        if logical_plan is not None and logical_plan.downgraded_nodes:
            detail_messages: set[str] = set()
            for downgraded_node in logical_plan.downgraded_nodes:
                detail_flag = self.compiler_risk_policy.downgraded_node_flag(
                    downgraded_node, logical_plan=logical_plan
                )
                if not detail_flag:
                    continue
                detail_message = str(detail_flag.get("message") or "").strip()
                if detail_message and detail_message not in detail_messages:
                    detail_messages.add(detail_message)
                    flags.append(detail_flag)
            flags.append(
                {
                    "code": "compiler_downgraded_nodes",
                    "severity": "medium",
                    "message": f"当前 logical_plan 中有 {len(logical_plan.downgraded_nodes)} 个节点未进入 compiler 主链，系统已回退到确定性模板链。",
                }
            )
        return self._dedupe_flags(flags)

    def _append_planning_signal_flags(
        self,
        flags: list[dict[str, Any]],
        query_plan: QueryPlan,
    ) -> None:
        planning_signal_trace = (
            query_plan.planning_signal_trace
            if isinstance(query_plan.planning_signal_trace, list)
            else []
        )
        llm_fallback_codes = {
            "llm_plan_candidate_fallback",
            "llm_plan_candidate_skipped",
            "llm_logical_plan_fallback",
        }
        llm_fallback_severity = {
            "llm_plan_candidate_fallback": "medium",
            "llm_plan_candidate_skipped": "high",
            "llm_logical_plan_fallback": "high",
        }
        for signal in planning_signal_trace:
            if not isinstance(signal, dict):
                continue
            decision = str(signal.get("decision") or "").strip()
            code = str(signal.get("code") or "").strip()
            path = str(signal.get("path") or "").strip()
            reason = str(signal.get("reason") or "").strip()
            message = str(signal.get("message") or "").strip()
            if decision == "fallback" and code in llm_fallback_codes:
                flags.append(
                    {
                        "code": code,
                        "severity": llm_fallback_severity.get(code, "high"),
                        "message": message
                        or "LLM planning fallback 已发生，当前继续沿用 rule-based planning。",
                        "path": path or None,
                        "provider": signal.get("provider"),
                        "model": signal.get("model"),
                        "decision": "fallback",
                        "reason": reason,
                        "validation_errors": signal.get("validation_errors"),
                    }
                )
                continue
            if decision != "suppressed":
                continue
            if not path or not message:
                continue
            flags.append(
                {
                    "code": "planning_signal_suppressed_path",
                    "severity": "medium",
                    "message": message,
                    "path": path,
                    "reason": reason,
                }
            )

    def _append_understanding_confidence_flags(
        self,
        flags: list[dict[str, Any]],
        low_confidence_slots: Any,
    ) -> None:
        for item in low_confidence_slots:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            if not slot:
                continue
            score = float(item.get("score", 0.99) or 0.99)
            reasons = [
                str(reason)
                for reason in item.get("reasons", [])
                if isinstance(reason, str) and reason
            ]
            flags.append(
                {
                    "code": "understanding_low_confidence_slot",
                    "severity": "medium" if score >= 0.55 else "high",
                    "message": f"理解阶段槽位 {slot} 置信度较低（{score:.2f}），当前规划可能受未决歧义影响。",
                    "slot": slot,
                    "score": round(score, 4),
                    "reasons": reasons,
                }
            )

    def _logical_plan_validation_risk_code(self, message: str) -> str:
        if "循环依赖" in message:
            return "logical_plan_cycle"
        if "断链" in message:
            return "logical_plan_disconnected_node"
        if "root_node_id 未命中" in message:
            return "logical_plan_root_node_invalid"
        if "重复节点 ID" in message:
            return "logical_plan_duplicate_node_id"
        if "当前 logical_plan 为空" in message:
            return "logical_plan_empty"
        if "缺少 metadata.step_id" in message:
            return "logical_plan_missing_step_id"
        if "不支持的 node_type" in message:
            return "logical_plan_unsupported_node_type"
        if "依赖了不存在的输入节点" in message:
            return "logical_plan_missing_input_node"
        if "通过跨步骤输入依赖上游步骤" in message and "未声明 dependency_contract" in message:
            return "logical_plan_cross_step_input_contract_missing"
        if "未声明在 dependency_contract 中的上游步骤" in message:
            return "logical_plan_cross_step_input_not_in_contract"
        if "节点 " in message and "未能通过 grounding" in message:
            return "logical_plan_grounding_coverage_gap"
        if "无可识别的终态节点" in message:
            return "logical_plan_missing_terminal_node"
        if "多个终态节点" in message:
            return "logical_plan_multiple_terminal_nodes"
        if "窗口节点 " in message and "缺少 ORDER BY 配置" in message:
            return "logical_plan_window_order_by_missing"
        if (
            "窗口节点 " in message
            and "PARTITION BY 字段" in message
            and "未出现在维度或分组列中" in message
        ):
            return "logical_plan_window_partition_dimension_not_projected"
        return "logical_plan_validation_pending_detail"

    def _dedupe_flags(self, flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
        deduped_flags: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()
        for flag in flags:
            code = str(flag.get("code") or "").strip()
            message = str(flag.get("message") or "").strip()
            key = (code, message)
            if not code or not message or key in seen_keys:
                continue
            seen_keys.add(key)
            deduped_flags.append(flag)
        return deduped_flags
