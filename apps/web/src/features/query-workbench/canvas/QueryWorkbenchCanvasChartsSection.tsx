import { Button, Card, Col, Row, Select, Space, Tag, Typography } from "antd";
import { Suspense, lazy, memo } from "react";

import type { QuerySession } from "../../../types/api";
import { PanelState } from "../../../components/PanelState";
import type { CardSize, ChartSelectionFilter } from "../shared";

const ChartView = lazy(() => import("../../../components/ChartView").then((module) => ({ default: module.ChartView })));

const CHART_TEMPLATE_LABELS: Record<string, string> = {
  summary_plus_main: "摘要图 + 主图",
  comparison_storyboard: "对比分析视图",
  contribution_storyboard: "贡献拆解视图",
  drilldown_storyboard: "逐层下钻视图",
  trend_storyboard: "趋势分析视图",
  ranking_storyboard: "排名分析视图",
};

const CHART_VIEW_ROLE_META: Record<string, { color: string; label: string }> = {
  summary: { color: "lime", label: "摘要图" },
  main: { color: "blue", label: "主图" },
  change_rank: { color: "volcano", label: "变化排序" },
  total_change: { color: "gold", label: "总量拆解" },
  baseline_compare: { color: "cyan", label: "基线对比" },
  signal_summary: { color: "magenta", label: "信号概览" },
  contribution_share: { color: "green", label: "贡献概览" },
  contribution_detail: { color: "purple", label: "来源明细" },
  context_overview: { color: "default", label: "背景总览" },
  focus_overview: { color: "blue", label: "焦点总览" },
  drilldown_primary: { color: "purple", label: "首层下钻" },
  drilldown_secondary: { color: "cyan", label: "继续下钻" },
  trend_main: { color: "blue", label: "趋势主图" },
  change_summary: { color: "volcano", label: "阶段变化" },
  ranking_main: { color: "geekblue", label: "排序主图" },
  head_share: { color: "green", label: "头部集中度" },
};

interface ResolvedChartExplanation {
  summary?: string;
  reasons: string[];
  transformations: string[];
  score?: number;
  alternativeChartTypes: string[];
  preferenceSummaryText?: string;
}

interface QueryWorkbenchCanvasChartsSectionProps {
  cardSize: CardSize;
  charts: QuerySession["chart_specs"];
  chartFilters: ChartSelectionFilter[];
  chartOverrides: Record<string, string>;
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

type ChartSpecItem = NonNullable<QuerySession["chart_specs"]>[number];

function resolveChartDimension(chart: ChartSpecItem) {
  if (typeof chart.data_binding?.x === "string") {
    return chart.data_binding.x;
  }
  if (typeof chart.data_binding?.name === "string") {
    return chart.data_binding.name;
  }
  return undefined;
}

function asRecord(value: unknown): Record<string, unknown> | undefined {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : undefined;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    : [];
}

function chartTypeList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.flatMap((item) => {
    if (typeof item === "string" && item.trim().length > 0) {
      return [item];
    }
    const record = asRecord(item);
    const chartType = record?.chart_type;
    return typeof chartType === "string" && chartType.trim().length > 0 ? [chartType] : [];
  });
}

export function resolveChartExplanation(chart: ChartSpecItem): ResolvedChartExplanation {
  const explanation = asRecord(chart.explanation);
  const recommendation = asRecord(chart.recommendation);
  const selected = asRecord(recommendation?.selected);
  const preferenceSummary = asRecord(explanation?.preference_summary) ?? asRecord(recommendation?.preference_summary);
  const score = typeof explanation?.score === "number" ? explanation.score : typeof selected?.score === "number" ? selected.score : undefined;
  return {
    summary: typeof explanation?.summary === "string" ? explanation.summary : undefined,
    reasons: stringList(explanation?.reasons).length > 0 ? stringList(explanation?.reasons) : stringList(selected?.reasons),
    transformations:
      stringList(explanation?.transformations).length > 0
        ? stringList(explanation?.transformations)
        : stringList(recommendation?.transformations),
    score,
    alternativeChartTypes:
      chartTypeList(explanation?.alternatives).length > 0
        ? chartTypeList(explanation?.alternatives)
        : chartTypeList(recommendation?.alternatives),
    preferenceSummaryText: typeof preferenceSummary?.summary === "string" ? preferenceSummary.summary : undefined,
  };
}

function QueryWorkbenchCanvasChartsSectionInner({
  cardSize,
  charts,
  chartFilters,
  chartOverrides,
  onChartSelection,
  onChartOverrideChange,
  onResetChartOverride,
}: QueryWorkbenchCanvasChartsSectionProps) {
  const safeCharts = charts ?? [];
  return (
    <Card
      size={cardSize}
      type="inner"
      title="图表分析画布"
      extra={`${safeCharts.length} 张图`}
    >
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        <Row gutter={[12, 12]}>
          {safeCharts.map((chart) => {
            const chartKey = `${chart.dataset_step_id}-${chart.title}`;
            const selectedChartType = chartOverrides[chartKey] ?? chart.chart_type;
            const chartDimension = resolveChartDimension(chart);
            const activeCategory = chartFilters.find((filter) => filter.dimension === chartDimension)?.value;
            const chartLayout = chart.layout as Record<string, unknown> | undefined;
            const chartSpan =
              typeof chartLayout?.span === "number" && Number.isFinite(chartLayout.span)
                ? Math.min(24, Math.max(8, chartLayout.span))
                : 12;
            const viewTemplate =
              typeof chartLayout?.template === "string"
                ? chartLayout.template
                : typeof chart.interaction?.view_template === "string"
                  ? chart.interaction.view_template
                  : typeof chart.recommendation?.template === "string"
                    ? chart.recommendation.template
                    : undefined;
            const viewRole =
              typeof chartLayout?.role === "string"
                ? chartLayout.role
                : typeof chart.interaction?.view_role === "string"
                  ? chart.interaction.view_role
                  : undefined;
            const viewRoleMeta = viewRole ? CHART_VIEW_ROLE_META[viewRole] : undefined;
            const viewTemplateLabel = viewTemplate ? CHART_TEMPLATE_LABELS[viewTemplate] : undefined;
            const suggestedNextDimension =
              typeof chart.interaction?.suggested_next_dimension === "string"
                ? chart.interaction.suggested_next_dimension
                : undefined;
            const suggestedQuestion =
              typeof chart.interaction?.suggested_question === "string"
                ? chart.interaction.suggested_question
                : undefined;
            const standardizedExplanation = asRecord(chart.explanation);
            const recommendation = asRecord(chart.recommendation);
            const chartExplanation = resolveChartExplanation(chart);
            const selectedScore = chartExplanation.score;
            const selectedReasons = chartExplanation.reasons;
            const transformations = chartExplanation.transformations;
            const preferenceSummary = asRecord(standardizedExplanation?.preference_summary) ?? asRecord(recommendation?.preference_summary);
            const preferenceSummaryText = chartExplanation.preferenceSummaryText;
            const preferenceMatchedCount = typeof preferenceSummary?.matched_signal_count === "number" ? preferenceSummary.matched_signal_count : undefined;
            const optionCandidates = (chart.option_candidates ?? {}) as Record<string, Record<string, unknown>>;
            const availableChartTypes = Array.from(
              new Set([chart.chart_type, ...Object.keys(optionCandidates), ...chartExplanation.alternativeChartTypes])
            );
            const displayedOption = optionCandidates[selectedChartType] ?? chart.option;

            return (
              <Col key={`${chart.dataset_step_id}-${chart.title}`} xs={24} lg={chartSpan}>
                <Card size={cardSize} type="inner" title={chart.title}>
                  {availableChartTypes.length > 1 ? (
                    <Space wrap style={{ marginBottom: 12 }}>
                      <Typography.Text type="secondary">图表类型</Typography.Text>
                      <Select
                        size="small"
                        value={selectedChartType}
                        style={{ minWidth: 180 }}
                        options={availableChartTypes.map((type) => ({ label: type, value: type }))}
                        onChange={(value) => onChartOverrideChange(chartKey, value)}
                      />
                      {selectedChartType !== chart.chart_type ? (
                        <Button size="small" onClick={() => onResetChartOverride(chartKey)}>
                          恢复系统推荐
                        </Button>
                      ) : null}
                    </Space>
                  ) : null}
                  <Suspense
                    fallback={
                      <PanelState
                        compact
                        embedded
                        title="图表模块加载中"
                        description="正在按需装载当前图表能力，避免查询页首屏被重图表拖慢。"
                      />
                    }
                  >
                    <ChartView
                      option={displayedOption}
                      activeCategory={activeCategory}
                      onPointClick={(params) => {
                        if (typeof params.name === "string") {
                          onChartSelection(chart.title, chartDimension, params.name, suggestedNextDimension, suggestedQuestion);
                        }
                      }}
                    />
                  </Suspense>
                  <Space wrap style={{ marginTop: 12 }}>
                    {chartDimension ? <Tag color="cyan">交互维度：{chartDimension}</Tag> : null}
                    {suggestedNextDimension ? <Tag color="purple">建议下钻：{suggestedNextDimension}</Tag> : null}
                    {selectedScore !== undefined ? <Tag color="geekblue">推荐分 {selectedScore.toFixed(2)}</Tag> : null}
                    {selectedChartType !== chart.chart_type ? <Tag color="orange">当前改用：{selectedChartType}</Tag> : null}
                    {viewTemplateLabel ? <Tag color="processing">编排：{viewTemplateLabel}</Tag> : null}
                    {viewRoleMeta ? <Tag color={viewRoleMeta.color}>{viewRoleMeta.label}</Tag> : null}
                    {preferenceMatchedCount ? <Tag color="green">偏好回流 {preferenceMatchedCount} 条</Tag> : null}
                    {transformations.map((item) => (
                      <Tag key={`${chart.title}-${item}`} color="gold">
                        变换：{item}
                      </Tag>
                    ))}
                    {selectedReasons.length > 0 ? (
                      <Typography.Text type="secondary">推荐理由：{selectedReasons.join("；")}</Typography.Text>
                    ) : null}
                    {chartExplanation.summary ? (
                      <Typography.Text type="secondary">推荐说明：{chartExplanation.summary}</Typography.Text>
                    ) : null}
                    {preferenceSummaryText ? (
                      <Typography.Text type="secondary">偏好回流：{preferenceSummaryText}</Typography.Text>
                    ) : null}
                    {chartExplanation.alternativeChartTypes.length > 0 ? (
                      <Typography.Text type="secondary">
                        备选图表：{chartExplanation.alternativeChartTypes.join(" / ")}
                      </Typography.Text>
                    ) : null}
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>
      </Space>
    </Card>
  );
}

export const QueryWorkbenchCanvasChartsSection = memo(QueryWorkbenchCanvasChartsSectionInner);
