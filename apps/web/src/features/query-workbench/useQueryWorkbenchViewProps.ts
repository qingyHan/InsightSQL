import { useCallback, useMemo } from "react";

import type {
  QueryEvent,
  QuerySession,
  QuerySessionBriefing,
  QuerySessionFeedback,
} from "../../types/api";
import {
  approvalAttentionTagColor,
  formatElapsedMetric,
  formatRepairCategory,
  formatTargetStatus,
  targetTagColor,
} from "./shared";
import { summarizeLiveEvent } from "./shared";
import type {
  ApprovalChecklistItem,
  CardSize,
  ChartSelectionFilter,
  HistoryAdvancedFilterSummaryItem,
  HistoryFocusSummary,
  QuickFollowFocusItem,
  SessionDiagnosticMetrics,
  SessionDiagnosticsSummary,
  SessionTimingMetrics,
  WorkspaceView,
} from "./shared";
import type { QueryWorkbenchTraceAlert } from "./shared";

interface QueryWorkbenchViewPropsInput {
  cardSize: CardSize;
  activeSession?: QuerySession;
  canRunQueries: boolean;
  workspaceView: WorkspaceView;
  setWorkspaceView: (value: WorkspaceView) => void;
  activeSessionBlockedAction: string;
  activeSessionDatasourceName?: string;
  activeSessionDatasetCount: number;
  hasSqlDraft: boolean;
  hasExecutionDatasets: boolean;
  feedbackEntries: QuerySessionFeedback[];
  sessionTimingMetrics: SessionTimingMetrics;
  sessionChain: QuerySession[];
  setActiveSessionId: (value: string | undefined) => void;
  understandingTraceAlert?: QueryWorkbenchTraceAlert;
  clarificationAnswers: Record<string, string>;
  setClarificationAnswers: (value: Record<string, string>) => void;
  handleClarify: () => Promise<void>;
  handleApprove: (approved: boolean) => Promise<void>;
  submitting: boolean;
  approvalChecklistItems: ApprovalChecklistItem[];
  sessionBriefing: QuerySessionBriefing | null;
  sessionDiagnosticMetrics: SessionDiagnosticMetrics;
  approvalDiagnosticMetrics: {
    reviewRequired: boolean;
    attentionLevel?: string;
    attentionLabel?: string;
  };
  chartFilters: ChartSelectionFilter[];
  chartFilterLabel: string;
  currentSqlText: string;
  currentInsightText: string;
  handleFollowUp: (
    focusDimension?: string,
    focusValue?: string,
    targetDimension?: string,
    questionOverride?: string,
  ) => Promise<void>;
  chartOverrides: Record<string, string>;
  quickFollowFocus: QuickFollowFocusItem[];
  compactFollowUp: boolean;
  resetResultInteractions: () => void;
  resetChartOverrides: () => void;
  clearChartFilter: (dimension?: string) => void;
  handleChartSelection: (
    chartTitle: string,
    dimension: string | undefined,
    value: string | undefined,
    targetDimension?: string,
    suggestedQuestion?: string,
  ) => void;
  handleChartOverrideChange: (chartId: string, chartType: string) => void;
  resetChartOverride: (chartId: string) => void;
  liveEvents: QueryEvent[];
  repairHotspotSummary: string;
  latestRepairSummary: string;
  handleResume: () => Promise<void>;
  filteredSessions: QuerySession[];
  sortedSessions: QuerySession[];
  historyFocusSummary: HistoryFocusSummary;
  historyAdvancedFilterSummary: HistoryAdvancedFilterSummaryItem[];
  sessionDiagnostics: Record<string, SessionDiagnosticsSummary>;
}

export function useQueryWorkbenchViewProps({
  cardSize,
  activeSession,
  canRunQueries,
  workspaceView,
  setWorkspaceView,
  activeSessionBlockedAction,
  activeSessionDatasourceName,
  activeSessionDatasetCount,
  hasSqlDraft,
  hasExecutionDatasets,
  feedbackEntries,
  sessionTimingMetrics,
  sessionChain,
  setActiveSessionId,
  understandingTraceAlert,
  clarificationAnswers,
  setClarificationAnswers,
  handleClarify,
  handleApprove,
  submitting,
  approvalChecklistItems,
  sessionBriefing,
  sessionDiagnosticMetrics,
  approvalDiagnosticMetrics,
  chartFilters,
  chartFilterLabel,
  currentSqlText,
  currentInsightText,
  handleFollowUp,
  chartOverrides,
  quickFollowFocus,
  compactFollowUp,
  resetResultInteractions,
  resetChartOverrides,
  clearChartFilter,
  handleChartSelection,
  handleChartOverrideChange,
  resetChartOverride,
  liveEvents,
  repairHotspotSummary,
  latestRepairSummary,
  handleResume,
  filteredSessions,
  sortedSessions,
  historyFocusSummary,
  historyAdvancedFilterSummary,
  sessionDiagnostics,
}: QueryWorkbenchViewPropsInput) {
  const handleApproveTrue = useCallback(() => void handleApprove(true), [handleApprove]);
  const handleApproveFalse = useCallback(() => void handleApprove(false), [handleApprove]);
  const handleResumeCallback = useCallback(() => void handleResume(), [handleResume]);
  const handleFollowUpCallback = useCallback(() => void handleFollowUp(), [handleFollowUp]);
  const handleClarifyCallback = useCallback(() => void handleClarify(), [handleClarify]);
  const handleFollowUpFromResults = useCallback(
    (
      focusDimension?: string,
      focusValue?: string,
      targetDimension?: string,
      questionOverride?: string,
    ) => void handleFollowUp(focusDimension, focusValue, targetDimension, questionOverride),
    [handleFollowUp],
  );


  const sessionOverviewProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    return {
      question: activeSession.raw_question,
      blockedAction: activeSessionBlockedAction,
      status: activeSession.status,
      datasourceName: activeSessionDatasourceName,
      datasetCount: activeSessionDatasetCount,
      hasSqlDraft,
      hasExecutionDatasets,
      historicalSummaryOnly: Boolean(
        activeSession.execution_result?.derived_metrics?.restored_execution_summary,
      ) && !hasExecutionDatasets,
      feedbackCount: feedbackEntries.length,
      totalElapsed: formatElapsedMetric(
        sessionTimingMetrics.endToEndMs ?? sessionTimingMetrics.completionMs,
      ),
      workspaceView,
      onWorkspaceViewChange: setWorkspaceView,
    };
  }, [
    activeSession,
    activeSessionBlockedAction,
    activeSessionDatasetCount,
    activeSessionDatasourceName,
    feedbackEntries.length,
    hasExecutionDatasets,
    hasSqlDraft,
    sessionTimingMetrics.completionMs,
    sessionTimingMetrics.endToEndMs,
    setWorkspaceView,
    workspaceView,
  ]);

  const understandingCardProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    return {
      cardSize,
      activeSession,
      sessionChain,
      onSelectSession: setActiveSessionId,
      understandingAlert: understandingTraceAlert,
    };
  }, [activeSession, cardSize, sessionChain, setActiveSessionId, understandingTraceAlert]);

  const approvalSectionProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    const showOverview = workspaceView === "overview";
    const showOperations = workspaceView === "operations";
    return {
      cardSize,
      showOverview,
      showOperations,
      activeSession,
      clarificationAnswers,
      onClarificationChange: (key: string, value: string) =>
        setClarificationAnswers({ ...clarificationAnswers, [key]: value }),
      onClarify: handleClarifyCallback,
      onApprove: handleApproveTrue,
      onReject: handleApproveFalse,
      onWorkspaceViewChange: setWorkspaceView,
      submitting,
      canRunQueries,
      approvalChecklistItems,
      sessionBriefing,
      preflightRepairAttemptCount: sessionDiagnosticMetrics.preflightRepairAttemptCount,
      approvalReviewRequired: approvalDiagnosticMetrics.reviewRequired,
      approvalAttentionLevel: approvalDiagnosticMetrics.attentionLevel,
      approvalAttentionLabel: approvalDiagnosticMetrics.attentionLabel,
      approvalAttentionTagColor,
    };
  }, [
    activeSession,
    approvalChecklistItems,
    approvalDiagnosticMetrics,
    canRunQueries,
    cardSize,
    clarificationAnswers,
    handleApproveFalse,
    handleApproveTrue,
    handleClarifyCallback,
    sessionBriefing,
    sessionDiagnosticMetrics,
    setClarificationAnswers,
    setWorkspaceView,
    submitting,
    workspaceView,
  ]);

  const canvasOverviewProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    return {
      cardSize,
      activeSession,
      canRunQueries,
      submitting,
      hasSqlDraft,
      currentSqlText,
      currentInsightText,
      onFollowUp: handleFollowUpCallback,
      onWorkspaceViewChange: setWorkspaceView,
    };
  }, [
    activeSession,
    canRunQueries,
    cardSize,
    currentInsightText,
    currentSqlText,
    handleFollowUpCallback,
    hasSqlDraft,
    setWorkspaceView,
    submitting,
  ]);

  const canvasResultsProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    const resultQualityReviewAction = sessionBriefing?.next_actions.find(
      (action) => action.key === "result_quality_review",
    );
    return {
      cardSize,
      activeSession,
      chartFilters,
      chartFilterLabel,
      chartOverrides,
      canRunQueries,
      submitting,
      quickFollowFocus,
      compactFollowUp,
      resultQualityReviewAction,
      onResetResultInteractions: resetResultInteractions,
      onResetChartOverrides: resetChartOverrides,
      onClearChartFilter: clearChartFilter,
      onFollowUp: handleFollowUpFromResults,
      onChartSelection: handleChartSelection,
      onChartOverrideChange: handleChartOverrideChange,
      onResetChartOverride: resetChartOverride,
    };
  }, [
    activeSession,
    canRunQueries,
    cardSize,
    chartFilterLabel,
    chartFilters,
    chartOverrides,
    clearChartFilter,
    compactFollowUp,
    handleChartOverrideChange,
    handleChartSelection,
    handleFollowUpFromResults,
    sessionBriefing,
    quickFollowFocus,
    resetChartOverride,
    resetChartOverrides,
    resetResultInteractions,
    submitting,
  ]);



  const operationsSectionProps = useMemo(() => {
    if (!activeSession) {
      return null;
    }
    return {
      cardSize,
      activeSession,
      liveEvents,
      sessionDiagnosticMetrics,
      sessionTimingMetrics,
      sessionBriefing,
      repairHotspotSummary,
      latestRepairSummary,
      submitting,
      canRunQueries,
      onResume: handleResumeCallback,
      renderLiveEventSummary: summarizeLiveEvent,
      formatRepairCategory,
      formatElapsedMetric,
      formatTargetStatus,
      targetTagColor,
    };
  }, [
    activeSession,
    canRunQueries,
    cardSize,
    latestRepairSummary,
    liveEvents,
    repairHotspotSummary,
    sessionBriefing,
    sessionDiagnosticMetrics,
    sessionTimingMetrics,
    handleResumeCallback,
    submitting,
  ]);

  const activeSessionContentProps = useMemo(() => {
    if (
      !activeSession ||
      !sessionOverviewProps ||
      !understandingCardProps ||
      !approvalSectionProps ||
      !canvasOverviewProps ||
      !canvasResultsProps ||
      !operationsSectionProps
    ) {
      return null;
    }

    const showOverview = workspaceView === "overview";
    const showCanvas = workspaceView === "canvas";
    const showOperations = workspaceView === "operations";
    const showFeedback = workspaceView === "feedback";
    const historicalSummaryOnly = Boolean(
      activeSession.execution_result?.derived_metrics?.restored_execution_summary,
    ) && !activeSession.execution_result?.datasets?.length;

    return {
      showOverview,
      showCanvas,
      showCanvasContent: Boolean(activeSession.execution_result?.datasets?.length),
      historicalSummaryOnly,
      showFeedback,
      showOperations,
      sessionOverviewProps,
      understandingCardProps,
      approvalSectionProps,
      canvasOverviewProps,
      canvasResultsProps,
      cardSize,
      activeSession,
      submitting,
      operationsSectionProps,
    };
  }, [
    activeSession,
    approvalSectionProps,
    canvasOverviewProps,
    canvasResultsProps,
    cardSize,
    operationsSectionProps,
    sessionOverviewProps,
    submitting,
    understandingCardProps,
    workspaceView,
  ]);

  const historyCardProps = useMemo(
    () => ({
      cardSize,
      filteredSessionCount: filteredSessions.length,
      totalSessionCount: sortedSessions.length,
      historyFocusSummary,
      historyAdvancedFilterSummary,
      filteredSessions,
      sessionDiagnostics,
      approvalAttentionTagColor,
    }),
    [
      cardSize,
      filteredSessions,
      historyAdvancedFilterSummary,
      historyFocusSummary,
      sessionDiagnostics,
      sortedSessions.length,
    ],
  );

  return {
    activeSessionContentProps,
    historyCardProps,
  };
}
