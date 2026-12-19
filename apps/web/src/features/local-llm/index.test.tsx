// 前端测试：覆盖模型运行时加载失败时的明确错误状态和重试入口。

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LocalLLMPanel } from ".";

vi.mock("../../services/api", () => ({
  getLLMRuntimeConfig: vi.fn(),
  getLocalLLMStatus: vi.fn(),
  updateLLMRuntimeConfig: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

describe("LocalLLMPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("distinguishes a runtime API failure from an unconfigured model", async () => {
    apiMock.getLocalLLMStatus.mockRejectedValue(new Error("运行时接口不可达"));
    apiMock.getLLMRuntimeConfig.mockResolvedValue({} as never);

    render(<LocalLLMPanel actorRole="admin" />);

    expect(await screen.findByText("模型运行时暂不可用")).toBeInTheDocument();
    expect(screen.getByText("运行时接口不可达")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新检查" })).toBeInTheDocument();
  });
});
