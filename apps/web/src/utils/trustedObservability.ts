const TRUSTED_EVIDENCE_TYPE_LABELS: Record<string, string> = {
  trace_events: "Trace 事件",
  semantic_context: "语义上下文",
  sql_generation_provenance: "SQL 生成证据",
  safety_decisions: "安全决策",
  repair_attempts: "修复尝试",
};

export const TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER = [
  "trace_events",
  "semantic_context",
  "sql_generation_provenance",
  "safety_decisions",
  "repair_attempts",
] as const;

const TRUSTED_REVIEW_ACTION_LABELS: Record<string, string> = {
  fill_trace_events: "补齐 Trace 事件",
  fill_semantic_context: "补齐语义上下文",
  fill_sql_generation_provenance: "补齐 SQL 生成证据",
  fill_safety_decisions: "补齐安全决策",
  fill_repair_attempts: "补齐修复尝试",
};

const TRUSTED_SEMANTIC_EVIDENCE_LABELS: Record<string, string> = {
  semantic_matched_metric_count: "命中指标",
  semantic_matched_dimension_count: "命中维度",
  semantic_matched_term_count: "业务术语",
  semantic_time_rule_count: "时间规则",
  semantic_sensitive_field_count: "敏感字段",
  semantic_role_policy_count: "权限策略",
  semantic_schema_warning_count: "Schema 告警",
};

export const TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER = [
  "semantic_matched_metric_count",
  "semantic_matched_dimension_count",
  "semantic_matched_term_count",
  "semantic_time_rule_count",
  "semantic_sensitive_field_count",
  "semantic_role_policy_count",
  "semantic_schema_warning_count",
] as const;

function readLabel(labels: Record<string, string> | undefined, key: string, fallbackLabels: Record<string, string>) {
  const label = labels?.[key];
  return label && label.trim() ? label : (fallbackLabels[key] ?? key);
}

export function createTrustedEvidenceTypeFormatter(labels?: Record<string, string>) {
  return (key: string) => readLabel(labels, key, TRUSTED_EVIDENCE_TYPE_LABELS);
}

export function createTrustedReviewActionFormatter(labels?: Record<string, string>) {
  return (key: string) => readLabel(labels, key, TRUSTED_REVIEW_ACTION_LABELS);
}

export function createTrustedSemanticEvidenceFormatter(labels?: Record<string, string>) {
  return (key: string) => readLabel(labels, key, TRUSTED_SEMANTIC_EVIDENCE_LABELS);
}

export function formatTrustedEvidenceType(key: string) {
  return createTrustedEvidenceTypeFormatter()(key);
}

export function formatTrustedReviewAction(key: string) {
  return createTrustedReviewActionFormatter()(key);
}

export function formatTrustedSemanticEvidence(key: string) {
  return createTrustedSemanticEvidenceFormatter()(key);
}
