// 前端测试：覆盖图表画布推荐解释解析，保证标准 explanation 优先且兼容旧 recommendation。

import { describe, expect, it } from "vitest";

import { resolveChartExplanation } from "./QueryWorkbenchCanvasChartsSection";
import type { QuerySession } from "../../../types/api";

describe("resolveChartExplanation", () => {
  it("prefers the standardized chart explanation contract", () => {
    const chart = {
      chart_type: "bar",
      title: "门店营收",
      dataset_step_id: "main",
      option: {},
      explanation: {
        summary: "系统推荐柱状图用于比较门店营收。",
        selected_chart_type: "bar",
        score: 0.91,
        reasons: ["分类维度 + 单一数值指标适合排序比较"],
        transformations: ["sort_desc_by:营收"],
        alternatives: ["line"],
        preference_summary: { summary: "本人曾改用 bar" },
      },
      recommendation: {
        selected: {
          score: 0.1,
          reasons: ["旧推荐理由"],
        },
        transformations: ["preserve_input_order"],
        alternatives: [{ chart_type: "donut" }],
      },
    } as unknown as NonNullable<QuerySession["chart_specs"]>[number];

    const explanation = resolveChartExplanation(chart);

    expect(explanation.summary).toBe("系统推荐柱状图用于比较门店营收。");
    expect(explanation.reasons).toEqual(["分类维度 + 单一数值指标适合排序比较"]);
    expect(explanation.transformations).toEqual(["sort_desc_by:营收"]);
    expect(explanation.score).toBe(0.91);
    expect(explanation.alternativeChartTypes).toEqual(["line"]);
    expect(explanation.preferenceSummaryText).toBe("本人曾改用 bar");
  });

  it("falls back to the legacy recommendation payload", () => {
    const chart = {
      chart_type: "donut",
      title: "门店营收分布",
      dataset_step_id: "main",
      option: {},
      recommendation: {
        selected: {
          score: 0.82,
          reasons: ["类别较少，适合构成展示"],
        },
        transformations: ["sort_desc_by:营收"],
        alternatives: [{ chart_type: "bar" }],
        preference_summary: { summary: "无匹配偏好" },
      },
    } as unknown as NonNullable<QuerySession["chart_specs"]>[number];

    const explanation = resolveChartExplanation(chart);

    expect(explanation.reasons).toEqual(["类别较少，适合构成展示"]);
    expect(explanation.transformations).toEqual(["sort_desc_by:营收"]);
    expect(explanation.score).toBe(0.82);
    expect(explanation.alternativeChartTypes).toEqual(["bar"]);
    expect(explanation.preferenceSummaryText).toBe("无匹配偏好");
  });
});
