import { useEffect, useRef } from "react";

import type { Datasource, QuerySession } from "../../types/api";
import { resolvePreferredSemanticDatasource } from "../../utils/semanticDatasource";
import type { ChartSelectionFilter, WorkspaceView } from "./shared";

interface UseQueryWorkbenchStateSyncParams {
  datasources: Datasource[];
  filteredSessions: QuerySession[];
  activeSession?: QuerySession;
  datasourceId?: string;
  setDatasourceId: (value: string | undefined) => void;
  activeSessionId?: string;
  setActiveSessionId: (value: string | undefined) => void;
  setChartFilters: (value: ChartSelectionFilter[] | ((current: ChartSelectionFilter[]) => ChartSelectionFilter[])) => void;
  setChartOverrides: (value: Record<string, string> | ((current: Record<string, string>) => Record<string, string>)) => void;
  setWorkspaceView: (value: WorkspaceView) => void;
}

export function useQueryWorkbenchStateSync({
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
}: UseQueryWorkbenchStateSyncParams) {
  const activeSessionStatus = activeSession?.status;
  const hasResolvedInitialDatasource = useRef(false);

  // P5 修复：增加安全的初始选中逻辑
  // 仅在 activeSessionId 为空且列表存在数据时，执行单次初始化，防止白屏空态。
  useEffect(() => {
    if (!activeSessionId && filteredSessions.length > 0) {
      setActiveSessionId(filteredSessions[0].id);
    }
  }, [activeSessionId, filteredSessions, setActiveSessionId]);

  useEffect(() => {
    if (hasResolvedInitialDatasource.current || datasources.length === 0) return;
    hasResolvedInitialDatasource.current = true;
    let cancelled = false;
    void resolvePreferredSemanticDatasource(datasources, datasourceId).then((preferredId) => {
      if (!cancelled && preferredId && preferredId !== datasourceId) setDatasourceId(preferredId);
    });
    return () => {
      cancelled = true;
    };
  }, [datasourceId, datasources, setDatasourceId]);

  useEffect(() => {
    if (!datasourceId || datasources.some((item) => item.id === datasourceId) || datasources.length === 0) return;
    let cancelled = false;
    void resolvePreferredSemanticDatasource(datasources).then((preferredId) => {
      if (!cancelled) setDatasourceId(preferredId);
    });
    return () => {
      cancelled = true;
    };
  }, [datasourceId, datasources, setDatasourceId]);

  useEffect(() => {
    setChartFilters([]);
    setChartOverrides({});
  }, [activeSession?.id, setChartFilters, setChartOverrides]);

  useEffect(() => {
    if (!activeSessionStatus) {
      setWorkspaceView("overview");
      return;
    }
    if (activeSessionStatus === "completed") {
      setWorkspaceView("canvas");
      return;
    }
    if (activeSessionStatus === "failed") {
      setWorkspaceView("operations");
      return;
    }
    setWorkspaceView("overview");
  }, [activeSession?.id, activeSessionStatus, setWorkspaceView]);


}
