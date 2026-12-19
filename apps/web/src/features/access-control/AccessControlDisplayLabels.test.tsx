// 前端测试：覆盖访问控制治理卡片的运行态 key 展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AccessControlDatasourcePoliciesCard } from "./AccessControlDatasourcePoliciesCard";
import { AccessControlSecurityBaselineCard } from "./AccessControlSecurityBaselineCard";

describe("AccessControl display labels", () => {
  it("renders localized datasource policy status labels", () => {
    render(
      <AccessControlDatasourcePoliciesCard
        datasourcePolicies={[
          {
            datasource_name: "warehouse",
            coverage_status: "review",
            status: "active",
            metric_count: 2,
            dimension_count: 1,
            role_policy_count: 1,
            filter_count: 1,
            sensitive_field_count: 0,
            invalid_policy_count: 0,
            matched_policy_count: 1,
            matched_filter_count: 1,
            issues: [],
          },
        ]}
      />,
    );

    expect(screen.getByText("需复核")).toBeInTheDocument();
    expect(screen.getByText("已启用")).toBeInTheDocument();
    expect(screen.queryByText("review")).not.toBeInTheDocument();
    expect(screen.queryByText("active")).not.toBeInTheDocument();
  });

  it("renders localized security baseline check status labels", () => {
    render(
      <AccessControlSecurityBaselineCard
        securityBaseline={{}}
        securityBaselineSummary={{
          ready: false,
          ready_check_count: 0,
          check_count: 1,
          readonly_candidate_count: 1,
          non_sqlite_active_datasource_count: 1,
          sensitive_policy_gap_count: 1,
          row_limit: 5000,
        }}
        securityChecks={[
          {
            key: "sensitive_policy",
            label: "敏感字段策略",
            status: "attention",
            detail: "需要补齐",
          },
        ]}
        deploymentModes={[]}
      />,
    );

    expect(screen.getByText("需关注")).toBeInTheDocument();
    expect(screen.queryByText("attention")).not.toBeInTheDocument();
  });
});
