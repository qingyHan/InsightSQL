from __future__ import annotations

from typing import Any

from app.core.errors import DomainError


class ApprovalGuardPolicy:
    """Evaluates logical-plan guard flags before a SQL draft can execute."""

    HARD_BLOCK_GUARD_CODES = {
        "denied_sensitive_field_access",
        "user_filter_conflicts_with_role_scope",
        "role_scope_filter_unenforceable",
        "role_scope_policy_dimension_not_found",
        "role_scope_join_path_unresolved",
        "role_scope_business_object_unreachable",
        "role_scope_table_coverage_gap",
        "role_scope_sql_target_table_gap",
        "role_scope_primary_target_table_drift",
        "role_scope_step_target_table_drift",
        "role_scope_derived_source_step_drift",
        "raw_business_object_for_metric_query",
        "business_object_outside_grounding_scope",
        "high_scan_without_time_range",
        "multi_table_scan_without_focus",
        "unsupported_logical_node_type",
    }

    REVIEW_REQUIRED_GUARD_CODES = {
        "compiled_dependency_contract_drift",
        "compiled_cross_step_input_drift",
        "compiled_source_step_graph_drift",
        "compiled_wrapper_chain_drift",
        "compiled_post_node_chain_drift",
        "compiled_step_graph_drift",
        "compiled_plan_segment_drift",
    }

    BLOCKER_LABELS = {
        "denied_sensitive_field_access": "请求命中了禁止访问的敏感字段",
        "user_filter_conflicts_with_role_scope": "用户过滤条件与角色范围冲突",
        "role_scope_filter_unenforceable": "角色范围过滤无法稳定下沉到当前查询",
        "role_scope_policy_dimension_not_found": "角色范围策略引用了不存在的语义维度",
        "role_scope_join_path_unresolved": "角色范围过滤所需的关联路径未解析完成",
        "role_scope_business_object_unreachable": "业务对象脱离了角色范围可约束链路",
        "role_scope_table_coverage_gap": "查询触达了角色范围无法稳定约束的表",
        "role_scope_sql_target_table_gap": "最终 SQL 触达了角色范围无法稳定约束的表",
        "compiled_dependency_contract_drift": "最终 SQL 的跨步骤依赖链偏离了 logical_plan 规划结果",
        "compiled_cross_step_input_drift": "最终 SQL 的跨步骤输入图偏离了 logical_plan 规划结果",
        "compiled_source_step_graph_drift": "最终 SQL 记录的上游 source step graph 合同偏离了 logical_plan 规划结果",
        "compiled_wrapper_chain_drift": "最终 SQL 的 wrapper operator chain 偏离了 logical_plan 规划结果",
        "compiled_post_node_chain_drift": "最终 SQL 的后置 operator chain 偏离了 logical_plan 规划结果",
        "compiled_step_graph_drift": "最终 SQL 的 step graph 合同偏离了 logical_plan 规划结果",
        "compiled_plan_segment_drift": "最终 SQL 的 plan segment 映射偏离了 logical_plan 规划结果",
        "role_scope_primary_target_table_drift": "最终 SQL 的主事实表偏离了角色范围下可解释的主对象",
        "role_scope_step_target_table_drift": "多步 SQL 中有步骤把主事实表漂移到了不可解释的对象",
        "role_scope_derived_source_step_drift": "派生步骤依赖了主对象已漂移的 SQL source step",
        "raw_business_object_for_metric_query": "业务指标查询仍落在 raw_* 原始对象",
        "business_object_outside_grounding_scope": "业务对象超出 grounding 授权范围",
        "high_scan_without_time_range": "未绑定时间范围的大范围扫描",
        "join_path_missing_for_multitable_plan": "多表计划缺少可解释关联路径",
        "multi_table_scan_without_focus": "多表扫描缺少聚焦约束",
        "unsupported_logical_node_type": "存在 compiler 尚不支持的节点类型",
    }

    def approval_guard_blockers(self, query_plan_payload: Any) -> list[dict[str, str]]:
        if not isinstance(query_plan_payload, dict):
            return []
        logical_plan = query_plan_payload.get("logical_plan", {})
        if not isinstance(logical_plan, dict):
            return []
        guard_flags = logical_plan.get("guard_flags", [])
        if not isinstance(guard_flags, list):
            return []
        blockers: list[dict[str, str]] = []
        for item in guard_flags:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            if code not in self.HARD_BLOCK_GUARD_CODES:
                continue
            severity = str(item.get("severity") or "high").strip().lower()
            if severity != "high":
                continue
            blockers.append(
                {
                    "code": code,
                    "message": str(item.get("message") or "").strip(),
                    "severity": severity,
                }
            )
        return blockers

    def ensure_allows_execution(self, query_plan_payload: Any) -> None:
        blockers = self.approval_guard_blockers(query_plan_payload)
        if not blockers:
            return
        formatted_blockers: list[str] = []
        for blocker in blockers:
            code = blocker["code"]
            label = self.BLOCKER_LABELS.get(code, code)
            message = blocker["message"]
            formatted_blockers.append(
                f"{label}（{code}）" if not message else f"{label}（{code}）：{message}"
            )
        raise DomainError(
            "当前草案存在审批前硬阻断，暂不允许直接执行：" + "；".join(formatted_blockers)
        )
