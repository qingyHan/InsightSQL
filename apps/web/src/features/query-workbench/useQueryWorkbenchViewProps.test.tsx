// 前端测试：覆盖查询工作台 view props 组装、操作回调和展示状态契约。

import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QuerySession } from "../../types/api";
import { useQueryWorkbenchViewProps } from "./useQueryWorkbenchViewProps";

function buildSession(overrides: Partial<QuerySession> = {}): QuerySession {
  return {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-admin",
    user_role: "admin",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status: "approval_pending",
    approval_status: "pending",
    clarification_questions: [],
    clarification_answers: {},
    structured_request: {} as QuerySession["structured_request"],
    query_plan: {} as QuerySession["query_plan"],
    grounded_context: {},
    sql_draft: { approval_required: true, steps: [] },
    execution_result: {
      status: "success",
      datasets: [],
      elapsed_ms: 0,
      warnings: [],
      derived_metrics: {},
    },
    chart_specs: [],
    insight_report: {
      summary: "",
      current_state: [],
      comparison: [],
      anomalies: [],
      reasons: [],
      suggestions: [],
    },
    follow_up_context: {},
    repair_attempts: [],
    state_history: [],
    audit_log: [],
    version: 1,
    created_at: "2026-04-10T00:00:00Z",
    updated_at: "2026-04-10T00:00:00Z",
    ...overrides,
  };
}

function buildProps(overrides: Partial<Parameters<typeof useQueryWorkbenchViewProps>[0]> = {}) {
  return {
    cardSize: "default" as const,
    activeSession: buildSession(),
    canRunQueries: true,
    workspaceView: "overview" as const,
    setWorkspaceView: vi.fn(),
    activeSessionBlockedAction: "等待审批",
    activeSessionDatasourceName: "demo",
    activeSessionDatasetCount: 0,
    hasSqlDraft: true,
    hasExecutionDatasets: false,
    feedbackEntries: [],
    sessionTimingMetrics: {},
    sessionChain: [],
    setActiveSessionId: vi.fn(),
    clarificationAnswers: {},
    setClarificationAnswers: vi.fn(),
    handleClarify: vi.fn().mockResolvedValue(undefined),
    handleApprove: vi.fn().mockResolvedValue(undefined),
    submitting: false,
    approvalChecklistItems: [],
    sessionBriefing: null,
    sessionDiagnosticMetrics: {
      repairAttemptCount: 0,
      preflightRepairAttemptCount: 0,
      runtimeRepairAttemptCount: 0,
      repairCategoryCounts: {},
      latestRepairCategories: [],
    },
    approvalDiagnosticMetrics: {
      reviewRequired: true,
      attentionLevel: "high",
      attentionLabel: "高风险",
    },
    chartFilters: [],
    chartFilterLabel: "",
    currentSqlText: "SELECT 1",
    currentInsightText: "",
    handleFollowUp: vi.fn().mockResolvedValue(undefined),
    chartOverrides: {},
    quickFollowFocus: [],
    compactFollowUp: false,
    resetResultInteractions: vi.fn(),
    resetChartOverrides: vi.fn(),
    clearChartFilter: vi.fn(),
    handleChartSelection: vi.fn(),
    handleChartOverrideChange: vi.fn(),
    resetChartOverride: vi.fn(),
    liveEvents: [],
    repairHotspotSummary: "当前还没有明显修复热点。",
    latestRepairSummary: "当前没有额外修复分类记录。",
    handleResume: vi.fn().mockResolvedValue(undefined),
    filteredSessions: [],
    sortedSessions: [],
    historyFocusSummary: {
      attention: 0,
      slow: 0,
      repairPressure: 0,
      approvalWait: 0,
      approvalReview: 0,
      runtimeBinding: 0,
    },
    historyAdvancedFilterSummary: [],
    sessionDiagnostics: {},
    ...overrides,
  };
}

describe("useQueryWorkbenchViewProps", () => {
  it("keeps approval and follow-up actions wired after workbench module split", () => {
    const handleApprove = vi.fn().mockResolvedValue(undefined);
    const handleFollowUp = vi.fn().mockResolvedValue(undefined);
    const props = buildProps({
      handleApprove,
      handleFollowUp,
    });

    const { result } = renderHook(() => useQueryWorkbenchViewProps(props));
    const contentProps = result.current.activeSessionContentProps;

    expect(contentProps).not.toBeNull();
    contentProps!.approvalSectionProps.onApprove();
    expect(handleApprove).toHaveBeenCalledWith(true);

    contentProps!.approvalSectionProps.onReject();
    expect(handleApprove).toHaveBeenCalledWith(false);

    contentProps!.canvasResultsProps.onFollowUp("store", "朝阳店", "date", "继续分析原因");
    expect(handleFollowUp).toHaveBeenCalledWith("store", "朝阳店", "date", "继续分析原因");
  });

  it("passes result quality review actions into the result canvas props", () => {
    const props = buildProps({
      sessionBriefing: {
        exported_at: "2026-06-19T00:00:00Z",
        session_id: "session-1",
        current_stage: "completed",
        stage_summary: [],
        blockers: [],
        next_actions: [
          {
            key: "result_quality_review",
            label: "先复核结果可信证据",
            target: "canvas",
            reason: "结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和 fallback 状态。",
          },
        ],
        recommended_follow_ups: [],
        memory_summary: {},
        metrics: {},
      },
    });

    const { result } = renderHook(() => useQueryWorkbenchViewProps(props));

    expect(result.current.activeSessionContentProps?.canvasResultsProps.resultQualityReviewAction).toEqual({
      key: "result_quality_review",
      label: "先复核结果可信证据",
      target: "canvas",
      reason: "结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和 fallback 状态。",
    });
  });
});
