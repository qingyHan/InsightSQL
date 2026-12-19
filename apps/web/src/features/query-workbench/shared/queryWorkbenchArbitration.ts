export interface ArbitrationRejectionEvent {
  slot: string;
  reason: string;
  message?: string;
  action?: string;
  decisionSource?: string;
  resolutionCode?: string;
}

const ARBITRATION_SLOT_LABELS: Record<string, string> = {
  intent_type: "意图",
  business_object: "业务对象",
  metrics: "指标",
  dimensions: "维度",
  filters: "过滤条件",
  time_range: "时间范围",
  granularity: "时间粒度",
  ranking_order: "排序方向",
  result_limit: "结果限制",
  comparison: "对比方式",
  visualization_hint: "可视化偏好",
};

const ARBITRATION_REJECTION_REASON_LABELS: Record<string, string> = {
  ambiguous_reason_without_dimension: "原因类问题未指明拆解维度",
  existing_time_range: "已有时间证据，未覆盖",
  missing_time_evidence: "缺少时间证据",
  share_of_total_ranking_truncation: "占比排序不截断结果",
  share_of_total_non_share_aggregation: "非占比聚合未采纳",
  implicit_global_top_one: "未显式要求 Top1",
  ranking_aggregation_downgrade: "排序聚合被降级",
  missing_metric_filter_evidence: "缺少指标过滤证据",
};

export function extractArbitrationRejectionEvents(
  trace: Record<string, unknown> | null | undefined
): ArbitrationRejectionEvent[] {
  if (!isRecord(trace)) {
    return [];
  }

  const events: ArbitrationRejectionEvent[] = [];
  const contract = trace.llm_arbitration_contract;
  if (isRecord(contract)) {
    events.push(...readRejectionEvents(contract.rejection_events));
  }

  const decisions = trace.llm_arbitration_decisions;
  if (Array.isArray(decisions)) {
    for (const decision of decisions) {
      if (!isRecord(decision)) {
        continue;
      }
      const slot = readString(decision.slot);
      const action = readString(decision.action);
      const decisionSource = readString(decision.decision_source);
      const resolutionCode = readString(decision.resolution_code);
      const decisionEvents = readRejectionEvents(decision.rejection_events).map((event) => ({
        ...event,
        slot: event.slot || slot || event.slot,
        action,
        decisionSource,
        resolutionCode,
      }));
      events.push(...decisionEvents);
    }
  }

  return dedupeRejectionEvents(events).slice(0, 8);
}

export function summarizeArbitrationRejectionEvent(event: ArbitrationRejectionEvent) {
  const slot = formatArbitrationSlotLabel(event.slot);
  const reason = formatArbitrationRejectionReason(event.reason);
  return event.message ? `${slot}：${reason} - ${event.message}` : `${slot}：${reason}`;
}

export function formatArbitrationSlotLabel(slot: string) {
  return ARBITRATION_SLOT_LABELS[slot] ?? slot;
}

export function formatArbitrationRejectionReason(reason: string) {
  return ARBITRATION_REJECTION_REASON_LABELS[reason] ?? reason;
}

function readRejectionEvents(value: unknown): ArbitrationRejectionEvent[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const events: ArbitrationRejectionEvent[] = [];
  for (const item of value) {
    if (!isRecord(item)) {
      continue;
    }
    const slot = readString(item.slot);
    const reason = readString(item.reason);
    if (!slot || !reason) {
      continue;
    }
    const event: ArbitrationRejectionEvent = { slot, reason };
    const message = readString(item.message);
    if (message) {
      event.message = message;
    }
    events.push(event);
  }
  return events;
}

function dedupeRejectionEvents(events: ArbitrationRejectionEvent[]) {
  const indexByKey = new Map<string, number>();
  const deduped: ArbitrationRejectionEvent[] = [];
  for (const event of events) {
    const key = [event.slot, event.reason, event.message ?? ""].join("|");
    const existingIndex = indexByKey.get(key);
    if (existingIndex !== undefined) {
      deduped[existingIndex] = { ...deduped[existingIndex], ...event };
      continue;
    }
    indexByKey.set(key, deduped.length);
    deduped.push(event);
  }
  return deduped;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(value: unknown) {
  return typeof value === "string" && value.trim() ? value : undefined;
}
