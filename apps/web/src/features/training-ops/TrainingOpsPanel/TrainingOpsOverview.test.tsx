// 前端测试：覆盖训练运营总览不会在可见文案中泄漏内部英文状态术语。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { TrainingOpsSummary } from "../../../types/api";
import { TrainingOpsOverview } from "./TrainingOpsOverview";

function buildPayload(): TrainingOpsSummary {
  return {
    summary: {
      blockers: ["missing_runtime_feedback_review"],
      ready_for_training: false,
      adapter_fallback_case_count: 2,
      real_holdout_pending_count: 1,
      demo_holdout_pending_count: 3,
    },
    guidance: {
      blockers: ["missing_runtime_feedback_review"],
    },
  } as unknown as TrainingOpsSummary;
}

describe("TrainingOpsOverview", () => {
  it("renders production-facing training signals without a runbook", () => {
    render(
      <TrainingOpsOverview
        payload={buildPayload()}
        briefing={null}
        handoff={null}
        setActiveSection={vi.fn()}
      />,
    );

    expect(screen.getByText("仍有回退样本")).toBeInTheDocument();
    expect(screen.getByText("先清阻塞项再推进训练")).toBeInTheDocument();
    expect(screen.queryByText("训练推进说明")).not.toBeInTheDocument();
    expect(screen.queryByText(/fallback/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/blocker/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/adapter exact match/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/combined/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/holdout/i)).not.toBeInTheDocument();
  });
});
