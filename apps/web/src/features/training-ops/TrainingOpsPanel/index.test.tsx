// 前端测试：覆盖训练运营入口加载态不会泄漏内部英文治理术语。

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TrainingOpsBriefing, TrainingOpsHandoff, TrainingOpsSummary } from "../../../types/api";
import { TrainingOpsPanel } from ".";

vi.mock("../../../services/api", () => ({
  createTrainingOpsOfflineRefreshRun: vi.fn(),
  createTrainingOpsRefreshRun: vi.fn(),
  downloadTrainingOpsHandoffJson: vi.fn(),
  downloadTrainingOpsHandoffMarkdown: vi.fn(),
  getTrainingOpsBriefing: vi.fn(),
  getTrainingOpsHandoff: vi.fn(),
  getTrainingOpsSummary: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../../services/api"));

function mockLoadedTrainingOpsStage(blockers: string[] = []) {
  apiMock.getTrainingOpsSummary.mockResolvedValue({
    summary: {
      ready_for_training: true,
      combined_record_count: 10,
      real_holdout_pending_count: 0,
      demo_holdout_pending_count: 0,
    },
    guidance: {
      readiness_score: 1,
      blockers,
    },
  } as unknown as TrainingOpsSummary);
  apiMock.getTrainingOpsBriefing.mockResolvedValue({
    current_stage: "ready_for_training",
    stage_summary: [],
    blockers: [],
    next_actions: [],
    recommended_commands: [],
    metrics: {},
  } as unknown as TrainingOpsBriefing);
  apiMock.getTrainingOpsHandoff.mockResolvedValue({
    operational_highlights: [],
    report_targets: [],
    export_targets: [],
    evidence_summary: {},
  } as unknown as TrainingOpsHandoff);
}

describe("TrainingOpsPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders the loading state without raw English governance terms", async () => {
    apiMock.getTrainingOpsSummary.mockReturnValue(new Promise(() => undefined));

    render(<TrainingOpsPanel actorRole="admin" />);

    expect(await screen.findByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(screen.queryByText(/combined/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/holdout/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/readiness/i)).not.toBeInTheDocument();
  });

  it("renders the briefing stage as a localized operations label", async () => {
    mockLoadedTrainingOpsStage();

    render(<TrainingOpsPanel actorRole="admin" />);

    expect(await screen.findByText("当前阶段")).toBeInTheDocument();
    expect(screen.getByText("可进入训练")).toBeInTheDocument();
    expect(screen.queryByText("ready_for_training")).not.toBeInTheDocument();
  });

  it("surfaces a conditional verdict when training is ready but governance blockers remain", async () => {
    mockLoadedTrainingOpsStage(["missing_report_revision"]);

    render(<TrainingOpsPanel actorRole="admin" />);

    expect(await screen.findByText("可有条件进入训练实验")).toBeInTheDocument();
    expect(screen.getByText("有条件")).toBeInTheDocument();
    expect(screen.getByText(/仍有 1 项治理事项需要在运行前确认/)).toBeInTheDocument();
    expect(screen.queryByText("可以进入正式训练实验")).not.toBeInTheDocument();
  });

  it("distinguishes a load failure from a missing training summary", async () => {
    apiMock.getTrainingOpsSummary.mockRejectedValue(new Error("训练摘要接口不可达"));

    render(<TrainingOpsPanel actorRole="admin" />);

    expect(await screen.findByText("训练摘要暂不可用")).toBeInTheDocument();
    expect(screen.getByText("训练摘要接口不可达")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });
});
