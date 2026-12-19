// 前端测试：覆盖理解卡顶部会话状态标签的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QuerySession } from "../../../types/api";
import { QueryWorkbenchUnderstandingCard } from "./QueryWorkbenchUnderstandingCard";

function buildSession(status: QuerySession["status"]): QuerySession {
  return {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-analyst",
    user_role: "analyst",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status,
    approval_status: "pending",
    understanding_summary: "已识别营收指标和门店维度。",
    clarification_questions: [],
    clarification_answers: {},
    structured_request: {} as QuerySession["structured_request"],
    query_plan: null,
    grounded_context: {},
    sql_draft: null,
    execution_result: null,
    chart_specs: [],
    insight_report: null,
    follow_up_context: {},
    repair_attempts: [],
    state_history: [],
    audit_log: [],
    version: 1,
    created_at: "2026-06-05T00:00:00Z",
    updated_at: "2026-06-05T00:00:00Z",
  };
}

describe("QueryWorkbenchUnderstandingCard", () => {
  it("renders query session status with localized labels", () => {
    const session = buildSession("sql_draft_ready");

    render(
      <QueryWorkbenchUnderstandingCard
        cardSize="small"
        activeSession={session}
        sessionChain={[session]}
        onSelectSession={vi.fn()}
      />,
    );

    expect(screen.getByText("SQL 草案就绪")).toBeInTheDocument();
    expect(screen.queryByText("sql_draft_ready")).not.toBeInTheDocument();
  });
});
