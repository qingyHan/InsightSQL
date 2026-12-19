// 前端测试：覆盖 AppErrorBoundary fallback 渲染和错误边界恢复契约。

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { AppErrorBoundary } from "./AppErrorBoundary";
import type { ReactNode } from "react";

const Boom = (): ReactNode => {
  throw new Error("boom panel");
};

const Stable = ({ text }: { text: string }) => <div data-testid="stable">{text}</div>;

describe("AppErrorBoundary", () => {
  it("renders children when no error", () => {
    render(
      <AppErrorBoundary>
        <Stable text="ok" />
      </AppErrorBoundary>,
    );
    expect(screen.getByTestId("stable")).toHaveTextContent("ok");
  });

  it("renders fallback Result when child throws", () => {
    // 抑制 React error log
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <AppErrorBoundary>
        <Boom />
      </AppErrorBoundary>,
    );
    // antd Result 的 status="error" 会渲染默认的错误图标和文案；
    // 我们至少能通过 'boom panel' 错误消息拿到证据
    const message = screen.getByText(/boom panel/i);
    expect(message).toBeInTheDocument();
    errorSpy.mockRestore();
  });

  it("uses custom title when provided", () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <AppErrorBoundary title="自定义标题">
        <Boom />
      </AppErrorBoundary>,
    );
    expect(screen.getByText(/自定义标题/)).toBeInTheDocument();
    errorSpy.mockRestore();
  });

  it("recovers when a fresh tree is mounted without error", () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    const { rerender } = render(
      <AppErrorBoundary>
        <Boom />
      </AppErrorBoundary>,
    );
    expect(screen.getByText(/boom panel/i)).toBeInTheDocument();

    // 重新挂载一个新的 boundary 实例（key 变化），children 不再抛错
    rerender(<AppErrorBoundary key="fresh"><Stable text="recovered" /></AppErrorBoundary>);
    expect(screen.getByTestId("stable")).toHaveTextContent("recovered");
    errorSpy.mockRestore();
  });
});
