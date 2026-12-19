import { startTransition, useCallback, useEffect, useMemo, useState } from "react";
import { message } from "antd";

import {
  getLLMRuntimeConfig,
  getSystemRuntimeBriefing,
  getTaskCenterSummary,
  listAlerts,
  listDatasources,
  listSessions,
} from "../services/api";
import type {
  AlertRecord,
  AuthSession,
  Datasource,
  LLMRuntimeConfig,
  QuerySession,
  SystemRuntimeBriefing,
  TaskCenterSummary,
  UserRole,
} from "../types/api";
import type { AppHeaderStatusShortcut } from "../components/AppHeaderBar";
import { formatErrorMessage } from "../utils/errorHandler";
import { formatRuntimeRate, readNumericRuntimeMetric } from "../utils/runtimeMetrics";

interface UseAppRuntimeSummaryOptions {
  authReady: boolean;
  authSession: AuthSession | null;
  actorUserId: string;
  actorRole: UserRole;
  activeTabKey: string;
  canViewAlerts: boolean;
  canViewRuntimeConfig: boolean;
  canViewLocalLLM: boolean;
  navigateToWorkspace: (tabKey: string) => void;
}

export function useAppRuntimeSummary({
  authReady,
  authSession,
  actorUserId,
  actorRole,
  activeTabKey,
  canViewAlerts,
  canViewRuntimeConfig,
  canViewLocalLLM,
  navigateToWorkspace,
}: UseAppRuntimeSummaryOptions) {
  const [datasources, setDatasources] = useState<Datasource[]>([]);
  const [sessions, setSessions] = useState<QuerySession[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [runtimeConfig, setRuntimeConfig] = useState<LLMRuntimeConfig | null>(null);
  const [runtimeBriefing, setRuntimeBriefing] = useState<SystemRuntimeBriefing | null>(null);
  const [taskSummary, setTaskSummary] = useState<TaskCenterSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!authReady || !authSession?.authenticated) {
      startTransition(() => {
        setDatasources([]);
        setSessions([]);
        setAlerts([]);
        setRuntimeConfig(null);
        setRuntimeBriefing(null);
        setTaskSummary(null);
        setLoadError(null);
      });
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [datasourceList, sessionList, alertList] = await Promise.all([
        listDatasources(),
        listSessions(),
        canViewAlerts ? listAlerts() : Promise.resolve([]),
      ]);
      const runtimePayload = canViewRuntimeConfig ? await getLLMRuntimeConfig().catch(() => null) : null;
      const runtimeBriefingPayload = await getSystemRuntimeBriefing().catch(() => null);
      const taskSummaryPayload = await getTaskCenterSummary().catch(() => null);
      startTransition(() => {
        setDatasources(datasourceList);
        setSessions(sessionList);
        setAlerts(alertList);
        setRuntimeConfig(runtimePayload);
        setRuntimeBriefing(runtimeBriefingPayload);
        setTaskSummary(taskSummaryPayload);
        setLoadError(null);
      });
    } catch (error) {
      const detail = formatErrorMessage(error);
      setLoadError(detail);
      message.error(detail);
    } finally {
      setLoading(false);
    }
  }, [authReady, authSession, canViewAlerts, canViewRuntimeConfig]);

  useEffect(() => {
    if (!authReady) {
      return;
    }
    void reload();
  }, [actorRole, actorUserId, authReady, authSession?.authenticated, reload]);

  const runtimeCompletionSlaRate = useMemo(
    () => readNumericRuntimeMetric(runtimeBriefing?.metrics ?? null, "completion_sla_rate_pct"),
    [runtimeBriefing?.metrics],
  );

  const statusShortcuts = useMemo<AppHeaderStatusShortcut[]>(() => {
    const items: AppHeaderStatusShortcut[] = [
      {
        key: "datasources",
        label: "数据源",
        value: `${datasources.length}`,
        accent: datasources.length === 0 ? "warning" : activeTabKey === "datasource" ? "active" : "neutral",
        actionLabel: "打开数据源",
        onSelect: () => navigateToWorkspace("datasource"),
      },
      {
        key: "sessions",
        label: "会话",
        value: `${sessions.length}`,
        accent: activeTabKey === "workbench" ? "active" : "neutral",
        actionLabel: "打开查询工作台",
        onSelect: () => navigateToWorkspace("workbench"),
      },
    ];

    if (canViewAlerts) {
      items.push({
        key: "alerts",
        label: "告警",
        value: `${alerts.length}`,
        accent: activeTabKey === "alerts" ? "active" : alerts.length > 0 ? "info" : "neutral",
        actionLabel: "打开主动洞察",
        onSelect: () => navigateToWorkspace("alerts"),
      });
    }

    if (taskSummary?.overview) {
      const queueCount = Number(taskSummary.overview["queue_count"] ?? 0);
      const failedCount = Number(taskSummary.overview["failed_count"] ?? 0);
      items.push({
        key: "tasks",
        label: "任务",
        value: failedCount > 0 ? `${failedCount} 失败` : `${queueCount} 排队`,
        accent:
          activeTabKey === "task-center"
            ? "active"
            : failedCount > 0
              ? "warning"
              : queueCount > 0
                ? "info"
                : "neutral",
        actionLabel: "打开任务中心",
        onSelect: () => navigateToWorkspace("task-center"),
      });
    }

    if (runtimeConfig) {
      items.push({
        key: "runtime",
        label: "模型模式",
        value: runtimeConfig.backend_mode,
        accent: activeTabKey === "local-llm" ? "active" : "info",
        actionLabel: canViewLocalLLM ? "查看本地模型" : "回查询工作台",
        onSelect: () => navigateToWorkspace(canViewLocalLLM ? "local-llm" : "workbench"),
      });
    }

    if (runtimeCompletionSlaRate !== undefined) {
      items.push({
        key: "runtime-sla",
        label: "完成SLA",
        value: formatRuntimeRate(runtimeCompletionSlaRate),
        accent: runtimeCompletionSlaRate >= 80 ? "info" : "warning",
        actionLabel: "查看系统健康",
        onSelect: () => {
          window.scrollTo({ top: 0, behavior: "smooth" });
        },
      });
    }

    items.push({
      key: "reload",
      label: "系统状态",
      value: loading ? "同步中..." : "点击刷新",
      accent: loading ? "info" : "neutral",
      actionLabel: loading ? "刷新中" : "立即刷新",
      disabled: loading,
      onSelect: () => {
        void reload();
      },
    });

    return items;
  }, [
    activeTabKey,
    alerts.length,
    canViewAlerts,
    canViewLocalLLM,
    datasources.length,
    loading,
    navigateToWorkspace,
    reload,
    runtimeCompletionSlaRate,
    runtimeConfig,
    sessions.length,
    taskSummary,
  ]);

  return {
    datasources,
    sessions,
    alerts,
    runtimeConfig,
    runtimeBriefing,
    taskSummary,
    loading,
    loadError,
    reload,
    statusShortcuts,
  };
}
