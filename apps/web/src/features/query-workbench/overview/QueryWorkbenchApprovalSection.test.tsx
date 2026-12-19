// 前端测试：覆盖审批清单对后端行动原因的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QuerySession, QuerySessionBriefing } from "../../../types/api";
import type { ApprovalChecklistItem } from "../shared";
import { QueryWorkbenchApprovalSection } from "./QueryWorkbenchApprovalSection";

function buildSession(overrides: Partial<QuerySession> = {}): QuerySession {
  const session: QuerySession = {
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

function buildSessionBriefing(): QuerySessionBriefing {
  return {
    exported_at: "2026-06-19T00:00:00Z",
    session_id: "session-1",
    current_stage: "approval_pending",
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
  };
}

const checklistItems: ApprovalChecklistItem[] = [
  {
    key: "sql_scope",
    label: "SQL 范围",
    detail: "确认目标表和扫描范围",
    status: "in_progress",
  },
];

describe("QueryWorkbenchApprovalSection", () => {
  it("renders localized next action reason inside the approval checklist", () => {
    render(
      <QueryWorkbenchApprovalSection
        cardSize="small"
        showOverview={true}
        showOperations={false}
        activeSession={buildSession()}
        clarificationAnswers={{}}
        onClarificationChange={vi.fn()}
        onClarify={vi.fn()}
        onApprove={vi.fn()}
        onReject={vi.fn()}
        onWorkspaceViewChange={vi.fn()}
        submitting={false}
        canRunQueries={true}
        approvalChecklistItems={checklistItems}
        sessionBriefing={buildSessionBriefing()}
        preflightRepairAttemptCount={0}
        approvalReviewRequired={true}
        approvalAttentionLevel="review"
        approvalAttentionLabel="需复核"
        approvalAttentionTagColor={() => "gold"}
      />,
    );

    expect(screen.getByText("先复核结果可信证据")).toBeInTheDocument();
    expect(
      screen.getByText("结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和回退状态。"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/fallback 状态/)).not.toBeInTheDocument();
  });
});
