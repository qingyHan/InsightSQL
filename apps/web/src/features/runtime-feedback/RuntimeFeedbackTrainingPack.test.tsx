// 前端测试：覆盖运行反馈训练候选包对训练状态和反馈统计的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { RuntimeFeedbackTrainingPack as RuntimeFeedbackTrainingPackPayload } from "../../types/api";
import { RuntimeFeedbackTrainingPack } from "./RuntimeFeedbackTrainingPack";

function buildTrainingPack(): RuntimeFeedbackTrainingPackPayload {
  return {
    summary: {
      feedback_record_count: 12,
      preference_record_count: 4,
      revision_record_count: 3,
      supervised_mix_record_count: 5,
      instruction_mix_record_count: 6,
      chat_mix_record_count: 7,
      visualization_override_record_count: 2,
      accepted_count: 8,
      needs_revision_count: 4,
      helpful_rate: 0.75,
      ready_for_preference_tuning: true,
      ready_for_revision_tuning: false,
      ready_for_supervised_mix_tuning: true,
      preference_skipped_result_quality_needs_review_count: 1,
      revision_skipped_result_quality_needs_review_count: 2,
      skipped_result_quality_needs_review_count: 3,
      skipped_result_quality_warning_code_distribution: {
        chart_dataset_ref_drift: 2,
      },
      skipped_result_quality_failed_trace_stage_distribution: {
        sql_execution: 2,
      },
      skipped_result_quality_trace_failure_record_count: 2,
      trusted_observability_evidence_type_distribution: {
        trace_events: 5,
        safety_decisions: 4,
      },
      trusted_observability_missing_evidence_distribution: {
        sql_generation_provenance: 3,
        safety_decisions: 1,
      },
      trusted_observability_review_action_distribution: {
        fill_sql_generation_provenance: 3,
      },
      trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_metric_count: 2,
      },
      trusted_observability_trace_failure_record_count: 2,
      trusted_observability_coverage_clear: false,
      fallback_record_count: 2,
      repair_record_count: 3,
      provider_distribution: {
        compatible_api: 5,
        fallback: 2,
      },
      tag_distribution: {
        visual_override: 2,
        repair_helpful: 3,
      },
      unmet_conditions: [],
    },
  } as unknown as RuntimeFeedbackTrainingPackPayload;
}

describe("RuntimeFeedbackTrainingPack", () => {
  it("renders localized training pack labels and readiness statuses", () => {
    render(<RuntimeFeedbackTrainingPack trainingPack={buildTrainingPack()} />);

    expect(screen.getByText("监督样本")).toBeInTheDocument();
    expect(screen.getByText("指令样本")).toBeInTheDocument();
    expect(screen.getByText("多轮样本")).toBeInTheDocument();
    expect(screen.getByText("修订样本")).toBeInTheDocument();
    expect(screen.getByText("已采纳反馈")).toBeInTheDocument();
    expect(screen.getByText("需修订反馈")).toBeInTheDocument();
    expect(screen.getByText("有帮助比例")).toBeInTheDocument();
    expect(screen.getByText("修订训练就绪")).toBeInTheDocument();
    expect(screen.getByText("监督样本就绪")).toBeInTheDocument();
    expect(screen.getAllByText("就绪").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("未就绪")).toBeInTheDocument();
    expect(screen.queryByText("supervised mix")).not.toBeInTheDocument();
    expect(screen.queryByText("instruction mix")).not.toBeInTheDocument();
    expect(screen.queryByText("chat mix")).not.toBeInTheDocument();
    expect(screen.queryByText("accepted")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 样本")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 训练就绪")).not.toBeInTheDocument();
    expect(screen.queryByText("needs revision")).not.toBeInTheDocument();
    expect(screen.queryByText("helpful rate")).not.toBeInTheDocument();
    expect(screen.queryByText("ready")).not.toBeInTheDocument();
    expect(screen.queryByText("not ready")).not.toBeInTheDocument();
  });

  it("renders localized training quality slices from the pack summary", () => {
    render(<RuntimeFeedbackTrainingPack trainingPack={buildTrainingPack()} />);

    expect(screen.getByText("样本质量切片")).toBeInTheDocument();
    expect(screen.getByText("回退关联记录")).toBeInTheDocument();
    expect(screen.getAllByText("2 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("修复关联记录")).toBeInTheDocument();
    expect(screen.getAllByText("3 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("供应商分布")).toBeInTheDocument();
    expect(screen.getByText("兼容 API: 5")).toBeInTheDocument();
    expect(screen.getByText("回退链路: 2")).toBeInTheDocument();
    expect(screen.getByText("标签分布")).toBeInTheDocument();
    expect(screen.getByText("图表调整: 2")).toBeInTheDocument();
    expect(screen.getByText("修复有帮助: 3")).toBeInTheDocument();
    expect(screen.queryByText("compatible_api: 5")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("visual_override: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("repair_helpful: 3")).not.toBeInTheDocument();
  });

  it("renders localized training admission governance evidence from the pack summary", () => {
    render(<RuntimeFeedbackTrainingPack trainingPack={buildTrainingPack()} />);

    expect(screen.getByText("训练准入治理")).toBeInTheDocument();
    expect(screen.getByText("偏好隔离待复核")).toBeInTheDocument();
    expect(screen.getByText("1 条")).toBeInTheDocument();
    expect(screen.getByText("修订隔离待复核")).toBeInTheDocument();
    expect(screen.getAllByText("2 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("隔离样本待复核")).toBeInTheDocument();
    expect(screen.getAllByText("3 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("隔离复核信号")).toBeInTheDocument();
    expect(screen.getByText("图表数据集引用漂移: 2")).toBeInTheDocument();
    expect(screen.getByText("隔离失败阶段")).toBeInTheDocument();
    expect(screen.getByText("SQL 执行: 2")).toBeInTheDocument();
    expect(screen.getByText("可信观测准入")).toBeInTheDocument();
    expect(screen.getAllByText("未通过").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("可信观测证据")).toBeInTheDocument();
    expect(screen.getByText("Trace 事件: 5")).toBeInTheDocument();
    expect(screen.getByText("安全决策: 4")).toBeInTheDocument();
    expect(screen.getByText("可信观测缺失证据")).toBeInTheDocument();
    expect(screen.getByText("SQL 生成证据: 3")).toBeInTheDocument();
    expect(screen.getByText("安全决策: 1")).toBeInTheDocument();
    expect(screen.getByText("可信观测复核行动")).toBeInTheDocument();
    expect(screen.getByText("补齐 SQL 生成证据: 3")).toBeInTheDocument();
    expect(screen.getByText("可信语义证据")).toBeInTheDocument();
    expect(screen.getByText("命中指标: 2")).toBeInTheDocument();
    expect(screen.queryByText("chart_dataset_ref_drift: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("sql_execution: 2")).not.toBeInTheDocument();
    expect(screen.queryByText("sql_generation_provenance: 3")).not.toBeInTheDocument();
    expect(screen.queryByText("fill_sql_generation_provenance: 3")).not.toBeInTheDocument();
    expect(screen.queryByText("semantic_matched_metric_count: 2")).not.toBeInTheDocument();
  });
});
