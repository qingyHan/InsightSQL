import { Alert, Button, ConfigProvider, Grid, theme as antdTheme } from "antd";
import zhCN from "antd/locale/zh_CN";
import { useEffect } from "react";

import type { UserRole } from "./types/api";
import { AppShell } from "./components/AppShell/AppShell";
import { WorkspaceHeader } from "./components/AppShell/WorkspaceHeader";
import { AppHeaderBar } from "./components/AppHeaderBar";
import { PanelState } from "./components/PanelState";
import { useAppRuntimeSummary } from "./hooks/useAppRuntimeSummary";
import { useAppShellState } from "./hooks/useAppShellState";
import { useAppWorkspaceTabs } from "./hooks/useAppWorkspaceTabs";
import { navigateToWorkspaceTarget, resolveWorkspaceTarget } from "./utils/workspaceNavigation";
import { readHashWorkspaceTab, writeHashWorkspaceTab, writeStoredWorkspaceTab } from "./utils/workspaceState";

const THEME_STORAGE_KEY = "insightsql-theme-mode";
const TOP_LEVEL_WORKSPACE_KEYS = new Set([
  "workbench",
  "datasource",
  "semantic",
  "alerts",
  "task-center",
  "local-llm",
  "access-control",
  "training-ops",
]);
const DEFAULT_ACTOR: { userId: string; userRole: UserRole } = {
  userId: "demo-admin",
  userRole: "admin",
};

export default function App() {
  const screens = Grid.useBreakpoint();
  const {
    activeTabKey,
    setActiveTabKey,
    authSession,
    authReady,
    actor,
    actorAuthenticated,
    actorEditable,
    themeMode,
    setThemeMode,
    navigationCollapsed,
    setNavigationCollapsed,
    canOpenWorkspace,
    navigateToWorkspace,
    updateActor,
  } = useAppShellState({
    defaultActor: DEFAULT_ACTOR,
    themeStorageKey: THEME_STORAGE_KEY,
    topLevelWorkspaceKeys: TOP_LEVEL_WORKSPACE_KEYS,
  });

  const canViewSemantic = actor.userRole !== "business_user";
  const canViewAlerts = actor.userRole !== "business_user";
  const canViewLocalLLM = actor.userRole !== "business_user";
  const canViewRuntimeConfig = actor.userRole !== "business_user";
  const canViewTrainingOps = true;
  const canViewAccessControl = true;
  const canViewTaskCenter = true;
  const isCompact = !screens.lg;

  const { datasources, sessions, loading, loadError, reload, statusShortcuts } = useAppRuntimeSummary({
    authReady,
    authSession,
    actorUserId: actor.userId,
    actorRole: actor.userRole,
    activeTabKey,
    canViewAlerts,
    canViewRuntimeConfig,
    canViewLocalLLM,
    navigateToWorkspace,
  });

  const tabItems = useAppWorkspaceTabs({
    actorRole: actor.userRole,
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
    onReload: reload,
    onNavigate: navigateToWorkspace,
  });

  useEffect(() => {
    if (!tabItems.some((item) => item?.key === activeTabKey)) {
      setActiveTabKey(tabItems[0]?.key ? String(tabItems[0].key) : "workbench");
    }
  }, [activeTabKey, setActiveTabKey, tabItems]);

  useEffect(() => {
    writeStoredWorkspaceTab(activeTabKey);
    writeHashWorkspaceTab(activeTabKey);
  }, [activeTabKey]);

  useEffect(() => {
    function handleHashChange() {
      const hashTab = readHashWorkspaceTab();
      if (!hashTab) return;
      const resolved = resolveWorkspaceTarget(hashTab);
      if (tabItems.some((item) => String(item?.key) === resolved.workspaceKey) && canOpenWorkspace(hashTab)) {
        navigateToWorkspaceTarget(undefined, hashTab);
        setActiveTabKey(resolved.workspaceKey);
      }
    }

    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, [canOpenWorkspace, setActiveTabKey, tabItems]);
  const activeWorkspace = tabItems.find((item) => item.key === activeTabKey) ?? tabItems[0];
  const workspaceDefinitions = tabItems.map(({ children: _children, ...workspace }) => workspace);

  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: themeMode === "dark" ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
        token: {
          colorPrimary: themeMode === "dark" ? "#82aebd" : "#315f70",
          colorInfo: themeMode === "dark" ? "#82aebd" : "#315f70",
          colorSuccess: themeMode === "dark" ? "#7da58f" : "#3c6755",
          colorWarning: themeMode === "dark" ? "#d1ac62" : "#8a6117",
          colorError: themeMode === "dark" ? "#d48880" : "#9b3f37",
          colorBgLayout: themeMode === "dark" ? "#121716" : "#f1f3f0",
          colorBgContainer: themeMode === "dark" ? "#191f1e" : "#ffffff",
          colorBorder: themeMode === "dark" ? "#313a37" : "#e1e5e0",
          borderRadius: 6,
          fontFamily:
            '"Avenir Next", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", sans-serif',
          fontSize: 14,
          lineHeight: 1.5,
        },
        components: {
          Tabs: {
            itemSelectedColor: themeMode === "dark" ? "#a3c4cf" : "#315f70",
            itemHoverColor: themeMode === "dark" ? "#a3c4cf" : "#244d5c",
            inkBarColor: themeMode === "dark" ? "#82aebd" : "#315f70",
            titleFontSize: 13,
          },
          Card: {
            borderRadiusLG: 6,
          },
          Button: {
            borderRadius: 6,
            fontSize: 14,
          },
          Input: {
            borderRadius: 6,
          },
          Select: {
            borderRadius: 6,
          },
          Tag: {
            borderRadius: 4,
            fontSize: 12,
          },
        },
      }}
    >
      <AppShell
        activeKey={activeTabKey}
        collapsed={navigationCollapsed}
        workspaces={workspaceDefinitions}
        onCollapse={() => setNavigationCollapsed((current) => !current)}
        onNavigate={navigateToWorkspace}
        header={
          <>
            <AppHeaderBar
              actorId={actor.userId}
              actorRole={actor.userRole}
              actorAuthenticated={actorAuthenticated}
              actorEditable={actorEditable}
              actorMode={authSession?.auth_mode ?? "unauthenticated"}
              isCompact={isCompact}
              themeMode={themeMode}
              statusShortcuts={actorAuthenticated ? statusShortcuts : []}
              workspaceLabel={activeWorkspace?.label}
              onActorIdChange={(userId) => updateActor({ userId })}
              onActorRoleChange={(userRole) => updateActor({ userRole })}
              onThemeModeChange={setThemeMode}
            />
            {activeWorkspace ? <WorkspaceHeader workspace={activeWorkspace} /> : null}
          </>
        }
      >
        {!authReady ? (
          <PanelState
            compact={isCompact}
            loading
            eyebrow="认证同步"
            title="正在同步当前身份"
            description="正在建立受信会话，请稍候。"
            tone="info"
          />
        ) : authSession && !authSession.authenticated ? (
          <PanelState
            compact={isCompact}
            eyebrow="认证待接入"
            title="无法验证当前身份"
            description="请完成组织身份验证后重新进入工作台。"
            tone="warning"
          />
        ) : (
          <>
            {loadError ? (
              <Alert
                className="app-runtime-alert"
                type="error"
                showIcon
                message="工作区数据同步失败"
                description={`${loadError} 当前页面可能显示最近一次成功加载的数据。`}
                action={
                  <Button size="small" loading={loading} onClick={() => void reload()}>
                    重新加载
                  </Button>
                }
              />
            ) : null}
            {activeWorkspace?.children}
          </>
        )}
      </AppShell>
    </ConfigProvider>
  );
}
