import { startTransition, type Dispatch, type SetStateAction } from "react";
import { message } from "antd";

import { copyCommand } from "../../utils/clipboard";
import {
  approveSession,
  clarifySession,
  createFollowUpSession,
  createSession,
  createSessionApprovalTask,
  resumeSession,
  submitSessionFeedback,
} from "../../services/api";
import type { QuerySession, QuerySessionBriefing, QuerySessionFeedback } from "../../types/api";
import { waitForBackgroundTaskCompletion } from "../../utils/backgroundTasks";
import {
  exportArchiveZip,
  exportBriefingMarkdown,
  exportEvidencePack,
  exportHandoffMarkdown,
  exportReportHtml,
  exportReportPdf,
  exportShareMarkdown,
} from "../../utils/queryExportHelpers";
import {
  extractResultQualitySummary,
  formatResultQualityWarning,
  buildTrustedEvidenceTypeDistribution,
  buildTrustedMissingEvidenceDistribution,
  buildTrustedSemanticEvidenceCounts,
  buildTrustedTraceFailureSamples,
  readTraceString,
  type ChartSelectionFilter,
} from "./shared";
import { useQueryWorkbenchStore } from "../../stores/queryWorkbenchStore";

interface UseQueryWorkbenchSessionActionsParams {
  activeSession?: QuerySession;
  sessionBriefing?: QuerySessionBriefing | null;
  datasourceId?: string;
  clarificationAnswers: Record<string, string>;
  chartFilters: ChartSelectionFilter[];
  chartOverrides: Record<string, string>;
  feedbackType: string;
  feedbackHelpful: boolean;
  feedbackRating: number;
  feedbackComment: string;
  feedbackTags: string[];
  onReload: () => Promise<void>;
  setActiveSessionId: ((value: string | undefined) => void) | Dispatch<SetStateAction<string | undefined>>;
  setClarificationAnswers: ((value: Record<string, string>) => void) | Dispatch<SetStateAction<Record<string, string>>>;
  setFeedbackEntries:
    | ((value: QuerySessionFeedback[] | ((prev: QuerySessionFeedback[]) => QuerySessionFeedback[])) => void)
    | Dispatch<SetStateAction<QuerySessionFeedback[]>>;
  setFeedbackComment: ((value: string) => void) | Dispatch<SetStateAction<string>>;
  setFeedbackTags: ((value: string[]) => void) | Dispatch<SetStateAction<string[]>>;
  setSubmitting: ((value: boolean) => void) | Dispatch<SetStateAction<boolean>>;
  setFeedbackSubmitting: ((value: boolean) => void) | Dispatch<SetStateAction<boolean>>;
}

export function useQueryWorkbenchSessionActions({
  activeSession,
  sessionBriefing,
  datasourceId,
  clarificationAnswers,
  chartFilters,
  chartOverrides,
  feedbackType,
  feedbackHelpful,
  feedbackRating,
  feedbackComment,
  feedbackTags,
  onReload,
  setActiveSessionId,
  setClarificationAnswers,
  setFeedbackEntries,
  setFeedbackComment,
  setFeedbackTags,
  setSubmitting,
  setFeedbackSubmitting,
}: UseQueryWorkbenchSessionActionsParams) {
  async function handleCreateSession() {
    if (!datasourceId) {
      message.warning("请先选择数据源");
      return;
    }
    setSubmitting(true);
    try {
      const { question } = useQueryWorkbenchStore.getState();
      const session = await createSession({ datasource_id: datasourceId, question });
      const { autoApprove } = useQueryWorkbenchStore.getState();
      startTransition(() => setActiveSessionId(session.id));
      await onReload();
      if (autoApprove && session.status === "approval_pending") {
        message.loading({ content: "自动执行模式：正在批准并执行...", key: "auto-approve", duration: 0 });
        const response = await createSessionApprovalTask(session.id, true, session.version);
        startTransition(() => setActiveSessionId(response.session.id));
        await onReload();
        await waitForBackgroundTaskCompletion(response.task.id, {
          failureMessage: "自动执行任务失败。",
          timeoutMessage: "自动执行跟踪超时。",
        });
        await onReload();
        message.success({ content: "自动执行完成", key: "auto-approve" });
      } else {
        message.success(session.status === "approval_pending" ? "查询草案已生成，请审查后批准" : "查询会话已创建");
      }
    } catch (error) {
      message.destroy("auto-approve");
      message.error(error instanceof Error ? error.message : "查询创建失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleClarify() {
    if (!activeSession) {
      return;
    }
    setSubmitting(true);
    try {
      const session = await clarifySession(activeSession.id, clarificationAnswers, activeSession.version);
      startTransition(() => setActiveSessionId(session.id));
      await onReload();
      setClarificationAnswers({});
      message.success("澄清已提交");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "提交澄清失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApprove(approved: boolean) {
    if (!activeSession) {
      return;
    }
    setSubmitting(true);
    try {
      if (approved) {
        const response = await createSessionApprovalTask(activeSession.id, true, activeSession.version);
        startTransition(() => setActiveSessionId(response.session.id));
        await onReload();
        message.loading({ content: "已提交后台执行任务，正在持续跟踪结果...", key: "query-approve-task", duration: 0 });
        await waitForBackgroundTaskCompletion(response.task.id, {
          failureMessage: "后台执行任务失败，可前往任务中心查看详情。",
          timeoutMessage: "后台执行跟踪超时，可前往任务中心继续观察状态。",
        });
        await onReload();
        message.success({ content: "后台执行任务已完成，可在任务中心继续复核执行链。", key: "query-approve-task" });
        return;
      }
      const session = await approveSession(activeSession.id, approved, activeSession.version);
      startTransition(() => setActiveSessionId(session.id));
      await onReload();
      if (!approved) {
        message.success("已驳回本次执行");
      }
    } catch (error) {
      message.destroy("query-approve-task");
      message.error(error instanceof Error ? error.message : "审批失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResume() {
    if (!activeSession) {
      return;
    }
    setSubmitting(true);
    try {
      const session = await resumeSession(activeSession.id);
      startTransition(() => setActiveSessionId(session.id));
      await onReload();
      message.success(session.status === "completed" ? "会话恢复并执行完成" : "会话状态已恢复");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "恢复会话失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleFollowUp(
    focusDimension?: string,
    focusValue?: string,
    targetDimension?: string,
    questionOverride?: string,
  ) {
    if (!activeSession) {
      return;
    }
    setSubmitting(true);
    try {
      const { followUpQuestion } = useQueryWorkbenchStore.getState();
      const session = await createFollowUpSession(activeSession.id, {
        question: questionOverride ?? followUpQuestion,
        focus_dimension: focusDimension,
        focus_value: focusValue,
        target_dimension: targetDimension,
        inherit_time_range: true,
      });
      startTransition(() => setActiveSessionId(session.id));
      await onReload();
      message.success("追问会话已创建");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "创建追问失败");
    } finally {
      setSubmitting(false);
    }
  }

  const handleExportReport = async () => exportReportHtml(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportPdfReport = async () => exportReportPdf(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportEvidencePack = async () =>
    exportEvidencePack(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportBriefingMarkdown = async () =>
    exportBriefingMarkdown(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportShareMarkdown = async () =>
    exportShareMarkdown(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportHandoffMarkdown = async () =>
    exportHandoffMarkdown(activeSession?.id, setSubmitting as (b: boolean) => void);
  const handleExportArchiveZip = async () => exportArchiveZip(activeSession?.id, setSubmitting as (b: boolean) => void);

  async function copyText(text: string, label: string) {
    if (!text.trim()) {
      message.warning(`${label} 还不可用`);
      return;
    }
    await copyCommand(text, label);
  }

  async function handleSubmitFeedback() {
    if (!activeSession) {
      return;
    }
    const visualizationOverrides = Object.entries(chartOverrides).map(([chartKey, chartType]) => ({
      chart_key: chartKey,
      chart_type: chartType,
    }));
    const resultQualitySummary = extractResultQualitySummary(activeSession.follow_up_context);
    const resultQualityReviewAction = sessionBriefing?.next_actions.find(
      (action) => action.key === "result_quality_review",
    );
    const resultQualityWarningCodes = resultQualitySummary?.warningCodes ?? [];
    const resultQualityWarningLabels = resultQualityWarningCodes.map((code) => formatResultQualityWarning(code));
    const trustedEvidenceTypeDistribution = buildTrustedEvidenceTypeDistribution(activeSession);
    const trustedMissingEvidenceDistribution = buildTrustedMissingEvidenceDistribution(activeSession);
    const trustedSemanticEvidenceCounts = buildTrustedSemanticEvidenceCounts(activeSession);
    const trustedTraceFailureSamples = buildTrustedTraceFailureSamples(activeSession);
    setFeedbackSubmitting(true);
    try {
      const feedback = await submitSessionFeedback(activeSession.id, {
        feedback_type: feedbackType,
        helpful: feedbackHelpful,
        rating: feedbackRating,
        comment: feedbackComment.trim() || undefined,
        tags: Array.from(
          new Set([
            feedbackType,
            activeSession.status,
            readTraceString(activeSession.understanding_trace, "provider") ?? "unknown_provider",
            ...feedbackTags,
            ...(visualizationOverrides.length > 0 ? ["visual_override"] : []),
          ]),
        ),
        ui_context: {
          page: "query_workbench",
          session_status: activeSession.status,
          datasource_id: activeSession.datasource_id,
          chart_filter_count: chartFilters.length,
          visualization_override_count: visualizationOverrides.length,
          visualization_overrides: visualizationOverrides,
          result_quality_observed: Boolean(resultQualitySummary),
          result_quality_needs_review: resultQualitySummary?.needsReview ?? false,
          result_quality_warning_codes: resultQualityWarningCodes,
          result_quality_warning_labels: resultQualityWarningLabels,
          trusted_observability_evidence_type_distribution: trustedEvidenceTypeDistribution,
          trusted_observability_missing_evidence_distribution: trustedMissingEvidenceDistribution,
          trusted_observability_semantic_evidence_counts: trustedSemanticEvidenceCounts,
          trusted_observability_trace_failure_samples: trustedTraceFailureSamples,
          ...(resultQualityReviewAction ? { result_quality_review_action: resultQualityReviewAction } : {}),
        },
      });
      startTransition(() => {
        setFeedbackEntries((current) => [feedback, ...current]);
      });
      setFeedbackComment("");
      setFeedbackTags([]);
      message.success("反馈已记录，后续可进入训练与治理链路");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "提交反馈失败");
    } finally {
      setFeedbackSubmitting(false);
    }
  }

  return {
    copyText,
    handleApprove,
    handleClarify,
    handleCreateSession,
    handleExportArchiveZip,
    handleExportBriefingMarkdown,
    handleExportEvidencePack,
    handleExportHandoffMarkdown,
    handleExportPdfReport,
    handleExportReport,
    handleExportShareMarkdown,
    handleFollowUp,
    handleResume,
    handleSubmitFeedback,
  };
}
