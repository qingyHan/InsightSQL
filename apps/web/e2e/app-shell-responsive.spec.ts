// 端到端测试：覆盖未认证状态下桌面与移动端工作区壳层的响应式访问体验。

import { expect, test } from "@playwright/test";

const unauthenticatedSession = {
  authenticated: false,
  auth_mode: "unauthenticated",
  configured_auth_mode: "hybrid",
  demo_session_available: false,
  client_header_auth_enabled: false,
  default_actor_fallback_enabled: false,
};

test("工作区壳层在桌面与移动端保持可用", async ({ page }, testInfo) => {
  const unexpectedApiRequests: string[] = [];

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/session") {
      await route.fulfill({ json: unauthenticatedSession });
      return;
    }

    unexpectedApiRequests.push(path);
    await route.fulfill({ json: [] });
  });

  await page.goto("/#local-llm");

  await expect(page.getByRole("heading", { name: "模型运行时" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "无法验证当前身份" })).toBeVisible();
  await expect(page.getByRole("button", { name: "刷新" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "导出" })).toHaveCount(0);
  await expect.poll(() => unexpectedApiRequests).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    ),
  ).toBe(true);

  const mobileNavigation = page.getByRole("navigation", { name: "移动端工作区导航" });
  const desktopNavigation = page.getByRole("complementary", { name: "主工作区导航" });

  if (testInfo.project.name === "mobile-chromium") {
    await expect(mobileNavigation).toBeVisible();
    await expect(desktopNavigation).toBeHidden();
    await mobileNavigation.getByRole("button", { name: "更多" }).click();
    const workspaceDialog = page.getByRole("dialog", { name: "全部工作区" });
    await expect(workspaceDialog).toBeVisible();
    for (const label of [
      "查询工作台",
      "主动洞察",
      "数据源",
      "语义模型",
      "任务中心",
      "模型运行时",
      "权限与审计",
      "训练与交付",
    ]) {
      await expect(workspaceDialog.getByRole("button", { name: label })).toBeVisible();
    }
  } else {
    await expect(desktopNavigation).toBeVisible();
    await expect(mobileNavigation).toBeHidden();
  }
});
