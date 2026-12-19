// 前端测试：覆盖 HTTP client base URL 解析和错误 payload 文案提取。

import { describe, expect, it, vi } from "vitest";

import { apiRequest, extractErrorMessageFromPayload, resolveApiBaseUrlFromRaw } from "./httpClient";

describe("resolveApiBaseUrlFromRaw", () => {
  it("normalizes absolute http(s) bases", () => {
    expect(resolveApiBaseUrlFromRaw("http://localhost:8000/api/", "http://ignored")).toBe("http://localhost:8000/api");
    expect(resolveApiBaseUrlFromRaw("https://x.test/api", "http://ignored")).toBe("https://x.test/api");
  });

  it("joins relative bases with origin", () => {
    expect(resolveApiBaseUrlFromRaw("/api", "http://localhost:5173")).toBe("http://localhost:5173/api");
    expect(resolveApiBaseUrlFromRaw("api", "http://localhost:5173")).toBe("http://localhost:5173/api");
    expect(resolveApiBaseUrlFromRaw("/custom-api", "https://insightsql.test")).toBe("https://insightsql.test/custom-api");
  });

  it("rejects empty bases", () => {
    expect(() => resolveApiBaseUrlFromRaw(" ", "http://localhost:5173")).toThrow("VITE_API_BASE_URL 不能为空");
  });
});

describe("extractErrorMessageFromPayload", () => {
  it("uses backend envelope message first", () => {
    expect(
      extractErrorMessageFromPayload(
        {
          message: "权限不足",
          detail: "raw detail",
        },
        "fallback",
      ),
    ).toBe("权限不足");
  });

  it("supports problem detail and fastapi detail shapes", () => {
    expect(
      extractErrorMessageFromPayload(
        {
          detail: {
            message: "字段非法",
          },
        },
        "fallback",
      ),
    ).toBe("字段非法");
    expect(extractErrorMessageFromPayload({ detail: "Not authenticated" }, "fallback")).toBe("Not authenticated");
    expect(extractErrorMessageFromPayload({ title: "Bad Request" }, "fallback")).toBe("Bad Request");
  });

  it("falls back for unknown payload shapes", () => {
    expect(extractErrorMessageFromPayload({ detail: { code: "E_UNKNOWN" } }, "fallback")).toBe("fallback");
    expect(extractErrorMessageFromPayload(null, "fallback")).toBe("fallback");
  });
});

describe("apiRequest", () => {
  it("accepts 204 no-content responses", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 204,
    } as Response);
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiRequest<void>("/semantic-models/demo", { method: "DELETE" })).resolves.toBeUndefined();

    vi.unstubAllGlobals();
  });
});
