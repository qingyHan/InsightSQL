import type { QueryEvent, QuerySession } from "../../../types/api";
import {
  extractPipelineStageEvents,
  pipelineStageColor,
  type PipelineStagePayload,
} from "../shared";

export function buildEventTypeOptions(liveEvents: QueryEvent[]) {
  return Array.from(new Set(liveEvents.map((event) => event.event_type).filter(Boolean)))
    .sort()
    .map((eventType) => ({ label: eventType, value: eventType }));
}

export function filterAndSortPipelineStageEvents(
  events: PipelineStagePayload[],
  search: string,
  statusFilter: string,
  riskFirst: boolean,
) {
  return events
    .filter((event) => pipelineStageMatches(event, search, statusFilter))
    .sort((a, b) => pipelineStageSortScore(b, riskFirst) - pipelineStageSortScore(a, riskFirst));
}

export function filterAndSortLiveEvents(
  events: QueryEvent[],
  search: string,
  eventTypeFilter: string,
  riskFirst: boolean,
  renderLiveEventSummary: (event: QueryEvent, index: number) => string,
) {
  return events
    .filter((event, index) =>
      liveEventMatches(event, index, search, eventTypeFilter, renderLiveEventSummary),
    )
    .sort((a, b) => liveEventSortScore(b, riskFirst) - liveEventSortScore(a, riskFirst));
}

export function liveEventColor(event: QueryEvent) {
  if (event.event_type === "execution_failed") {
    return "red";
  }
  if (event.event_type === "repair_attempts_updated") {
    return "gold";
  }
  if (event.event_type === "llm_stage_trace") {
    if (event.payload.used_fallback === true) {
      return "orange";
    }
    return event.payload.provider === "local" ? "green" : "blue";
  }
  if (event.event_type === "pipeline_stage") {
    const [pipelineEvent] = extractPipelineStageEvents([event]);
    return pipelineEvent ? pipelineStageColor(pipelineEvent.status) : "blue";
  }
  return "blue";
}

export function compactRecordEntries(record: Record<string, unknown>) {
  return Object.entries(record)
    .map(([key, value]) => [key, readDisplayValue(value)] as [string, string | undefined])
    .filter((entry): entry is [string, string] => Boolean(entry[1]))
    .slice(0, 5);
}

export function readDisplayValue(value: unknown): string | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  if (typeof value === "string") {
    return value.trim() || undefined;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (Array.isArray(value)) {
    return value.length > 0 ? `${value.length} 项` : undefined;
  }
  if (typeof value === "object") {
    return Object.keys(value).length > 0 ? `${Object.keys(value).length} 项` : undefined;
  }
  return undefined;
}

export function repairTaxonomyEntries(
  taxonomy: NonNullable<QuerySession["repair_attempts"]>[number]["repair_taxonomy"],
): Array<[string, string]> {
  if (!taxonomy || typeof taxonomy !== "object") {
    return [];
  }
  const failure = readRecordValue(taxonomy.failure);
  const repair = readRecordValue(taxonomy.repair);
  const outcome = readRecordValue(taxonomy.outcome);
  return [
    ["failure", readDisplayValue(failure.family)],
    ["layer", readDisplayValue(repair.layer)],
    ["primary", readDisplayValue(repair.primary_category)],
    ["retryable", readDisplayValue(outcome.retryable)],
    ["user_input", readDisplayValue(outcome.needs_user_input)],
  ].filter((entry): entry is [string, string] => Boolean(entry[1]));
}

export function pipelineStageGuardCodes(event: PipelineStagePayload) {
  return event.guardFlags.map((item) => readDisplayValue(item.code)).filter(Boolean);
}

export function pipelineStageRepairStrategies(event: PipelineStagePayload) {
  return event.repairHints
    .map((item) => readDisplayValue(item.strategy ?? item.reason ?? item.message))
    .filter(Boolean);
}

function pipelineStageMatches(event: PipelineStagePayload, search: string, statusFilter: string) {
  if (statusFilter !== "all" && event.status !== statusFilter) {
    return false;
  }
  const query = search.trim().toLowerCase();
  if (!query) {
    return true;
  }
  return pipelineStageSearchText(event).includes(query);
}

function pipelineStageSearchText(event: PipelineStagePayload) {
  return [
    event.stage,
    event.status,
    event.module,
    event.message,
    event.warnings.join(" "),
    ...event.guardFlags.map((item) => readDisplayValue(item.code)),
    ...event.repairHints.map((item) =>
      readDisplayValue(item.strategy ?? item.reason ?? item.message),
    ),
    ...compactRecordEntries(event.summary).map(([key, value]) => `${key} ${value}`),
    ...compactRecordEntries(event.metrics).map(([key, value]) => `${key} ${value}`),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

function pipelineStageSortScore(event: PipelineStagePayload, riskFirst: boolean) {
  if (!riskFirst) {
    return 0;
  }
  let score = 0;
  if (event.status === "failed") {
    score += 100;
  }
  if (event.status === "pending") {
    score += 40;
  }
  score += Math.min(event.warnings.length, 5) * 10;
  score += Math.min(event.guardFlags.length, 5) * 8;
  score += Math.min(event.repairHints.length, 5) * 6;
  return score;
}

function liveEventMatches(
  event: QueryEvent,
  index: number,
  search: string,
  eventTypeFilter: string,
  renderLiveEventSummary: (event: QueryEvent, index: number) => string,
) {
  if (eventTypeFilter !== "all" && event.event_type !== eventTypeFilter) {
    return false;
  }
  const query = search.trim().toLowerCase();
  if (!query) {
    return true;
  }
  return liveEventSearchText(event, index, renderLiveEventSummary).includes(query);
}

function liveEventSearchText(
  event: QueryEvent,
  index: number,
  renderLiveEventSummary: (event: QueryEvent, index: number) => string,
) {
  return [
    event.event_type,
    event.timestamp,
    renderLiveEventSummary(event, index),
    JSON.stringify(event.payload ?? {}),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

function liveEventSortScore(event: QueryEvent, riskFirst: boolean) {
  if (!riskFirst) {
    return 0;
  }
  if (event.event_type === "execution_failed") {
    return 100;
  }
  if (event.event_type === "repair_attempts_updated") {
    return 70;
  }
  if (event.event_type === "pipeline_stage") {
    const [pipelineEvent] = extractPipelineStageEvents([event]);
    return pipelineEvent ? pipelineStageSortScore(pipelineEvent, true) : 0;
  }
  if (event.event_type === "llm_stage_trace" && event.payload.used_fallback === true) {
    return 60;
  }
  return 0;
}

function readRecordValue(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}
