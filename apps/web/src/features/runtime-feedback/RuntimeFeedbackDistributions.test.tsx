// 前端测试：覆盖运行反馈分布页对结果质量告警与复核行动分布的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { RuntimeFeedbackDashboard } from "../../types/api";
import { RuntimeFeedbackDistributions } from "./RuntimeFeedbackDistributions";

describe("RuntimeFeedbackDistributions", () => {
  it("renders result quality warning and review action distributions", () => {
    const dashboard: RuntimeFeedbackDashboard = {
      summary: {},
      distributions: {
        feedback_type_distribution: { result_quality: 2, visualization_preference: 1 },
        provider_distribution: {
          compatible_api: 2,
          local: 1,
          api: 1,
          fallback: 1,
          heuristic_fast_path: 1,
          policy_guard: 1,
        },
        runtime_backend_distribution: { compatible_api: 2, heuristic: 1, local_api: 2, api: 1 },
        tag_distribution: { chart_preference: 2, repair_helpful: 1 },
        result_quality_warning_code_distribution: {
          chart_dataset_ref_drift: 1,
          insight_fallback_used: 1,
          insight_suggestion_without_action: 1,
        },
        result_quality_review_action_distribution: {
          result_quality_review: 2,
          mark_for_revision: 1,
        },
        failed_trace_stage_distribution: {
          semantic_grounding: 1,
          sql_execution: 2,
          insight: 1,
        },
        trusted_observability_evidence_type_distribution: {
          trace_events: 4,
          semantic_context: 3,
          sql_generation_provenance: 2,
          safety_decisions: 2,
          repair_attempts: 1,
        },
        trusted_observability_missing_evidence_distribution: {
          sql_generation_provenance: 3,
          safety_decisions: 4,
          repair_attempts: 2,
        },
        trusted_observability_review_action_distribution: {
          fill_sql_generation_provenance: 3,
          fill_safety_decisions: 4,
          fill_repair_attempts: 2,
        },
        trusted_observability_semantic_evidence_count_distribution: {
          semantic_matched_metric_count: 3,
          semantic_matched_dimension_count: 2,
          semantic_schema_warning_count: 1,
        },
        rating_distribution: {
          "5": 2,
          "2": 1,
        },
        resolution_distribution: {
          accepted: 2,
          revision: 1,
          pending: 1,
        },
      },
      recent_comments: [],
      result_quality_warning_labels: {
        chart_dataset_ref_drift: "后端图表数据集引用漂移",
      },
      failure_attribution_stage_catalog: [{ key: "sql_execution", label: "后端 SQL 执行" }],
      trusted_observability_evidence_type_labels: {
        trace_events: "服务端 Trace 事件",
        semantic_context: "服务端语义上下文",
        sql_generation_provenance: "服务端 SQL 生成证据",
        safety_decisions: "服务端安全决策",
        repair_attempts: "服务端修复尝试",
      },
      trusted_observability_review_action_labels: {
        fill_sql_generation_provenance: "服务端补齐 SQL 生成证据",
        fill_safety_decisions: "服务端补齐安全决策",
        fill_repair_attempts: "服务端补齐修复尝试",
      },
      trusted_observability_semantic_evidence_labels: {
        semantic_matched_metric_count: "服务端命中指标",
        semantic_matched_dimension_count: "服务端命中维度",
        semantic_schema_warning_count: "服务端 Schema 告警",
      },
      trusted_observability_trace_failure_samples: [
        "trace-visualization / visualization / failed / 图表推荐失败",
        "trace-insight / insight / blocked / 洞察证据不足",
      ],
    };

    render(<RuntimeFeedbackDistributions dashboard={dashboard} />);

    expect(screen.getByText("反馈类型分布")).toBeInTheDocument();
    expect(screen.getByText("结果质量: 2")).toBeInTheDocument();
    expect(screen.getByText("图表偏好: 1")).toBeInTheDocument();
    expect(screen.queryByText("result_quality: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("visualization_preference: 1")).not.toBeInTheDocument();
    expect(screen.getByText("模型提供方分布")).toBeInTheDocument();
    expect(screen.getAllByText("兼容 API: 2").length).toBeGreaterThan(0);
    expect(screen.getByText("本地模型: 1")).toBeInTheDocument();
    expect(screen.getAllByText("统一远程 API: 1").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("回退链路: 1")).toBeInTheDocument();
    expect(screen.getByText("规则快速路径: 1")).toBeInTheDocument();
    expect(screen.getByText("策略阻断: 1")).toBeInTheDocument();
    expect(screen.queryByText("compatible_api: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("api: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("heuristic_fast_path: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("policy_guard: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("Provider 分布")).not.toBeInTheDocument();
    expect(screen.getByText("运行后端分布")).toBeInTheDocument();
    expect(screen.getAllByText("兼容 API: 2").length).toBeGreaterThan(0);
    expect(screen.getByText("规则引擎: 1")).toBeInTheDocument();
    expect(screen.getByText("本地/API 路由: 2")).toBeInTheDocument();
    expect(screen.getAllByText("统一远程 API: 1").length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText("local_api: 2")).not.toBeInTheDocument();
    expect(screen.getByText("反馈标签分布")).toBeInTheDocument();
    expect(screen.getAllByText("图表偏好: 2").length).toBeGreaterThan(0);
    expect(screen.getByText("修复有帮助: 1")).toBeInTheDocument();
    expect(screen.queryByText("chart_preference: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("repair_helpful: 1")).not.toBeInTheDocument();
    expect(screen.getByText("结果质量告警分布")).toBeInTheDocument();
    expect(screen.getByText("后端图表数据集引用漂移: 1")).toBeInTheDocument();
    expect(screen.getByText("洞察回退: 1")).toBeInTheDocument();
    expect(screen.getByText("建议不可行动: 1")).toBeInTheDocument();
    expect(screen.queryByText("洞察 fallback: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("chart_dataset_ref_drift: 1")).not.toBeInTheDocument();
    expect(screen.getByText("结果质量复核行动分布")).toBeInTheDocument();
    expect(screen.getByText("结果质量复核: 2")).toBeInTheDocument();
    expect(screen.getByText("标记为修订样本: 1")).toBeInTheDocument();
    expect(screen.queryByText("标记为 revision 样本: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("result_quality_review: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("mark_for_revision: 1")).not.toBeInTheDocument();
    expect(screen.getByText("结果质量失败阶段分布")).toBeInTheDocument();
    expect(screen.getByText("语义定位: 1")).toBeInTheDocument();
    expect(screen.getByText("后端 SQL 执行: 2")).toBeInTheDocument();
    expect(screen.getByText("洞察生成: 1")).toBeInTheDocument();
    expect(screen.queryByText("semantic_grounding: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("sql_execution: 2")).not.toBeInTheDocument();
    expect(screen.getByText("可信观测证据类型")).toBeInTheDocument();
    expect(screen.getByText("服务端 Trace 事件: 4")).toBeInTheDocument();
    expect(screen.getByText("服务端语义上下文: 3")).toBeInTheDocument();
    expect(screen.getByText("服务端 SQL 生成证据: 2")).toBeInTheDocument();
    expect(screen.getByText("服务端安全决策: 2")).toBeInTheDocument();
    expect(screen.getByText("服务端修复尝试: 1")).toBeInTheDocument();
    expect(screen.queryByText("语义上下文: 3")).not.toBeInTheDocument();
    expect(screen.getByText("可信观测缺失证据")).toBeInTheDocument();
    expect(screen.getByText("服务端 SQL 生成证据: 3")).toBeInTheDocument();
    expect(screen.getByText("服务端修复尝试: 2")).toBeInTheDocument();
    expect(screen.getByText("可信观测审查动作")).toBeInTheDocument();
    expect(screen.getByText("服务端补齐 SQL 生成证据: 3")).toBeInTheDocument();
    expect(screen.getByText("服务端补齐安全决策: 4")).toBeInTheDocument();
    expect(screen.getByText("服务端补齐修复尝试: 2")).toBeInTheDocument();
    expect(screen.queryByText("fill_sql_generation_provenance: 3")).not.toBeInTheDocument();
    expect(screen.queryByText("fill_safety_decisions: 4")).not.toBeInTheDocument();
    expect(screen.queryByText("fill_repair_attempts: 2")).not.toBeInTheDocument();
    expect(screen.getByText("可信语义证据计数")).toBeInTheDocument();
    expect(screen.getByText("服务端命中指标: 3")).toBeInTheDocument();
    expect(screen.getByText("服务端命中维度: 2")).toBeInTheDocument();
    expect(screen.getByText("服务端 Schema 告警: 1")).toBeInTheDocument();
    expect(screen.getByText("可信观测失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText("trace-visualization / 可视化 / failed / 图表推荐失败")).toBeInTheDocument();
    expect(screen.getByText("trace-insight / 洞察生成 / blocked / 洞察证据不足")).toBeInTheDocument();
    expect(screen.queryByText("trace-insight / insight / blocked / 洞察证据不足")).not.toBeInTheDocument();
    expect(screen.getByText("评分分布")).toBeInTheDocument();
    expect(screen.getByText("5 分: 2")).toBeInTheDocument();
    expect(screen.getByText("2 分: 1")).toBeInTheDocument();
    expect(screen.queryByText("Rating 分布")).not.toBeInTheDocument();
    expect(screen.getByText("反馈处理结果分布")).toBeInTheDocument();
    expect(screen.getByText("已采纳: 2")).toBeInTheDocument();
    expect(screen.getByText("需修订: 1")).toBeInTheDocument();
    expect(screen.getByText("待处理: 1")).toBeInTheDocument();
    expect(screen.queryByText("Resolution 分布")).not.toBeInTheDocument();
    expect(screen.queryByText("accepted: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("revision: 1")).not.toBeInTheDocument();
    expect(screen.queryByText("pending: 1")).not.toBeInTheDocument();
  });

  it("renders trusted trace failure empty state with localized wording", () => {
    const dashboard: RuntimeFeedbackDashboard = {
      summary: {},
      distributions: {},
      recent_comments: [],
    };

    render(<RuntimeFeedbackDistributions dashboard={dashboard} />);

    expect(screen.getByText("暂无失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText("当前没有可展示的失败或阻断轨迹样本。")).toBeInTheDocument();
    expect(screen.queryByText("当前没有可展示的失败或阻断 trace 样本。")).not.toBeInTheDocument();
  });
});
