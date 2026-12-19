// 前端测试：覆盖工作区状态持久化、恢复和默认值归一化工具。

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  readHashWorkspaceTab,
  readStoredJson,
  readStoredWorkspaceTab,
  resolveInitialWorkspaceTab,
  writeHashWorkspaceTab,
  writeStoredJson,
  writeStoredWorkspaceTab,
} from "./workspaceState";

describe("workspaceState utils", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, "", "/");
  });

  it("returns null when no stored tab key", () => {
    expect(readStoredWorkspaceTab()).toBeNull();
  });

  it("persists and reads workspace tab key", () => {
    writeStoredWorkspaceTab("workbench");
    expect(readStoredWorkspaceTab()).toBe("workbench");
  });

  it("hash tab key reads after write", () => {
    writeHashWorkspaceTab("training");
    expect(readHashWorkspaceTab()).toBe("training");
  });

  it("resolveInitialWorkspaceTab prefers hash over storage", () => {
    writeStoredWorkspaceTab("a");
    writeHashWorkspaceTab("b");
    expect(resolveInitialWorkspaceTab()).toBe("b");
  });

  it("resolveInitialWorkspaceTab falls back to storage when no hash", () => {
    writeStoredWorkspaceTab("storage-only");
    expect(resolveInitialWorkspaceTab()).toBe("storage-only");
  });

  it("resolveInitialWorkspaceTab returns provided fallback when neither set", () => {
    expect(resolveInitialWorkspaceTab("default-tab")).toBe("default-tab");
  });

  it("readStoredJson returns fallback for missing key", () => {
    const fallback = { ok: 1 };
    expect(readStoredJson("__missing__", fallback)).toBe(fallback);
  });

  it("readStoredJson returns fallback for invalid JSON", () => {
    window.localStorage.setItem("bad", "not-json");
    const fallback = { ok: 2 };
    expect(readStoredJson("bad", fallback)).toBe(fallback);
  });

  it("writeStoredJson + readStoredJson roundtrip", () => {
    const value = { metric: "营收", limit: 5 };
    writeStoredJson("k", value);
    const got = readStoredJson<typeof value>("k", { metric: "", limit: 0 });
    expect(got).toEqual(value);
  });

  it("readHashWorkspaceTab returns null when hash empty", () => {
    window.history.replaceState(null, "", "/");
    expect(readHashWorkspaceTab()).toBeNull();
  });

  it("readHashWorkspaceTab strips leading # and trims whitespace", () => {
    window.history.replaceState(null, "", "/page#trim-me");
    expect(readHashWorkspaceTab()).toBe("trim-me");
  });
});
