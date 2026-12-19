import { CheckCircleOutlined, SafetyCertificateOutlined, WarningOutlined } from "@ant-design/icons";
import { Collapse, Descriptions, Tag } from "antd";

import { readNumber } from "../../utils/recordHelpers";
import { WorkspaceExportActions } from "../../components/WorkspaceExportActions";
import type { AccessControlOverviewCardProps } from "./types";

export function AccessControlOverviewCard({
  overview,
  blockers,
  summaryExportActions,
}: AccessControlOverviewCardProps) {
  const datasourceCount = readNumber(overview.datasource_count as unknown);
  const policyCount = readNumber(overview.policy_count as unknown);
  const sensitiveFieldCount = readNumber(overview.sensitive_field_count as unknown);
  const activeDatasourceCount = readNumber(overview.active_datasource_count as unknown);
  const withoutSemantic = readNumber(overview.datasource_without_semantic_count as unknown);
  const withoutRolePolicy = readNumber(overview.datasource_without_role_policy_count as unknown);
  const withoutSensitive = readNumber(overview.datasource_without_sensitive_policy_count as unknown);
  const maskedSensitive = readNumber(overview.masked_sensitive_field_count as unknown);
  const deniedSensitive = readNumber(overview.denied_sensitive_field_count as unknown);
  const invalidPolicyCount = readNumber(overview.invalid_policy_count as unknown);
  const auditLogCount = readNumber(overview.access_audit_log_count as unknown);
  const llmAuditedCount = readNumber(overview.llm_policy_audited_event_count as unknown);
  const llmViolationCount = readNumber(overview.llm_policy_violation_count as unknown);
  const baselineReady = Boolean(overview.security_baseline_ready as unknown);
  const readyCheckCount = readNumber(overview.security_baseline_ready_check_count as unknown);
  const checkCount = readNumber(overview.security_baseline_check_count as unknown);
  const governanceReady = baselineReady && blockers.length === 0;

  return (
    <section className={`access-decision-panel ${governanceReady ? "is-ready" : "is-attention"}`}>
      <div className="access-decision-heading">
        <span className="access-decision-icon">{governanceReady ? <CheckCircleOutlined /> : <WarningOutlined />}</span>
        <div>
          <span>安全基线判断</span>
          <h2>{governanceReady ? "权限治理满足当前交付要求" : "权限治理仍有待处理缺口"}</h2>
          <p>
            {governanceReady
              ? "角色范围、敏感字段和安全检查当前没有发现主阻塞。"
              : `${blockers.length} 项治理阻塞需要处理；安全检查已通过 ${readyCheckCount}/${checkCount} 项。`}
          </p>
        </div>
        <Tag color={governanceReady ? "green" : "warning"}>{governanceReady ? "已通过" : "需处理"}</Tag>
        <WorkspaceExportActions actions={summaryExportActions} />
      </div>

      <div className="access-metric-strip">
        <article>
          <span>活跃数据源</span>
          <strong>
            {activeDatasourceCount} / {datasourceCount}
          </strong>
        </article>
        <article>
          <span>角色策略</span>
          <strong>{policyCount}</strong>
        </article>
        <article>
          <span>敏感字段</span>
          <strong>{sensitiveFieldCount}</strong>
        </article>
        <article className={blockers.length ? "is-warning" : ""}>
          <span>治理缺口</span>
          <strong>{blockers.length}</strong>
        </article>
      </div>

      <Collapse
        ghost
        items={[
          {
            key: "governance-evidence",
            label: "查看治理覆盖证据",
            children: (
              <Descriptions bordered size="small" column={2}>
                <Descriptions.Item label="缺语义模型">{withoutSemantic}</Descriptions.Item>
                <Descriptions.Item label="缺角色策略">{withoutRolePolicy}</Descriptions.Item>
                <Descriptions.Item label="缺敏感字段策略">{withoutSensitive}</Descriptions.Item>
                <Descriptions.Item label="脱敏 / 拒绝字段">
                  {maskedSensitive} / {deniedSensitive}
                </Descriptions.Item>
                <Descriptions.Item label="失效过滤">{invalidPolicyCount}</Descriptions.Item>
                <Descriptions.Item label="治理审计日志">{auditLogCount}</Descriptions.Item>
                <Descriptions.Item label="LLM 出站审计">{llmAuditedCount}</Descriptions.Item>
                <Descriptions.Item label="LLM 策略告警">{llmViolationCount}</Descriptions.Item>
                <Descriptions.Item label="安全基线">{baselineReady ? "已通过" : "未通过"}</Descriptions.Item>
                <Descriptions.Item label="安全检查">
                  {readyCheckCount} / {checkCount}
                </Descriptions.Item>
              </Descriptions>
            ),
          },
        ]}
      />
      <SafetyCertificateOutlined className="access-decision-watermark" aria-hidden="true" />
    </section>
  );
}
