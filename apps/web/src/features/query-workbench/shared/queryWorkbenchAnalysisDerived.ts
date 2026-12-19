/**
 * 纯派生状态计算函数 —— 从 useQueryWorkbenchAnalysisState (771行) 中提取。
 *
 * 设计原则：
 * - 所有函数均为纯函数（无副作用、无 React hooks）
 * - 函数保持引用透明，可独立单测
 * - 保留原始 useMemo 的语义，调用方在 useMemo 中包裹即可
 */

import type {
  QuerySession,
  QuerySessionBriefing,
  QuerySessionFeedback,
  SqlDraftStep,
} from "../../../types/api";
import {
  formatApprovalAttentionLabel,
  formatLatencyStageLabel,
  formatRepairCategory,
  readBooleanMetric,
  readNumericMetric,
  readRecordMetric,
  readStringMetric,
} from "./queryWorkbenchDiagnostics";
import { formatQueryWorkbenchDisplayText } from "./queryWorkbenchDisplayText";
import type {
  ApprovalChecklistItem,
  ApprovalDiagnosticMetrics,
  ChartSelectionFilter,
  FocusStat,
  QuickFollowFocusItem,
  SessionDiagnosticMetrics,
  SessionTimingMetrics,
} from "./queryWorkbenchShared";
type BriefingMetrics = QuerySessionBriefing["metrics"] | null | undefined;

// ---------------------------------------------------------------------------
// Timing / Diagnostic / Approval  Metrics
// ---------------------------------------------------------------------------

export function deriveSessionTimingMetrics(
  briefingMetrics: BriefingMetrics,
  executionElapsedMs: number | null | undefined,
): SessionTimingMetrics {
  return {
    endToEndMs: readNumericMetric(briefingMetrics, "end_to_end_elapsed_ms"),
    understandingMs: readNumericMetric(briefingMetrics, "time_to_understanding_ms"),
    sqlDraftMs: readNumericMetric(briefingMetrics, "time_to_sql_draft_ms"),
    firstResultMs: readNumericMetric(briefingMetrics, "time_to_first_result_ms"),
    completionMs: readNumericMetric(briefingMetrics, "time_to_completion_ms"),
    approvalWaitMs: readNumericMetric(briefingMetrics, "approval_wait_ms"),
    executionMs: readNumericMetric(briefingMetrics, "execution_elapsed_ms") ?? executionElapsedMs ?? undefined,
    withinTargetSqlDraft: readBooleanMetric(briefingMetrics, "within_target_sql_draft"),
    withinTargetFirstResult: readBooleanMetric(briefingMetrics, "within_target_first_result"),
    withinTargetCompletion: readBooleanMetric(briefingMetrics, "within_target_completion"),
  };
}

export function deriveSessionDiagnosticMetrics(
  briefingMetrics: BriefingMetrics,
  repairAttemptsLength: number,
): SessionDiagnosticMetrics {
  const metrics = briefingMetrics as Record<string, unknown> | null | undefined;
  const latestRepairCategories =
    Array.isArray(metrics?.latest_repair_categories)
      ? (metrics!.latest_repair_categories as unknown[]).filter(
          (item): item is string => typeof item === "string" && Boolean(item),
        )
      : [];

  return {
    repairAttemptCount: readNumericMetric(briefingMetrics, "repair_attempt_count") ?? repairAttemptsLength,
    preflightRepairAttemptCount: readNumericMetric(briefingMetrics, "preflight_repair_attempt_count") ?? 0,
    runtimeRepairAttemptCount: readNumericMetric(briefingMetrics, "runtime_repair_attempt_count") ?? 0,
    repairCategoryCounts: readRecordMetric(metrics, "repair_category_counts"),
    topRepairCategory: readStringMetric(metrics, "top_repair_category"),
    failureErrorType: readStringMetric(metrics, "failure_error_type"),
    failureMessage: readStringMetric(metrics, "failure_message"),
    dominantLatencyStage: readStringMetric(metrics, "dominant_latency_stage"),
    dominantLatencyLabel:
      readStringMetric(metrics, "dominant_latency_stage_label") ??
      formatLatencyStageLabel(readStringMetric(metrics, "dominant_latency_stage")),
    dominantLatencyMs: readNumericMetric(briefingMetrics, "dominant_latency_ms"),
    latestRepairStatus: readStringMetric(metrics, "latest_repair_status"),
    latestRepairTrigger: readStringMetric(metrics, "latest_repair_trigger"),
    latestRepairCategories,
  };
}

export function deriveApprovalDiagnosticMetrics(
  briefingMetrics: BriefingMetrics,
  steps: SqlDraftStep[],
): ApprovalDiagnosticMetrics {
  const targetTableCount = new Set(steps.flatMap((step) => step.target_tables)).size;
  const highRiskStepCount = steps.filter((step) => step.risk_level === "high").length;
  const highScanStepCount = steps.filter((step) => step.estimated_scan_level === "high").length;
  const sensitiveStepCount = steps.filter((step) => (step.sensitive_fields ?? []).length > 0).length;
  const sensitiveFieldCount = steps.reduce((total, step) => total + (step.sensitive_fields ?? []).length, 0);
  const runtimeBindingStepCount = steps.filter((step) => (step.runtime_bindings ?? []).length > 0).length;
  const runtimeBindingCount = steps.reduce((total, step) => total + (step.runtime_bindings ?? []).length, 0);
  const joinPathRiskStepCount = steps.filter((step) =>
    (step.risk_summary ?? []).some((item) => item.includes("未找到可用关联路径")),
  ).length;
  const attentionLevel = readStringMetric(briefingMetrics, "approval_attention_level");

  return {
    reviewRequired: readBooleanMetric(briefingMetrics, "approval_review_required") ?? false,
    attentionLevel,
    attentionLabel:
      readStringMetric(briefingMetrics, "approval_attention_level_label") ?? formatApprovalAttentionLabel(attentionLevel),
    stepCount: readNumericMetric(briefingMetrics, "approval_step_count") ?? steps.length,
    targetTableCount: readNumericMetric(briefingMetrics, "approval_target_table_count") ?? targetTableCount,
    highRiskStepCount: readNumericMetric(briefingMetrics, "approval_high_risk_step_count") ?? highRiskStepCount,
    highScanStepCount: readNumericMetric(briefingMetrics, "approval_high_scan_step_count") ?? highScanStepCount,
    sensitiveStepCount: readNumericMetric(briefingMetrics, "approval_sensitive_step_count") ?? sensitiveStepCount,
    sensitiveFieldCount: readNumericMetric(briefingMetrics, "approval_sensitive_field_count") ?? sensitiveFieldCount,
    runtimeBindingStepCount:
      readNumericMetric(briefingMetrics, "approval_runtime_binding_step_count") ?? runtimeBindingStepCount,
    runtimeBindingCount: readNumericMetric(briefingMetrics, "approval_runtime_binding_count") ?? runtimeBindingCount,
    joinPathRiskStepCount:
      readNumericMetric(briefingMetrics, "approval_join_path_risk_step_count") ?? joinPathRiskStepCount,
  };
}

// ---------------------------------------------------------------------------
// Text / Label  Derivations
// ---------------------------------------------------------------------------

type ExecutionDatasetItem = NonNullable<NonNullable<QuerySession["execution_result"]>["datasets"]>[number];

export function deriveQuickFollowFocus(topDataset: ExecutionDatasetItem | undefined): QuickFollowFocusItem[] {
  if (!topDataset?.rows?.length) return [];
  const row = topDataset.rows[0];
  return topDataset.columns
    .filter((column) => typeof row[column] === "string" && !(topDataset.masked_fields ?? []).includes(column))
    .slice(0, 2)
    .map((column) => ({
      label: `${String(row[column])}`,
      dimension: column,
      value: String(row[column]),
    }));
}

export function deriveRepairHotspotSummary(repairCategoryCounts: Record<string, number>): string {
  const sorted = Object.entries(repairCategoryCounts)
    .filter((entry) => entry[1] > 0)
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0], "zh-CN"))
    .slice(0, 3);
  if (sorted.length === 0) return "当前还没有明显修复热点。";
  return sorted.map(([category, count]) => `${formatRepairCategory(category)} ${count} 次`).join("，");
}

export function deriveLatestRepairSummary(latestRepairCategories: string[]): string {
  if (latestRepairCategories.length === 0) return "当前没有额外修复分类记录。";
  return latestRepairCategories.map((category) => formatRepairCategory(category)).join(" / ");
}

export function deriveCurrentSqlText(steps: SqlDraftStep[]): string {
  if (steps.length === 0) return "";
  return steps.map((step, index) => `-- Step ${index + 1}: ${step.step_id}\n${step.sql}`).join("\n\n");
}

export function deriveCurrentInsightText(insightReport: QuerySession["insight_report"] | null | undefined): string {
  if (!insightReport) return "";
  const sections = [
    insightReport.summary,
    ...(insightReport.current_state ?? []).map((item) => item.statement),
    ...(insightReport.comparison ?? []).map((item) => item.statement),
    ...(insightReport.anomalies ?? []).map((item) => item.statement),
    ...(insightReport.reasons ?? []).map((item) => item.statement),
    ...(insightReport.suggestions ?? []).map((item) => item.statement),
  ].filter((item): item is string => Boolean(item));
  return sections.join("\n");
}

export function deriveTopInsightStatement(insightReport: QuerySession["insight_report"] | null | undefined): string {
  if (!insightReport) return "等待洞察结论";
  return insightReport.current_state?.[0]?.statement ?? insightReport.summary ?? "等待洞察结论";
}

export function deriveInsightPreviewItems(insightReport: QuerySession["insight_report"] | null | undefined): string[] {
  if (!insightReport) return [];
  return [
    ...(insightReport.current_state ?? []).map((item) => item.statement),
    ...(insightReport.comparison ?? []).map((item) => item.statement),
    ...(insightReport.anomalies ?? []).map((item) => item.statement),
  ]
    .filter((item) => Boolean(item))
    .slice(0, 3);
}

// ---------------------------------------------------------------------------
// Approval Checklist
// ---------------------------------------------------------------------------

export function deriveApprovalChecklistItems(
  activeSession: QuerySession | undefined,
  sessionBriefing: QuerySessionBriefing | null,
  sessionDiagnosticMetrics: SessionDiagnosticMetrics,
  approvalDiagnosticMetrics: ApprovalDiagnosticMetrics,
): ApprovalChecklistItem[] {
  if (!activeSession || activeSession.status !== "approval_pending") return [];

  const nonApprovalBlockers = (sessionBriefing?.blockers ?? []).filter((item) => item.key !== "approval");

  return [
    {
      key: "repair",
      label: "预修复与稳定性",
      status: sessionDiagnosticMetrics.repairAttemptCount > 0 ? "in_progress" : "done",
      detail:
        sessionDiagnosticMetrics.repairAttemptCount > 0
          ? `审批前已记录 ${sessionDiagnosticMetrics.preflightRepairAttemptCount} 次预修复，热点集中在 ${formatRepairCategory(sessionDiagnosticMetrics.topRepairCategory)}。`
          : "当前没有额外预修复记录，草案稳定性风险相对较低。",
    },
    {
      key: "risk",
      label: "扫描与敏感风险",
      status:
        approvalDiagnosticMetrics.highRiskStepCount > 0 ||
        approvalDiagnosticMetrics.highScanStepCount > 0 ||
        approvalDiagnosticMetrics.sensitiveFieldCount > 0
          ? "blocked"
          : "done",
      detail:
        approvalDiagnosticMetrics.highRiskStepCount > 0 ||
        approvalDiagnosticMetrics.highScanStepCount > 0 ||
        approvalDiagnosticMetrics.sensitiveFieldCount > 0
          ? `当前有 ${approvalDiagnosticMetrics.highRiskStepCount} 个高风险步骤、${approvalDiagnosticMetrics.highScanStepCount} 个高扫描步骤，涉及 ${approvalDiagnosticMetrics.sensitiveFieldCount} 个敏感字段，需要先确认再执行。`
          : "当前没有高风险扫描或敏感字段告警，可以更放心地进入真实执行。",
    },
    {
      key: "scope",
      label: "执行范围与绑定",
      status: approvalDiagnosticMetrics.stepCount > 0 ? "done" : "pending",
      detail:
        approvalDiagnosticMetrics.stepCount > 0
          ? `本轮将执行 ${approvalDiagnosticMetrics.stepCount} 个步骤，覆盖 ${approvalDiagnosticMetrics.targetTableCount} 张表，存在 ${approvalDiagnosticMetrics.runtimeBindingCount} 个运行时绑定，请确认业务口径与范围。`
          : "当前还没有足够的草案信息来判断执行范围。",
    },
    {
      key: "blockers",
      label: "审批前提醒",
      status: nonApprovalBlockers.length > 0 ? "blocked" : "in_progress",
      detail:
        nonApprovalBlockers.length > 0
          ? nonApprovalBlockers.map((item) => item.title).join("；")
          : formatQueryWorkbenchDisplayText(
              sessionBriefing?.next_actions?.[0]?.reason ?? "确认以上检查项后即可批准执行，进入结果、图表和洞察阶段。",
            ),
    },
  ];
}

// ---------------------------------------------------------------------------
// Focus Stats
// ---------------------------------------------------------------------------

export function deriveFocusStats(
  analysisWorkspaceFocus: { title: string; detail: string },
  quickFollowFocus: QuickFollowFocusItem[],
  chartFilters: ChartSelectionFilter[],
  chartFilterLabel: string,
  feedbackEntries: QuerySessionFeedback[],
  hasExecutionDatasets: boolean,
  visualizationPreferenceCount: number,
): FocusStat[] {
  const quickFocus = quickFollowFocus[0];
  return [
    {
      key: "workspace",
      label: "当前焦点",
      value: analysisWorkspaceFocus.title,
      detail: analysisWorkspaceFocus.detail,
    },
    {
      key: "follow-up",
      label: "快速追问",
      value: quickFocus
        ? `${quickFocus.dimension}=${quickFocus.label}`
        : hasExecutionDatasets
          ? "等待下一步钻取焦点"
          : "结果返回后生成焦点",
      detail: quickFocus
        ? "可直接把结果中的关键维度转成下一轮问题。"
        : hasExecutionDatasets
          ? "先点选图表或从结果里选择维度，再继续自然语言追问。"
          : "先跑出可用结果，再继续做下钻分析。",
    },
    {
      key: "filters",
      label: "结果联动",
      value:
        chartFilters.length > 0
          ? `${chartFilters.length} 个筛选已生效`
          : hasExecutionDatasets
            ? "当前是全局结果视图"
            : "暂未进入结果画布",
      detail:
        chartFilters.length > 0
          ? chartFilterLabel
          : hasExecutionDatasets
            ? "点击图表点位可快速缩小分析范围。"
            : "执行完成后可使用图表联动分析。",
    },
    {
      key: "feedback",
      label: "反馈回流",
      value:
        feedbackEntries.length > 0
          ? `${feedbackEntries.length} 条反馈已沉淀`
          : hasExecutionDatasets
            ? "建议补 1 条真实反馈"
            : "等待结果后再收集反馈",
      detail:
        feedbackEntries.length > 0
          ? visualizationPreferenceCount > 0
            ? `${visualizationPreferenceCount} 条图表偏好已记录，可继续检查训练运营闭环。`
            : "当前已有结果反馈，可继续汇总到训练运营里的反馈与治理链。"
          : hasExecutionDatasets
            ? "接受、修订或图表偏好至少补一类，后续优化链才会有真实信号。"
            : "先完成当前主链，再进入反馈回流。",
    },
  ];
}
