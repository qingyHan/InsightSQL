export function readNumericRuntimeMetric(metrics: Record<string, unknown> | null | undefined, key: string) {
  const value = metrics?.[key];
  return typeof value === "number" ? value : undefined;
}

export function readStringRuntimeMetric(metrics: Record<string, unknown> | null | undefined, key: string) {
  const value = metrics?.[key];
  return typeof value === "string" && value.trim() ? value : undefined;
}

export function readCountRuntimeMetric(
  metrics: Record<string, unknown> | null | undefined,
  key: string
): Record<string, number> {
  const value = metrics?.[key];
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }

  return Object.fromEntries(
    Object.entries(value).filter((entry): entry is [string, number] => typeof entry[1] === "number")
  );
}

export function formatRuntimeElapsed(elapsedMs?: number) {
  if (typeof elapsedMs !== "number") {
    return "待记录";
  }
  if (elapsedMs < 1000) {
    return `${elapsedMs}ms`;
  }
  const seconds = elapsedMs / 1000;
  if (seconds < 60) {
    return `${seconds.toFixed(1)}s`;
  }
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${(seconds % 60).toFixed(1)}s`;
}

export function formatRuntimeRate(rate?: number) {
  if (typeof rate !== "number") {
    return "待记录";
  }
  return `${rate.toFixed(1)}%`;
}
