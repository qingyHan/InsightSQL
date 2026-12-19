export const RESULT_QUALITY_WARNING_LABELS: Record<string, string> = {
  chart_binding_field_drift: "图表字段漂移",
  chart_dataset_ref_drift: "图表数据集引用漂移",
  chart_option_contract_violation: "图表契约异常",
  chart_result_mismatch: "图表结果不一致",
  chart_without_explanation: "图表缺少解释",
  dataset_without_chart: "数据集未覆盖",
  empty_dataset: "空数据集",
  insight_evidence_field_ref_drift: "洞察字段引用漂移",
  insight_evidence_ref_drift: "洞察引用漂移",
  insight_fallback_used: "洞察回退",
  insight_suggestion_without_action: "建议不可行动",
  no_chart_generated: "未生成图表",
  no_insight_statement: "无洞察语句",
  unsupported_insight_statement: "洞察缺证据",
};

export type ResultQualityWarningLabels = Record<string, string> | null | undefined;

const RESULT_QUALITY_REVIEW_ACTION_LABELS: Record<string, string> = {
  result_quality_review: "结果质量复核",
  mark_for_revision: "标记为修订样本",
};

export function formatResultQualityWarning(
  code: string,
  labels?: ResultQualityWarningLabels,
) {
  const label = labels?.[code];
  return label && label.trim() ? label : RESULT_QUALITY_WARNING_LABELS[code] ?? code;
}

export function createResultQualityWarningFormatter(labels?: ResultQualityWarningLabels) {
  return (code: string) => formatResultQualityWarning(code, labels);
}

export function formatResultQualityReviewAction(key: string) {
  return RESULT_QUALITY_REVIEW_ACTION_LABELS[key] ?? key;
}
