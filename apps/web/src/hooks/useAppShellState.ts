import { startTransition, useEffect, useState } from "react";
import { message } from "antd";

import { createDemoSession, getAuthSession } from "../services/api";
import type { AuthSession, UserRole } from "../types/api";
import type { ThemeMode } from "../components/AppHeaderBar";
import {
  canViewWorkspaceTarget,
  navigateToWorkspaceTarget,
  resolveWorkspaceTarget,
} from "../utils/workspaceNavigation";
import { resolveInitialWorkspaceTab } from "../utils/workspaceState";

interface ActorState {
  userId: string;
  userRole: UserRole;
}

interface UseAppShellStateOptions {
  defaultActor: ActorState;
  themeStorageKey: string;
  topLevelWorkspaceKeys: ReadonlySet<string>;
}

export function useAppShellState({ defaultActor, themeStorageKey, topLevelWorkspaceKeys }: UseAppShellStateOptions) {
  const [activeTabKey, setActiveTabKey] = useState(() => {
    const initialTab = resolveInitialWorkspaceTab("workbench");
    const resolved = resolveWorkspaceTarget(initialTab);
    if (topLevelWorkspaceKeys.has(resolved.workspaceKey)) {
      navigateToWorkspaceTarget(undefined, initialTab);
      return resolved.workspaceKey;
    }
    return "workbench";
  });
  const [authSession, setAuthSession] = useState<AuthSession | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [actor, setActor] = useState(defaultActor);
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => {
    const storedTheme = window.localStorage.getItem(themeStorageKey);
    return storedTheme === "dark" ? "dark" : "light";
  });
  const [navigationCollapsed, setNavigationCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem("insightsql-navigation-collapsed") === "true";
    } catch {
      return false;
    }
  });

  const actorAuthenticated = authSession?.authenticated ?? false;
  const actorEditable = Boolean(authSession?.demo_session_available);

  function canOpenWorkspace(tabKey: string) {
    const resolved = resolveWorkspaceTarget(tabKey);
    return topLevelWorkspaceKeys.has(resolved.workspaceKey) && canViewWorkspaceTarget(tabKey, actor.userRole);
  }

  function navigateToWorkspace(tabKey: string) {
    const resolved = resolveWorkspaceTarget(tabKey);
    if (!canOpenWorkspace(tabKey)) {
      setActiveTabKey("workbench");
      return;
    }
    navigateToWorkspaceTarget(undefined, tabKey);
    setActiveTabKey(resolved.workspaceKey);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function updateActor(partial: Partial<ActorState>) {
    if (!actorEditable) {
      return;
    }
    const nextActor = { ...actor, ...partial };
    if (nextActor.userId === actor.userId && nextActor.userRole === actor.userRole) {
      return;
    }
    try {
      const nextSession = await createDemoSession({
        user_id: nextActor.userId,
        user_role: nextActor.userRole,
      });
      startTransition(() => {
        setAuthSession(nextSession);
        if (nextSession.user_id && nextSession.user_role) {
          setActor({ userId: nextSession.user_id, userRole: nextSession.user_role });
        }
      });
      message.success("演示身份已切换");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "演示身份切换失败");
    }
  }

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      try {
        const session = await getAuthSession();
        if (cancelled) {
          return;
        }
        startTransition(() => {
          setAuthSession(session);
          if (session.authenticated && session.user_id && session.user_role) {
            setActor({ userId: session.user_id, userRole: session.user_role });
          }
        });
      } catch {
        if (!cancelled) {
          startTransition(() => {
            setAuthSession({
              authenticated: false,
              auth_mode: "unauthenticated",
              configured_auth_mode: "hybrid",
              demo_session_available: false,
              client_header_auth_enabled: false,
              default_actor_fallback_enabled: false,
            });
          });
        }
      } finally {
        if (!cancelled) {
          setAuthReady(true);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = themeMode;
    window.localStorage.setItem(themeStorageKey, themeMode);
  }, [themeMode, themeStorageKey]);

  useEffect(() => {
    try {
      window.localStorage.setItem("insightsql-navigation-collapsed", String(navigationCollapsed));
    } catch {
      // Navigation remains usable when local persistence is unavailable.
    }
  }, [navigationCollapsed]);

  return {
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
  };
}
