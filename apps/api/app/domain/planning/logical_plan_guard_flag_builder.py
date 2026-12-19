from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.planning.plan_contract import PlanContractService
from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.query_contracts import (
    LogicalPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class LogicalPlanGuardFlagDependencies:
    compiler_supported_node_types: set[str]
    contract_service: PlanContractService

    @classmethod
    def from_contract_service(
        cls,
        contract_service: PlanContractService,
        *,
        compiler_supported_node_types: set[str],
    ) -> LogicalPlanGuardFlagDependencies:
        return cls(
            compiler_supported_node_types=compiler_supported_node_types,
            contract_service=contract_service,
        )


class LogicalPlanGuardFlagBuilder:
    """Build guard flags for logical plans and compiled SQL drift."""

    def __init__(
        self,
        *,
        dependencies: LogicalPlanGuardFlagDependencies,
        understanding_guardrail_policy: PlanningUnderstandingGuardrailPolicy | None = None,
    ) -> None:
        self.deps = dependencies
        self.contract_service = dependencies.contract_service
        self.understanding_guardrail_policy = (
            understanding_guardrail_policy or PlanningUnderstandingGuardrailPolicy()
        )

    def build(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        logical_plan: LogicalPlan,
        semantic: SemanticConfig | None = None,
        sql_draft: SqlDraft | None = None,
    ) -> list[dict[str, Any]]:
        semantic = semantic or SemanticConfig()
        flags: list[dict[str, Any]] = []
        candidate_table_names = {
            str(table.get("name"))
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        }
        role_scope_trace = grounded_context.get("role_scope_trace", [])
        sensitive_field_access: dict[tuple[str, str], str] = {}
        for field in semantic.sensitive_fields:
            if isinstance(field, dict):
                table_name = str(field.get("table") or "").strip()
                field_name = str(field.get("field") or "").strip()
                access = str(field.get("access") or "deny").lower()
            else:
                table_name = str(getattr(field, "table", "") or "").strip()
                field_name = str(getattr(field, "field", "") or "").strip()
                access = str(getattr(field, "access", "deny") or "deny").lower()
            if table_name and field_name:
                sensitive_field_access[(table_name, field_name)] = access
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        required_tables = [
            str(item)
            for item in grounded_context.get("required_tables", [])
            if isinstance(item, str) and item
        ]
        raw_join_path_candidates = grounded_context.get("join_path_candidates", [])
        join_path_candidates = (
            raw_join_path_candidates if isinstance(raw_join_path_candidates, list) else []
        )
        business_object = str(request.business_object or "").strip()
        if business_object.startswith("raw_") and request.metrics:
            flags.append(
                {
                    "code": "raw_business_object_for_metric_query",
                    "severity": "high",
                    "message": (
                        f"当前业务指标查询仍落在原始对象 {business_object} 上，"
                        "应先回到理解/语义层重新生成业务化对象。"
                    ),
                }
            )
        if (
            business_object
            and candidate_table_names
            and business_object not in candidate_table_names
        ):
            flags.append(
                {
                    "code": "business_object_outside_grounding_scope",
                    "severity": "high",
                    "message": (
                        f"当前业务对象 {business_object} 不在 grounding 保留的候选表中，"
                        "直接执行可能落到错误对象。"
                    ),
                }
            )
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        if self.understanding_guardrail_policy.should_suppress_window_ranking(
            request, low_confidence_slots
        ):
            slot_labels = "、".join(
                self.understanding_guardrail_policy.format_understanding_slot_labels(
                    low_confidence_slots, limit=2
                )
            )
            flags.append(
                {
                    "code": "understanding_low_confidence_window_ranking_suppressed",
                    "severity": "medium",
                    "message": (
                        "当前分组排名相关槽位仍低置信，系统已保守抑制窗口排名自动扩展"
                        + (f"（{slot_labels}）" if slot_labels else "")
                        + "。"
                    ),
                }
            )
        requested_dimension_names = list(
            dict.fromkeys(
                [
                    *request.dimensions,
                    *request.partition_dimensions,
                    *[item.dimension_name for item in request.filters if item.dimension_name],
                ]
            )
        )
        denied_sensitive_dimensions: list[str] = []
        masked_sensitive_dimensions: list[str] = []
        for dimension_name in requested_dimension_names:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                continue
            field_access = sensitive_field_access.get((dimension.source_table, dimension.column))
            if field_access == "deny" and dimension_name not in denied_sensitive_dimensions:
                denied_sensitive_dimensions.append(dimension_name)
            elif field_access == "mask" and dimension_name not in masked_sensitive_dimensions:
                masked_sensitive_dimensions.append(dimension_name)
        if denied_sensitive_dimensions:
            flags.append(
                {
                    "code": "denied_sensitive_field_access",
                    "severity": "high",
                    "message": (
                        f"当前请求显式命中了禁止访问的敏感字段：{'、'.join(denied_sensitive_dimensions)}。"
                    ),
                }
            )
        if masked_sensitive_dimensions:
            flags.append(
                {
                    "code": "masked_sensitive_field_access",
                    "severity": "medium",
                    "message": (
                        f"当前请求显式命中了需脱敏字段：{'、'.join(masked_sensitive_dimensions)}，"
                        "审批前请确认是否允许以脱敏结果继续分析。"
                    ),
                }
            )
        conflicting_scope_dimensions = [
            dimension_name
            for dimension_name in self.contract_service.conflicting_scope_dimensions(request)
            if dimension_name
        ]
        if conflicting_scope_dimensions:
            flags.append(
                {
                    "code": "user_filter_conflicts_with_role_scope",
                    "severity": "high",
                    "message": (
                        "当前用户显式过滤条件与角色范围过滤冲突："
                        f"{'、'.join(conflicting_scope_dimensions)}。"
                        "建议先调整请求口径或更换授权范围后再重新生成草案。"
                    ),
                }
            )
        unenforceable_scope_dimensions = [
            dimension_name
            for dimension_name in self.contract_service.unenforceable_scope_dimensions(
                request,
                candidate_table_names,
                dimension_map,
            )
            if dimension_name
        ]
        if unenforceable_scope_dimensions:
            flags.append(
                {
                    "code": "role_scope_filter_unenforceable",
                    "severity": "high",
                    "message": (
                        "当前角色范围过滤字段未能进入 grounding 保留范围："
                        f"{'、'.join(unenforceable_scope_dimensions)}。"
                        "继续执行可能导致权限约束无法稳定下沉到 SQL。"
                    ),
                }
            )
        unresolved_scope_join_dimensions = [
            dimension_name
            for dimension_name in self.contract_service.scope_dimensions_with_unresolved_join_paths(
                request,
                grounded_context.get("join_path_candidates", []),
                dimension_map,
                candidate_table_names,
            )
            if dimension_name
        ]
        if unresolved_scope_join_dimensions:
            flags.append(
                {
                    "code": "role_scope_join_path_unresolved",
                    "severity": "high",
                    "message": (
                        "当前角色范围过滤依赖的关联路径未解析完成："
                        f"{'、'.join(unresolved_scope_join_dimensions)}。"
                        "继续执行可能导致权限过滤无法稳定下沉到 SQL。"
                    ),
                }
            )
        if self.contract_service.scope_business_object_unreachable(
            request,
            grounded_context.get("join_path_candidates", []),
            dimension_map,
        ):
            business_object = str(request.business_object or "").strip()
            flags.append(
                {
                    "code": "role_scope_business_object_unreachable",
                    "severity": "high",
                    "message": (
                        f"当前业务对象 {business_object} 无法通过角色范围锚点稳定约束。"
                        "继续执行可能绕开现有权限边界。"
                    ),
                }
            )
        scope_table_coverage_gaps = [
            table_name
            for table_name in self.contract_service.scope_table_coverage_gaps(
                request,
                required_tables,
                grounded_context.get("join_path_candidates", []),
                dimension_map,
            )
            if table_name
        ]
        if scope_table_coverage_gaps:
            flags.append(
                {
                    "code": "role_scope_table_coverage_gap",
                    "severity": "high",
                    "message": (
                        "当前查询触达了角色范围无法稳定约束的表："
                        f"{'、'.join(scope_table_coverage_gaps)}。"
                        "继续执行可能绕开现有权限过滤边界。"
                    ),
                }
            )
        sql_target_table_gaps = [
            table_name
            for table_name in self.contract_service.scope_sql_target_table_gaps(
                request,
                sql_draft,
                grounded_context.get("join_path_candidates", []),
                dimension_map,
            )
            if table_name and table_name not in scope_table_coverage_gaps
        ]
        if sql_target_table_gaps:
            flags.append(
                {
                    "code": "role_scope_sql_target_table_gap",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 实际触达了角色范围无法稳定约束的表："
                        f"{'、'.join(sql_target_table_gaps)}。"
                        "这说明生成结果已经偏离规划阶段的权限边界。"
                    ),
                }
            )
        dependency_contract_drifts = self.contract_service.compiled_dependency_contract_drifts(
            logical_plan,
            sql_draft,
        )
        if dependency_contract_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留依赖链）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in dependency_contract_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_dependency_contract_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的跨步骤依赖链已经偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变 cross-step binding 语义。"
                    ),
                }
            )
        cross_step_input_drifts = self.contract_service.compiled_cross_step_input_drifts(
            logical_plan,
            sql_draft,
        )
        if cross_step_input_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留跨步骤输入图）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in cross_step_input_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_cross_step_input_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的跨步骤 operator 输入图已经偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变跨步骤输入依赖语义。"
                    ),
                }
            )
        source_step_graph_drifts = self.contract_service.compiled_source_step_graph_drifts(
            logical_plan,
            sql_draft,
        )
        if source_step_graph_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留上游 step graph 合同）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in source_step_graph_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_source_step_graph_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的上游 source step graph 合同已偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变 derived step 所依赖的上游 operator graph 语义。"
                    ),
                }
            )
        wrapper_chain_drifts = self.contract_service.compiled_wrapper_chain_drifts(
            logical_plan,
            sql_draft,
        )
        if wrapper_chain_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留 wrapper chain）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in wrapper_chain_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_wrapper_chain_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的 wrapper operator chain 已偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变 cte/subquery 的包装语义。"
                    ),
                }
            )
        post_node_chain_drifts = self.contract_service.compiled_post_node_chain_drifts(
            logical_plan,
            sql_draft,
        )
        if post_node_chain_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留后置算子链）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in post_node_chain_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_post_node_chain_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的后置 operator chain 已偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变 having/sort/limit/window 的组合语义。"
                    ),
                }
            )
        step_graph_drifts = self.contract_service.compiled_step_graph_drifts(
            logical_plan,
            sql_draft,
        )
        granular_operator_drifts_present = bool(
            dependency_contract_drifts
            or cross_step_input_drifts
            or source_step_graph_drifts
            or wrapper_chain_drifts
            or post_node_chain_drifts
        )
        if step_graph_drifts and not granular_operator_drifts_present:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else (
                    f"{item['step_id']}（期望 {item['expected_signature']}，但最终 SQL 未保留 step graph 合同）"
                    if item["reason"] == "missing_in_sql"
                    else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                )
                for item in step_graph_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_step_graph_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的 step graph 合同已偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 compiler 或 repair 已改变 nested operator graph 的整体语义。"
                    ),
                }
            )
        plan_segment_drifts = self.contract_service.compiled_plan_segment_drifts(
            logical_plan,
            sql_draft,
        )
        if plan_segment_drifts and not granular_operator_drifts_present and not step_graph_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']}（期望 {item['expected_signature']}，实际 {item['observed_signature']}）"
                if item["reason"] == "signature_mismatch"
                else f"{item['step_id']}（最终 SQL 额外引入了 {item['observed_signature']}）"
                for item in plan_segment_drifts[:3]
            )
            flags.append(
                {
                    "code": "compiled_plan_segment_drift",
                    "severity": "high",
                    "message": (
                        "当前最终 SQL 的计划片段映射已偏离 logical_plan 规划结果："
                        f"{formatted_drifts}。"
                        "这说明 step 与 plan segment 的对应关系已经被 compiler 或 repair 改写。"
                    ),
                }
            )
        primary_target_table_drift = self.contract_service.scope_primary_sql_target_table_drift(
            request,
            semantic,
            sql_draft,
            grounded_context.get("join_path_candidates", []),
            dimension_map,
        )
        if (
            primary_target_table_drift
            and primary_target_table_drift["table"] not in sql_target_table_gaps
        ):
            drift_table = primary_target_table_drift["table"]
            expected_tables = primary_target_table_drift["expected_tables"]
            flags.append(
                {
                    "code": "role_scope_primary_target_table_drift",
                    "severity": "high",
                    "message": (
                        f"当前最终 SQL 以 {drift_table} 作为主事实表/主对象，"
                        f"但角色范围下可解释的主落点仅有 {'、'.join(expected_tables)}。"
                        "这说明 compiler 或 repair 已把主分析对象漂移到其他表。"
                    ),
                }
            )
        step_target_table_drifts = self.contract_service.scope_step_target_table_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=grounded_context.get("join_path_candidates", []),
            dimension_map=dimension_map,
        )
        if step_target_table_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']} -> {item['table']}" for item in step_target_table_drifts
            )
            expected_tables = "、".join(step_target_table_drifts[0]["expected_tables"])
            flags.append(
                {
                    "code": "role_scope_step_target_table_drift",
                    "severity": "high",
                    "message": (
                        "当前多步 SQL 中有步骤把主事实表/主对象漂移到了角色范围下不可解释的对象："
                        f"{formatted_drifts}。"
                        f"当前 scope 下允许的主落点仅有 {expected_tables}。"
                    ),
                }
            )
        derived_source_step_drifts = self.contract_service.scope_derived_source_step_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=grounded_context.get("join_path_candidates", []),
            dimension_map=dimension_map,
        )
        if derived_source_step_drifts:
            formatted_drifts = "；".join(
                f"{item['step_id']} <- {item['source_step_ids']}"
                for item in derived_source_step_drifts
            )
            flags.append(
                {
                    "code": "role_scope_derived_source_step_drift",
                    "severity": "high",
                    "message": (
                        "当前派生步骤依赖了主对象已漂移的 SQL source step："
                        f"{formatted_drifts}。"
                        "继续执行会把越界对象的结果继续传递到 compare/share_of_total 等非 SQL 步骤。"
                    ),
                }
            )
        unresolved_policy_dimensions = [
            dimension_name
            for dimension_name in self.contract_service.unresolved_role_scope_policy_dimensions(
                role_scope_trace
            )
            if dimension_name
        ]
        if unresolved_policy_dimensions:
            flags.append(
                {
                    "code": "role_scope_policy_dimension_not_found",
                    "severity": "high",
                    "message": (
                        "当前角色范围策略引用了语义层不存在的维度："
                        f"{'、'.join(unresolved_policy_dimensions)}。"
                        "继续执行会导致权限策略无法生效。"
                    ),
                }
            )
        has_explainable_join_path = bool(join_path_candidates)
        if not request.time_range and any(
            node.node_type in {"scan", "join", "aggregate", "window"} for node in logical_plan.nodes
        ):
            severity = (
                "high"
                if any(node.node_type == "window" for node in logical_plan.nodes)
                or (len(required_tables) > 1 and not has_explainable_join_path)
                else "medium"
            )
            flags.append(
                {
                    "code": "high_scan_without_time_range",
                    "severity": severity,
                    "message": "当前 logical_plan 缺少时间范围约束，可能触发高风险的大范围扫描。",
                }
            )
        if len(required_tables) > 1 and not has_explainable_join_path:
            flags.append(
                {
                    "code": "join_path_missing_for_multitable_plan",
                    "severity": "high",
                    "message": "当前 logical_plan 依赖多表结果，但 grounding 阶段没有给出可解释的关联路径。",
                }
            )
        if (
            len(required_tables) > 1
            and not request.time_range
            and not request.filters
            and not request.scoped_filters
        ):
            flags.append(
                {
                    "code": "multi_table_scan_without_focus",
                    "severity": "medium" if has_explainable_join_path else "high",
                    "message": "当前 logical_plan 同时涉及多张表，但缺少时间范围或过滤约束，扫描范围过宽。",
                }
            )

        unsupported_node_types = sorted(
            {
                node.node_type
                for node in logical_plan.nodes
                if node.node_type not in self.deps.compiler_supported_node_types
            }
        )
        if unsupported_node_types:
            flags.append(
                {
                    "code": "unsupported_logical_node_type",
                    "severity": "high",
                    "message": f"当前 logical_plan 包含 compiler 尚不支持的节点类型：{'、'.join(unsupported_node_types)}。",
                }
            )

        for node in logical_plan.nodes:
            if node.node_type != "window":
                continue
            partition_missing_dimensions = [
                field_name
                for field_name in node.partition_by
                if field_name not in node.dimensions and field_name not in node.group_by
            ]
            if partition_missing_dimensions:
                flags.append(
                    {
                        "code": "window_partition_not_projected",
                        "severity": "high",
                        "message": (
                            f"窗口节点 {node.node_id} 的分组字段 {'、'.join(partition_missing_dimensions)} "
                            "未出现在维度或分组列中。"
                        ),
                        "node_id": node.node_id,
                    }
                )
            if not node.order_by:
                flags.append(
                    {
                        "code": "window_order_missing",
                        "severity": "high",
                        "message": f"窗口节点 {node.node_id} 缺少排序配置，当前排名语义不完整。",
                        "node_id": node.node_id,
                    }
                )
        return flags
