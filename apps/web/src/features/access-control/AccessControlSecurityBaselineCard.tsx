import { Card, List, Space, Tag, Typography } from "antd";
import { CheckCircleFilled, ExclamationCircleFilled, InfoCircleFilled } from "@ant-design/icons";

import { PaginatedList } from "../../components/PaginatedList";
import { readNumber, readString } from "../../utils/recordHelpers";
import { formatGovernanceStatus } from "../../utils/runtimeFeedbackLabels";
import type { AccessControlSecurityBaselineCardProps } from "./types";

/**
 * 安全基线自查卡片（~120 行）
 * 展示安全基线检查状态、覆盖指标和部署模式
 */
export function AccessControlSecurityBaselineCard({
  securityBaseline: _securityBaseline,
  securityBaselineSummary,
  securityChecks,
  deploymentModes,
}: AccessControlSecurityBaselineCardProps) {
  const isReady = Boolean(securityBaselineSummary.ready as unknown);
  const readyCheckCount = readNumber(securityBaselineSummary.ready_check_count as unknown);
  const checkCount = readNumber(securityBaselineSummary.check_count as unknown);
  const readonlyCandidateCount = readNumber(securityBaselineSummary.readonly_candidate_count as unknown);
  const nonSqliteActiveDatasourceCount = readNumber(securityBaselineSummary.non_sqlite_active_datasource_count as unknown);
  const sensitivePolicyGapCount = readNumber(securityBaselineSummary.sensitive_policy_gap_count as unknown);
  const rowLimit = readNumber(securityBaselineSummary.row_limit as unknown);

  return (
    <Card
      title="安全基线自查"
      className="ops-section-card"
      extra={
        <Tag color={isReady ? "green" : "warning"}>
          {isReady ? "已满足安全交付基线" : "存在安全交付缺口"} ({String(readyCheckCount)}/{String(checkCount)})
        </Tag>
      }
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <div className="training-ops-grid">
          <div className="training-ops-tile">
            <span>只读账号</span>
            <strong>{`${String(readonlyCandidateCount)} / ${String(nonSqliteActiveDatasourceCount)}`}</strong>
          </div>
          <div className="training-ops-tile">
            <span>敏感策略缺口</span>
            <strong>{String(sensitivePolicyGapCount)}</strong>
          </div>
          <div className="training-ops-tile">
            <span>结果行数上限</span>
            <strong>{String(rowLimit)}</strong>
          </div>
        </div>
        <PaginatedList
          dataSource={securityChecks}
          renderItem={(item, index) => {
            const status = readString(item.status as string, "review");
            const statusLabel = formatGovernanceStatus(status);
            const statusColor = status === "ready" ? "green" : status === "attention" ? "warning" : "blue";
            return (
              <List.Item key={`${String(item.key ?? "security-check")}-${index}`}>
                <div style={{ display: "flex", gap: "10px", alignItems: "flex-start", width: "100%" }}>
                  {status === "ready" ? <CheckCircleFilled style={{ color: "var(--app-success)", marginTop: "4px" }} /> :
                   status === "attention" ? <ExclamationCircleFilled style={{ color: "var(--app-warning)", marginTop: "4px" }} /> :
                   <InfoCircleFilled style={{ color: "var(--app-info)", marginTop: "4px" }} />}
                  <div style={{ flex: 1 }}>
                    <Space wrap size={6} style={{ marginBottom: 2 }}>
                      <Typography.Text strong>{readString(item.label as string, "安全检查")}</Typography.Text>
                      <Tag color={statusColor}>{statusLabel}</Tag>
                    </Space>
                    <Typography.Text type="secondary">
                      {readString(item.detail as string, "")}
                    </Typography.Text>
                  </div>
                </div>
              </List.Item>
            );
          }}
        />
        <Space wrap>
          {deploymentModes.map((item, index) => (
            <Tag
              key={`${String(item.key ?? "deployment")}-${index}`}
              color={item.available ? (item.recommended ? "green" : "blue") : "default"}
            >
              {`${readString(item.label as string)} · ${item.available ? "已具备" : "未配置"}`}
            </Tag>
          ))}
        </Space>
      </Space>
    </Card>
  );
}
