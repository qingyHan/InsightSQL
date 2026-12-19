// 前端测试：覆盖主动洞察的数据源边界、规则管理、告警筛选和处置闭环。

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AlertRecord, Datasource, MonitorRule, SemanticConfig } from "../../types/api";
import { AlertCenter } from ".";

vi.mock("../../services/api", () => ({
  archiveMonitorRule: vi.fn(),
  createMonitorRule: vi.fn(),
  createMonitorRuleRunTask: vi.fn(),
  getSemanticConfig: vi.fn(),
  listAlerts: vi.fn(),
  listMonitorRules: vi.fn(),
  updateAlertStatus: vi.fn(),
  updateMonitorRule: vi.fn(),
}));

vi.mock("../../utils/backgroundTasks", () => ({
  waitForBackgroundTaskCompletion: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

const datasource = {
  id: "ds-analytics",
  tenant_id: "default",
  name: "经营分析库",
  db_type: "sqlite",
  database_name: "analytics.db",
  status: "active",
  options: { data_role: "analytics" },
  created_at: "2026-07-19T00:00:00Z",
  updated_at: "2026-07-19T00:00:00Z",
} satisfies Datasource;

const sourceDatasource = {
  ...datasource,
  id: "ds-source",
  name: "原始输入库",
  options: { data_role: "source" },
} satisfies Datasource;

const semanticConfig: SemanticConfig = {
  metrics: [
    {
      name: "营收",
      display_name: "营收",
      expression: "SUM(net_sales)",
      source_table: "sales",
      synonyms: [],
      default_time_column: "order_date",
    },
  ],
  dimensions: [
    {
      name: "区域",
      display_name: "区域",
      source_table: "sales",
      column: "region_name",
      synonyms: [],
      drilldown_to: [],
    },
  ],
  business_terms: [],
  time_rules: [],
  sensitive_fields: [],
  drilldown_rules: [],
  role_policies: [],
  join_relations: [],
};

const rule = {
  id: "rule-1",
  datasource_id: datasource.id,
  name: "营收周期监控",
  metric_name: "营收",
  comparison_basis: "period_over_period",
  period_days: 30,
  threshold_ratio: 0.15,
  top_n: 5,
  schedule_minutes: 60,
  dedup_window_minutes: 180,
  min_consecutive_runs: 1,
  forecast_window_count: 3,
  status: "active",
  config: {},
  created_at: "2026-07-19T00:00:00Z",
  updated_at: "2026-07-19T00:00:00Z",
} as MonitorRule;

describe("AlertCenter monitor rule closure", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    apiMock.getSemanticConfig.mockResolvedValue({ datasource_id: datasource.id, config: semanticConfig });
    apiMock.listAlerts.mockResolvedValue([]);
    apiMock.listMonitorRules.mockResolvedValue([rule]);
    apiMock.updateMonitorRule.mockResolvedValue(rule);
    apiMock.archiveMonitorRule.mockResolvedValue({ ...rule, status: "archived" } as never);
  });

  it("exposes edit, pause, archive, and semantic-backed fields", async () => {
    render(<AlertCenter actorRole="admin" datasources={[datasource]} />);

    expect(await screen.findByRole("button", { name: `编辑规则 ${rule.name}` })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: `暂停规则 ${rule.name}` }));
    await waitFor(() => expect(apiMock.updateMonitorRule).toHaveBeenCalledWith(rule.id, { status: "paused" }));

    fireEvent.click(screen.getByRole("button", { name: `编辑规则 ${rule.name}` }));
    expect(await screen.findByRole("dialog", { name: "编辑巡检规则" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: /监控指标/ })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /监控指标/ })).not.toBeInTheDocument();
  });

  it("prevents invalid rule creation when the datasource has no semantic metrics", async () => {
    apiMock.getSemanticConfig.mockResolvedValue({
      datasource_id: datasource.id,
      config: { ...semanticConfig, metrics: [] },
    });
    apiMock.listMonitorRules.mockResolvedValue([]);

    render(<AlertCenter actorRole="admin" datasources={[datasource]} onNavigate={vi.fn()} />);

    expect(await screen.findByRole("button", { name: /配置语义模型/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /新建规则/ })).not.toBeInTheDocument();
    expect(screen.getByText("当前数据源没有可用于巡检的语义指标。")).toBeInTheDocument();
  });

  it("excludes source-only datasources from monitoring selection", async () => {
    render(<AlertCenter actorRole="admin" datasources={[sourceDatasource, datasource]} />);

    expect(await screen.findByText("监控规则")).toBeInTheDocument();
    expect(apiMock.getSemanticConfig).not.toHaveBeenCalledWith(sourceDatasource.id);
    expect(screen.queryByText(sourceDatasource.name)).not.toBeInTheDocument();
  });

  it("renders localized alert status, severity, and time", async () => {
    const alert = {
      id: "alert-1",
      datasource_id: datasource.id,
      rule_id: rule.id,
      status: "open",
      severity: "critical",
      title: "营收异常下降",
      summary: "东区营收较上一周期下降。",
      last_triggered_at: "2026-07-19T04:44:12Z",
    } as AlertRecord;
    apiMock.listAlerts.mockResolvedValue([alert]);

    render(<AlertCenter actorRole="admin" datasources={[datasource]} />);

    expect(await screen.findAllByText("待处理")).not.toHaveLength(0);
    expect(screen.getAllByText("高风险")).not.toHaveLength(0);
    expect(screen.queryByText("open")).not.toBeInTheDocument();
    expect(screen.queryByText("critical")).not.toBeInTheDocument();
    expect(screen.queryByText("2026-07-19T04:44:12Z")).not.toBeInTheDocument();
  });
});
