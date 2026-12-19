import type { UserRole } from "../types/api";

const ACCESS_CONTROL_SECTION_STORAGE_KEY = "insightsql-access-control-section";
const TRAINING_OPS_SECTION_STORAGE_KEY = "insightsql-training-ops-section";

const WORKSPACE_TARGET_ALIASES: Record<string, string> = {
  "data-mgmt": "datasource",
  "sys-ops": "task-center",
  governance: "training-ops",
  audit: "access-control",
  "runtime-feedback": "training-ops",
  "delivery-center": "training-ops",
};

export type MergedWorkspaceSection = "audit" | "feedback" | "delivery";

export interface WorkspaceTargetOptions {
  fallbackMergedSection?: MergedWorkspaceSection;
  fallbackTarget?: string;
}

export interface ResolvedWorkspaceTarget {
  mergedSection?: MergedWorkspaceSection;
  workspaceKey: string;
}

export function resolveWorkspaceTarget(target?: string, options?: WorkspaceTargetOptions): ResolvedWorkspaceTarget {
  const requestedTarget = target?.trim() || options?.fallbackTarget || "workbench";
  let mergedSection = options?.fallbackMergedSection;

  if (requestedTarget === "audit") {
    mergedSection = "audit";
  } else if (requestedTarget === "runtime-feedback") {
    mergedSection = "feedback";
  } else if (requestedTarget === "delivery-center") {
    mergedSection = "delivery";
  }

  return {
    workspaceKey: WORKSPACE_TARGET_ALIASES[requestedTarget] ?? requestedTarget,
    mergedSection,
  };
}

function primeMergedWorkspaceSection(mergedSection?: MergedWorkspaceSection) {
  if (typeof window === "undefined" || !mergedSection) {
    return;
  }

  try {
    if (mergedSection === "audit") {
      window.localStorage.setItem(ACCESS_CONTROL_SECTION_STORAGE_KEY, JSON.stringify("audit"));
      return;
    }
    if (mergedSection === "feedback") {
      window.localStorage.setItem(TRAINING_OPS_SECTION_STORAGE_KEY, JSON.stringify("feedback"));
      return;
    }
    if (mergedSection === "delivery") {
      window.localStorage.setItem(TRAINING_OPS_SECTION_STORAGE_KEY, JSON.stringify("delivery"));
    }
  } catch {
    // Ignore local persistence failures.
  }
}

export function canViewWorkspaceTarget(target: string | undefined, actorRole: UserRole, options?: WorkspaceTargetOptions) {
  const { workspaceKey } = resolveWorkspaceTarget(target, options);

  switch (workspaceKey) {
    case "semantic":
    case "alerts":
    case "local-llm":
      return actorRole !== "business_user";
    case "workbench":
    case "datasource":
    case "task-center":
    case "access-control":
    case "training-ops":
      return true;
    default:
      return true;
  }
}

export function navigateToWorkspaceTarget(
  onNavigate: ((tabKey: string) => void) | undefined,
  target?: string,
  options?: WorkspaceTargetOptions
) {
  const resolved = resolveWorkspaceTarget(target, options);
  primeMergedWorkspaceSection(resolved.mergedSection);
  onNavigate?.(resolved.workspaceKey);
  return resolved.workspaceKey;
}
