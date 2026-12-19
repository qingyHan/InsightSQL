// 前端测试：覆盖查询历史筛选摘要中的会话状态展示契约。

import { renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { QuerySession } from "../../types/api";
import { useQueryWorkbenchHistoryState } from "./useQueryWorkbenchHistoryState";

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

describe("useQueryWorkbenchHistoryState", () => {
  it("renders advanced status filters with localized session status labels", () => {
    const { result } = renderHook(() =>
      useQueryWorkbenchHistoryState({
        sessions: [buildSession("sql_draft_ready")],
        datasources: [],
        deferredHistoryKeyword: "",
        historyStatus: "sql_draft_ready",
        historyDatasourceId: "all",
        historyScope: "all",
        historyFocus: "all",
      }),
    );

    expect(result.current.historyAdvancedFilterSummary).toContainEqual({
      key: "status",
      label: "状态 · SQL 草案就绪",
    });
    expect(result.current.historyAdvancedFilterSummary.map((item) => item.label).join(" ")).not.toContain(
      "sql_draft_ready",
    );
  });
});
