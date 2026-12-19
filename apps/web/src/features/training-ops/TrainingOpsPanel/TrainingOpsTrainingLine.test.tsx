// 前端测试：覆盖训练运营训练主线对训练混合与就绪状态的展示契约。

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { TrainingOpsSummary } from "../../../types/api";
import { TrainingOpsTrainingLine } from "./TrainingOpsTrainingLine";

function buildPayload(): TrainingOpsSummary {
  return {
    summary: {
      combined_record_count: 12,
      train_count: 8,
      valid_count: 2,
      test_count: 2,
      runtime_feedback_instruction_mix_count: 3,
      runtime_feedback_chat_mix_count: 4,
      runtime_feedback_supervised_mix_count: 5,
      adapter_exact_match_rate: 0.9,
      adapter_fallback_case_count: 1,
      latest_training_execution_state_observed: true,
      latest_training_execution_evidence_observed: false,
      latest_training_execution_confirmed: false,
      latest_training_run_label: "combined_smoke_dlcv",
      latest_training_global_step: 0,
      runtime_feedback_training_pack_ready_for_tuning: true,
      runtime_feedback_provider_mix_ready: false,
      runtime_feedback_ready_for_operational_tuning: true,
      runtime_feedback_ready_for_tuning: false,
      runtime_feedback_ready_for_revision_tuning: true,
      runtime_feedback_ready_for_supervised_mix_tuning: false,
    },
    training_data_summary: {
      synthetic_record_count: 1,
      session_record_count: 2,
      demo_enterprise_record_count: 3,
      distilled_record_count: 4,
    },
  } as unknown as TrainingOpsSummary;
}

describe("TrainingOpsTrainingLine", () => {
  it("renders training mix and readiness labels without raw English status text", () => {
    render(<TrainingOpsTrainingLine payload={buildPayload()} />);

    expect(screen.getByText("训练资产概览")).toBeInTheDocument();
    expect(screen.getByText("可用样本")).toBeInTheDocument();
    expect(screen.getByText("最近训练")).toBeInTheDocument();
    fireEvent.click(screen.getByText("查看样本构成与训练证据"));
    expect(screen.getByText("反馈指令样本")).toBeInTheDocument();
    expect(screen.getByText("反馈多轮样本")).toBeInTheDocument();
    expect(screen.getByText("反馈监督样本")).toBeInTheDocument();
    expect(screen.getByText("训练 / 验证 / 测试")).toBeInTheDocument();
    expect(screen.getByText("适配器精确匹配率")).toBeInTheDocument();
    expect(screen.getByText("适配器回退样本")).toBeInTheDocument();
    expect(screen.getByText("训练执行状态")).toBeInTheDocument();
    expect(screen.getByText("状态已记录")).toBeInTheDocument();
    expect(screen.getByText("训练执行证据")).toBeInTheDocument();
    expect(screen.getByText("证据未观察")).toBeInTheDocument();
    expect(screen.getByText("训练执行确认")).toBeInTheDocument();
    expect(screen.getByText("未确认")).toBeInTheDocument();
    expect(screen.getByText("训练全局步数")).toBeInTheDocument();
    expect(screen.getByText("偏好训练")).toBeInTheDocument();
    expect(screen.getByText("修订训练")).toBeInTheDocument();
    expect(screen.getByText("监督混合训练")).toBeInTheDocument();
    fireEvent.click(screen.getByText("查看准入依赖"));
    expect(screen.getByText("训练包数量")).toBeInTheDocument();
    expect(screen.getByText("提供方组合")).toBeInTheDocument();
    expect(screen.getByText("运营闭环")).toBeInTheDocument();
    expect(screen.getAllByText("就绪").length).toBeGreaterThanOrEqual(3);
    expect(screen.getAllByText("未就绪").length).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText("反馈 instruction mix")).not.toBeInTheDocument();
    expect(screen.queryByText("反馈 chat mix")).not.toBeInTheDocument();
    expect(screen.queryByText("反馈 supervised mix")).not.toBeInTheDocument();
    expect(screen.queryByText("adapter exact match")).not.toBeInTheDocument();
    expect(screen.queryByText("adapter fallback")).not.toBeInTheDocument();
    expect(screen.queryByText("Adapter 精确匹配率")).not.toBeInTheDocument();
    expect(screen.queryByText("Adapter 回退样本")).not.toBeInTheDocument();
    expect(screen.queryByText("Provider Mix 就绪")).not.toBeInTheDocument();
    expect(screen.queryByText("Combined 训练主线")).not.toBeInTheDocument();
    expect(screen.queryByText("train / valid / test")).not.toBeInTheDocument();
    expect(screen.queryByText("训练 global step")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 训练就绪")).not.toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_confirmed")).not.toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_state_observed")).not.toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_evidence_observed")).not.toBeInTheDocument();
    expect(screen.queryByText("证据已记录")).not.toBeInTheDocument();
    expect(screen.queryByText("证据未确认")).not.toBeInTheDocument();
    expect(screen.queryByText("ready")).not.toBeInTheDocument();
    expect(screen.queryByText("not ready")).not.toBeInTheDocument();
  });
});
