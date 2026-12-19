import { useMemo } from "react";

import type { Datasource, QuerySession, QuerySessionBriefing, QuerySessionFeedback } from "../../types/api";
import type {
  ApprovalChecklistItem,
  ApprovalDiagnosticMetrics,
  ChartSelectionFilter,
  QuickFollowFocusItem,
  SessionDiagnosticMetrics,
  SessionTimingMetrics,
} from "./shared";
import {
  deriveApprovalChecklistItems,
  deriveApprovalDiagnosticMetrics,
  deriveCurrentInsightText,
  deriveCurrentSqlText,
  deriveLatestRepairSummary,
  deriveQuickFollowFocus,
  deriveRepairHotspotSummary,
  deriveSessionDiagnosticMetrics,
  deriveSessionTimingMetrics,
  deriveTopInsightStatement,
} from "./shared";

interface UseQueryWorkbenchAnalysisStateParams {
  activeSession?: QuerySession;
  datasources: Datasource[];
  feedbackEntries: QuerySessionFeedback[];
  sessionBriefing: QuerySessionBriefing | null;
  chartFilters: ChartSelectionFilter[];
}

interface UseQueryWorkbenchAnalysisStateResult {
  hasSqlDraft: boolean;
  hasExecutionDatasets: boolean;
  activeSessionDatasourceName?: string;
  activeSessionDatasetCount: number;
  activeSessionChartCount: number;
  chartFilterLabel: string;
  quickFollowFocus: QuickFollowFocusItem[];
  feedbackHelpfulCount: number;
  feedbackAverageRating?: number;
  visualizationPreferenceCount: number;
  sessionTimingMetrics: SessionTimingMetrics;
  sessionDiagnosticMetrics: SessionDiagnosticMetrics;
  approvalDiagnosticMetrics: ApprovalDiagnosticMetrics;
  topChartRecommendation: string;
  topInsightStatement: string;
  currentSqlText: string;
  currentInsightText: string;
  repairHotspotSummary: string;
  latestRepairSummary: string;
  activeSessionBlockedAction: string;
  approvalChecklistItems: ApprovalChecklistItem[];
}

export function useQueryWorkbenchAnalysisState({
  activeSession,
  datasources,
  feedbackEntries,
  sessionBriefing,
  chartFilters,
}: UseQueryWorkbenchAnalysisStateParams): UseQueryWorkbenchAnalysisStateResult {
  const safeChartFilters = chartFilters;
  const safeFeedbackEntries = feedbackEntries;

  const steps = useMemo(() => activeSession?.sql_draft?.steps ?? [], [activeSession?.sql_draft?.steps]);
  const repairAttempts = useMemo(
    () => activeSession?.repair_attempts ?? [],
    [activeSession?.repair_attempts]
  );
  const activeSessionDatasetCount = activeSession?.execution_result?.datasets?.length ?? 0;
  const activeSessionChartCount = (activeSession?.chart_specs ?? []).length;
  const hasSqlDraft = steps.length > 0;
  const hasExecutionDatasets = activeSessionDatasetCount > 0;
  const topChart = activeSession?.chart_specs?.[0];
  const topDataset = activeSession?.execution_result?.datasets?.[0];

  // ---------- 纯计算（委托给 derived 模块） ----------

  const chartFilterLabel = useMemo(
    () => safeChartFilters.map((item) => `${item.dimension}=${item.value}`).join(" / "),
    [safeChartFilters]
  );

  const quickFollowFocus = useMemo(() => deriveQuickFollowFocus(topDataset), [topDataset]);

  const activeSessionDatasourceName = useMemo(
    () => {
      if (!activeSession?.datasource_id) {
        return undefined;
      }
      return datasources.find((d) => d.id === activeSession.datasource_id)?.name ?? "已归档数据源";
    },
    [activeSession?.datasource_id, datasources]
  );

  const feedbackHelpfulCount = useMemo(
    () => safeFeedbackEntries.filter((item) => item.helpful).length,
    [safeFeedbackEntries]
  );
  const feedbackAverageRating = useMemo(() => {
    const ratings = safeFeedbackEntries.map((item) => item.rating).filter((item): item is number => typeof item === "number");
    return ratings.length === 0 ? undefined : ratings.reduce((sum, item) => sum + item, 0) / ratings.length;
  }, [safeFeedbackEntries]);
  const visualizationPreferenceCount = useMemo(
    () => safeFeedbackEntries.filter((item) => item.feedback_type === "visualization_preference").length,
    [safeFeedbackEntries]
  );

  const sessionTimingMetrics = useMemo(
    () => deriveSessionTimingMetrics(sessionBriefing?.metrics, activeSession?.execution_result?.elapsed_ms),
    [activeSession?.execution_result?.elapsed_ms, sessionBriefing?.metrics]
  );

  const sessionDiagnosticMetrics = useMemo(
    () => deriveSessionDiagnosticMetrics(
      sessionBriefing?.metrics,
      repairAttempts.length,
    ),
    [repairAttempts.length, sessionBriefing?.metrics]
  );

  const approvalDiagnosticMetrics = useMemo(
    () => deriveApprovalDiagnosticMetrics(sessionBriefing?.metrics, steps),
    [sessionBriefing?.metrics, steps]
  );

  const topChartRecommendation = useMemo(() => {
    const selected = topChart?.recommendation?.selected as Record<string, unknown> | undefined;
    if (selected && typeof selected === "object" && typeof selected.chart_type === "string") {
      return String(selected.chart_type);
    }
    return topChart?.chart_type ?? "等待图表推荐";
  }, [topChart]);

  const topInsightStatement = useMemo(
    () => deriveTopInsightStatement(activeSession?.insight_report),
    [activeSession?.insight_report]
  );
  const currentSqlText = useMemo(() => deriveCurrentSqlText(steps), [steps]);
  const currentInsightText = useMemo(
    () => deriveCurrentInsightText(activeSession?.insight_report),
    [activeSession?.insight_report]
  );

  const repairHotspotSummary = useMemo(
    () => deriveRepairHotspotSummary(sessionDiagnosticMetrics.repairCategoryCounts),
    [sessionDiagnosticMetrics.repairCategoryCounts]
  );
  const latestRepairSummary = useMemo(
    () => deriveLatestRepairSummary(sessionDiagnosticMetrics.latestRepairCategories),
    [sessionDiagnosticMetrics.latestRepairCategories]
  );

  // ---------- 状态描述 ----------

  const activeSessionBlockedAction = useMemo(() => {
    if (!activeSession) return "发起查询后，这里会出现会话状态、模型链路和执行结果。";
    if (activeSession.status === "clarify_pending") return "先完成关键澄清，再继续生成 SQL 草案。";
    if (activeSession.status === "approval_pending") return "当前处于待审批阶段，确认风险后再执行。";
    if (activeSession.status === "failed") return "当前执行失败，可查看错误说明并恢复重试。";
    if (activeSession.status === "completed") return "当前会话已完成，可继续追问、切图、导出和提交反馈。";
    return "当前会话正在处理中。";
  }, [activeSession]);

  const approvalChecklistItems = useMemo(
    () => deriveApprovalChecklistItems(activeSession, sessionBriefing, sessionDiagnosticMetrics, approvalDiagnosticMetrics),
    [activeSession, approvalDiagnosticMetrics, sessionBriefing, sessionDiagnosticMetrics]
  );

  return {
    hasSqlDraft,
    hasExecutionDatasets,
    activeSessionDatasourceName,
    activeSessionDatasetCount,
    activeSessionChartCount,
    chartFilterLabel,
    quickFollowFocus,
    feedbackHelpfulCount,
    feedbackAverageRating,
    visualizationPreferenceCount,
    sessionTimingMetrics,
    sessionDiagnosticMetrics,
    approvalDiagnosticMetrics,
    topChartRecommendation,
    topInsightStatement,
    currentSqlText,
    currentInsightText,
    repairHotspotSummary,
    latestRepairSummary,
    activeSessionBlockedAction,
    approvalChecklistItems,
  };
}
