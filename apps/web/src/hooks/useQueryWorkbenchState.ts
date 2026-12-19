import { useDeferredValue } from "react";
import { useShallow } from "zustand/react/shallow";
import { useQueryWorkbenchStore } from "../stores/queryWorkbenchStore";

/**
 * 工作台的真实架构是“单一 canonical store + slice hook”。
 * 这些 hook 负责把同一个 store 切成稳定的订阅边界，而不是映射到多个独立 store。
 */
export function useQuerySessionState() {
  return useQueryWorkbenchStore(
    useShallow((s) => ({
      datasourceId: s.datasourceId,
      setDatasourceId: s.setDatasourceId,
      question: s.question,
      setQuestion: s.setQuestion,
      followUpQuestion: s.followUpQuestion,
      setFollowUpQuestion: s.setFollowUpQuestion,
      activeSessionId: s.activeSessionId,
      setActiveSessionId: s.setActiveSessionId,
      clarificationAnswers: s.clarificationAnswers,
      setClarificationAnswers: s.setClarificationAnswers,
      submitting: s.submitting,
      setSubmitting: s.setSubmitting,
    }))
  );
}

/**
 * 细粒度订阅 Hook：布局与视图
 */
export function useQueryLayoutState() {
  return useQueryWorkbenchStore(
    useShallow((s) => ({
      workspaceView: s.workspaceView,
      setWorkspaceView: s.setWorkspaceView,
      leftRailView: s.leftRailView,
      setLeftRailView: s.setLeftRailView,
    }))
  );
}

export function useQueryWorkbenchPreferenceState() {
  return useQueryWorkbenchStore(
    useShallow((s) => ({
      autoApprove: s.autoApprove,
      setAutoApprove: s.setAutoApprove,
    }))
  );
}

/**
 * 细粒度订阅 Hook：历史、筛选与图表交互
 */
export function useQueryChartHistoryState() {
  const state = useQueryWorkbenchStore(
    useShallow((s) => ({
      historyKeyword: s.historyKeyword,
      setHistoryKeyword: s.setHistoryKeyword,
      historyStatus: s.historyStatus,
      setHistoryStatus: s.setHistoryStatus,
      historyDatasourceId: s.historyDatasourceId,
      setHistoryDatasourceId: s.setHistoryDatasourceId,
      historyScope: s.historyScope,
      setHistoryScope: s.setHistoryScope,
      historyFocus: s.historyFocus,
      setHistoryFocus: s.setHistoryFocus,
      chartFilters: s.chartFilters,
      setChartFilters: s.setChartFilters,
      chartOverrides: s.chartOverrides,
      setChartOverrides: s.setChartOverrides,
      resetHistoryFilters: s.resetHistoryFilters,
    }))
  );
  const deferredHistoryKeyword = useDeferredValue(state.historyKeyword.trim());
  return { ...state, deferredHistoryKeyword };
}
