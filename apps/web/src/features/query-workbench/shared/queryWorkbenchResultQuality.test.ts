// 前端测试：覆盖结果质量摘要中洞察行动建议质量字段的解析与告警标签。

import { describe, expect, it } from "vitest";

import {
  extractResultQualitySummary,
  formatResultQualityStatus,
  formatResultQualityWarning,
} from "./queryWorkbenchResultQuality";

describe("queryWorkbenchResultQuality", () => {
  it("extracts insight suggestion actionability diagnostics", () => {
    const summary = extractResultQualitySummary({
      result_quality: {
        insight: {
          statement_count: 3,
          suggestion_count: 2,
          actionable_count: 1,
          actionable_suggestion_count: 1,
          non_actionable_suggestion_count: 1,
          suggestion_actionability_coverage: 0.5,
          warning_codes: ["insight_suggestion_without_action"],
          coverage_status: "needs_review",
        },
      },
    });

    expect(summary?.insight?.suggestionCount).toBe(2);
    expect(summary?.insight?.actionableCount).toBe(1);
    expect(summary?.insight?.actionableSuggestionCount).toBe(1);
    expect(summary?.insight?.nonActionableSuggestionCount).toBe(1);
    expect(summary?.insight?.suggestionActionabilityCoverage).toBe(0.5);
    expect(formatResultQualityWarning("insight_suggestion_without_action")).toBe("建议不可行动");
  });

  it("extracts chart dataset reference drift diagnostics", () => {
    const summary = extractResultQualitySummary({
      result_quality: {
        visualization: {
          chart_count: 1,
          non_empty_dataset_count: 1,
          chart_dataset_ref_drift_count: 1,
          chart_dataset_ref_drift_samples: [
            {
              chart_title: "幽灵数据集图表",
              dataset_step_id: "missing",
              reason: "unknown_dataset_step_id",
            },
          ],
          warning_codes: ["chart_dataset_ref_drift"],
          coverage_status: "needs_review",
        },
      },
    });

    expect(summary?.visualization?.chartDatasetRefDriftCount).toBe(1);
    expect(summary?.visualization?.chartDatasetRefDriftSamples).toEqual([
      {
        chart_title: "幽灵数据集图表",
        dataset_step_id: "missing",
        reason: "unknown_dataset_step_id",
      },
    ]);
    expect(formatResultQualityWarning("chart_dataset_ref_drift")).toBe("图表数据集引用漂移");
  });

  it("formats missing coverage status as a localized empty state", () => {
    const summary = extractResultQualitySummary({
      result_quality: {
        visualization: {
          chart_count: 1,
        },
        insight: {
          statement_count: 1,
        },
      },
    });

    expect(formatResultQualityStatus(summary?.visualization?.coverageStatus ?? "")).toBe("未记录");
    expect(formatResultQualityStatus(summary?.insight?.coverageStatus ?? "")).toBe("未记录");
    expect(formatResultQualityStatus(summary?.visualization?.coverageStatus ?? "")).not.toBe("unknown");
  });
});
