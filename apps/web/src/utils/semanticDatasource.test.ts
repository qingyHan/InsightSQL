// 前端测试：覆盖原始输入源与问数数据源的语义治理候选筛选和默认选择规则。

import { describe, expect, it, vi } from "vitest";

import * as api from "../services/api";
import type { Datasource } from "../types/api";
import { isSemanticDatasourceCandidate, resolvePreferredSemanticDatasource } from "./semanticDatasource";

vi.mock("../services/api", () => ({
  getSemanticConfig: vi.fn(),
}));

const datasource = (id: string, dataRole: "analytics" | "source") =>
  ({
    id,
    tenant_id: "default",
    name: id,
    db_type: "sqlite",
    database_name: `${id}.db`,
    status: "active",
    options: { data_role: dataRole },
    created_at: "2026-07-19T00:00:00Z",
    updated_at: "2026-07-19T00:00:00Z",
  }) satisfies Datasource;

describe("semantic datasource selection", () => {
  it("treats source-only connections as non-queryable", () => {
    expect(isSemanticDatasourceCandidate(datasource("raw", "source"))).toBe(false);
    expect(isSemanticDatasourceCandidate(datasource("analytics", "analytics"))).toBe(true);
  });

  it("never probes or selects a source-only connection", async () => {
    const getSemanticConfig = vi.mocked(api.getSemanticConfig);
    getSemanticConfig.mockResolvedValue({
      datasource_id: "analytics",
      config: { metrics: [{ name: "营收" }], dimensions: [] },
    } as never);

    const selected = await resolvePreferredSemanticDatasource([
      datasource("raw", "source"),
      datasource("analytics", "analytics"),
    ]);

    expect(selected).toBe("analytics");
    expect(getSemanticConfig).toHaveBeenCalledTimes(1);
    expect(getSemanticConfig).toHaveBeenCalledWith("analytics");
  });
});
