import { Button, Card, Space } from "antd";
import type { RuntimeFeedbackDashboard, RuntimeFeedbackTrainingPack, UserRole } from "../../types/api";
import { WorkspaceExportActions } from "../../components/WorkspaceExportActions";
import {
  downloadRuntimeFeedbackArchiveZip,
  downloadRuntimeFeedbackArchiveManifestJson,
  downloadRuntimeFeedbackBriefingMarkdown,
  downloadRuntimeFeedbackHandoffJson,
  downloadRuntimeFeedbackHandoffMarkdown,
  downloadRuntimeFeedbackShareMarkdown,
} from "../../services/api";
import { createExportActions } from "../../utils/createExportActions";
import { formatRuntimeFeedbackProvider, formatRuntimeFeedbackType } from "../../utils/runtimeFeedbackLabels";

interface RuntimeFeedbackOverviewProps {
  dashboard: RuntimeFeedbackDashboard;
  trainingPack: RuntimeFeedbackTrainingPack;
  actorRole: UserRole;
  onNavigate?: (tabKey: string) => void;
  refreshing: boolean;
  onRefresh: () => void;
  setActiveSection: (section: "overview" | "training" | "distributions") => void;
}

function readPositiveNumber(value: unknown): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
}

function readNumber(value: unknown): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function readRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function readStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

export function RuntimeFeedbackOverview({
  dashboard,
  trainingPack,
  actorRole,
  onNavigate,
  refreshing,
  onRefresh,
  setActiveSection,
}: RuntimeFeedbackOverviewProps) {
  const summary = dashboard.summary;
  const trainingSummary = trainingPack.summary;
  const topFeedbackType = Object.entries(dashboard.distributions?.feedback_type_distribution ?? {}).sort(
    (a, b) => b[1] - a[1],
  )[0];
  const topProvider = Object.entries(dashboard.distributions?.provider_distribution ?? {}).sort(
    (a, b) => b[1] - a[1],
  )[0];
  const newestComment = dashboard.recent_comments?.[0];
  const recordCount = Number(summary?.record_count ?? 0);
  const resultQualityFeedbackCount = Number(summary?.result_quality_feedback_record_count ?? 0);
  const resultQualityNeedsReviewCount = Number(summary?.result_quality_needs_review_record_count ?? 0);
  const resultQualityReviewActionCount = Number(summary?.result_quality_review_action_record_count ?? 0);
  const collectionWorkbookSummary = readRecord(dashboard.collection_workbook_summary);
  const collectionWorkbookPlan = readRecord(collectionWorkbookSummary.collection_plan);
  const collectionQueuedCandidateCount =
    readNumber(collectionWorkbookPlan.queued_session_candidate_count) ||
    readNumber(collectionWorkbookSummary.candidate_count);
  const collectionModelBackedQueuedCandidateCount = readNumber(
    collectionWorkbookPlan.model_backed_queued_session_candidate_count,
  );
  const collectionNonModelBackedQueuedCandidateCount = readNumber(
    collectionWorkbookPlan.non_model_backed_queued_session_candidate_count,
  );
  const collectionRequiresModelBackedSessions = collectionWorkbookPlan.requires_model_backed_sessions === true;
  const collectionRemainingModelBackedRecordCount = readNumber(
    collectionWorkbookPlan.remaining_model_backed_record_count,
  );
  const collectionMinimumNewModelBackedSessionCount = readNumber(
    collectionWorkbookPlan.minimum_new_model_backed_session_count,
  );
  const hasModelBackedCollectionGap =
    collectionRequiresModelBackedSessions ||
    collectionRemainingModelBackedRecordCount > 0 ||
    collectionMinimumNewModelBackedSessionCount > 0;
  const collectionPlannedFeedbackCount = readNumber(collectionWorkbookSummary.planned_feedback_record_count);
  const collectionPlannedPreferenceCount = readNumber(collectionWorkbookSummary.planned_preference_label_count);
  const collectionPlannedRevisionCount = readNumber(collectionWorkbookSummary.planned_revision_label_count);
  const collectionModelBackedNewSessionTaskCount = readNumber(
    collectionWorkbookSummary.model_backed_new_session_task_count,
  );
  const showCollectionWorkbook =
    collectionQueuedCandidateCount > 0 ||
    collectionPlannedFeedbackCount > 0 ||
    collectionPlannedPreferenceCount > 0 ||
    collectionPlannedRevisionCount > 0 ||
    collectionModelBackedNewSessionTaskCount > 0 ||
    hasModelBackedCollectionGap;
  const trustedTraceFailureSamples = readStringList(dashboard.trusted_observability_trace_failure_samples);
  const trustedTraceFailureSampleCount = Math.max(
    readPositiveNumber(summary?.trusted_observability_trace_failure_record_count),
    trustedTraceFailureSamples.length,
  );
  const trustedObservabilityObservedValue = summary?.trusted_observability_observed_record_count;
  const trustedObservabilityMissingValue = summary?.trusted_observability_missing_record_count;
  const hasTrustedObservability =
    trustedObservabilityObservedValue !== undefined && trustedObservabilityObservedValue !== null;
  const trustedObservabilityObservedCount = Number(trustedObservabilityObservedValue ?? 0);
  const trustedObservabilityMissingCount = hasTrustedObservability
    ? Math.max(
        Number(trustedObservabilityMissingValue ?? recordCount - trustedObservabilityObservedCount),
        0,
      )
    : 0;

  const reportExportActions = createExportActions([
    {
      key: "archive",
      label: "导出完整归档 ZIP",
      download: downloadRuntimeFeedbackArchiveZip,
      filename: "runtime-feedback-latest.zip",
      successLabel: "运行反馈归档",
      primary: true,
    },
    {
      key: "share",
      label: "导出分享摘要 MD",
      download: downloadRuntimeFeedbackShareMarkdown,
      filename: "runtime-feedback-share-latest.md",
      successLabel: "运行反馈分享摘要",
    },
    {
      key: "manifest",
      label: "导出归档清单 JSON",
      download: downloadRuntimeFeedbackArchiveManifestJson,
      filename: "runtime-feedback-archive-manifest-latest.json",
      successLabel: "运行反馈归档清单",
    },
    {
      key: "briefing",
      label: "导出反馈简报 MD",
      download: downloadRuntimeFeedbackBriefingMarkdown,
      filename: "runtime-feedback-briefing-latest.md",
      successLabel: "运行反馈简报",
    },
    {
      key: "handoff-md",
      label: "导出反馈交接单 MD",
      download: downloadRuntimeFeedbackHandoffMarkdown,
      filename: "runtime-feedback-handoff-latest.md",
      successLabel: "运行反馈交接单 MD",
    },
    {
      key: "handoff-json",
      label: "导出反馈交接 JSON",
      download: downloadRuntimeFeedbackHandoffJson,
      filename: "runtime-feedback-handoff-latest.json",
      successLabel: "运行反馈交接 JSON",
    },
  ]);

  const feedbackPriorityAction =
    recordCount === 0
      ? {
          title: "先通过查询工作台提交第一批真实反馈",
          description: "当前还没有任何运行反馈记录，继续跑真实会话并留下正/负/修订反馈是第一优先级。",
          label: "去查询工作台",
          onAction: () => onNavigate?.("workbench"),
        }
      : trustedObservabilityMissingCount > 0
        ? {
            title: "先补齐运行反馈可信观测证据",
            description: `仍有 ${trustedObservabilityMissingCount} 条反馈缺少轨迹事件、语义或安全证据，进入训练前需要先查看缺口分布并补齐。`,
            label: "看证据分布",
            onAction: () => setActiveSection("distributions"),
          }
        : trustedTraceFailureSampleCount > 0
          ? {
              title: "先复核可信观测失败轨迹",
              description: `当前有 ${trustedTraceFailureSampleCount} 条运行反馈带有失败或阻断轨迹样本，进入训练前需要先复核失败阶段和原因。`,
              label: "看证据分布",
              onAction: () => setActiveSection("distributions"),
            }
        : resultQualityNeedsReviewCount > 0
          ? {
              title: "先处理结果质量复核信号",
              description: "结果质量告警已经进入反馈飞轮，应先查看告警分布和复核行动，再推进偏好学习。",
              label: "看告警分布",
              onAction: () => setActiveSection("distributions"),
            }
          : hasModelBackedCollectionGap
            ? {
                title: "先采集模型驱动查询反馈",
                description: `当前仍缺 ${collectionRemainingModelBackedRecordCount} 条模型驱动反馈，且至少要新增 ${collectionMinimumNewModelBackedSessionCount} 个模型驱动会话；规则引擎队列不能替代这部分证据。`,
                label: "去查询工作台",
                onAction: () => onNavigate?.("workbench"),
              }
          : !(trainingSummary?.ready_for_preference_tuning as boolean)
            ? {
              title: "继续积累偏好样本与修订样本",
                description: "当前反馈量还不足以启动偏好学习，应继续收集有帮助/没帮助的混合反馈。",
                label: "看分布分析",
                onAction: () => setActiveSection("distributions"),
              }
            : {
                title: "训练资产已达到当前准入门槛",
                description: `已形成 ${String(Number(trainingSummary?.preference_record_count ?? 0) + Number(trainingSummary?.revision_record_count ?? 0))} 条偏好与修订样本，可在训练资产和治理审核中继续复核。`,
                label: undefined,
                onAction: undefined,
              };

  return (
    <div className="ops-section-grid">
      <Card title="反馈决策信号" className="ops-section-card">
        <div className="runtime-kpi-grid">
          <article>
            <span>反馈总量</span>
            <strong>{String(recordCount)}</strong>
            <small>本轮有效运行反馈</small>
          </article>
          <article>
            <span>训练样本</span>
            <strong>
              {String(Number(trainingSummary?.preference_record_count ?? 0) + Number(trainingSummary?.revision_record_count ?? 0))}
            </strong>
            <small>{`偏好 ${String(trainingSummary?.preference_record_count ?? 0)} / 修订 ${String(trainingSummary?.revision_record_count ?? 0)}`}</small>
          </article>
          <article>
            <span>待复核结果</span>
            <strong>{String(resultQualityNeedsReviewCount)}</strong>
            <small>{resultQualityNeedsReviewCount > 0 ? "需要优先处理" : "当前无积压"}</small>
          </article>
          <article>
            <span>可信证据覆盖</span>
            <strong>{hasTrustedObservability ? `${trustedObservabilityObservedCount}/${recordCount}` : "未统计"}</strong>
            <small>{trustedObservabilityMissingCount > 0 ? `${trustedObservabilityMissingCount} 条缺口` : "证据完整"}</small>
          </article>
        </div>

        <details className="runtime-feedback-details">
          <summary>查看完整运行信号</summary>
          <div className="panel-quick-grid">
          <div className="panel-quick-card">
            <span>主要反馈类型</span>
            <strong>{topFeedbackType ? formatRuntimeFeedbackType(topFeedbackType[0]) : "暂无"}</strong>
          </div>
          <div className="panel-quick-card">
            <span>主要路由</span>
            <strong>{topProvider ? formatRuntimeFeedbackProvider(topProvider[0]) : "暂无"}</strong>
          </div>
          <div className="panel-quick-card">
            <span>最新评论</span>
            <strong>{newestComment?.helpful ? "正向接受" : newestComment ? "需要修订" : "暂无评论"}</strong>
          </div>
          <div className="panel-quick-card">
            <span>可视化偏好</span>
            <strong>{String(summary?.visualization_override_record_count ?? 0)} 条</strong>
          </div>
          <div className="panel-quick-card">
            <span>结果质量反馈</span>
            <strong>{String(resultQualityFeedbackCount)} 条</strong>
          </div>
          <div className="panel-quick-card">
            <span>复核行动</span>
            <strong>{String(resultQualityReviewActionCount)} 条</strong>
          </div>
          {showCollectionWorkbook ? (
            <>
              <div className="panel-quick-card">
                <span>采集队列</span>
                <strong>{String(collectionQueuedCandidateCount)} 个</strong>
              </div>
              <div className="panel-quick-card">
                <span>模型驱动排队</span>
                <strong>{String(collectionModelBackedQueuedCandidateCount)} 个</strong>
              </div>
              <div className="panel-quick-card">
                <span>非模型驱动排队</span>
                <strong>{String(collectionNonModelBackedQueuedCandidateCount)} 个</strong>
              </div>
              {hasModelBackedCollectionGap ? (
                <>
                  <div className="panel-quick-card">
                    <span>模型反馈缺口</span>
                    <strong>{String(collectionRemainingModelBackedRecordCount)} 条</strong>
                  </div>
                  <div className="panel-quick-card">
                    <span>新增模型会话</span>
                    <strong>{String(collectionMinimumNewModelBackedSessionCount)} 个</strong>
                  </div>
                  <div className="panel-quick-card">
                    <span>模型任务排程</span>
                    <strong>{String(collectionModelBackedNewSessionTaskCount)} 个</strong>
                  </div>
                </>
              ) : null}
              <div className="panel-quick-card">
                <span>反馈排程</span>
                <strong>{String(collectionPlannedFeedbackCount)} 条</strong>
              </div>
              <div className="panel-quick-card">
                <span>偏好标签排程</span>
                <strong>{String(collectionPlannedPreferenceCount)} 条</strong>
              </div>
              <div className="panel-quick-card">
                <span>修订反馈排程</span>
                <strong>{String(collectionPlannedRevisionCount)} 条</strong>
              </div>
            </>
          ) : null}
          {hasTrustedObservability ? (
            <>
              <div className="panel-quick-card">
                <span>可信观测缺口</span>
                <strong>{String(trustedObservabilityMissingCount)} 条</strong>
              </div>
              <div className="panel-quick-card">
                <span>失败轨迹样本</span>
                <strong>{String(trustedTraceFailureSampleCount)} 条</strong>
              </div>
            </>
          ) : null}
          </div>
        </details>
      </Card>

      <Card title="反馈处理" className="ops-section-card">
        <div className="runtime-feedback-action-summary">
          <strong>{feedbackPriorityAction.title}</strong>
          <p>{feedbackPriorityAction.description}</p>
        </div>
        <Space wrap className="runtime-feedback-action-buttons">
          {feedbackPriorityAction.onAction && feedbackPriorityAction.label ? (
            <Button type="primary" onClick={feedbackPriorityAction.onAction}>
              {feedbackPriorityAction.label}
            </Button>
          ) : null}
          {actorRole === "admin" ? (
            <Button onClick={onRefresh} loading={refreshing}>
              刷新反馈资产
            </Button>
          ) : null}
        </Space>
      </Card>

      <Card title="反馈资产导出" className="ops-section-card">
        <WorkspaceExportActions actions={reportExportActions} />
      </Card>
    </div>
  );
}
