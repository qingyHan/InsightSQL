export type LocalLLMSection = "overview" | "connectivity";
export type PersistedLocalLLMSection = LocalLLMSection | "providers" | "runbook";

export function normalizeLocalLLMSection(section: PersistedLocalLLMSection): LocalLLMSection {
  return section === "runbook" || section === "providers" ? "overview" : section;
}
