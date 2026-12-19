import type { QueryEvent } from "../../../types/api";
import { formatRuntimeFeedbackProvider } from "../../../utils/runtimeFeedbackLabels";
import { formatQuerySessionStatusLabel } from "./queryWorkbenchShared";

export interface PipelineStagePayload {
  stage: string;
  status: string;
  module?: string;
  message?: string;
  summary: Record<string, unknown>;
  metrics: Record<string, unknown>;
  warnings: string[];
  guardFlags: Record<string, unknown>[];
  repairHints: Record<string, unknown>[];
  traceId?: string;
  inputSummary: Record<string, unknown>;
  outputSummary: Record<string, unknown>;
  evidenceRefs: Record<string, unknown>[];
  riskFlags: Record<string, unknown>[];
  durationMs?: number;
  visibleLevel?: string;
  error?: Record<string, unknown> | null;
  userSummary?: string;
  technicalDetail: Record<string, unknown>;
  timestamp?: string;
}

const PIPELINE_STAGE_LABELS: Record<string, string> = {
  understanding: "理解",
  role_scope: "权限范围",
  grounding: "语义定位",
  planning: "查询规划",
  sql_generation: "SQL 草案",
  preflight: "执行前检查",
  approval: "审批等待",
  execution_prepare: "执行准备",
  execution: "SQL 执行",
  repair: "自动修复",
  post_processing: "结果后处理",
  visualization: "可视化",
  insight: "洞察生成",
};

const PIPELINE_STATUS_LABELS: Record<string, string> = {
  started: "开始",
  succeeded: "完成",
  failed: "失败",
  skipped: "跳过",
  pending: "等待",
};

export function isPipelineStageEvent(event: QueryEvent) {
  return event.event_type === "pipeline_stage" && parsePipelineStageEvent(event) !== null;
}

export function parsePipelineStageEvent(event: QueryEvent): PipelineStagePayload | null {
  if (event.event_type !== "pipeline_stage" || !isRecord(event.payload)) {
    return null;
  }
  const stage = readString(event.payload.stage);
  const status = readString(event.payload.status);
  if (!stage || !status) {
    return null;
  }
  return {
    stage,
    status,
    module: readString(event.payload.module),
    message: readString(event.payload.message),
    summary: readRecord(event.payload.summary),
    metrics: readRecord(event.payload.metrics),
    warnings: readStringList(event.payload.warnings),
    guardFlags: readRecordList(event.payload.guard_flags),
    repairHints: readRecordList(event.payload.repair_hints),
    traceId: readString(event.payload.trace_id),
    inputSummary: readRecord(event.payload.input_summary),
    outputSummary: readRecord(event.payload.output_summary),
    evidenceRefs: readRecordList(event.payload.evidence_refs),
    riskFlags: readRecordList(event.payload.risk_flags),
    durationMs: readNumber(event.payload.duration_ms),
    visibleLevel: readString(event.payload.visible_level),
    error: isRecord(event.payload.error) ? event.payload.error : null,
    userSummary: readString(event.payload.user_summary),
    technicalDetail: readRecord(event.payload.technical_detail),
    timestamp: readString(event.payload.timestamp) ?? event.timestamp,
  };
}

export function extractPipelineStageEvents(events: QueryEvent[]) {
  return events
    .map((event) => parsePipelineStageEvent(event))
    .filter((event): event is PipelineStagePayload => event !== null)
    .reverse();
}

export function summarizePipelineStageEvent(event: QueryEvent, index: number) {
  const parsed = parsePipelineStageEvent(event);
  if (!parsed) {
    return `${event.timestamp ?? index} - pipeline_stage`;
  }
  return `${parsed.timestamp ?? event.timestamp ?? index} - ${formatPipelineStageLabel(parsed.stage)} ${formatPipelineStatusLabel(parsed.status)}${parsed.module ? ` / ${parsed.module}` : ""}${parsed.message ? ` - ${parsed.message}` : ""}`;
}

export function formatPipelineStageLabel(stage: unknown) {
  const normalizedStage = readString(stage);
  if (!normalizedStage || normalizedStage === "unknown") {
    return "未记录";
  }
  return PIPELINE_STAGE_LABELS[normalizedStage] ?? normalizedStage;
}

export function formatPipelineStatusLabel(status: unknown) {
  const normalizedStatus = readString(status);
  if (!normalizedStatus || normalizedStatus === "unknown") {
    return "未记录";
  }
  return PIPELINE_STATUS_LABELS[normalizedStatus] ?? normalizedStatus;
}

export function pipelineStageColor(status: string) {
  if (status === "failed") return "red";
  if (status === "pending") return "gold";
  if (status === "succeeded") return "green";
  if (status === "skipped") return "gray";
  return "blue";
}

export function summarizeLiveEvent(event: QueryEvent, index: number) {
  if (isPipelineStageEvent(event)) {
    return summarizePipelineStageEvent(event, index);
  }
  if (event.event_type === "llm_stage_trace") {
    const model = readString(event.payload.model) ?? "未记录";
    const usedFallback = event.payload.used_fallback === true;
    const routeStatus = usedFallback ? "回退链路" : "直接链路";
    return `${event.timestamp ?? index} - ${formatPipelineStageLabel(event.payload.stage)} -> ${formatRuntimeFeedbackProvider(
      event.payload.provider,
    )}（${routeStatus}） / ${model}`;
  }
  if (event.event_type === "repair_attempts_updated") {
    const attempts = Array.isArray(event.payload.attempts) ? event.payload.attempts.length : 0;
    return `${event.timestamp ?? index} - repair_attempts_updated (${attempts} 次)`;
  }
  if (event.event_type === "state_transition") {
    return `${event.timestamp ?? index} - 状态切换 -> ${formatQuerySessionStatusLabel(event.payload.to_status)}`;
  }
  return `${event.timestamp ?? index} - ${event.event_type}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(value: unknown) {
  return typeof value === "string" && value.trim() ? value : undefined;
}

function readRecord(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {};
}

function readNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function readRecordList(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter(isRecord);
}

function readStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}
