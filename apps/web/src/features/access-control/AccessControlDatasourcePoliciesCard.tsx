import { Card, Descriptions, List, Space, Tag, Typography } from "antd";
import { CheckCircleFilled, ExclamationCircleFilled } from "@ant-design/icons";

import { PaginatedList } from "../../components/PaginatedList";
import { readNumber, readString } from "../../utils/recordHelpers";
import { formatGovernanceStatus } from "../../utils/runtimeFeedbackLabels";
import type { AccessControlDatasourcePoliciesCardProps } from "./types";

/**
 * 数据源权限治理覆盖卡片（~120 行）
 * 展示每个数据源的权限策略覆盖情况、指标维度和问题列表
 */
export function AccessControlDatasourcePoliciesCard({
  datasourcePolicies,
}: AccessControlDatasourcePoliciesCardProps) {
  return (
    <Card title="数据源权限治理覆盖" className="ops-section-card">
      <PaginatedList
        dataSource={datasourcePolicies}
        renderItem={(item) => {
          const issues = Array.isArray(item.issues)
            ? (item.issues as Record<string, unknown>[]).filter((issue) => typeof issue === "object" && issue !== null)
            : [];
          const coverageStatus = readString(item.coverage_status as string, "review");
          const coverageStatusLabel = formatGovernanceStatus(coverageStatus);
          const datasourceStatusLabel = formatGovernanceStatus(item.status);
          const coverageColor = coverageStatus === "ready" ? "green" : coverageStatus === "review" ? "orange" : "red";

          const metricCount = readNumber(item.metric_count as unknown);
          const dimensionCount = readNumber(item.dimension_count as unknown);
          const rolePolicyCount = readNumber(item.role_policy_count as unknown);
          const filterCount = readNumber(item.filter_count as unknown);
          const sensitiveFieldCount = readNumber(item.sensitive_field_count as unknown);
          const invalidPolicyCount = readNumber(item.invalid_policy_count as unknown);
          const matchedPolicyCount = readNumber(item.matched_policy_count as unknown);
          const matchedFilterCount = readNumber(item.matched_filter_count as unknown);
          const semanticGovernanceRequired = item.semantic_governance_required !== false;

          return (
            <List.Item>
              <List.Item.Meta
                title={
                  <Space wrap>
                    <Typography.Text strong>{readString(item.datasource_name as string)}</Typography.Text>
                    <Tag>{semanticGovernanceRequired ? "问数数据源" : "原始输入源"}</Tag>
                    <Tag color={coverageColor}>{coverageStatusLabel}</Tag>
                    <Tag>{datasourceStatusLabel}</Tag>
                  </Space>
                }
                description={
                  <Space direction="vertical" size={10} style={{ width: "100%" }}>
                    {semanticGovernanceRequired ? (
                      <Descriptions bordered size="small" column={2}>
                        <Descriptions.Item label="指标 / 维度">
                          {`${String(metricCount)} / ${String(dimensionCount)}`}
                        </Descriptions.Item>
                        <Descriptions.Item label="角色策略 / 范围条件">
                          {`${String(rolePolicyCount)} / ${String(filterCount)}`}
                        </Descriptions.Item>
                        <Descriptions.Item label="敏感字段 / 失效策略">
                          {`${String(sensitiveFieldCount)} / ${String(invalidPolicyCount)}`}
                        </Descriptions.Item>
                        <Descriptions.Item label="当前角色命中策略 / 条件">
                          {`${String(matchedPolicyCount)} / ${String(matchedFilterCount)}`}
                        </Descriptions.Item>
                      </Descriptions>
                    ) : (
                      <Typography.Text type="secondary">
                        仅用于数据准备与加工，不进入问数主链；仍受只读连接、审计留痕和租户隔离约束。
                      </Typography.Text>
                    )}
                    {issues.length > 0 ? (
                      <Space direction="vertical" size={2} style={{ width: "100%", marginTop: "8px" }}>
                        {issues.map((issue, index) => {
                          const isHigh = readString(issue.severity as string) === "high";
                          return (
                            <div key={`${String(issue.message ?? "issue")}-${index}`} style={{ display: "flex", gap: "6px", alignItems: "flex-start", padding: "6px 0" }}>
                              <ExclamationCircleFilled style={{ color: isHigh ? "var(--app-warning)" : "var(--app-info)", marginTop: "3px", fontSize: "14px" }} />
                              <Typography.Text style={{ color: isHigh ? "var(--app-warning)" : "var(--app-info)", fontSize: "13px" }}>
                                {readString(issue.message as string, "待复核问题")}
                              </Typography.Text>
                            </div>
                          );
                        })}
                      </Space>
                    ) : (
                      <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: "8px", color: "var(--app-text-secondary)" }}>
                        <CheckCircleFilled style={{ color: "var(--app-success)" }} />
                        <Typography.Text type="secondary" style={{ fontSize: "13px" }}>
                          {semanticGovernanceRequired ? "数据源权限治理结构已齐备" : "原始输入源治理边界已明确"}
                        </Typography.Text>
                      </div>
                    )}
                  </Space>
                }
              />
            </List.Item>
          );
        }}
      />
    </Card>
  );
}
