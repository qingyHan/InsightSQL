// 前端测试：覆盖演示访问门的提交、键盘操作、错误反馈和可访问状态保持。

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AccessPortal } from "./AccessPortal";

describe("AccessPortal", () => {
  it("offers a visible submit action and accepts Enter", async () => {
    const onAccessGranted = vi.fn();
    render(<AccessPortal expectedAccessCode="accepted" onAccessGranted={onAccessGranted} />);

    const input = screen.getByLabelText("演示访问码");
    fireEvent.change(input, { target: { value: "accepted" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => expect(onAccessGranted).toHaveBeenCalledTimes(1));
  });

  it("keeps the user in context and announces an invalid code", async () => {
    render(<AccessPortal expectedAccessCode="accepted" onAccessGranted={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("演示访问码"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "验证并进入" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("访问码不正确");
    expect(screen.getByLabelText("演示访问码")).toHaveAttribute("aria-invalid", "true");
  });
});
