// 前端测试：覆盖查询工作台会话总览卡的状态展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { QueryWorkbenchSessionOverviewCard } from "./QueryWorkbenchSessionOverviewCard";

describe("QueryWorkbenchSessionOverviewCard", () => {
  it("renders query session status with localized labels", () => {
    render(
      <QueryWorkbenchSessionOverviewCard
        question="最近7天各门店营收怎么样"
        blockedAction="当前会话正在处理中。"
        status="sql_draft_ready"
        datasetCount={0}
        hasSqlDraft={true}
        hasExecutionDatasets={false}
        feedbackCount={0}
        totalElapsed="待记录"
        workspaceView="overview"
        onWorkspaceViewChange={vi.fn()}
      />,
    );

    expect(screen.getByText("SQL 草案就绪")).toBeInTheDocument();
    expect(screen.queryByText("sql_draft_ready")).not.toBeInTheDocument();
  });
});
