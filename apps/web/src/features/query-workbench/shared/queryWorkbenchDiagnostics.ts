import type { QuerySession } from "../../../types/api";
import type { HistoryFocus, SessionDiagnosticsSummary } from "./queryWorkbenchShared";

const REPAIR_CATEGORY_LABELS: Record<string, string> = {
  missing_table: "缺表切表",
  missing_column: "字段映射",
  join_path: "关联修复",
  runtime_binding: "绑定链修复",
  filter_relaxation: "过滤放宽",
  time_range_expand: "时间扩窗",
  conservative_regeneration: "保守重生成",
  other: "其他修复",
};

const LATENCY_STAGE_LABELS: Record<string, string> = {
  understanding: "问题理解",
  sql_draft: "SQL 草案",
  first_result: "首次结果",
  approval_wait: "审批等待",
  execution: "真实执行",
  completion: "完整完成",
};

const APPROVAL_ATTENTION_LABELS: Record<string, string> = {
  normal: "常规",
  low: "轻度关注",
  medium: "重点关注",
  high: "高风险",
};

export interface LocalSessionTiming {
  endToEndMs?: number;
  timeToUnderstandingMs?: number;
  timeToSqlDraftMs?: number;
  timeToFirstResultMs?: number;
  timeToCompletionMs?: number;
  approvalWaitMs?: number;
  executionMs?: number;
}

export interface LocalSessionDiagnostics extends SessionDiagnosticsSummary {
  preflightRepairCount: number;
  runtimeRepairCount: number;
  repairCategoryCounts: Record<string, number>;
  dominantLatencyStage?: string;
  approvalStepCount: number;
  approvalTargetTableCount: number;
  approvalHighRiskStepCount: number;
  approvalHighScanStepCount: number;
  approvalSensitiveStepCount: number;
  approvalSensitiveFieldCount: number;
  approvalRuntimeBindingStepCount: number;
  approvalJoinPathRiskStepCount: number;
  approvalCrossTableMetricStepCount: number;
  isAttention: boolean;
}

export function readNumericMetric(
  metrics: Record<string, number | string | boolean> | null | undefined,
  key: string
) {
  const value = metrics?.[key];
  return typeof value === "number" ? value : undefined;
}

export function readBooleanMetric(
  metrics: Record<string, number | string | boolean> | null | undefined,
  key: string
) {
  const value = metrics?.[key];
  return typeof value === "boolean" ? value : undefined;
}

export function readStringMetric(
  metrics: Record<string, unknown> | null | undefined,
  key: string
) {
  const value = metrics?.[key];
  return typeof value === "string" && value.trim() ? value : undefined;
}

export function readRecordMetric(
  metrics: Record<string, unknown> | null | undefined,
  key: string
) {
  const value = metrics?.[key];
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  return Object.fromEntries(
    Object.entries(value).filter((entry): entry is [string, number] => typeof entry[1] === "number")
  );
}

export function formatElapsedMetric(elapsedMs?: number) {
  if (typeof elapsedMs !== "number" || elapsedMs <= 0) {
    return "待记录";
  }
  if (elapsedMs < 1000) {
    return `${elapsedMs}ms`;
  }
  const seconds = elapsedMs / 1000;
  if (seconds < 60) {
    return `${seconds.toFixed(1)}s`;
  }
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${(seconds % 60).toFixed(1)}s`;
}

export function formatTargetStatus(withinTarget?: boolean) {
  if (withinTarget === undefined) {
    return "待记录";
  }
  return withinTarget ? "达标" : "未达标";
}

export function targetTagColor(withinTarget?: boolean) {
  if (withinTarget === undefined) {
    return "default";
  }
  return withinTarget ? "green" : "red";
}

export function formatRepairCategory(category?: string) {
  if (!category) {
    return "待识别";
  }
  return REPAIR_CATEGORY_LABELS[category] ?? category;
}

export function approvalAttentionTagColor(level?: string) {
  if (level === "high") {
    return "red";
  }
  if (level === "medium") {
    return "gold";
  }
  if (level === "low") {
    return "blue";
  }
  return "default";
}

export function formatLatencyStageLabel(stage?: string) {
  if (!stage) {
    return undefined;
  }
  return LATENCY_STAGE_LABELS[stage] ?? stage;
}

export function formatApprovalAttentionLabel(level?: string) {
  if (!level) {
    return undefined;
  }
  return APPROVAL_ATTENTION_LABELS[level] ?? level;
}

function parseTimestamp(value?: string) {
  if (!value) {
    return undefined;
  }
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? undefined : parsed;
}

function inferRepairCategories(strategy?: string, categories?: string[]) {
  if (Array.isArray(categories) && categories.length > 0) {
    return Array.from(new Set(categories.filter((item) => typeof item === "string" && Boolean(item))));
  }
  if (!strategy) {
    return [] as string[];
  }

  const inferred: string[] = [];
  if (strategy.includes("关联路径") || strategy.includes("关联维度的事实表") || strategy.includes("可执行的事实表")) {
    inferred.push("join_path");
  }
  if (
    strategy.includes("运行时绑定") ||
    strategy.includes("绑定字段") ||
    strategy.includes("前置步骤") ||
    strategy.includes("绑定占位符") ||
    strategy.includes("执行链闭环")
  ) {
    inferred.push("runtime_binding");
  }
  if (strategy.includes("映射为") || strategy.includes("映射到")) {
    inferred.push("missing_column");
  }
  if (strategy.includes("可用表")) {
    inferred.push("missing_table");
  }
  if (strategy.includes("过滤条件") || strategy.includes("追问过滤条件") || strategy.includes("维度字段")) {
    inferred.push("filter_relaxation");
  }
  if (strategy.includes("扩大时间窗口")) {
    inferred.push("time_range_expand");
  }
  if (strategy.includes("保守的 SQL")) {
    inferred.push("conservative_regeneration");
  }
  if (inferred.length === 0) {
    inferred.push("other");
  }
  return Array.from(new Set(inferred));
}

function topCounterKey(values: Record<string, number>) {
  const entries = Object.entries(values);
  if (entries.length === 0) {
    return undefined;
  }
  return entries.sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0], "zh-CN"))[0]?.[0];
}

export function buildLocalSessionTiming(session: QuerySession): LocalSessionTiming {
  const createdAt = parseTimestamp(session.created_at);
  const updatedAt = parseTimestamp(session.updated_at);
  if (createdAt === undefined || updatedAt === undefined) {
    return {
      endToEndMs: undefined,
      timeToUnderstandingMs: undefined,
      timeToSqlDraftMs: undefined,
      timeToFirstResultMs: undefined,
      timeToCompletionMs: undefined,
      approvalWaitMs: undefined,
      executionMs: session.execution_result?.elapsed_ms,
    };
  }

  const stateEvents = (session.state_history ?? [])
    .map((event) => ({
      toStatus: event.to_status,
      timestamp: parseTimestamp(event.timestamp),
    }))
    .filter((event): event is { toStatus: string; timestamp: number } => Boolean(event.toStatus) && event.timestamp !== undefined)
    .sort((left, right) => left.timestamp - right.timestamp);

  const transitionTimes: Record<string, number> = {};
  const statusDurations: Record<string, number> = {};
  const lastTimestamp = Math.max(createdAt, updatedAt);

  stateEvents.forEach((event, index) => {
    if (transitionTimes[event.toStatus] === undefined) {
      transitionTimes[event.toStatus] = event.timestamp;
    }
    const nextTimestamp = stateEvents[index + 1]?.timestamp ?? lastTimestamp;
    if (nextTimestamp >= event.timestamp) {
      statusDurations[event.toStatus] = nextTimestamp - event.timestamp;
    }
  });

  const elapsedTo = (...statuses: string[]) => {
    for (const status of statuses) {
      const timestamp = transitionTimes[status];
      if (timestamp !== undefined) {
        return Math.max(0, timestamp - createdAt);
      }
    }
    return undefined;
  };

  return {
    endToEndMs: Math.max(0, lastTimestamp - createdAt),
    timeToUnderstandingMs: elapsedTo("planned", "sql_draft_ready", "approval_pending", "clarify_pending"),
    timeToSqlDraftMs: elapsedTo("sql_draft_ready", "approval_pending"),
    timeToFirstResultMs: elapsedTo("post_processing", "visualizing", "insight_generating", "completed"),
    timeToCompletionMs: elapsedTo("completed"),
    approvalWaitMs: statusDurations.approval_pending,
    executionMs: session.execution_result?.elapsed_ms,
  };
}

export function buildLocalSessionDiagnostics(session: QuerySession): LocalSessionDiagnostics {
  const timing = buildLocalSessionTiming(session);
  const repairCategoryCounts: Record<string, number> = {};
  let preflightRepairCount = 0;
  let runtimeRepairCount = 0;
  const steps = session.sql_draft?.steps ?? [];
  const targetTableCount = new Set(steps.flatMap((step) => step.target_tables ?? [])).size;
  const highRiskStepCount = steps.filter((step) => step.risk_level === "high").length;
  const highScanStepCount = steps.filter((step) => step.estimated_scan_level === "high").length;
  const sensitiveStepCount = steps.filter((step) => (step.sensitive_fields?.length ?? 0) > 0).length;
  const sensitiveFieldCount = steps.reduce((total, step) => total + (step.sensitive_fields?.length ?? 0), 0);
  const runtimeBindingStepCount = steps.filter((step) => (step.runtime_bindings?.length ?? 0) > 0).length;
  const runtimeBindingCount = steps.reduce((total, step) => total + (step.runtime_bindings?.length ?? 0), 0);
  const joinPathRiskStepCount = steps.filter((step) =>
    (step.risk_summary ?? []).some((item) => item.includes("未找到可用关联路径"))
  ).length;
  const crossTableMetricStepCount = steps.filter((step) =>
    (step.risk_summary ?? []).some((item) => item.includes("多指标来自不同事实表"))
  ).length;

  for (const attempt of session.repair_attempts ?? []) {
    if (attempt.trigger === "preflight") {
      preflightRepairCount += 1;
    } else if (attempt.trigger === "runtime") {
      runtimeRepairCount += 1;
    }
    for (const category of inferRepairCategories(attempt.strategy ?? undefined, attempt.categories)) {
      repairCategoryCounts[category] = (repairCategoryCounts[category] ?? 0) + 1;
    }
  }

  const repairAttemptCount = session.repair_attempts?.length ?? 0;
  const completionMs = timing.timeToCompletionMs ?? (session.status === "completed" ? timing.endToEndMs : undefined);
  const approvalWaitMs = timing.approvalWaitMs;
  const topRepairCategory = topCounterKey(repairCategoryCounts);
  const latencyCandidates: Array<[string, number | undefined]> = [
    ["understanding", timing.timeToUnderstandingMs],
    ["sql_draft", timing.timeToSqlDraftMs],
    ["first_result", timing.timeToFirstResultMs],
    ["approval_wait", timing.approvalWaitMs],
    ["execution", timing.executionMs],
    ["completion", timing.timeToCompletionMs],
  ];
  const dominantLatency = latencyCandidates
    .filter((entry): entry is [string, number] => typeof entry[1] === "number")
    .sort((left, right) => right[1] - left[1])[0];
  const dominantLatencyStage = dominantLatency?.[0];
  const dominantLatencyMs = dominantLatency?.[1];
  const isSlowCompletion = typeof completionMs === "number" && completionMs > 25_000;
  const hasLongApprovalWait = typeof approvalWaitMs === "number" && approvalWaitMs > 5_000;
  const hasRepairPressure = runtimeRepairCount > 0 || repairAttemptCount >= 3;
  let approvalAttentionLevel: keyof typeof APPROVAL_ATTENTION_LABELS = "normal";
  if (highRiskStepCount > 0 || highScanStepCount > 0 || sensitiveFieldCount > 0 || joinPathRiskStepCount > 0) {
    approvalAttentionLevel = "high";
  } else if (runtimeBindingCount > 0 || crossTableMetricStepCount > 0 || targetTableCount >= 2) {
    approvalAttentionLevel = "medium";
  } else if (steps.length > 1) {
    approvalAttentionLevel = "low";
  }
  if (preflightRepairCount > 0 && (approvalAttentionLevel === "normal" || approvalAttentionLevel === "low")) {
    approvalAttentionLevel = "medium";
  }
  const approvalReviewRequired = approvalAttentionLevel === "medium" || approvalAttentionLevel === "high";
  const isAttention =
    session.status === "failed" || isSlowCompletion || hasLongApprovalWait || hasRepairPressure || approvalReviewRequired;

  return {
    repairAttemptCount,
    preflightRepairCount,
    runtimeRepairCount,
    repairCategoryCounts,
    topRepairCategory,
    completionMs,
    approvalWaitMs,
    failureErrorType: session.execution_result?.error_type,
    dominantLatencyStage,
    dominantLatencyLabel: dominantLatencyStage ? LATENCY_STAGE_LABELS[dominantLatencyStage] ?? dominantLatencyStage : undefined,
    dominantLatencyMs,
    isSlowCompletion,
    hasLongApprovalWait,
    hasRepairPressure,
    approvalReviewRequired,
    approvalAttentionLevel,
    approvalAttentionLabel: APPROVAL_ATTENTION_LABELS[approvalAttentionLevel],
    approvalStepCount: steps.length,
    approvalTargetTableCount: targetTableCount,
    approvalHighRiskStepCount: highRiskStepCount,
    approvalHighScanStepCount: highScanStepCount,
    approvalSensitiveStepCount: sensitiveStepCount,
    approvalSensitiveFieldCount: sensitiveFieldCount,
    approvalRuntimeBindingStepCount: runtimeBindingStepCount,
    approvalRuntimeBindingCount: runtimeBindingCount,
    approvalJoinPathRiskStepCount: joinPathRiskStepCount,
    approvalCrossTableMetricStepCount: crossTableMetricStepCount,
    isAttention,
  };
}

export function matchesHistoryFocus(
  diagnostics: LocalSessionDiagnostics | undefined,
  focus: HistoryFocus
) {
  if (!diagnostics || focus === "all") {
    return true;
  }
  if (focus === "attention") {
    return diagnostics.isAttention;
  }
  if (focus === "slow") {
    return diagnostics.isSlowCompletion;
  }
  if (focus === "repair_pressure") {
    return diagnostics.hasRepairPressure;
  }
  if (focus === "approval_wait") {
    return diagnostics.hasLongApprovalWait;
  }
  if (focus === "approval_review") {
    return diagnostics.approvalReviewRequired;
  }
  if (focus === "runtime_binding") {
    return diagnostics.approvalRuntimeBindingCount > 0;
  }
  return true;
}
