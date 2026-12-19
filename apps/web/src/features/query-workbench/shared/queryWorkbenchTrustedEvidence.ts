import type { QuerySession } from "../../../types/api";
import { formatFailureAttributionStage } from "../../../utils/failureAttribution";
import {
  formatTrustedEvidenceType,
  formatTrustedSemanticEvidence,
  TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER,
  TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER,
} from "../../../utils/trustedObservability";

function positiveCount(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
}

function recordValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

function stringValue(value: unknown) {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;
}

function hasSqlGenerationProvenance(step: NonNullable<NonNullable<QuerySession["sql_draft"]>["steps"]>[number]) {
  const provenance = recordValue(recordValue(step.derived_spec)?.generation_provenance);
  if (!provenance) {
    return false;
  }
  return Boolean(
    stringValue(provenance.source) ||
    stringValue(provenance.owner) ||
    stringValue(provenance.compiler_mode) ||
    stringValue(provenance.dialect) ||
    stringValue(provenance.fallback_reason) ||
    provenance.fallback === true,
  );
}

function sortTrustedEvidenceDistribution(distribution: Record<string, number>) {
  return Object.entries(distribution).sort(([left], [right]) => {
    const leftIndex = TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER.indexOf(
      left as (typeof TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER)[number],
    );
    const rightIndex = TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER.indexOf(
      right as (typeof TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER)[number],
    );
    if (leftIndex === -1 && rightIndex === -1) {
      return left.localeCompare(right);
    }
    if (leftIndex === -1) {
      return 1;
    }
    if (rightIndex === -1) {
      return -1;
    }
    return leftIndex - rightIndex;
  });
}

function hasEvidence(distribution: Record<string, number>, evidenceType: string) {
  return positiveCount(distribution[evidenceType]) > 0;
}

export function buildTrustedEvidenceTypeDistribution(session?: QuerySession): Record<string, number> {
  if (!session) {
    return {};
  }
  const distribution: Record<string, number> = {};
  const traceEventCount = positiveCount(session.trace_events?.length);
  if (traceEventCount > 0) {
    distribution.trace_events = traceEventCount;
  }
  if (session.semantic_context) {
    distribution.semantic_context = 1;
  }
  const sqlGenerationProvenanceCount = positiveCount(
    session.sql_draft?.steps?.filter(hasSqlGenerationProvenance).length,
  );
  if (sqlGenerationProvenanceCount > 0) {
    distribution.sql_generation_provenance = sqlGenerationProvenanceCount;
  }
  const safetyDecisionCount = positiveCount(
    (session.safety_decisions?.length ?? 0) + (session.execution_result?.safety_decisions?.length ?? 0),
  );
  if (safetyDecisionCount > 0) {
    distribution.safety_decisions = safetyDecisionCount;
  }
  const repairAttemptCount = positiveCount(session.repair_attempts?.length);
  if (repairAttemptCount > 0) {
    distribution.repair_attempts = repairAttemptCount;
  }
  return distribution;
}

export function buildTrustedMissingEvidenceDistribution(session?: QuerySession): Record<string, number> {
  if (!session) {
    return {};
  }
  const evidenceDistribution = buildTrustedEvidenceTypeDistribution(session);
  const missingDistribution: Record<string, number> = {};
  for (const evidenceType of ["trace_events", "semantic_context", "sql_generation_provenance", "safety_decisions"]) {
    if (!hasEvidence(evidenceDistribution, evidenceType)) {
      missingDistribution[evidenceType] = 1;
    }
  }
  const repairAttemptsRecorded = Array.isArray((session as { repair_attempts?: unknown }).repair_attempts);
  if (!repairAttemptsRecorded && !hasEvidence(evidenceDistribution, "repair_attempts")) {
    missingDistribution.repair_attempts = 1;
  }
  return missingDistribution;
}

export function formatTrustedEvidenceTypeDistribution(distribution: Record<string, number>) {
  const orderedEntries = sortTrustedEvidenceDistribution(distribution);
  if (orderedEntries.length === 0) {
    return "暂无";
  }
  return orderedEntries.map(([key, value]) => `${formatTrustedEvidenceType(key)}: ${value}`).join(" · ");
}

export function formatTrustedMissingEvidenceDistribution(distribution: Record<string, number>) {
  const orderedEntries = sortTrustedEvidenceDistribution(distribution);
  if (orderedEntries.length === 0) {
    return "已补齐";
  }
  return orderedEntries.map(([key, value]) => `${formatTrustedEvidenceType(key)}: ${value}`).join(" · ");
}

export function buildTrustedSemanticEvidenceCounts(session?: QuerySession): Record<string, number> {
  const context = session?.semantic_context;
  return {
    semantic_matched_metric_count: positiveCount(context?.matched_metrics?.length),
    semantic_matched_dimension_count: positiveCount(context?.matched_dimensions?.length),
    semantic_matched_term_count: positiveCount(context?.matched_terms?.length),
    semantic_time_rule_count: positiveCount(context?.time_rules?.length),
    semantic_sensitive_field_count: positiveCount(context?.sensitive_fields?.length),
    semantic_role_policy_count: positiveCount(context?.role_policies?.length),
    semantic_schema_warning_count: positiveCount(context?.schema_warnings?.length),
  };
}

export function formatTrustedSemanticEvidenceCounts(counts: Record<string, number>) {
  const entries = TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER.map(
    (key) => [formatTrustedSemanticEvidence(key), positiveCount(counts[key])] as const,
  ).filter(([, value]) => value > 0);
  if (entries.length === 0) {
    return "暂无";
  }
  return entries.map(([label, value]) => `${label} ${value}`).join(" / ");
}

export function buildTrustedTraceFailureSamples(session?: QuerySession): string[] {
  const traceEvents = session?.trace_events ?? [];
  const samples: string[] = [];
  for (const event of traceEvents) {
    const status = stringValue(event.status)?.toLowerCase();
    if (status !== "failed" && status !== "blocked") {
      continue;
    }
    const stage = stringValue(event.stage);
    const parts = [
      stringValue(event.trace_id),
      stage ? formatFailureAttributionStage(stage) : undefined,
      stringValue(event.status),
      stringValue(event.message) ?? stringValue(event.user_summary),
      traceEventErrorType(event),
      traceEventRiskFlagCodes(event).join(" / "),
    ].filter((part): part is string => Boolean(part));
    if (parts.length > 0) {
      samples.push(parts.join(" / "));
    }
    if (samples.length >= 3) {
      break;
    }
  }
  return samples;
}

function traceEventErrorType(event: NonNullable<QuerySession["trace_events"]>[number]) {
  const errorPayload = recordValue(event.error);
  const technicalDetail = recordValue(event.technical_detail);
  return stringValue(errorPayload?.error_type) ?? stringValue(technicalDetail?.error_type);
}

function traceEventRiskFlagCodes(event: NonNullable<QuerySession["trace_events"]>[number]) {
  return (event.risk_flags ?? [])
    .map((flag, index) => {
      const payload = recordValue(flag);
      return (
        stringValue(payload?.code) ??
        stringValue(payload?.name) ??
        stringValue(payload?.type) ??
        stringValue(payload?.message) ??
        `risk_${index + 1}`
      );
    })
    .filter((value): value is string => Boolean(value))
    .slice(0, 5);
}
