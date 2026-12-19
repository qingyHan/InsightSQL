import { Alert, Button, Card, Input, List, Select, Space, Tag, Typography } from "antd";

import type { QuerySession } from "../../../types/api";
import { PanelState } from "../../../components/PanelState";
import {
  formatRuntimeFeedbackActorRole,
  formatRuntimeFeedbackProvider,
  formatRuntimeFeedbackTag,
  formatRuntimeFeedbackType,
} from "../../../utils/runtimeFeedbackLabels";
import type { CardSize } from "../shared";
import { useQueryWorkbenchFeedback } from "./QueryWorkbenchFeedbackContext";
import { useQueryWorkbenchExport } from "../QueryWorkbenchExportContext";

const { TextArea } = Input;

interface QueryWorkbenchFeedbackSectionProps {
  cardSize: CardSize;
  activeSession: QuerySession;
  submitting: boolean;
}

export function QueryWorkbenchFeedbackSection({
  cardSize,
  activeSession,
  submitting,
}: QueryWorkbenchFeedbackSectionProps) {
  const {
    feedbackEntries,
    feedbackHelpfulCount,
    visualizationPreferenceCount,
    feedbackAverageRating,
    feedbackType,
    setFeedbackType: onFeedbackTypeChange,
    feedbackHelpful,
    setFeedbackHelpful: onFeedbackHelpfulChange,
    feedbackRating,
    setFeedbackRating: onFeedbackRatingChange,
    feedbackComment,
    setFeedbackComment: onFeedbackCommentChange,
    feedbackTags,
    setFeedbackTags: onFeedbackTagsChange,
    feedbackSubmitting,
    handleSubmitFeedback: onSubmitFeedback,
  } = useQueryWorkbenchFeedback();
  const { handleExportReport: onExportReport, handleExportPdfReport: onExportPdfReport } =
    useQueryWorkbenchExport();
  const insightReport = activeSession.insight_report;
  const showStructuredReport = activeSession.status === "completed" && Boolean(insightReport);
  const showFeedbackCollection = activeSession.status === "completed" || activeSession.status === "failed";

  return (
    <>
      {showStructuredReport ? (
        <Card
          size={cardSize}
          title="结构化洞察报告"
          extra={
            <Space wrap>
              <span>仅输出 A/B 级正式结论</span>
              <Button onClick={onExportReport} loading={submitting}>
                导出 HTML 报告
              </Button>
              <Button onClick={onExportPdfReport} loading={submitting}>
                导出 PDF 报告
              </Button>
            </Space>
          }
        >
          <Space direction="vertical" style={{ width: "100%" }}>
            <Alert type="success" showIcon message={insightReport?.summary ?? ""} />
            {[
              ["现状", insightReport?.current_state ?? []],
              ["对比", insightReport?.comparison ?? []],
              ["异常", insightReport?.anomalies ?? []],
              ["原因", insightReport?.reasons ?? []],
              ["建议", insightReport?.suggestions ?? []],
            ].map(([title, items]) => (
              <Card key={String(title)} size={cardSize} type="inner" title={title as string}>
                {(items as Array<{ statement: string; level: string; evidence_refs: string[] }>).length === 0 ? (
                  <PanelState
                    compact
                    embedded
                    eyebrow="结构化洞察"
                    title="暂无内容"
                    description="当前板块还没有可输出的正式结论。"
                    tone="neutral"
                  />
                ) : (
                  <List
                    dataSource={items as Array<{ statement: string; level: string; evidence_refs: string[] }>}
                    renderItem={(item) => (
                      <List.Item>
                        <Space direction="vertical" style={{ width: "100%" }}>
                          <Space>
                            <Tag color={item.level === "A" ? "green" : item.level === "B" ? "blue" : "gold"}>{item.level}</Tag>
                            <Typography.Text>{item.statement}</Typography.Text>
                          </Space>
                          <Typography.Text type="secondary">证据引用：{item.evidence_refs.join(", ")}</Typography.Text>
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
              </Card>
            ))}
          </Space>
        </Card>
      ) : null}

      {showFeedbackCollection ? (
        <Card
          size={cardSize}
          title="使用反馈采集"
          extra={<Tag color="blue">{feedbackEntries.length} 条</Tag>}
          className="workbench-feedback-card"
        >
          <Space direction="vertical" style={{ width: "100%" }} size={16}>
            <div className="feedback-ops-grid">
              <div className="canvas-overview-tile">
                <span>反馈总数</span>
                <strong>{feedbackEntries.length}</strong>
              </div>
              <div className="canvas-overview-tile">
                <span>有效反馈</span>
                <strong>{feedbackEntries.length > 0 ? `${Math.round((feedbackHelpfulCount / feedbackEntries.length) * 100)}%` : "待积累"}</strong>
              </div>
              <div className="canvas-overview-tile">
                <span>图表偏好</span>
                <strong>{visualizationPreferenceCount}</strong>
              </div>
              <div className="canvas-overview-tile">
                <span>平均评分</span>
                <strong>{feedbackAverageRating !== undefined ? feedbackAverageRating.toFixed(1) : "待评分"}</strong>
              </div>
            </div>
            <Space wrap>
              <Select
                value={feedbackType}
                style={{ width: 180 }}
                onChange={onFeedbackTypeChange}
                options={[
                  { label: "结果质量", value: "result_quality" },
                  { label: "工作流体验", value: "workflow" },
                  { label: "页面交互", value: "ui_experience" },
                  { label: "图表偏好", value: "visualization_preference" },
                ]}
              />
              <Select
                value={feedbackHelpful ? "helpful" : "not_helpful"}
                style={{ width: 150 }}
                onChange={(value) => onFeedbackHelpfulChange(value === "helpful")}
                options={[
                  { label: "有帮助", value: "helpful" },
                  { label: "没帮助", value: "not_helpful" },
                ]}
              />
              <Select
                value={feedbackRating}
                style={{ width: 120 }}
                onChange={(value) => onFeedbackRatingChange(value)}
                options={[1, 2, 3, 4, 5].map((item) => ({ label: `${item} 分`, value: item }))}
              />
              <Select
                mode="multiple"
                value={feedbackTags}
                style={{ minWidth: 260 }}
                placeholder="选择反馈标签"
                onChange={onFeedbackTagsChange}
                options={[
                  { label: "指标口径不准", value: "metric_mismatch" },
                  { label: "维度选择不准", value: "dimension_mismatch" },
                  { label: "SQL 可疑", value: "sql_issue" },
                  { label: "洞察证据不足", value: "weak_evidence" },
                  { label: "图表偏好", value: "chart_preference" },
                  { label: "修复有帮助", value: "repair_helpful" },
                  { label: "响应偏慢", value: "latency" },
                  { label: "需要追问", value: "needs_followup" },
                ]}
              />
            </Space>
            <TextArea
              rows={3}
              value={feedbackComment}
              onChange={(event) => onFeedbackCommentChange(event.target.value)}
              placeholder="可填写哪里不准确、哪一步不顺手、希望系统如何改进。"
            />
            <Button type="primary" onClick={onSubmitFeedback} loading={feedbackSubmitting}>
              提交反馈
            </Button>
            {feedbackEntries.length > 0 ? (
              <List
                size="small"
                dataSource={feedbackEntries}
                renderItem={(item) => (
                  <List.Item>
                    <Space direction="vertical" style={{ width: "100%" }} size={4}>
                      <Space wrap>
                        <Tag color={item.helpful ? "green" : "red"}>{item.helpful ? "有帮助" : "没帮助"}</Tag>
                        <Tag>{formatRuntimeFeedbackType(item.feedback_type)}</Tag>
                        {item.rating ? <Tag>{item.rating} 分</Tag> : null}
                        <Tag>{formatRuntimeFeedbackActorRole(item.actor_role)}</Tag>
                        {(item.tags ?? []).map((tag) => (
                          <Tag key={tag} color="geekblue">
                            {formatRuntimeFeedbackTag(tag)}
                          </Tag>
                        ))}
                      </Space>
                      {item.comment ? <Typography.Text>{item.comment}</Typography.Text> : null}
                      <Typography.Text type="secondary">
                        {item.created_at} ·{" "}
                        {formatRuntimeFeedbackProvider(item.trace?.runtime_backend)}
                      </Typography.Text>
                    </Space>
                  </List.Item>
                )}
              />
            ) : (
              <PanelState
                compact
                embedded
                eyebrow="运行反馈"
                title="还没有反馈"
                description="完成查询后可以在这里记录结果质量、流程体验和图表偏好。"
                tone="warning"
              />
            )}
          </Space>
        </Card>
      ) : null}
    </>
  );
}
