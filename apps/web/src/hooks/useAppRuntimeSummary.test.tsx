// 前端测试：覆盖应用运行摘要对数据源、会话、告警、任务与模型配置的聚合契约。

import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getLLMRuntimeConfig,
  getSystemRuntimeBriefing,
  getTaskCenterSummary,
  listAlerts,
  listDatasources,
  listSessions,
} from "../services/api";
import type {
  AuthSession,
  LLMRuntimeConfig,
  SystemRuntimeBriefing,
  TaskCenterSummary,
} from "../types/api";
import { useAppRuntimeSummary } from "./useAppRuntimeSummary";

vi.mock("antd", () => ({
  message: { error: vi.fn() },
}));

vi.mock("../services/api", () => ({
  getLLMRuntimeConfig: vi.fn(),
  getSystemRuntimeBriefing: vi.fn(),
  getTaskCenterSummary: vi.fn(),
  listAlerts: vi.fn(),
  listDatasources: vi.fn(),
  listSessions: vi.fn(),
}));

const unauthenticatedSession: AuthSession = {
  authenticated: false,
  auth_mode: "unauthenticated",
  configured_auth_mode: "hybrid",
  demo_session_available: false,
  client_header_auth_enabled: false,
  default_actor_fallback_enabled: false,
};

const authenticatedSession: AuthSession = {
  authenticated: true,
  auth_mode: "demo_session",
  configured_auth_mode: "hybrid",
  demo_session_available: true,
  client_header_auth_enabled: false,
  default_actor_fallback_enabled: false,
  user_id: "demo-admin",
  user_role: "admin",
};

function renderRuntimeSummary(authSession: AuthSession | null) {
  return renderHook(() =>
    useAppRuntimeSummary({
      authReady: true,
      authSession,
      actorUserId: "demo-admin",
      actorRole: "admin",
      activeTabKey: "workbench",
      canViewAlerts: true,
      canViewRuntimeConfig: true,
      canViewLocalLLM: true,
      navigateToWorkspace: vi.fn(),
    }),
  );
}

describe("useAppRuntimeSummary authentication boundary", () => {
  beforeEach(() => {
    vi.mocked(listDatasources).mockReset().mockResolvedValue([]);
    vi.mocked(listSessions).mockReset().mockResolvedValue([]);
    vi.mocked(listAlerts).mockReset().mockResolvedValue([]);
    vi.mocked(getLLMRuntimeConfig).mockReset().mockResolvedValue({} as LLMRuntimeConfig);
    vi.mocked(getSystemRuntimeBriefing).mockReset().mockResolvedValue({} as SystemRuntimeBriefing);
    vi.mocked(getTaskCenterSummary).mockReset().mockResolvedValue({} as TaskCenterSummary);
  });

  it.each([
    ["身份尚未建立", null],
    ["身份未认证", unauthenticatedSession],
  ])("%s时不请求业务接口", (_label, authSession) => {
    renderRuntimeSummary(authSession);

    expect(listDatasources).not.toHaveBeenCalled();
    expect(listSessions).not.toHaveBeenCalled();
    expect(listAlerts).not.toHaveBeenCalled();
    expect(getLLMRuntimeConfig).not.toHaveBeenCalled();
    expect(getSystemRuntimeBriefing).not.toHaveBeenCalled();
    expect(getTaskCenterSummary).not.toHaveBeenCalled();
  });

  it("业务数据加载失败时保留可观察的错误状态", async () => {
    vi.mocked(listDatasources).mockRejectedValueOnce(new Error("数据源服务暂不可用"));

    const { result } = renderRuntimeSummary(authenticatedSession);

    await waitFor(() => {
      expect(result.current.loading).toBe(false);
      expect(result.current.loadError).toBe("数据源服务暂不可用");
    });
    expect(result.current.datasources).toEqual([]);
  });
});
