// 前端测试：覆盖查询工作台派生审批检查项的展示文案格式化。

import { describe, expect, it } from "vitest";

import type { QuerySession } from "../../../types/api";
import { deriveApprovalChecklistItems } from "./queryWorkbenchAnalysisDerived";
import type { ApprovalDiagnosticMetrics, SessionDiagnosticMetrics } from "./queryWorkbenchShared";

function buildSessionDiagnosticMetrics(): SessionDiagnosticMetrics {
  return {
    repairAttemptCount: 0,
    preflightRepairAttemptCount: 0,
    runtimeRepairAttemptCount: 0,
    repairCategoryCounts: {},
    latestRepairCategories: [],
  };
}

function buildApprovalDiagnosticMetrics(): ApprovalDiagnosticMetrics {
  return {
    reviewRequired: false,
    stepCount: 0,
    targetTableCount: 0,
    highRiskStepCount: 0,
    highScanStepCount: 0,
    sensitiveStepCount: 0,
    sensitiveFieldCount: 0,
    runtimeBindingStepCount: 0,
    runtimeBindingCount: 0,
    joinPathRiskStepCount: 0,
  };
}

describe("queryWorkbenchAnalysisDerived", () => {
  it("formats approval next action reasons before exposing checklist detail", () => {
    const items = deriveApprovalChecklistItems(
      { status: "approval_pending" } as QuerySession,
      {
        exported_at: "2026-07-02T00:00:00Z",
        session_id: "session-1",
        current_stage: "approval_pending",
        stage_summary: [],
        blockers: [],
        next_actions: [
          {
            key: "result_quality_review",
            label: "复核结果质量",
            target: "approval",
            reason: "结果质量摘要存在 fallback 状态，需要先核对图表和洞察证据。",
          },
        ],
        recommended_follow_ups: [],
        memory_summary: {},
        metrics: {},
      },
      buildSessionDiagnosticMetrics(),
      buildApprovalDiagnosticMetrics(),
    );

    const blockerItem = items.find((item) => item.key === "blockers");

    expect(blockerItem?.detail).toBe("结果质量摘要存在回退状态，需要先核对图表和洞察证据。");
    expect(blockerItem?.detail).not.toContain("fallback 状态");
  });
});
