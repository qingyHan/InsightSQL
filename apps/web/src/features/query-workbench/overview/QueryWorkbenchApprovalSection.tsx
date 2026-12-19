import { Alert, Button, Card, Descriptions, Input, Select, Space, Tag, Tooltip, Typography } from "antd";

import type { QuerySession, QuerySessionBriefing } from "../../../types/api";
import { formatQueryWorkbenchDisplayText, type ApprovalChecklistItem, type CardSize, type WorkspaceView } from "../shared";
import { RISK_LEVEL_COLORS, SCAN_LEVEL_COLORS, SEMANTIC_COLORS } from "../../../constants/colors";

const RISK_LEVEL_LABELS: Record<string, string> = {
  low: "低",
  medium: "中",
  high: "高",
  critical: "严重",
};

const SCAN_LEVEL_LABELS: Record<string, string> = {
  low: "小",
  medium: "中",
  high: "大",
};

interface QueryWorkbenchApprovalSectionProps {
  cardSize: CardSize;
  showOverview: boolean;
  showOperations: boolean;
  activeSession: QuerySession;
  clarificationAnswers: Record<string, string>;
  onClarificationChange: (key: string, value: string) => void;
  onClarify: () => void;
  onApprove: () => void;
  onReject: () => void;
  onWorkspaceViewChange: (value: WorkspaceView) => void;
  submitting: boolean;
  canRunQueries: boolean;
  approvalChecklistItems: ApprovalChecklistItem[];
  sessionBriefing: QuerySessionBriefing | null;
  preflightRepairAttemptCount: number;
  approvalReviewRequired: boolean;
  approvalAttentionLevel?: string;
  approvalAttentionLabel?: string;
  approvalAttentionTagColor: (level?: string) => string;
}

export function QueryWorkbenchApprovalSection({
  cardSize,
  showOverview,
  showOperations,
  activeSession,
  clarificationAnswers,
  onClarificationChange,
  onClarify,
  onApprove,
  onReject,
  onWorkspaceViewChange,
  submitting,
  canRunQueries,
  approvalChecklistItems,
  sessionBriefing,
  preflightRepairAttemptCount,
  approvalReviewRequired,
  approvalAttentionLevel,
  approvalAttentionLabel,
  approvalAttentionTagColor,
}: QueryWorkbenchApprovalSectionProps) {
  const clarificationQuestions = activeSession.clarification_questions ?? [];
  const repairAttempts = activeSession.repair_attempts ?? [];
  const sqlDraftSteps = activeSession.sql_draft?.steps ?? [];
  const showClarification = showOverview && clarificationQuestions.length > 0 && activeSession.status === "clarify_pending";
  const showSqlDraft = (showOverview || showOperations) && sqlDraftSteps.length > 0;
  const showApprovalChecklist = showOverview && activeSession.status === "approval_pending" && approvalChecklistItems.length > 0;

  return (
    <>
      {showClarification ? (
        <Card size={cardSize} title="关键歧义澄清" extra="这些信息会直接影响 SQL 质量">
          <Space direction="vertical" style={{ width: "100%" }}>
            {repairAttempts.length > 0 && activeSession.execution_result?.error_type ? (
              <Alert
                type="warning"
                showIcon
                message="自动修复后仍需你确认关键口径"
                description={`系统已经尝试自动修复，但最后仍卡在 ${activeSession.execution_result.error_type}。下面这些结构化选项能更快帮我收口 SQL。`}
              />
            ) : null}
            {clarificationQuestions.map((questionItem) => (
              <div key={questionItem.key}>
                <Typography.Text strong>{questionItem.question}</Typography.Text>
                {questionItem.options.length > 0 ? (
                  <Select
                    style={{ width: "100%", marginTop: 8 }}
                    options={questionItem.options.map((option) => ({ label: option, value: option }))}
                    value={clarificationAnswers[questionItem.key]}
                    onChange={(value) => onClarificationChange(questionItem.key, value)}
                    disabled={!canRunQueries}
                  />
                ) : (
                  <Input
                    style={{ marginTop: 8 }}
                    value={clarificationAnswers[questionItem.key]}
                    onChange={(event) => onClarificationChange(questionItem.key, event.target.value)}
                    disabled={!canRunQueries}
                  />
                )}
              </div>
            ))}
            <Button type="primary" onClick={onClarify} loading={submitting} disabled={!canRunQueries}>
              提交澄清并继续生成
            </Button>
          </Space>
        </Card>
      ) : null}

      {showSqlDraft ? (
        <Card size={cardSize} title="SQL 草案与风险摘要" extra={<Tag color={SEMANTIC_COLORS.approval}>先审后执</Tag>}>
          <Space direction="vertical" style={{ width: "100%" }}>
            {sqlDraftSteps.map((step, index) => {
              const targetTables = step.target_tables ?? [];
              const targetFields = step.target_fields ?? [];
              const sensitiveFields = step.sensitive_fields ?? [];
              const riskSummary = (step.risk_summary ?? [])
                .map(formatQueryWorkbenchDisplayText)
                .filter(Boolean);
              const runtimeBindings = step.runtime_bindings ?? [];
              return (
                <Card
                  key={step.step_id}
                  size={cardSize}
                  type="inner"
                  title={sqlDraftSteps.length === 1 ? "主查询" : `查询步骤 ${index + 1}`}
                >
                  <Typography.Paragraph>{formatQueryWorkbenchDisplayText(step.rationale)}</Typography.Paragraph>
                  <Descriptions bordered size="small" column={2} style={{ marginBottom: 12 }}>
                    <Descriptions.Item label="风险级别">
                      <Tag color={RISK_LEVEL_COLORS[step.risk_level as keyof typeof RISK_LEVEL_COLORS]}>
                        {RISK_LEVEL_LABELS[step.risk_level] ?? step.risk_level}
                      </Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="预计扫描">
                      <Tag color={SCAN_LEVEL_COLORS[step.estimated_scan_level as keyof typeof SCAN_LEVEL_COLORS]}>
                        {SCAN_LEVEL_LABELS[step.estimated_scan_level] ?? step.estimated_scan_level}
                      </Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="目标表">{targetTables.join("、") || "未识别"}</Descriptions.Item>
                    <Descriptions.Item label="目标字段">{targetFields.join("、") || "未识别"}</Descriptions.Item>
                    {sensitiveFields.length > 0 ? (
                      <Descriptions.Item label="敏感字段" span={2}>
                        {sensitiveFields.join("、")}
                      </Descriptions.Item>
                    ) : null}
                  </Descriptions>
                  <pre className="sql-block">{step.sql}</pre>
                  {riskSummary.length > 0 ? (
                    <Alert type="warning" showIcon message="风险提醒" description={riskSummary.join("；")} />
                  ) : null}
                  {runtimeBindings.length > 0 ? (
                    <Alert
                      style={{ marginTop: 12 }}
                      type="info"
                      showIcon
                      message={`运行时关联：${runtimeBindings
                        .map((binding) => `${binding.source_field} → ${binding.target_dimension_name}`)
                        .join("；")}`}
                    />
                  ) : null}
                </Card>
              );
            })}
            {activeSession.status === "approval_pending" ? (
              <Space role="group" aria-label="SQL 审批操作">
                <Tooltip title={!canRunQueries ? "当前角色无执行权限" : ""}>
                  <Button
                    type="primary"
                    onClick={onApprove}
                    loading={submitting}
                    disabled={!canRunQueries}
                    aria-label="批准并执行 SQL"
                  >
                    批准并执行
                  </Button>
                </Tooltip>
                <Tooltip title={!canRunQueries ? "当前角色无执行权限" : ""}>
                  <Button
                    danger
                    onClick={onReject}
                    loading={submitting}
                    disabled={!canRunQueries}
                    aria-label="驳回本次 SQL 执行"
                  >
                    驳回本次执行
                  </Button>
                </Tooltip>
              </Space>
            ) : null}
          </Space>
        </Card>
      ) : null}

      {showApprovalChecklist ? (
        <Card
          size={cardSize}
          title="审批前检查清单"
          extra={
            <Space size={8} wrap>
              <Tag color="gold">{`预修复 ${preflightRepairAttemptCount} 次`}</Tag>
              {approvalReviewRequired && approvalAttentionLabel ? (
                <Tag color={approvalAttentionTagColor(approvalAttentionLevel)}>{approvalAttentionLabel}</Tag>
              ) : null}
            </Space>
          }
        >
          <Space direction="vertical" size={14} style={{ width: "100%" }}>
            <Alert
              type={approvalChecklistItems.some((item) => item.status === "blocked") ? "warning" : "info"}
              showIcon
              message={sessionBriefing?.next_actions?.[0]?.label ?? "先核对检查项再执行"}
              description={formatQueryWorkbenchDisplayText(
                sessionBriefing?.next_actions?.[0]?.reason ??
                  "当前草案已就绪，等待执行审批。",
              )}
            />
            <div className="analysis-progress-list">
              {approvalChecklistItems.map((item) => (
                <div key={item.key} className={`analysis-progress-item is-${item.status}`}>
                  <div className="analysis-progress-badge">
                    {item.status === "done" ? "已核对" : item.status === "blocked" ? "注意" : item.status === "in_progress" ? "处理中" : "待确认"}
                  </div>
                  <div className="analysis-progress-copy">
                    <strong>{item.label}</strong>
                    <small>{item.detail}</small>
                  </div>
                </div>
              ))}
            </div>
            <Space wrap>
              <Button type="primary" onClick={onApprove} loading={submitting} disabled={!canRunQueries}>
                核对后批准执行
              </Button>
              <Button onClick={() => onWorkspaceViewChange("operations")}>去执行轨迹复盘</Button>
              <Button danger onClick={onReject} loading={submitting} disabled={!canRunQueries}>
                暂不执行
              </Button>
            </Space>
          </Space>
        </Card>
      ) : null}
    </>
  );
}
