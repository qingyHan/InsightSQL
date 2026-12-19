from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SQLCompilerNarrativeContext:
    where_parts: Sequence[str] = field(default_factory=tuple)
    compiler_filters: Sequence[Any] = field(default_factory=tuple)
    having_clauses: Sequence[str] = field(default_factory=tuple)
    metric_source_tables: Collection[str] = field(default_factory=tuple)
    sensitive_fields: Sequence[str] = field(default_factory=tuple)
    skipped_sensitive_dimensions: Sequence[str] = field(default_factory=tuple)
    skipped_sensitive_filters: Sequence[str] = field(default_factory=tuple)
    skipped_unresolved_dimensions: Sequence[str] = field(default_factory=tuple)
    unresolved_filter_dimensions: Sequence[str] = field(default_factory=tuple)
    table_fallback_note: str | None = None
    runtime_bindings: Sequence[Any] = field(default_factory=tuple)
    compiled_dependency_signature: str | None = None
    compiled_cross_step_input_nodes: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    compiled_source_step_graph_signature: str | None = None
    compiled_plan_segment: Mapping[str, Any] = field(default_factory=dict)
    understanding_guardrail: Mapping[str, Any] | None = None
    compiled_post_node_chain: Sequence[Mapping[str, Any]] = field(default_factory=tuple)


class SQLCompilerNarrativePolicy:
    def common_risk_messages(
        self,
        context: SQLCompilerNarrativeContext,
        *,
        include_post_node_chain: bool,
    ) -> list[str]:
        messages: list[str] = []
        if not context.where_parts:
            messages.append("未显式限制时间范围，请确认扫描范围是否符合分析预期")
        if context.compiler_filters:
            messages.append("当前 SQL 已附带过滤条件，请确认聚焦对象正确")
        if context.having_clauses:
            messages.append("当前 SQL 包含聚合后过滤（HAVING），请确认阈值口径与指标定义一致。")
        if include_post_node_chain and context.compiled_post_node_chain:
            messages.append(
                "当前 SQL 保留了 logical_plan 的后置算子链："
                + self.post_node_chain_label(context.compiled_post_node_chain)
                + "。"
            )
        if len(context.metric_source_tables) > 1:
            messages.append(
                "当前多指标来自不同事实表，系统优先按主指标事实表生成 SQL，建议确认口径一致性。"
            )
        if context.sensitive_fields:
            messages.append(f"查询命中需脱敏字段：{'、'.join(context.sensitive_fields)}")
        if context.skipped_sensitive_dimensions:
            messages.append(f"已移除敏感维度：{'、'.join(context.skipped_sensitive_dimensions)}")
        if context.skipped_sensitive_filters:
            messages.append(f"已忽略敏感过滤条件：{'、'.join(context.skipped_sensitive_filters)}")
        if context.skipped_unresolved_dimensions:
            messages.append(
                f"以下维度未找到可用关联路径：{'、'.join(context.skipped_unresolved_dimensions)}"
            )
        if context.unresolved_filter_dimensions:
            messages.append(
                f"以下过滤条件未找到可用关联路径：{'、'.join(context.unresolved_filter_dimensions)}"
            )
        if context.table_fallback_note:
            messages.append(context.table_fallback_note)
        if context.runtime_bindings:
            messages.append(
                "该步骤依赖前序结果自动绑定过滤条件，执行时会按上一阶段的顶部对象完成聚焦。"
            )
        if context.compiled_dependency_signature:
            messages.append(f"当前步骤依赖前序步骤链：{context.compiled_dependency_signature}。")
        cross_step_label = self.cross_step_input_label(context.compiled_cross_step_input_nodes)
        if cross_step_label:
            messages.append(f"当前步骤在 operator graph 中直接引用了跨 step 上游节点：{cross_step_label}。")
        if context.compiled_source_step_graph_signature:
            messages.append(
                f"当前步骤记录的上游 step graph 合同：{context.compiled_source_step_graph_signature}。"
            )
        segment_signature = context.compiled_plan_segment.get("segment_signature")
        if segment_signature:
            messages.append(f"当前步骤对应的 plan segment：{segment_signature}。")
        if context.understanding_guardrail and isinstance(
            context.understanding_guardrail.get("message"), str
        ):
            messages.append(str(context.understanding_guardrail["message"]))
        return messages

    def rationale_suffix(
        self,
        context: SQLCompilerNarrativeContext,
        *,
        include_post_node_chain: bool,
    ) -> str:
        suffix = ""
        if include_post_node_chain and context.compiled_post_node_chain:
            suffix += f" 后置算子链为 {self.post_node_chain_label(context.compiled_post_node_chain)}。"
        if context.compiled_dependency_signature:
            suffix += f" 依赖链为 {context.compiled_dependency_signature}。"
        cross_step_label = self.cross_step_input_label(context.compiled_cross_step_input_nodes)
        if cross_step_label:
            suffix += f" operator graph 还直接引用了跨 step 上游节点 {cross_step_label}。"
        if context.compiled_source_step_graph_signature:
            suffix += f" 上游步骤算子图合同为 {context.compiled_source_step_graph_signature}。"
        segment_signature = context.compiled_plan_segment.get("segment_signature")
        if segment_signature:
            suffix += f" 对应的计划片段为 {segment_signature}。"
        return suffix

    @staticmethod
    def post_node_chain_label(post_node_chain: Sequence[Mapping[str, Any]]) -> str:
        return " -> ".join(str(item["node_type"]) for item in post_node_chain)

    @staticmethod
    def cross_step_input_label(cross_step_input_nodes: Sequence[Mapping[str, Any]]) -> str:
        return "、".join(
            f"{item['node_id']}[{item['source_step_id']}]"
            for item in cross_step_input_nodes
            if isinstance(item, dict)
        )
