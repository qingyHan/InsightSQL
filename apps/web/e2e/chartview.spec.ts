// 前端 E2E 测试：覆盖 ChartView 在真实浏览器中渲染非空 ECharts canvas。

import { expect, test, type Locator } from "@playwright/test";

test.describe("ChartView browser rendering", () => {
  test("renders a nonblank ECharts canvas", async ({ page }) => {
    await page.goto("/e2e/chartview-harness.html");
    await expect(page.getByTestId("chartview-browser-harness")).toBeVisible();

    const canvas = page.locator("canvas").first();
    await expect(canvas).toBeVisible();
    await expect
      .poll(async () => await canvasHasNonBlankPixels(canvas), {
        message: "ChartView canvas should contain rendered pixels",
      })
      .toBe(true);

    const box = await canvas.boundingBox();
    expect(box?.width).toBeGreaterThan(240);
    expect(box?.height).toBeGreaterThan(240);
  });
});

async function canvasHasNonBlankPixels(canvasLocator: Locator) {
  return canvasLocator.evaluate((canvas: HTMLCanvasElement) => {
    const context = canvas.getContext("2d");
    if (!context || canvas.width === 0 || canvas.height === 0) {
      return false;
    }
    const imageData = context.getImageData(0, 0, canvas.width, canvas.height).data;
    const stride = Math.max(4, Math.floor(imageData.length / 20_000));
    for (let index = 0; index < imageData.length; index += stride - (stride % 4)) {
      const pixelIndex = index - (index % 4);
      const alpha = imageData[pixelIndex + 3];
      const red = imageData[pixelIndex];
      const green = imageData[pixelIndex + 1];
      const blue = imageData[pixelIndex + 2];
      if (alpha > 0 && (red < 245 || green < 245 || blue < 245)) {
        return true;
      }
    }
    return false;
  });
}
