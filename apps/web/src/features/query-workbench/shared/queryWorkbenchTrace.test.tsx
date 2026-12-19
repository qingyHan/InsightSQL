// 前端测试：覆盖查询工作台模型链路证据对 provider 与回退状态的展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { QuerySession } from "../../../types/api";
import {
  QueryWorkbenchTraceCard,
  renderSessionFallbackTag,
  renderSessionProviderTag,
} from "./queryWorkbenchTrace";

function buildSession(trace: Record<string, unknown>): QuerySession {
  return {
    session_id: "session-1",
    raw_question: "最近7天各门店营收怎么样",
    status: "completed",
    datasource_id: "demo",
    user_id: "analyst",
    created_at: "2026-06-05T00:00:00Z",
    updated_at: "2026-06-05T00:00:01Z",
    understanding_trace: trace,
  } as unknown as QuerySession;
}

describe("queryWorkbenchTrace display labels", () => {
  it("renders localized provider and fallback tags for session summaries", () => {
    const session = buildSession({
      provider: "compatible_api",
      used_fallback: true,
    });

    render(
      <>
        {renderSessionProviderTag(session)}
        {renderSessionFallbackTag(session)}
      </>,
    );

    expect(screen.getByText("理解 兼容 API")).toBeInTheDocument();
    expect(screen.getByText("API 回退")).toBeInTheDocument();
    expect(screen.queryByText("理解 compatible_api")).not.toBeInTheDocument();
    expect(screen.queryByText("API fallback")).not.toBeInTheDocument();
  });

  it("renders localized provider and route status inside trace cards", () => {
    render(
      <QueryWorkbenchTraceCard
        cardSize="small"
        title="理解链路"
        trace={{
          provider: "compatible_api",
          model: "provider/model-a",
          reason: "远程模型补齐语义槽位",
          used_fallback: true,
          attempts: 2,
        }}
      />,
    );

    expect(screen.getByText("兼容 API")).toBeInTheDocument();
    expect(screen.getByText("回退链路")).toBeInTheDocument();
    expect(screen.getByText("attempts 2")).toBeInTheDocument();
    expect(screen.queryByText("compatible_api")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback")).not.toBeInTheDocument();
  });

  it("uses a localized fallback label when trace provider is missing", () => {
    render(<QueryWorkbenchTraceCard cardSize="small" title="理解链路" trace={{ used_fallback: false }} />);

    expect(screen.getAllByText("未记录")).toHaveLength(2);
    expect(screen.getByText("直接链路")).toBeInTheDocument();
    expect(screen.queryByText("unknown")).not.toBeInTheDocument();
    expect(screen.queryByText("direct")).not.toBeInTheDocument();
  });
});
