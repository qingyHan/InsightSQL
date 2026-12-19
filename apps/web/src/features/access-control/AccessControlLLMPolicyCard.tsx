import { Button, Card, List, Space, Tag, Typography } from "antd";

import { PaginatedList } from "../../components/PaginatedList";
import { readNumber, readString } from "../../utils/recordHelpers";
import type { AccessControlLLMPolicyCardProps } from "./types";

/**
 * LLM 数据最小外发卡片（~100 行）
 * 展示 LLM 调用的数据外发策略、审计统计和合规情况
 */
export function AccessControlLLMPolicyCard({
  llmDataPolicy,
  llmDataPolicySummary,
  llmPolicyStages,
  llmPrinciples,
  actorRole,
  onOpenAudit,
}: AccessControlLLMPolicyCardProps) {
  const violationCount = readNumber(llmDataPolicySummary.violation_count as unknown);
  const auditedEventCount = readNumber(llmDataPolicySummary.audited_event_count as unknown);
  const compliantEventCount = readNumber(llmDataPolicySummary.compliant_event_count as unknown);

  return (
    <Card
      title="LLM 数据最小外发"
      className="ops-section-card"
      extra={<Tag color="blue">策略标识：{readString(llmDataPolicy.policy_version as string, "待同步")}</Tag>}
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>

        <div className="training-ops-grid">
          <div className="training-ops-tile">
            <span>audited</span>
            <strong>{String(auditedEventCount)}</strong>
          </div>
          <div className="training-ops-tile">
            <span>compliant</span>
            <strong>{String(compliantEventCount)}</strong>
          </div>
          <div className="training-ops-tile">
            <span>violations</span>
            <strong style={{ color: violationCount > 0 ? "var(--app-warning)" : "inherit" }}>{String(violationCount)}</strong>
          </div>
        </div>
        <Space wrap>
          {llmPrinciples.map((item) => (
            <Tag key={item} color="blue">
              {item}
            </Tag>
          ))}
        </Space>
        <PaginatedList
          dataSource={llmPolicyStages}
          renderItem={(item, index) => {
            const stageViolationCount = readNumber(item.violation_count as unknown);
            return (
              <List.Item key={`${String(item.stage ?? "stage")}-${index}`}>
                <List.Item.Meta
                  title={
                    <Space wrap>
                      <Typography.Text strong>{readString(item.label as string, readString(item.stage as string))}</Typography.Text>
                      <Tag color={stageViolationCount > 0 ? "red" : "green"}>{`告警 ${String(stageViolationCount)}`}</Tag>
                      <Tag>{`审计 ${String(readNumber(item.audited_event_count as unknown))}`}</Tag>
                    </Space>
                  }
                  description={
                    <Space direction="vertical" size={6} style={{ width: "100%" }}>
                      <Typography.Text type="secondary">
                        {`允许出站：${Array.isArray(item.allowed_payloads) ? (item.allowed_payloads as string[]).join(" / ") : "待同步"}；最近检查 ${readString(item.last_checked_at as string)}。`}
                      </Typography.Text>
                      {stageViolationCount > 0 && actorRole !== "business_user" ? (
                        <Button size="small" onClick={onOpenAudit}>
                          去审计日志复核
                        </Button>
                      ) : null}
                    </Space>
                  }
                />
              </List.Item>
            );
          }}
        />
      </Space>
    </Card>
  );
}
