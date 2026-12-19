export function readNumber(value: unknown): number {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function readString(value: unknown, fallback = "待记录"): string {
  if (typeof value === "string" && value.trim()) {
    return value;
  }
  return fallback;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function isTargetVisible(target: unknown): boolean {
  if (!isRecord(target)) return false;
  const status = readString(target.status, "");
  return status !== "dropped" && status !== "deprecated";
}
