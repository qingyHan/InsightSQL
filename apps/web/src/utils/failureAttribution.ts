const FAILURE_ATTRIBUTION_STAGE_LABELS: Record<string, string> = {
  understanding: "意图理解",
  semantic_grounding: "语义定位",
  planning: "查询规划",
  sql_generation: "SQL 生成",
  sql_safety: "SQL 安全",
  sql_execution: "SQL 执行",
  repair: "自动修复",
  visualization: "可视化",
  insight: "洞察生成",
  result_validation: "结果校验",
  semantic_mismatch: "语义不一致",
  unknown: "未知阶段",
};

const FAILURE_ATTRIBUTION_STAGE_ALIASES: Record<string, string> = {
  understanding: "understanding",
  role_scope: "semantic_grounding",
  grounding: "semantic_grounding",
  semantic_grounding: "semantic_grounding",
  semantic: "semantic_grounding",
  planning: "planning",
  query_planning: "planning",
  sql_generation: "sql_generation",
  preflight: "sql_safety",
  approval: "sql_safety",
  safety: "sql_safety",
  sql_safety: "sql_safety",
  execution_prepare: "sql_execution",
  execution: "sql_execution",
  sql_execution: "sql_execution",
  repair: "repair",
  visualization: "visualization",
  chart: "visualization",
  insight: "insight",
  post_processing: "result_validation",
  result_quality: "result_validation",
  result_validation: "result_validation",
  semantic_mismatch: "semantic_mismatch",
};

export interface FailureAttributionStageCatalogItem {
  key?: string | null;
  label?: string | null;
}

export function normalizeFailureAttributionStage(value: unknown) {
  const text = String(value ?? "").trim().toLowerCase().replace(/[-\s]+/g, "_");
  if (!text) {
    return "unknown";
  }
  return FAILURE_ATTRIBUTION_STAGE_ALIASES[text] ?? "unknown";
}

export function formatFailureAttributionStage(value: unknown) {
  const stage = normalizeFailureAttributionStage(value);
  return FAILURE_ATTRIBUTION_STAGE_LABELS[stage] ?? stage;
}

export function formatFailureAttributionSample(sample: string) {
  const parts = sample.split(" / ").map((part) => part.trim());
  if (parts.length < 2) {
    return sample;
  }
  const rawStage = parts[1];
  const stage = normalizeFailureAttributionStage(rawStage);
  if (stage === "unknown" && rawStage.trim().toLowerCase().replace(/[-\s]+/g, "_") !== "unknown") {
    return sample;
  }
  return [parts[0], FAILURE_ATTRIBUTION_STAGE_LABELS[stage] ?? stage, ...parts.slice(2)].join(" / ");
}

export function createFailureAttributionStageFormatter(
  catalog: FailureAttributionStageCatalogItem[] | undefined,
) {
  const labels = Object.fromEntries(
    (catalog ?? [])
      .map((item) => {
        const stage = normalizeFailureAttributionStage(item.key);
        const label = typeof item.label === "string" ? item.label.trim() : "";
        return label ? ([stage, label] as const) : null;
      })
      .filter((item): item is readonly [string, string] => item !== null),
  );
  return (value: unknown) => {
    const stage = normalizeFailureAttributionStage(value);
    return labels[stage] ?? FAILURE_ATTRIBUTION_STAGE_LABELS[stage] ?? stage;
  };
}
