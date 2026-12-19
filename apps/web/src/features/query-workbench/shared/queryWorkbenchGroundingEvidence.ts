export interface GroundingEvidenceSummary {
  totalCount: number;
  scopeCounts: Record<string, number>;
  statusCounts: Record<string, number>;
  sensitiveFieldCount: number;
  roleScopeAppliedFilterCount: number;
  roleScopeSkippedFilterCount: number;
  joinPathCount: number;
  trimmed: boolean;
  requiredTablesPreserved: boolean;
}

const GROUNDING_SCOPE_LABELS: Record<string, string> = {
  metric: "指标",
  dimension: "维度",
  filter: "过滤",
  time: "时间",
  sensitive_field: "敏感字段",
  role_scope: "角色范围",
  join_path: "关联路径",
  token_budget: "Token 预算",
};

const GROUNDING_STATUS_LABELS: Record<string, string> = {
  grounded: "已命中",
  missing_semantic_definition: "缺语义定义",
  missing_grounded_table: "缺表",
  missing_grounded_field: "缺字段",
  missing_time_column: "缺时间字段",
  not_requested: "未请求",
  deny: "拒绝",
  mask: "脱敏",
  applied: "已应用",
  skipped: "跳过",
  candidate: "候选",
  within_budget: "预算内",
  trimmed: "已裁剪",
};

export function extractGroundingEvidenceSummary(
  groundedContext: Record<string, unknown> | null | undefined
): GroundingEvidenceSummary | null {
  const evidence = readRecord(groundedContext?.grounding_evidence);
  if (!evidence) {
    return null;
  }
  const summary = readRecord(evidence.summary);
  if (!summary) {
    return null;
  }
  const totalCount = readNumber(summary.total_count);
  const scopeCounts = readNumberMap(summary.scope_counts);
  const statusCounts = readNumberMap(summary.status_counts);
  if (totalCount <= 0 && Object.keys(scopeCounts).length === 0 && Object.keys(statusCounts).length === 0) {
    return null;
  }
  return {
    totalCount,
    scopeCounts,
    statusCounts,
    sensitiveFieldCount: readNumber(summary.sensitive_field_count),
    roleScopeAppliedFilterCount: readNumber(summary.role_scope_applied_filter_count),
    roleScopeSkippedFilterCount: readNumber(summary.role_scope_skipped_filter_count),
    joinPathCount: readNumber(summary.join_path_count),
    trimmed: summary.trimmed === true,
    requiredTablesPreserved: summary.required_tables_preserved !== false,
  };
}

export function formatGroundingScopeLabel(scope: string) {
  return GROUNDING_SCOPE_LABELS[scope] ?? scope;
}

export function formatGroundingStatusLabel(status: string) {
  return GROUNDING_STATUS_LABELS[status] ?? status;
}

export function groundingCountEntries(
  counts: Record<string, number>,
  formatter: (key: string) => string
): Array<[string, string]> {
  return Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => [formatter(key), String(count)] as [string, string])
    .slice(0, 8);
}

function readRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function readNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function readNumberMap(value: unknown): Record<string, number> {
  const record = readRecord(value);
  if (!record) {
    return {};
  }
  const counts: Record<string, number> = {};
  for (const [key, raw] of Object.entries(record)) {
    const count = readNumber(raw);
    if (count > 0) {
      counts[key] = count;
    }
  }
  return counts;
}
