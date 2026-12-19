// 前端测试：覆盖 PanelState 加载、空态、错误态和内容态展示契约。

import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { PanelState } from "./PanelState";

describe("PanelState", () => {
  it("renders title, description and tips in default state", () => {
    render(
      <PanelState
        title="无数据"
        description="请先选择数据源"
        tips={["提示 A", "提示 B"]}
      />,
    );
    expect(screen.getByText("无数据")).toBeInTheDocument();
    expect(screen.getByText("请先选择数据源")).toBeInTheDocument();
    expect(screen.getByText("提示 A")).toBeInTheDocument();
    expect(screen.getByText("提示 B")).toBeInTheDocument();
  });

  it("shows eyebrow when provided", () => {
    render(<PanelState eyebrow="小标签" description="内容" />);
    expect(screen.getByText("小标签")).toBeInTheDocument();
  });

  it("renders action node", () => {
    render(
      <PanelState
        description="desc"
        action={<button data-testid="retry">重试</button>}
      />,
    );
    expect(screen.getByTestId("retry")).toHaveTextContent("重试");
  });

  it("renders in embedded mode without Card wrapper class", () => {
    const { container } = render(
      <PanelState description="emb" embedded tone="info" className="custom" />,
    );
    const root = container.firstChild as HTMLElement;
    expect(root.className).toContain("panel-state-embedded");
    expect(root.className).toContain("panel-state-info");
    expect(root.className).toContain("custom");
  });

  it("applies tone class on Card in default mode", () => {
    const { container } = render(
      <PanelState description="x" tone="warning" />,
    );
    const hasToneClass = container.innerHTML.includes("panel-state-warning");
    expect(hasToneClass).toBe(true);
  });

  it("defaults title text to 暂无内容 when title omitted", () => {
    render(<PanelState description="desc" />);
    expect(screen.getByText("暂无内容")).toBeInTheDocument();
  });
});
