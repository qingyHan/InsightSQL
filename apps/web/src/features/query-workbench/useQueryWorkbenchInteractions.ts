import type { Dispatch, SetStateAction } from "react";

import type { ChartSelectionFilter } from "./shared";

interface UseQueryWorkbenchInteractionsParams {
  setChartFilters: ((value: ChartSelectionFilter[] | ((c: ChartSelectionFilter[]) => ChartSelectionFilter[])) => void) | Dispatch<SetStateAction<ChartSelectionFilter[]>>;
  setChartOverrides: ((value: Record<string, string> | ((c: Record<string, string>) => Record<string, string>)) => void) | Dispatch<SetStateAction<Record<string, string>>>;
}

export function useQueryWorkbenchInteractions({
  setChartFilters,
  setChartOverrides,
}: UseQueryWorkbenchInteractionsParams) {
  function handleChartSelection(
    chartTitle: string,
    dimension: string | undefined,
    value: string | undefined,
    targetDimension?: string,
    suggestedQuestion?: string
  ) {
    if (!dimension || !value) {
      return;
    }
    setChartFilters((current) => {
      const existingIndex = current.findIndex((item) => item.dimension === dimension);
      if (existingIndex >= 0 && current[existingIndex].value === value) {
        return current.filter((item) => item.dimension !== dimension);
      }
      const next = current.filter((item) => item.dimension !== dimension);
      next.push({ dimension, value, sourceChartTitle: chartTitle, targetDimension, suggestedQuestion });
      return next.slice(-3);
    });
  }

  function clearChartFilter(dimension?: string) {
    if (!dimension) {
      setChartFilters([]);
      return;
    }
    setChartFilters((current) => current.filter((item) => item.dimension !== dimension));
  }

  function resetChartOverrides() {
    setChartOverrides({});
  }

  function handleChartOverrideChange(chartKey: string, value: string) {
    setChartOverrides((current) => ({
      ...current,
      [chartKey]: value,
    }));
  }

  function resetChartOverride(chartKey: string) {
    setChartOverrides((current) => {
      const next = { ...current };
      delete next[chartKey];
      return next;
    });
  }

  function resetResultInteractions() {
    setChartFilters([]);
    resetChartOverrides();
  }

  return {
    handleChartSelection,
    clearChartFilter,
    resetChartOverrides,
    handleChartOverrideChange,
    resetChartOverride,
    resetResultInteractions,
  };
}
