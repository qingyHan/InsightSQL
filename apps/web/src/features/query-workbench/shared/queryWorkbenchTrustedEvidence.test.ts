// 覆盖 QueryWorkbench 可信证据展示格式化的共享治理标签目录。

import { describe, expect, it } from "vitest";

import {
  formatTrustedEvidenceTypeDistribution,
  formatTrustedSemanticEvidenceCounts,
} from "./queryWorkbenchTrustedEvidence";

describe("queryWorkbenchTrustedEvidence", () => {
  it("使用共享治理标签目录格式化可信证据", () => {
    expect(
      formatTrustedEvidenceTypeDistribution({
        semantic_context: 1,
        safety_decisions: 2,
      }),
    ).toBe("语义上下文: 1 · 安全决策: 2");

    expect(
      formatTrustedSemanticEvidenceCounts({
        semantic_matched_metric_count: 1,
        semantic_matched_dimension_count: 2,
        semantic_schema_warning_count: 3,
      }),
    ).toBe("命中指标 1 / 命中维度 2 / Schema 告警 3");
  });
});
