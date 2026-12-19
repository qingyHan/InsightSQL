"""项目通用常量定义。

所有跨模块共享的常量应集中定义在此处，避免多处拷贝导致的一致性问题。
"""

from __future__ import annotations

REPAIR_CATEGORY_LABELS: dict[str, str] = {
    "missing_table": "缺表切表",
    "missing_column": "字段映射",
    "join_path": "关联修复",
    "runtime_binding": "绑定链修复",
    "operator_chain": "算子链回正",
    "window_ranking_fallback": "窗口排名降级",
    "window_partition_alignment": "窗口分组对齐",
    "window_order_alignment": "窗口排序对齐",
    "understanding_guardrail": "理解护栏降级",
    "role_scope_alignment": "权限主对象回正",
    "filter_relaxation": "过滤放宽",
    "empty_table_pruning": "空表剪枝",
    "time_range_expand": "时间扩窗",
    "conservative_regeneration": "保守重生成",
    "other": "其他修复",
}

REPAIR_LAYER_LABELS: dict[str, str] = {
    "plan_fix": "计划修复",
    "compiler_fix": "编译修复",
    "sql_text_fix": "SQL 文本修复",
}

WINDOW_REPAIR_REASON_LABELS: dict[str, str] = {
    "dense_rank_to_rank": "Dense Rank 降级为 Rank",
    "rank_to_row_number": "Rank 降级为 Row Number",
    "window_function_adjusted": "窗口函数已调整",
}

WINDOW_FAILURE_NODE_KIND_LABELS: dict[str, str] = {
    "window_function": "窗口函数节点",
    "partition": "分组分区节点",
    "order_by": "排序节点",
}

RESULT_QUALITY_WARNING_LABELS: dict[str, str] = {
    "chart_binding_field_drift": "图表字段漂移",
    "chart_dataset_ref_drift": "图表数据集引用漂移",
    "chart_option_contract_violation": "图表契约异常",
    "chart_result_mismatch": "图表结果不一致",
    "chart_without_explanation": "图表缺少解释",
    "dataset_without_chart": "数据集未覆盖",
    "empty_dataset": "空数据集",
    "insight_evidence_field_ref_drift": "洞察字段引用漂移",
    "insight_evidence_ref_drift": "洞察引用漂移",
    "insight_fallback_used": "洞察回退",
    "insight_suggestion_without_action": "建议不可行动",
    "no_chart_generated": "未生成图表",
    "no_insight_statement": "无洞察语句",
    "unsupported_insight_statement": "洞察缺证据",
}
