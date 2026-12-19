export interface VisualizationQualitySummary {
  chartCount: number;
  datasetCount: number;
  nonEmptyDatasetCount: number;
  emptyDatasetCount: number;
  chartTypeCounts: Record<string, number>;
  templateCounts: Record<string, number>;
  candidateChartCount: number;
  interactiveChartCount: number;
  highlightedChartCount: number;
  chartDatasetRefDriftCount: number;
  chartDatasetRefDriftSamples: Array<Record<string, string>>;
  bindingFieldDriftCount: number;
  bindingFieldDriftSamples: Array<Record<string, string>>;
  optionContractViolationCount: number;
  optionContractViolationSamples: Array<Record<string, string>>;
  preferenceContextAvailable: boolean;
  uncoveredDatasetIds: string[];
  warningCodes: string[];
  coverageStatus: string;
}

export interface InsightQualitySummary {
  statementCount: number;
  sectionCounts: Record<string, number>;
  suggestionCount: number;
  actionableCount: number;
  actionableSuggestionCount: number;
  nonActionableSuggestionCount: number;
  suggestionActionabilityCoverage: number;
  evidenceRefCount: number;
  unsupportedStatementCount: number;
  evidenceRefDriftCount: number;
  evidenceRefDriftSamples: Array<Record<string, string>>;
  evidenceFieldRefDriftCount: number;
  evidenceFieldRefDriftSamples: Array<Record<string, string>>;
  averageConfidence: number;
  usedFallback: boolean;
  warningCodes: string[];
  coverageStatus: string;
}

export interface ResultQualitySummary {
  visualization: VisualizationQualitySummary | null;
  insight: InsightQualitySummary | null;
  warningCodes: string[];
  needsReview: boolean;
}

export { formatResultQualityWarning } from "../../../utils/resultQualityWarnings";

const RESULT_QUALITY_STATUS_LABELS: Record<string, string> = {
  covered: "已覆盖",
  supported: "有证据",
  needs_review: "需复核",
  missing: "未记录",
  unknown: "未记录",
};

export function extractResultQualitySummary(
  followUpContext: Record<string, unknown> | null | undefined
): ResultQualitySummary | null {
  const resultQuality = readRecord(followUpContext?.result_quality);
  if (!resultQuality) {
    return null;
  }
  const visualization = extractVisualizationQualitySummary(resultQuality.visualization);
  const insight = extractInsightQualitySummary(resultQuality.insight);
  if (!visualization && !insight) {
    return null;
  }
  const warningCodes = [
    ...(visualization?.warningCodes ?? []),
    ...(insight?.warningCodes ?? []),
  ];
  const needsReview =
    visualization?.coverageStatus === "needs_review" ||
    insight?.coverageStatus === "needs_review" ||
    warningCodes.length > 0;
  return {
    visualization,
    insight,
    warningCodes,
    needsReview,
  };
}

export function formatResultQualityStatus(status: unknown) {
  const normalizedStatus = readString(status);
  if (!normalizedStatus) {
    return "未记录";
  }
  return RESULT_QUALITY_STATUS_LABELS[normalizedStatus] ?? normalizedStatus;
}

export function resultQualityCountEntries(counts: Record<string, number>): Array<[string, string]> {
  return Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => [key, String(count)] as [string, string])
    .slice(0, 8);
}

function extractVisualizationQualitySummary(value: unknown): VisualizationQualitySummary | null {
  const record = readRecord(value);
  if (!record) {
    return null;
  }
  return {
    chartCount: readNumber(record.chart_count),
    datasetCount: readNumber(record.dataset_count),
    nonEmptyDatasetCount: readNumber(record.non_empty_dataset_count),
    emptyDatasetCount: readNumber(record.empty_dataset_count),
    chartTypeCounts: readNumberMap(record.chart_type_counts),
    templateCounts: readNumberMap(record.template_counts),
    candidateChartCount: readNumber(record.candidate_chart_count),
    interactiveChartCount: readNumber(record.interactive_chart_count),
    highlightedChartCount: readNumber(record.highlighted_chart_count),
    chartDatasetRefDriftCount: readNumber(record.chart_dataset_ref_drift_count),
    chartDatasetRefDriftSamples: readRecordList(record.chart_dataset_ref_drift_samples),
    bindingFieldDriftCount: readNumber(record.binding_field_drift_count),
    bindingFieldDriftSamples: readRecordList(record.binding_field_drift_samples),
    optionContractViolationCount: readNumber(record.option_contract_violation_count),
    optionContractViolationSamples: readRecordList(record.option_contract_violation_samples),
    preferenceContextAvailable: record.preference_context_available === true,
    uncoveredDatasetIds: readStringList(record.uncovered_dataset_ids),
    warningCodes: readStringList(record.warning_codes),
    coverageStatus: readString(record.coverage_status) ?? "missing",
  };
}

function extractInsightQualitySummary(value: unknown): InsightQualitySummary | null {
  const record = readRecord(value);
  if (!record) {
    return null;
  }
  return {
    statementCount: readNumber(record.statement_count),
    sectionCounts: readNumberMap(record.section_counts),
    suggestionCount: readNumber(record.suggestion_count),
    actionableCount: readNumber(record.actionable_count),
    actionableSuggestionCount: readNumber(record.actionable_suggestion_count),
    nonActionableSuggestionCount: readNumber(record.non_actionable_suggestion_count),
    suggestionActionabilityCoverage: readNumber(record.suggestion_actionability_coverage),
    evidenceRefCount: readNumber(record.evidence_ref_count),
    unsupportedStatementCount: readNumber(record.unsupported_statement_count),
    evidenceRefDriftCount: readNumber(record.evidence_ref_drift_count),
    evidenceRefDriftSamples: readRecordList(record.evidence_ref_drift_samples),
    evidenceFieldRefDriftCount: readNumber(record.evidence_field_ref_drift_count),
    evidenceFieldRefDriftSamples: readRecordList(record.evidence_field_ref_drift_samples),
    averageConfidence: readNumber(record.average_confidence),
    usedFallback: record.used_fallback === true,
    warningCodes: readStringList(record.warning_codes),
    coverageStatus: readString(record.coverage_status) ?? "missing",
  };
}

function readRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function readNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function readString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value : undefined;
}

function readStringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    : [];
}

function readRecordList(value: unknown): Array<Record<string, string>> {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .map((item) => {
      const record = readRecord(item);
      if (!record) {
        return null;
      }
      const normalized: Record<string, string> = {};
      for (const [key, raw] of Object.entries(record)) {
        const text = readString(raw);
        if (text) {
          normalized[key] = text;
        }
      }
      return Object.keys(normalized).length > 0 ? normalized : null;
    })
    .filter((item): item is Record<string, string> => item !== null)
    .slice(0, 8);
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
