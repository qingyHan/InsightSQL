// 前端测试：覆盖查询工作台反馈历史对运行反馈枚举的展示标签契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QuerySession, QuerySessionFeedback } from "../../../types/api";
import { QueryWorkbenchExportContext } from "../QueryWorkbenchExportContext";
import { QueryWorkbenchFeedbackContext } from "./QueryWorkbenchFeedbackContext";
import { QueryWorkbenchFeedbackSection } from "./QueryWorkbenchFeedbackSection";

function buildSession(): QuerySession {
  return {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-analyst",
    user_role: "analyst",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status: "failed",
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
    created_at: "2026-06-30T00:00:00Z",
    updated_at: "2026-06-30T00:00:00Z",
  };
}

function buildFeedback(): QuerySessionFeedback {
  return {
    id: "feedback-1",
    session_id: "session-1",
    tenant_id: "default",
    actor_user_id: "demo-analyst",
    actor_role: "analyst",
    feedback_type: "visualization_preference",
    helpful: true,
    rating: 4,
    comment: "图表切换后更清楚",
    tags: ["chart_preference", "repair_helpful"],
    ui_context: {},
    trace: {
      runtime_backend: "compatible_api",
    },
    created_at: "2026-06-30T08:00:00Z",
    updated_at: "2026-06-30T08:00:00Z",
  };
}

function renderFeedbackSection(feedbackEntries: QuerySessionFeedback[]) {
  return render(
    <QueryWorkbenchExportContext.Provider
      value={{
        handleExportReport: vi.fn(async () => undefined),
        handleExportPdfReport: vi.fn(async () => undefined),
        handleExportBriefingMarkdown: vi.fn(async () => undefined),
        handleExportHandoffMarkdown: vi.fn(async () => undefined),
        handleExportArchiveZip: vi.fn(async () => undefined),
        handleExportShareMarkdown: vi.fn(async () => undefined),
        handleExportEvidencePack: vi.fn(async () => undefined),
        copyText: vi.fn(async () => undefined),
      }}
    >
      <QueryWorkbenchFeedbackContext.Provider
        value={{
          feedbackEntries,
          feedbackHelpfulCount: feedbackEntries.filter((item) => item.helpful).length,
          visualizationPreferenceCount: feedbackEntries.filter((item) => item.feedback_type === "visualization_preference")
            .length,
          feedbackAverageRating: 4,
          feedbackType: "result_quality",
          setFeedbackType: vi.fn(),
          feedbackHelpful: true,
          setFeedbackHelpful: vi.fn(),
          feedbackRating: 4,
          setFeedbackRating: vi.fn(),
          feedbackComment: "",
          setFeedbackComment: vi.fn(),
          feedbackTags: [],
          setFeedbackTags: vi.fn(),
          feedbackSubmitting: false,
          handleSubmitFeedback: vi.fn(async () => undefined),
        }}
      >
        <QueryWorkbenchFeedbackSection
          cardSize="small"
          activeSession={buildSession()}
          submitting={false}
        />
      </QueryWorkbenchFeedbackContext.Provider>
    </QueryWorkbenchExportContext.Provider>,
  );
}

describe("QueryWorkbenchFeedbackSection", () => {
  it("renders feedback history with user-facing labels instead of raw runtime keys", () => {
    renderFeedbackSection([buildFeedback()]);

    expect(screen.getAllByText("图表偏好").length).toBeGreaterThan(0);
    expect(screen.getByText("修复有帮助")).toBeInTheDocument();
    expect(screen.getByText("分析师")).toBeInTheDocument();
    expect(screen.getByText(/兼容 API/)).toBeInTheDocument();
    expect(screen.queryByText("visualization_preference")).not.toBeInTheDocument();
    expect(screen.queryByText("chart_preference")).not.toBeInTheDocument();
    expect(screen.queryByText("repair_helpful")).not.toBeInTheDocument();
    expect(screen.queryByText("compatible_api")).not.toBeInTheDocument();
    expect(screen.queryByText("analyst")).not.toBeInTheDocument();
  });

  it("renders missing runtime backend as a localized unknown provider", () => {
    renderFeedbackSection([
      {
        ...buildFeedback(),
        trace: {},
      },
    ]);

    expect(screen.getByText(/未知/)).toBeInTheDocument();
    expect(screen.queryByText("unknown")).not.toBeInTheDocument();
  });
});
