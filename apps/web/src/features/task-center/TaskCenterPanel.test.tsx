// 前端测试：覆盖任务中心状态聚合、任务呈现和空状态的用户可理解性。

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TaskCenterSummary } from "../../types/api";
import { TaskCenterPanel } from "./TaskCenterPanel";

vi.mock("../../services/api", () => ({
  getTaskCenterSummary: vi.fn(),
  listBackgroundTasks: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

describe("TaskCenterPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.getTaskCenterSummary.mockResolvedValue({
      overview: {},
      blockers: [],
      next_actions: [],
    } as unknown as TaskCenterSummary);
    apiMock.listBackgroundTasks.mockResolvedValue([]);
  });

  it("uses a named compact status selector on mobile viewports", async () => {
    render(<TaskCenterPanel actorRole="admin" />);

    expect(await screen.findByRole("combobox", { name: "筛选任务状态" })).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
    expect(screen.queryByText("交接与导出")).not.toBeInTheDocument();
  });

  it("distinguishes a service failure from an empty task list", async () => {
    apiMock.getTaskCenterSummary.mockRejectedValue(new Error("任务接口不可达"));

    render(<TaskCenterPanel actorRole="admin" />);

    expect(await screen.findByText("任务中心暂不可用")).toBeInTheDocument();
    expect(screen.getByText("任务接口不可达")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });
});
