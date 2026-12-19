import { useMemo } from "react";

import type { Datasource, QuerySession } from "../../types/api";
import {
  buildLocalSessionDiagnostics,
  formatQuerySessionStatusLabel,
  matchesHistoryFocus,
  type LocalSessionDiagnostics,
} from "./shared";
import type {
  HistoryAdvancedFilterSummaryItem,
  HistoryFocus,
  HistoryFocusSummary,
  HistoryScope,
} from "./shared";

interface UseQueryWorkbenchHistoryStateParams {
  sessions: QuerySession[];
  datasources: Datasource[];
  deferredHistoryKeyword: string;
  historyStatus: string;
  historyDatasourceId: string;
  historyScope: HistoryScope;
  historyFocus: HistoryFocus;
  activeSessionId?: string;
}

interface UseQueryWorkbenchHistoryStateResult {
  sortedSessions: QuerySession[];
  sessionDiagnostics: Record<string, LocalSessionDiagnostics>;
  sessionMap: Record<string, QuerySession>;
  historyFocusSummary: HistoryFocusSummary;
  filteredSessions: QuerySession[];
  historyAdvancedFilterSummary: HistoryAdvancedFilterSummaryItem[];
  activeSession?: QuerySession;
}

export function useQueryWorkbenchHistoryState({
  sessions,
  datasources,
  deferredHistoryKeyword,
  historyStatus,
  historyDatasourceId,
  historyScope,
  historyFocus,
  activeSessionId,
}: UseQueryWorkbenchHistoryStateParams): UseQueryWorkbenchHistoryStateResult {
  const sortedSessions = useMemo(() => sessions, [sessions]);
  const sessionDiagnostics = useMemo(
    () => Object.fromEntries(sortedSessions.map((session) => [session.id, buildLocalSessionDiagnostics(session)])),
    [sortedSessions]
  );
  const sessionMap = useMemo(
    () => Object.fromEntries(sortedSessions.map((session) => [session.id, session])),
    [sortedSessions]
  );

  const historyBaseSessions = useMemo(() => {
    return sortedSessions.filter((session) => {
      const matchesKeyword =
        !deferredHistoryKeyword ||
        session.raw_question.includes(deferredHistoryKeyword) ||
        (session.understanding_summary ?? "").includes(deferredHistoryKeyword);
      const matchesStatus = historyStatus === "all" || session.status === historyStatus;
      const matchesDatasource = historyDatasourceId === "all" || session.datasource_id === historyDatasourceId;
      const matchesScope =
        historyScope === "all" ||
        (historyScope === "root" ? !session.parent_session_id : Boolean(session.parent_session_id));

      return matchesKeyword && matchesStatus && matchesDatasource && matchesScope;
    });
  }, [deferredHistoryKeyword, historyDatasourceId, historyScope, historyStatus, sortedSessions]);

  const historyFocusSummary = useMemo(() => {
    return historyBaseSessions.reduce<HistoryFocusSummary>(
      (summary, session) => {
        const diagnostics = sessionDiagnostics[session.id];
        if (!diagnostics) {
          return summary;
        }
        if (diagnostics.isAttention) {
          summary.attention += 1;
        }
        if (diagnostics.isSlowCompletion) {
          summary.slow += 1;
        }
        if (diagnostics.hasRepairPressure) {
          summary.repairPressure += 1;
        }
        if (diagnostics.hasLongApprovalWait) {
          summary.approvalWait += 1;
        }
        if (diagnostics.approvalReviewRequired) {
          summary.approvalReview += 1;
        }
        if (diagnostics.approvalRuntimeBindingCount > 0) {
          summary.runtimeBinding += 1;
        }
        return summary;
      },
      { attention: 0, slow: 0, repairPressure: 0, approvalWait: 0, approvalReview: 0, runtimeBinding: 0 }
    );
  }, [historyBaseSessions, sessionDiagnostics]);

  const filteredSessions = useMemo(() => {
    return historyBaseSessions.filter((session) => matchesHistoryFocus(sessionDiagnostics[session.id], historyFocus));
  }, [historyBaseSessions, historyFocus, sessionDiagnostics]);

  const historyAdvancedFilterSummary = useMemo<HistoryAdvancedFilterSummaryItem[]>(() => {
    const scopeLabels: Record<HistoryScope, string> = {
      all: "全部会话",
      root: "仅根会话",
      follow_up: "仅追问链",
    };
    const items: HistoryAdvancedFilterSummaryItem[] = [];

    if (historyStatus !== "all") {
      items.push({ key: "status", label: `状态 · ${formatQuerySessionStatusLabel(historyStatus)}` });
    }
    if (historyScope !== "all") {
      items.push({ key: "scope", label: `范围 · ${scopeLabels[historyScope]}` });
    }
    if (historyDatasourceId !== "all") {
      items.push({
        key: "datasource",
        label: `数据源 · ${datasources.find((item) => item.id === historyDatasourceId)?.name ?? historyDatasourceId}`,
      });
    }
    return items;
  }, [datasources, historyDatasourceId, historyScope, historyStatus]);

  const activeSession = useMemo(
    () => filteredSessions.find((session) => session.id === activeSessionId) ?? filteredSessions[0],
    [activeSessionId, filteredSessions]
  );

  return {
    sortedSessions,
    sessionDiagnostics,
    sessionMap,
    historyFocusSummary,
    filteredSessions,
    historyAdvancedFilterSummary,
    activeSession,
  };
}
