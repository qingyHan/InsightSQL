const GOVERNANCE_STAGE_LABELS: Record<string, string> = {
  acceptance_attention: "验收需关注",
  acceptance_ready: "验收就绪",
  collecting: "采集中",
  delivery_ready: "交付就绪",
  ready_for_preference_tuning: "可进入偏好训练",
  ready_for_training: "可进入训练",
  release_quality_review_required: "需复核发布质量",
  report_freshness_review_required: "需复核报告新鲜度",
  security_baseline_review_required: "需复核安全基线",
  snapshot_resync_required: "需重新同步快照",
  warming_up: "预热中",
};

function readStageText(value: unknown): string {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : "";
}

export function formatGovernanceStageLabel(value: unknown, fallback = "待同步") {
  const stage = readStageText(value);
  if (!stage) {
    return fallback;
  }
  return GOVERNANCE_STAGE_LABELS[stage] ?? stage;
}
