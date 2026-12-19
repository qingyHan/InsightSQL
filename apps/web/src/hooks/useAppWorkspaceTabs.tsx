import { Suspense, lazy, useCallback, useMemo, type ReactNode } from "react";

import { WORKSPACE_REGISTRY, type WorkspaceDefinition, type WorkspaceKey } from "../app/workspaceRegistry";
import type { Datasource, QuerySession, UserRole } from "../types/api";
import { AppErrorBoundary } from "../components/AppErrorBoundary";
import { PanelState } from "../components/PanelState";

export interface AppWorkspaceItem extends WorkspaceDefinition {
  children: ReactNode;
}

const DatasourcePanel = lazy(() =>
  import("../features/datasource/DatasourcePanel").then((module) => ({ default: module.DatasourcePanel })),
);
const QueryWorkbench = lazy(() =>
  import("../features/query-workbench/QueryWorkbench").then((module) => ({ default: module.QueryWorkbench })),
);
const SemanticPanel = lazy(() =>
  import("../features/semantic/SemanticPanel").then((module) => ({ default: module.SemanticPanel })),
);
const AlertCenter = lazy(() => import("../features/alerts").then((module) => ({ default: module.AlertCenter })));
const LocalLLMPanel = lazy(() => import("../features/local-llm").then((module) => ({ default: module.LocalLLMPanel })));
const AccessControlPanel = lazy(() =>
  import("../features/access-control").then((module) => ({ default: module.AccessControlPanel })),
);
const TaskCenterPanel = lazy(() =>
  import("../features/task-center/TaskCenterPanel").then((module) => ({ default: module.TaskCenterPanel })),
);
const TrainingOpsPanel = lazy(() =>
  import("../features/training-ops/TrainingOpsPanel").then((module) => ({ default: module.TrainingOpsPanel })),
);

interface UseAppWorkspaceTabsOptions {
  actorRole: UserRole;
  datasources: Datasource[];
  sessions: QuerySession[];
  isCompact: boolean;
  loading: boolean;
  canViewSemantic: boolean;
  canViewAlerts: boolean;
  canViewLocalLLM: boolean;
  canViewAccessControl: boolean;
  canViewTaskCenter: boolean;
  canViewTrainingOps: boolean;
  onReload: () => Promise<void>;
  onNavigate: (tabKey: string) => void;
}

export function useAppWorkspaceTabs({
  actorRole,
  datasources,
  sessions,
  isCompact,
  loading,
  canViewSemantic,
  canViewAlerts,
  canViewLocalLLM,
  canViewAccessControl,
  canViewTaskCenter,
  canViewTrainingOps,
  onReload,
  onNavigate,
}: UseAppWorkspaceTabsOptions): AppWorkspaceItem[] {
  const withPanelFallback = useCallback(
    (node: ReactNode) => {
      return (
        <AppErrorBoundary title="面板加载失败">
          <Suspense
            fallback={
              <PanelState
                loading={loading}
                compact={isCompact}
                eyebrow="工作区加载"
                title="模块加载中"
                description="正在准备当前功能面板。"
                tone="info"
              />
            }
          >
            {node}
          </Suspense>
        </AppErrorBoundary>
      );
    },
    [isCompact, loading],
  );

  return useMemo<AppWorkspaceItem[]>(() => {
    const createWorkspace = (key: WorkspaceKey, children: ReactNode): AppWorkspaceItem => {
      const definition = WORKSPACE_REGISTRY.find((workspace) => workspace.key === key);
      if (!definition) {
        throw new Error(`Unknown workspace: ${key}`);
      }
      return { ...definition, children: withPanelFallback(children) };
    };

    const workbenchTab = createWorkspace(
      "workbench",
      <QueryWorkbench
        actorRole={actorRole}
        datasources={datasources}
        sessions={sessions}
        onReload={onReload}
        onNavigate={onNavigate}
      />,
    );

    const allTabs: AppWorkspaceItem[] = [workbenchTab];
    allTabs.push(
      createWorkspace(
        "datasource",
        <DatasourcePanel
          actorRole={actorRole}
          datasources={datasources}
          onChanged={onReload}
          onNavigate={onNavigate}
        />,
      ),
    );

    if (canViewSemantic) {
      allTabs.push(
        createWorkspace(
          "semantic",
          <SemanticPanel actorRole={actorRole} datasources={datasources} onNavigate={onNavigate} />,
        ),
      );
    }
    if (canViewAlerts) {
      allTabs.push(
        createWorkspace(
          "alerts",
          <AlertCenter actorRole={actorRole} datasources={datasources} onNavigate={onNavigate} />,
        ),
      );
    }
    if (canViewTaskCenter) {
      allTabs.push(createWorkspace("task-center", <TaskCenterPanel actorRole={actorRole} onNavigate={onNavigate} />));
    }
    if (canViewLocalLLM) {
      allTabs.push(createWorkspace("local-llm", <LocalLLMPanel actorRole={actorRole} onRuntimeChanged={onReload} />));
    }
    if (canViewAccessControl) {
      allTabs.push(
        createWorkspace(
          "access-control",
          <AccessControlPanel actorRole={actorRole} datasources={datasources} onNavigate={onNavigate} />,
        ),
      );
    }
    if (canViewTrainingOps) {
      allTabs.push(createWorkspace("training-ops", <TrainingOpsPanel actorRole={actorRole} onNavigate={onNavigate} />));
    }
    return allTabs;
  }, [
    actorRole,
    canViewAlerts,
    canViewAccessControl,
    canViewLocalLLM,
    canViewSemantic,
    canViewTaskCenter,
    canViewTrainingOps,
    datasources,
    onNavigate,
    onReload,
    sessions,
    withPanelFallback,
  ]);
}
