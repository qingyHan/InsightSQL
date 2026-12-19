// 前端测试：覆盖权限总览加载失败时的明确错误状态和重试入口。

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccessControlPanel } from ".";

vi.mock("../../services/api", () => ({
  downloadAccessControlArchiveZip: vi.fn(),
  downloadAccessControlShareMarkdown: vi.fn(),
  getAccessControlSummary: vi.fn(),
  listAuditLogs: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

describe("AccessControlPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("distinguishes a governance API failure from an empty snapshot", async () => {
    apiMock.getAccessControlSummary.mockRejectedValue(new Error("权限接口不可达"));

    render(<AccessControlPanel actorRole="admin" datasources={[]} />);

    expect(await screen.findByText("权限中心暂不可用")).toBeInTheDocument();
    expect(screen.getByText("权限接口不可达")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });
});
