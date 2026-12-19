export type CardSize = "default" | "small";

const QUERY_SESSION_STATUS_LABELS: Record<string, string> = {
  created: "已创建",
  understanding: "理解中",
  clarify_pending: "待澄清",
  planned: "已规划",
  sql_draft_ready: "SQL 草案就绪",
  approval_pending: "待审批",
  executing: "执行中",
  post_processing: "结果处理中",
  visualizing: "生成图表中",
  insight_generating: "生成洞察中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
  archived: "已归档",
  unknown: "未知状态",
};

export function formatQuerySessionStatusLabel(status: unknown, fallback = "未记录") {
  if (typeof status !== "string" || status.trim().length === 0) {
    return fallback;
  }
  const normalizedStatus = status.trim();
  return QUERY_SESSION_STATUS_LABELS[normalizedStatus] ?? normalizedStatus;
}

export type HistoryFocus =
  | "all"
  | "attention"
  | "slow"
  | "repair_pressure"
  | "approval_wait"
  | "approval_review"
  | "runtime_binding";

export type HistoryScope = "all" | "root" | "follow_up";

export type LeftRailView = "compose" | "history";

export type WorkspaceView = "overview" | "canvas" | "operations" | "feedback";

export interface ChartSelectionFilter {
  dimension: string;
  value: string;
  sourceChartTitle: string;
  targetDimension?: string;
  suggestedQuestion?: string;
}

export interface QuickFollowFocusItem {
  label: string;
  dimension: string;
  value: string;
}

export interface HistoryFocusSummary {
  attention: number;
  slow: number;
  repairPressure: number;
  approvalWait: number;
  approvalReview: number;
  runtimeBinding: number;
}

export interface HistoryAdvancedFilterSummaryItem {
  key: string;
  label: string;
}

export interface HistoryStatusPillItem {
  key: string;
  label: string;
  count: number;
}

export interface SessionTriageCard {
  key: string;
  eyebrow: string;
  count: number;
  title: string;
  description: string;
  focus: HistoryFocus;
  status: string;
  workspaceView: WorkspaceView;
}

export interface SessionDiagnosticsSummary {
  completionMs?: number;
  repairAttemptCount: number;
  topRepairCategory?: string;
  failureErrorType?: string | null;
  dominantLatencyLabel?: string;
  dominantLatencyMs?: number;
  isSlowCompletion: boolean;
  hasRepairPressure: boolean;
  approvalReviewRequired: boolean;
  approvalAttentionLevel: string;
  approvalAttentionLabel: string;
  hasLongApprovalWait: boolean;
  approvalWaitMs?: number;
  approvalRuntimeBindingCount: number;
}

export interface PriorityAction {
  title: string;
  description: string;
  label: string;
  onAction: () => void;
}

export interface SecondaryAction {
  label: string;
  detail: string;
  onAction: () => void;
}

export interface ProgressItem {
  key: string;
  label: string;
  status: string;
  detail: string;
}

export interface FocusStat {
  key: string;
  label: string;
  value: string;
  detail: string;
}

export interface AnalysisWorkspaceFocus {
  title: string;
  detail: string;
}

export interface ApprovalChecklistItem {
  key: string;
  label: string;
  status: string;
  detail: string;
}

export interface SessionTimingMetrics {
  endToEndMs?: number;
  understandingMs?: number;
  sqlDraftMs?: number;
  firstResultMs?: number;
  completionMs?: number;
  approvalWaitMs?: number;
  executionMs?: number;
  withinTargetSqlDraft?: boolean;
  withinTargetFirstResult?: boolean;
  withinTargetCompletion?: boolean;
}

export interface SessionDiagnosticMetrics {
  repairAttemptCount: number;
  preflightRepairAttemptCount: number;
  runtimeRepairAttemptCount: number;
  repairCategoryCounts: Record<string, number>;
  topRepairCategory?: string;
  failureErrorType?: string | null;
  failureMessage?: string;
  dominantLatencyStage?: string;
  dominantLatencyLabel?: string;
  dominantLatencyMs?: number;
  latestRepairStatus?: string;
  latestRepairTrigger?: string;
  latestRepairCategories: string[];
}

export interface ApprovalDiagnosticMetrics {
  reviewRequired: boolean;
  attentionLevel?: string;
  attentionLabel?: string;
  stepCount: number;
  targetTableCount: number;
  highRiskStepCount: number;
  highScanStepCount: number;
  sensitiveStepCount: number;
  sensitiveFieldCount: number;
  runtimeBindingStepCount: number;
  runtimeBindingCount: number;
  joinPathRiskStepCount: number;
}
