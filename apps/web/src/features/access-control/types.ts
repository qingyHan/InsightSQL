import type { AccessControlBriefing, AccessControlHandoff, AccessControlSummary, UserRole } from "../../types/api";

/**
 * AccessControlPanel 子组件共享 Props 接口
 */

export interface AccessControlPanelState {
  payload: AccessControlSummary | null;
  briefing: AccessControlBriefing | null;
  handoff: AccessControlHandoff | null;
  actorRole: UserRole;
}

export interface AccessControlPanelActions {
  onRefresh: () => Promise<void>;
  onNavigate?: (tabKey: string) => void;
}

/**
 * 当前角色卡片 Props
 */
export interface AccessControlActorCardProps {
  currentActor: Record<string, unknown>;
}

/**
 * 主阻塞卡片 Props
 */
export interface AccessControlBlockersCardProps {
  blockers: Record<string, unknown>[];
}

/**
 * LLM 数据外发卡片 Props
 */
export interface AccessControlLLMPolicyCardProps {
  llmDataPolicy: Record<string, unknown>;
  llmDataPolicySummary: Record<string, unknown>;
  llmPolicyStages: Record<string, unknown>[];
  llmPrinciples: string[];
  actorRole: UserRole;
  onOpenAudit?: () => void;
}

/**
 * 安全基线卡片 Props
 */
export interface AccessControlSecurityBaselineCardProps {
  securityBaseline: Record<string, unknown>;
  securityBaselineSummary: Record<string, unknown>;
  securityChecks: Record<string, unknown>[];
  deploymentModes: Record<string, unknown>[];
}

/**
 * 数据源权限卡片 Props
 */
export interface AccessControlDatasourcePoliciesCardProps {
  datasourcePolicies: Record<string, unknown>[];
}

/**
 * 角色矩阵卡片 Props
 */
export interface AccessControlRoleMatrixCardProps {
  roleMatrix: Record<string, unknown>[];
}

/**
 * 交接与导出卡片 Props
 */
export interface AccessControlHandoffCardProps {
  highlights: Record<string, unknown>[];
  handoffExportActions: Array<{
    key: string;
    label: string;
    onClick: () => void;
    type?: "dashed" | "default" | "link" | "primary" | "text";
  }>;
  onNavigate?: (tabKey: string) => void;
}

/**
 * 总览卡片 Props
 */
export interface AccessControlOverviewCardProps {
  overview: Record<string, unknown>;
  blockers: Record<string, unknown>[];
  summaryExportActions: Array<{
    key: string;
    label: string;
    onClick: () => void;
    type?: "dashed" | "default" | "link" | "primary" | "text";
  }>;
}
