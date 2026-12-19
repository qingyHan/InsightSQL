// 前端测试：覆盖工作区导航目标解析和锚点滚动行为。

import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  canViewWorkspaceTarget,
  navigateToWorkspaceTarget,
  resolveWorkspaceTarget,
} from "./workspaceNavigation";

describe("workspaceNavigation", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("解析合并工作区目标别名", () => {
    expect(resolveWorkspaceTarget("runtime-feedback")).toEqual({
      workspaceKey: "training-ops",
      mergedSection: "feedback",
    });
    expect(resolveWorkspaceTarget("delivery-center")).toEqual({
      workspaceKey: "training-ops",
      mergedSection: "delivery",
    });
    expect(resolveWorkspaceTarget("audit")).toEqual({
      workspaceKey: "access-control",
      mergedSection: "audit",
    });
  });

  it("目标缺失时使用默认合并分区", () => {
    expect(
      resolveWorkspaceTarget(undefined, {
        fallbackTarget: "training-ops",
        fallbackMergedSection: "delivery",
      })
    ).toEqual({
      workspaceKey: "training-ops",
      mergedSection: "delivery",
    });
  });

  it("支持当前工作区目标和显式合并分区", () => {
    expect(resolveWorkspaceTarget("access-control", { fallbackMergedSection: "audit" })).toEqual(
      {
        workspaceKey: "access-control",
        mergedSection: "audit",
      }
    );
    expect(resolveWorkspaceTarget("training-ops", { fallbackMergedSection: "feedback" })).toEqual(
      {
        workspaceKey: "training-ops",
        mergedSection: "feedback",
      }
    );
  });

  it("按解析后的当前顶层工作区判断可见性", () => {
    expect(canViewWorkspaceTarget("runtime-feedback", "business_user")).toBe(true);
    expect(canViewWorkspaceTarget("audit", "business_user")).toBe(true);
    expect(canViewWorkspaceTarget("semantic", "business_user")).toBe(false);
  });

  it("导航前写入合并工作区分区状态", () => {
    const onNavigate = vi.fn();

    navigateToWorkspaceTarget(onNavigate, "runtime-feedback");
    expect(window.localStorage.getItem("insightsql-training-ops-section")).toBe(JSON.stringify("feedback"));
    expect(onNavigate).toHaveBeenCalledWith("training-ops");

    navigateToWorkspaceTarget(onNavigate, "audit");
    expect(window.localStorage.getItem("insightsql-access-control-section")).toBe(JSON.stringify("audit"));
    expect(onNavigate).toHaveBeenLastCalledWith("access-control");
  });
});
