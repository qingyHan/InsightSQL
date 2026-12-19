"""SQL 编译叙事策略测试。

覆盖通用风险文案和 rationale suffix 生成规则。"""

from __future__ import annotations

from app.domain.sql.compiler_narrative_policy import (
    SQLCompilerNarrativeContext,
    SQLCompilerNarrativePolicy,
)


def test_compiler_narrative_policy_builds_common_risk_messages() -> None:
    policy = SQLCompilerNarrativePolicy()
    context = SQLCompilerNarrativeContext(
        where_parts=[],
        compiler_filters=[object()],
        having_clauses=["SUM(amount) > :threshold"],
        metric_source_tables={"sales_orders", "inventory_snapshots"},
        sensitive_fields=["手机号"],
        skipped_sensitive_dimensions=["客户"],
        skipped_sensitive_filters=["手机号"],
        skipped_unresolved_dimensions=["渠道"],
        unresolved_filter_dimensions=["区域"],
        table_fallback_note="表不可用，已回退。",
        runtime_bindings=[object()],
        compiled_dependency_signature="main:aggregate",
        compiled_cross_step_input_nodes=[
            {"node_id": "main_result", "source_step_id": "main", "node_type": "aggregate"}
        ],
        compiled_source_step_graph_signature="main_graph",
        compiled_plan_segment={"segment_signature": "segment_a"},
        understanding_guardrail={"message": "规划提醒"},
        compiled_post_node_chain=[{"node_type": "having"}, {"node_type": "sort"}],
    )

    messages = policy.common_risk_messages(context, include_post_node_chain=True)

    assert messages == [
        "未显式限制时间范围，请确认扫描范围是否符合分析预期",
        "当前 SQL 已附带过滤条件，请确认聚焦对象正确",
        "当前 SQL 包含聚合后过滤（HAVING），请确认阈值口径与指标定义一致。",
        "当前 SQL 保留了 logical_plan 的后置算子链：having -> sort。",
        "当前多指标来自不同事实表，系统优先按主指标事实表生成 SQL，建议确认口径一致性。",
        "查询命中需脱敏字段：手机号",
        "已移除敏感维度：客户",
        "已忽略敏感过滤条件：手机号",
        "以下维度未找到可用关联路径：渠道",
        "以下过滤条件未找到可用关联路径：区域",
        "表不可用，已回退。",
        "该步骤依赖前序结果自动绑定过滤条件，执行时会按上一阶段的顶部对象完成聚焦。",
        "当前步骤依赖前序步骤链：main:aggregate。",
        "当前步骤在 operator graph 中直接引用了跨 step 上游节点：main_result[main]。",
        "当前步骤记录的上游 step graph 合同：main_graph。",
        "当前步骤对应的 plan segment：segment_a。",
        "规划提醒",
    ]


def test_compiler_narrative_policy_builds_rationale_suffix() -> None:
    policy = SQLCompilerNarrativePolicy()
    context = SQLCompilerNarrativeContext(
        compiled_dependency_signature="main:aggregate",
        compiled_cross_step_input_nodes=[
            {"node_id": "main_result", "source_step_id": "main", "node_type": "aggregate"}
        ],
        compiled_source_step_graph_signature="main_graph",
        compiled_plan_segment={"segment_signature": "segment_a"},
        compiled_post_node_chain=[{"node_type": "sort"}],
    )

    assert policy.rationale_suffix(context, include_post_node_chain=True) == (
        " 后置算子链为 sort。"
        " 依赖链为 main:aggregate。"
        " operator graph 还直接引用了跨 step 上游节点 main_result[main]。"
        " 上游步骤算子图合同为 main_graph。"
        " 对应的计划片段为 segment_a。"
    )
