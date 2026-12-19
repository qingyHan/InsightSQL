// 前端测试：覆盖查询结果画布对后端复核行动的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QuerySession, QuerySessionBriefing } from "../../../types/api";
import { QueryWorkbenchCanvasResultsSection } from "./QueryWorkbenchCanvasResultsSection";

function buildSession(overrides: Partial<QuerySession> = {}): QuerySession {
  const session: QuerySession = {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-admin",
    user_role: "admin",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status: "completed",
    approval_status: "approved",
    clarification_questions: [],
    clarification_answers: {},
    structured_request: {} as QuerySession["structured_request"],
    query_plan: {
      decomposition_score: 0,
      route_score: 0,
      strategy: "single_sql",
      explanation: "",
      steps: [],
      planning_signal_trace: [],
    },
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
    created_at: "2026-06-19T00:00:00Z",
    updated_at: "2026-06-19T00:00:00Z",
  };
  return { ...session, ...overrides };
}

describe("QueryWorkbenchCanvasResultsSection", () => {
  it("surfaces result quality review actions on the result canvas", () => {
    const reviewAction: QuerySessionBriefing["next_actions"][number] = {
      key: "result_quality_review",
      label: "先复核结果可信证据",
      target: "canvas",
      reason: "结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和 fallback 状态。",
    };

    render(
      <QueryWorkbenchCanvasResultsSection
        cardSize="small"
        activeSession={buildSession()}
        chartFilters={[]}
        chartFilterLabel=""
        chartOverrides={{}}
        canRunQueries={true}
        submitting={false}
        quickFollowFocus={[]}
        compactFollowUp={false}
        resultQualityReviewAction={reviewAction}
        onResetResultInteractions={vi.fn()}
        onResetChartOverrides={vi.fn()}
        onClearChartFilter={vi.fn()}
        onFollowUp={vi.fn()}
        onChartSelection={vi.fn()}
        onChartOverrideChange={vi.fn()}
        onResetChartOverride={vi.fn()}
      />,
    );

    expect(screen.getByText("先复核结果可信证据")).toBeInTheDocument();
    expect(
      screen.getByText("结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和回退状态。"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/fallback 状态/)).not.toBeInTheDocument();
  });
});
