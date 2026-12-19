const ACTIVE_WORKSPACE_STORAGE_KEY = "insightsql-active-workspace";

function canUseWindow() {
  return typeof window !== "undefined";
}

export function readStoredWorkspaceTab() {
  if (!canUseWindow()) {
    return null;
  }
  try {
    return window.localStorage.getItem(ACTIVE_WORKSPACE_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function writeStoredWorkspaceTab(tabKey: string) {
  if (!canUseWindow()) {
    return;
  }
  try {
    window.localStorage.setItem(ACTIVE_WORKSPACE_STORAGE_KEY, tabKey);
  } catch {
    // Ignore local persistence failures.
  }
}

export function readHashWorkspaceTab() {
  if (!canUseWindow()) {
    return null;
  }
  const hash = window.location.hash.replace(/^#/, "").trim();
  return hash || null;
}

export function writeHashWorkspaceTab(tabKey: string) {
  if (!canUseWindow()) {
    return;
  }
  const nextUrl = `${window.location.pathname}${window.location.search}#${tabKey}`;
  window.history.replaceState(null, "", nextUrl);
}

export function resolveInitialWorkspaceTab(fallback = "workbench") {
  return readHashWorkspaceTab() ?? readStoredWorkspaceTab() ?? fallback;
}

export function readStoredJson<T>(storageKey: string, fallback: T) {
  if (!canUseWindow()) {
    return fallback;
  }
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) {
      return fallback;
    }
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function writeStoredJson<T>(storageKey: string, value: T) {
  if (!canUseWindow()) {
    return;
  }
  try {
    window.localStorage.setItem(storageKey, JSON.stringify(value));
  } catch {
    // Ignore local persistence failures.
  }
}
