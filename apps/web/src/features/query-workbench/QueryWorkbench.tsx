import { Grid } from "antd";
import { useMemo } from "react";

import type { Datasource, QuerySession, UserRole } from "../../types/api";
import { QueryWorkbenchComposeBar } from "./QueryWorkbenchComposeBar";
import { QueryWorkbenchEmptyState } from "./QueryWorkbenchEmptyState";
import { QueryWorkbenchHistoryRail } from "./QueryWorkbenchHistoryRail";
import { QueryWorkbenchActiveSessionContent } from "./canvas";
import { QueryWorkbenchFeedbackContext } from "./feedback/QueryWorkbenchFeedbackContext";
import { QueryWorkbenchExportContext } from "./QueryWorkbenchExportContext";
import { useQueryWorkbenchAnalysisState } from "./useQueryWorkbenchAnalysisState";
import { useQueryWorkbenchHistoryState } from "./useQueryWorkbenchHistoryState";
import { useQueryWorkbenchInteractions } from "./useQueryWorkbenchInteractions";
import { useQueryWorkbenchSessionActions } from "./useQueryWorkbenchSessionActions";
import { useQueryWorkbenchFeedbackFormState } from "./useQueryWorkbenchFeedbackFormState";
import { useQueryWorkbenchSessionMeta } from "./useQueryWorkbenchSessionMeta";
import { useQueryWorkbenchSessionResources } from "./useQueryWorkbenchSessionResources";
import {
  useQuerySessionState,
  useQueryLayoutState,
  useQueryChartHistoryState,
} from "../../hooks/useQueryWorkbenchState";
import { useQueryWorkbenchStateSync } from "./useQueryWorkbenchStateSync";
import type { CardSize } from "./shared";
import { useQueryWorkbenchViewProps } from "./useQueryWorkbenchViewProps";


interface QueryWorkbenchProps {
  actorRole: UserRole;
  datasources: Datasource[];
  sessions: QuerySession[];
  onReload: () => Promise<void>;
  onNavigate?: (tabKey: string) => void;
}

export function QueryWorkbench({ actorRole, datasources, sessions, onReload, onNavigate }: QueryWorkbenchProps) {
  const screens = Grid.useBreakpoint();

  // P3 架构重构：基于 Slice 细粒度订阅布局状态
  const { workspaceView, setWorkspaceView } = useQueryLayoutState();
  const { datasourceId, setDatasourceId, activeSessionId, setActiveSessionId, submitting, setSubmitting, setClarificationAnswers, clarificationAnswers } = useQuerySessionState();
  const { historyStatus, historyDatasourceId, historyScope, historyFocus, setChartFilters, setChartOverrides, chartFilters, chartOverrides, deferredHistoryKeyword } = useQueryChartHistoryState();

  const canRunQueries = actorRole !== "auditor";
  const cardSize: CardSize = screens.lg ? "default" : "small";

  const {
    sortedSessions,
    sessionDiagnostics,
    sessionMap,
    historyFocusSummary,
    filteredSessions,
    historyAdvancedFilterSummary,
    activeSession,
  } = useQueryWorkbenchHistoryState({
    sessions,
    datasources,
    deferredHistoryKeyword,
    historyStatus,
    historyDatasourceId,
    historyScope,
    historyFocus,
    activeSessionId,
  });

  const {
    sessionDetail,
    feedbackEntries,
    liveEvents,
    sessionBriefing,
    setFeedbackEntries,
  } = useQueryWorkbenchSessionResources({ activeSession });

  const resolvedActiveSession = sessionDetail ?? activeSession;

  const { sessionChain, understandingTraceAlert } = useQueryWorkbenchSessionMeta({
    activeSession: resolvedActiveSession,
    sessionMap,
  });
  const {
    feedbackSubmitting,
    setFeedbackSubmitting,
    feedbackType,
    setFeedbackType,
    feedbackHelpful,
    setFeedbackHelpful,
    feedbackRating,
    setFeedbackRating,
    feedbackComment,
    setFeedbackComment,
    feedbackTags,
    setFeedbackTags,
  } = useQueryWorkbenchFeedbackFormState(activeSession?.id);

  const {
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
  } = useQueryWorkbenchSessionActions({
    activeSession: resolvedActiveSession,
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
  });

  const {
    handleChartSelection,
    clearChartFilter,
    resetChartOverrides,
    handleChartOverrideChange,
    resetChartOverride,
    resetResultInteractions,
  } = useQueryWorkbenchInteractions({
    setChartFilters,
    setChartOverrides,
  });

  const {
    hasSqlDraft,
    hasExecutionDatasets,
    activeSessionDatasourceName,
    activeSessionDatasetCount,
    chartFilterLabel,
    quickFollowFocus,
    feedbackHelpfulCount,
    feedbackAverageRating,
    visualizationPreferenceCount,
    sessionTimingMetrics,
    sessionDiagnosticMetrics,
    approvalDiagnosticMetrics,
    currentSqlText,
    currentInsightText,
    repairHotspotSummary,
    latestRepairSummary,
    activeSessionBlockedAction,
    approvalChecklistItems,
  } = useQueryWorkbenchAnalysisState({
    activeSession: resolvedActiveSession,
    datasources,
    feedbackEntries,
    sessionBriefing,
    chartFilters,
  });

  useQueryWorkbenchStateSync({
    datasources,
    filteredSessions,
    activeSession,
    datasourceId,
    setDatasourceId,
    activeSessionId,
    setActiveSessionId,
    setChartFilters,
    setChartOverrides,
    setWorkspaceView,
  });

  const feedbackContextValue = useMemo(
    () => ({
      feedbackEntries,
      feedbackHelpfulCount,
      visualizationPreferenceCount,
      feedbackAverageRating,
      feedbackType,
      setFeedbackType,
      feedbackHelpful,
      setFeedbackHelpful,
      feedbackRating,
      setFeedbackRating,
      feedbackComment,
      setFeedbackComment,
      feedbackTags,
      setFeedbackTags,
      feedbackSubmitting,
      handleSubmitFeedback,
    }),
    [
      feedbackEntries,
      feedbackHelpfulCount,
      visualizationPreferenceCount,
      feedbackAverageRating,
      feedbackType,
      setFeedbackType,
      feedbackHelpful,
      setFeedbackHelpful,
      feedbackRating,
      setFeedbackRating,
      feedbackComment,
      setFeedbackComment,
      feedbackTags,
      setFeedbackTags,
      feedbackSubmitting,
      handleSubmitFeedback,
    ],
  );

  const exportContextValue = useMemo(
    () => ({
      handleExportReport,
      handleExportPdfReport,
      handleExportBriefingMarkdown,
      handleExportHandoffMarkdown,
      handleExportArchiveZip,
      handleExportShareMarkdown,
      handleExportEvidencePack,
      copyText,
    }),
    [
      handleExportReport,
      handleExportPdfReport,
      handleExportBriefingMarkdown,
      handleExportHandoffMarkdown,
      handleExportArchiveZip,
      handleExportShareMarkdown,
      handleExportEvidencePack,
      copyText,
    ],
  );

  const { activeSessionContentProps, historyCardProps } = useQueryWorkbenchViewProps({
    cardSize,
    activeSession: resolvedActiveSession,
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
    compactFollowUp: !screens.md,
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
  });

  return (
    <QueryWorkbenchFeedbackContext.Provider value={feedbackContextValue}>
      <QueryWorkbenchExportContext.Provider value={exportContextValue}>
        <div className="wb-shell">
          {/* ── 顶部输入条：数据源选择 + 自然语言输入 + 提交 ── */}
          <header className="wb-compose-bar">
            <QueryWorkbenchComposeBar
              canRunQueries={canRunQueries}
              datasources={datasources}
              onCreateSession={handleCreateSession}
              onNavigate={onNavigate}
            />
          </header>

          {/* ── 主体：左侧历史会话列表 + 右侧结果区 ── */}
          <div className="wb-body">
            <QueryWorkbenchHistoryRail historyCardProps={historyCardProps} />

            {/* ── 右侧结果主区 ── */}
            <main className="wb-canvas">
              {!activeSession ? (
                <QueryWorkbenchEmptyState compact={!screens.lg} hasDatasources={datasources.length > 0} onNavigate={onNavigate} />
              ) : (
                <QueryWorkbenchActiveSessionContent {...activeSessionContentProps!} />
              )}
            </main>
          </div>
        </div>
      </QueryWorkbenchExportContext.Provider>
    </QueryWorkbenchFeedbackContext.Provider>
  );
}
