import { Alert, Card, Tag } from "antd";

import type { QuerySession, QuerySessionBriefing } from "../../../types/api";
import { formatQueryWorkbenchDisplayText, type CardSize, type ChartSelectionFilter, type QuickFollowFocusItem } from "../shared";
import { QueryWorkbenchCanvasChartsSection } from "./QueryWorkbenchCanvasChartsSection";
import { QueryWorkbenchCanvasDatasetSection } from "./QueryWorkbenchCanvasDatasetSection";
import { QueryWorkbenchCanvasFollowUpSection } from "./QueryWorkbenchCanvasFollowUpSection";
import { QueryWorkbenchCanvasInteractionSummary } from "./QueryWorkbenchCanvasInteractionSummary";

interface QueryWorkbenchCanvasResultsSectionProps {
  cardSize: CardSize;
  activeSession: QuerySession;
  chartFilters: ChartSelectionFilter[];
  chartFilterLabel: string;
  chartOverrides: Record<string, string>;
  canRunQueries: boolean;
  submitting: boolean;
  quickFollowFocus: QuickFollowFocusItem[];
  compactFollowUp: boolean;
  resultQualityReviewAction?: QuerySessionBriefing["next_actions"][number];
  onResetResultInteractions: () => void;
  onResetChartOverrides: () => void;
  onClearChartFilter: (dimension?: string) => void;
  onFollowUp: (
    focusDimension?: string,
    focusValue?: string,
    targetDimension?: string,
    questionOverride?: string
  ) => void;
  onChartSelection: (
    chartTitle: string,
    dimension: string | undefined,
    value: string | undefined,
    targetDimension?: string,
    suggestedQuestion?: string
  ) => void;
  onChartOverrideChange: (chartKey: string, value: string) => void;
  onResetChartOverride: (chartKey: string) => void;
}

export function QueryWorkbenchCanvasResultsSection({
  cardSize,
  activeSession,
  chartFilters,
  chartFilterLabel,
  chartOverrides,
  canRunQueries,
  submitting,
  quickFollowFocus,
  compactFollowUp,
  resultQualityReviewAction,
  onResetResultInteractions,
  onResetChartOverrides,
  onClearChartFilter,
  onFollowUp,
  onChartSelection,
  onChartOverrideChange,
  onResetChartOverride,
}: QueryWorkbenchCanvasResultsSectionProps) {
  const hasOverrides = Object.keys(chartOverrides).length > 0;
  const showFollowUp = activeSession.status === "completed" || activeSession.status === "failed";
  const executionResult = activeSession.execution_result;

  if (!executionResult) {
    return null;
  }

  return (
    <div className="result-canvas-main">
      <Card
        size={cardSize}
        title="执行结果与可视化"
        extra={<Tag color="green">{executionResult.status}</Tag>}
        className="workbench-results-card"
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 18, width: "100%" }}>
          {resultQualityReviewAction ? (
            <Alert
              showIcon
              type="warning"
              message={resultQualityReviewAction.label}
              description={formatQueryWorkbenchDisplayText(resultQualityReviewAction.reason)}
            />
          ) : null}
          <QueryWorkbenchCanvasInteractionSummary
            chartFilters={chartFilters}
            chartFilterLabel={chartFilterLabel}
            hasOverrides={hasOverrides}
            canRunQueries={canRunQueries}
            warnings={executionResult.warnings ?? []}
            onResetChartOverrides={onResetChartOverrides}
            onResetResultInteractions={onResetResultInteractions}
            onClearChartFilter={onClearChartFilter}
            onFollowUp={onFollowUp}
          />
          <QueryWorkbenchCanvasDatasetSection
            cardSize={cardSize}
            datasets={executionResult.datasets ?? []}
            chartFilters={chartFilters}
          />
          <QueryWorkbenchCanvasChartsSection
            cardSize={cardSize}
            charts={activeSession.chart_specs ?? []}
            chartFilters={chartFilters}
            chartOverrides={chartOverrides}
            onChartSelection={onChartSelection}
            onChartOverrideChange={onChartOverrideChange}
            onResetChartOverride={onResetChartOverride}
          />
        </div>
      </Card>
      {showFollowUp ? (
        <QueryWorkbenchCanvasFollowUpSection
          cardSize={cardSize}
          canRunQueries={canRunQueries}
          submitting={submitting}
          quickFollowFocus={quickFollowFocus}
          compactFollowUp={compactFollowUp}
          onFollowUp={onFollowUp}
        />
      ) : null}
    </div>
  );
}
