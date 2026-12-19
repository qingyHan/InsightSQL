// 前端测试：覆盖工作区导航图标、标签和响应式折叠状态的可操作契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WORKSPACE_REGISTRY } from "../../app/workspaceRegistry";
import { WorkspaceNavigation } from "./WorkspaceNavigation";

describe("WorkspaceNavigation", () => {
  it("keeps the icon and label as separate responsive targets", () => {
    render(
      <WorkspaceNavigation
        activeKey="workbench"
        collapsed={false}
        workspaces={[WORKSPACE_REGISTRY[0]]}
        onCollapse={vi.fn()}
        onNavigate={vi.fn()}
      />,
    );

    const item = screen.getByRole("button", { name: "查询工作台" });
    expect(item.querySelector(".workspace-nav-icon")).toBeInTheDocument();
    expect(item.querySelector(".workspace-nav-label")).toHaveTextContent("查询工作台");
  });
});
