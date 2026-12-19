import { getSemanticConfig } from "../services/api";
import type { Datasource } from "../types/api";

export function isSemanticDatasourceCandidate(datasource: Datasource) {
  return datasource.options?.data_role !== "source";
}

export async function resolvePreferredSemanticDatasource(datasources: Datasource[], currentId?: string) {
  const governed = datasources.filter(isSemanticDatasourceCandidate);
  const active = governed.filter((item) => item.status === "active");
  const candidates = active.length > 0 ? active : governed;
  if (candidates.length === 0) {
    return undefined;
  }

  const semanticCoverage = await Promise.all(
    candidates.map(async (item) => {
      try {
        const { config } = await getSemanticConfig(item.id);
        return {
          id: item.id,
          configured: config.metrics.length > 0 || config.dimensions.length > 0,
        };
      } catch {
        return { id: item.id, configured: false };
      }
    }),
  );

  const current = semanticCoverage.find((item) => item.id === currentId);
  if (current?.configured) {
    return current.id;
  }
  return semanticCoverage.find((item) => item.configured)?.id ?? candidates[0].id;
}
