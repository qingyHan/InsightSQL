// 前端测试：覆盖本地 LLM 区块状态归一化和展示状态推导。

import { describe, expect, it } from "vitest";

import { normalizeLocalLLMSection } from "./localLLMSectionState";

describe("normalizeLocalLLMSection", () => {
  it("保持当前支持的分区不变", () => {
    expect(normalizeLocalLLMSection("overview")).toBe("overview");
    expect(normalizeLocalLLMSection("connectivity")).toBe("connectivity");
    expect(normalizeLocalLLMSection("providers")).toBe("overview");
  });

  it("将历史持久化的 runbook 分区归一到总览", () => {
    expect(normalizeLocalLLMSection("runbook")).toBe("overview");
  });
});
