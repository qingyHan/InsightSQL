// 前端测试：覆盖错误格式化和异步操作错误处理工具。

import { describe, expect, it, vi } from "vitest";
import { formatErrorMessage, handleAsyncOperation } from "./errorHandler";

// mock antd message 避免在 jsdom 下实际渲染
vi.mock("antd", () => ({
  message: {
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
  },
}));

describe("formatErrorMessage", () => {
  it("extracts message from Error instance", () => {
    expect(formatErrorMessage(new Error("boom"))).toBe("boom");
  });

  it("returns string as-is", () => {
    expect(formatErrorMessage("raw string")).toBe("raw string");
  });

  it("extracts message from object with message key", () => {
    expect(formatErrorMessage({ message: "api failed" })).toBe("api failed");
  });

  it("falls back to default text for nulls / numbers / empty", () => {
    expect(formatErrorMessage(null)).toBe("操作失败，请稍后重试");
    expect(formatErrorMessage(undefined)).toBe("操作失败，请稍后重试");
    expect(formatErrorMessage(42)).toBe("操作失败，请稍后重试");
  });
});

describe("handleAsyncOperation", () => {
  it("resolves value on success and calls onSuccess", async () => {
    const onSuccess = vi.fn();
    const result = await handleAsyncOperation(
      async () => 123,
      { successMessage: "ok", onSuccess },
    );
    expect(result).toBe(123);
    expect(onSuccess).toHaveBeenCalledWith(123);
  });

  it("returns null on failure and calls onError", async () => {
    const onError = vi.fn();
    const result = await handleAsyncOperation(
      async () => {
        throw new Error("fail");
      },
      { errorMessage: "任务失败", onError },
    );
    expect(result).toBeNull();
    expect(onError).toHaveBeenCalledOnce();
  });
});
