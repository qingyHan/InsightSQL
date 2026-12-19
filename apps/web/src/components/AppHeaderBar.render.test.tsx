// 前端测试：覆盖 AppHeaderBar 在不同会话与权限状态下的渲染契约。

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { AppHeaderBar, type AppHeaderStatusShortcut } from "./AppHeaderBar";

const BASE_SHORTCUTS: AppHeaderStatusShortcut[] = [
  {
    key: "alerts",
    label: "告警",
    value: "3",
    accent: "warning",
    onSelect: vi.fn(),
  },
  {
    key: "tasks",
    label: "后台任务",
    value: "0",
    accent: "neutral",
    onSelect: vi.fn(),
  },
  {
    key: "runtime",
    label: "运行态",
    value: "healthy",
    accent: "info",
    onSelect: vi.fn(),
  },
];

describe("AppHeaderBar rendering", () => {
  it("renders brand, prioritized status and the remaining status menu", () => {
    render(
      <AppHeaderBar
        actorId="demo-admin"
        actorRole="admin"
        actorAuthenticated
        actorEditable
        actorMode="demo_session"
        isCompact={false}
        themeMode="light"
        statusShortcuts={BASE_SHORTCUTS}
        workspaceLabel="模型运行时"
        onActorIdChange={vi.fn()}
        onActorRoleChange={vi.fn()}
        onThemeModeChange={vi.fn()}
      />,
    );
    expect(screen.getAllByText("InsightSQL")).toHaveLength(2);
    // ARIA role banner
    expect(screen.getByRole("banner")).toBeInTheDocument();
    // toolbar group
    expect(screen.getByRole("toolbar", { name: "工作台快捷操作" })).toBeInTheDocument();
    expect(screen.getByLabelText("当前位置：模型运行时")).toBeInTheDocument();
    // 桌面端只保留两个高优先级状态，其余状态收进菜单。
    expect(screen.getByRole("button", { name: /告警：3/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /后台任务：0/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "查看系统状态" })).toBeInTheDocument();
  });

  it("shows user badge with role label", () => {
    render(
      <AppHeaderBar
        actorId="demo-admin"
        actorRole="analyst"
        actorAuthenticated
        actorEditable
        actorMode="demo_session"
        isCompact={false}
        themeMode="dark"
        statusShortcuts={BASE_SHORTCUTS}
        onActorIdChange={vi.fn()}
        onActorRoleChange={vi.fn()}
        onThemeModeChange={vi.fn()}
      />,
    );
    // 至少应该出现 actor id 和 "分析师" 文案
    expect(screen.getByText("demo-admin")).toBeInTheDocument();
    expect(screen.getByText("分析师")).toBeInTheDocument();
  });

  it("handles unauthenticated state gracefully", () => {
    render(
      <AppHeaderBar
        actorId=""
        actorRole="business_user"
        actorAuthenticated={false}
        actorEditable={false}
        actorMode="unauthenticated"
        isCompact
        themeMode="light"
        statusShortcuts={[]}
        onActorIdChange={vi.fn()}
        onActorRoleChange={vi.fn()}
        onThemeModeChange={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: /当前身份：未认证/ })).toBeInTheDocument();
  });
});
