// 前端测试：覆盖训练报告页只呈现可交付报告与导出操作，不泄露内部运行命令。

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { TrainingOpsSummary } from "../../../types/api";
import { TrainingOpsReports } from "./TrainingOpsReports";

function buildPayload(recommendedCommands: Array<Record<string, string>> = []): TrainingOpsSummary {
  return {
    summary: {},
    training_data_summary: {},
    training_readiness_summary: {},
    project_readiness_summary: {},
    runtime_feedback_summary: {},
    runtime_feedback_collection_workbook_summary: {},
    data_governance_summary: {},
    holdout_review_summary: {},
    holdout_gap_summary: {},
    insight_evidence_calibration_summary: {},
    model_route_calibration_summary: {},
    llm_data_policy_summary: {},
    reports: {
      briefing: {
        label: "训练运营简报",
        filename: "training-ops-briefing-latest.json",
        path: "evaluation/reports/training-ops-briefing-latest.json",
        exists: true,
        updated_at: "2026-07-02T00:00:00Z",
      },
      handoff: {
        label: "训练运营交接单",
        filename: "training-ops-handoff-latest.json",
        path: "evaluation/reports/training-ops-handoff-latest.json",
        exists: false,
        updated_at: null,
      },
    },
    guidance: {
      severity: "medium",
      blockers: [],
      next_steps: [],
      recommended_commands: recommendedCommands,
    },
  } as unknown as TrainingOpsSummary;
}

describe("TrainingOpsReports", () => {
  it("renders report availability without exposing storage paths", () => {
    render(<TrainingOpsReports payload={buildPayload()} />);

    expect(screen.getByText("报告与导出")).toBeInTheDocument();
    expect(screen.getAllByText("训练运营简报").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("训练运营交接单").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("已生成")).toBeInTheDocument();
    expect(screen.getByText("缺失")).toBeInTheDocument();
    expect(screen.queryByText("evaluation/reports/training-ops-briefing-latest.json")).not.toBeInTheDocument();
  });

  it("does not expose backend runbook commands in the production report view", () => {
    render(
      <TrainingOpsReports
        payload={buildPayload([
          {
            label: "启动本地模型服务",
            command: "make start-local-llm-vllm",
            reason: "当前模型服务不可达。",
          },
          {
            label: "补录真实派生候选问题",
            command: "EDIT configs/evaluation/real_holdout_derived_candidates.json",
            reason: "补齐来源证据。",
          },
        ])}
      />,
    );

    expect(screen.getByText("关键报告")).toBeInTheDocument();
    expect(screen.queryByText("交付前需处理")).not.toBeInTheDocument();
    expect(screen.queryByText("推荐命令队列")).not.toBeInTheDocument();
    expect(screen.queryByText("make start-local-llm-vllm")).not.toBeInTheDocument();
    expect(screen.queryByText("EDIT configs/evaluation/real_holdout_derived_candidates.json")).not.toBeInTheDocument();
  });
});
