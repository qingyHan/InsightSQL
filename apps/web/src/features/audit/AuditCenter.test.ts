// 前端测试：覆盖审计事件从技术字段到业务摘要的转换，避免列表暴露内部追踪噪音。

import { describe, expect, it } from "vitest";

import { summarizeAuditDetail } from "./auditDisplay";

describe("audit detail summary", () => {
  it("renders semantic revisions as business evidence", () => {
    expect(
      summarizeAuditDetail("semantic.updated", {
        metric_count: 9,
        dimension_count: 9,
        current_revision: 2,
        change_count: 2,
      }),
    ).toBe("指标：9 项 · 维度：9 项 · 语义版本：v2");
  });

  it("does not expose unlabelled internal trace fields in the list summary", () => {
    expect(
      summarizeAuditDetail("query_session.llm_understanding", {
        summary: "识别为营收趋势查询",
        backend: "remote",
        slot_arbitration: { internal: true },
      }),
    ).toBe("理解摘要：识别为营收趋势查询 · 理解方式：远程模型");
  });

  it("summarizes large training refresh evidence without file-key noise", () => {
    expect(
      summarizeAuditDetail("training_ops_refreshed", {
        runtime_feedback_dashboard: "path/to/report.json",
        training_readiness_report: "path/to/readiness.json",
      }),
    ).toBe("训练运营报告、反馈资产与就绪证据已重新生成");
  });
});
