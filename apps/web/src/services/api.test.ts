// 前端测试：覆盖 API service 路径拼接和前端请求契约。

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  downloadRuntimeFeedbackArtifact,
  getAuthSession,
  getSessionEventsUrl,
  normalizeApiDownloadPath,
} from "./api";

describe("api service", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllGlobals();
  });

  it("includes credentials when requesting auth session", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        authenticated: false,
        auth_mode: "unauthenticated",
        demo_session_available: false,
        client_header_auth_enabled: false,
        default_actor_fallback_enabled: false,
      }),
    } as Response);

    await getAuthSession();

    expect(fetchMock).toHaveBeenCalledWith(
      `${window.location.origin}/api/auth/session`,
      expect.objectContaining({
        credentials: "include",
        headers: expect.objectContaining({
          "Content-Type": "application/json",
        }),
      })
    );
  });

  it("surfaces backend detail messages on auth failures", async () => {
    fetchMock.mockResolvedValue({
      ok: false,
      status: 401,
      json: async () => ({ detail: "当前环境仅接受受信代理注入的身份头" }),
    } as Response);

    await expect(getAuthSession()).rejects.toThrow("当前环境仅接受受信代理注入的身份头");
  });

  it("builds websocket urls with the expected ws protocol", () => {
    const expectedHost = window.location.host;
    const expectedProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    expect(getSessionEventsUrl("session-123")).toBe(
      `${expectedProtocol}//${expectedHost}/api/query-sessions/session-123/events`
    );
  });

  it("normalizes backend-provided API download paths", () => {
    expect(normalizeApiDownloadPath("/api/training-ops/export/training_data_report")).toBe(
      "/training-ops/export/training_data_report"
    );
    expect(normalizeApiDownloadPath("/training-ops/export/release_scorecard_report.md")).toBe(
      "/training-ops/export/release_scorecard_report.md"
    );
    expect(
      normalizeApiDownloadPath(
        `${window.location.origin}/api/training-ops/export/runtime_feedback_dashboard`
      )
    ).toBe("/training-ops/export/runtime_feedback_dashboard");
  });

  it("rejects unsafe dynamic download paths", () => {
    expect(() => normalizeApiDownloadPath(" ")).toThrow("下载路径不能为空");
    expect(() => normalizeApiDownloadPath("training-ops/export/report")).toThrow(
      "下载路径必须使用绝对业务路径"
    );
    expect(() => normalizeApiDownloadPath("https://example.test/api/training-ops/export/report")).toThrow(
      "下载链接必须指向当前 API 服务"
    );
  });

  it("downloads runtime feedback artifacts through the runtime feedback export API", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      blob: async () => new Blob(["artifact"]),
    } as Response);

    await downloadRuntimeFeedbackArtifact("runtime feedback/gap report");

    expect(fetchMock).toHaveBeenCalledWith(
      `${window.location.origin}/api/runtime-feedback/export/runtime%20feedback%2Fgap%20report`,
      expect.objectContaining({
        credentials: "include",
      })
    );
  });

  it("rejects blank runtime feedback artifact keys", async () => {
    await expect(downloadRuntimeFeedbackArtifact(" ")).rejects.toThrow("运行反馈产物 key 不能为空");
  });
});
