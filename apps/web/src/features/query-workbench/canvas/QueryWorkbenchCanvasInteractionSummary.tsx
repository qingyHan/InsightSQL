import { Alert, Breadcrumb, Button, Space, Typography } from "antd";

import type { ChartSelectionFilter } from "../shared";

interface QueryWorkbenchCanvasInteractionSummaryProps {
  chartFilters: ChartSelectionFilter[];
  chartFilterLabel: string;
  hasOverrides: boolean;
  canRunQueries: boolean;
  warnings: string[];
  onResetChartOverrides: () => void;
  onResetResultInteractions: () => void;
  onClearChartFilter: (dimension?: string) => void;
  onFollowUp: (
    focusDimension?: string,
    focusValue?: string,
    targetDimension?: string,
    questionOverride?: string
  ) => void;
}

export function QueryWorkbenchCanvasInteractionSummary({
  chartFilters,
  chartFilterLabel,
  hasOverrides,
  canRunQueries,
  warnings,
  onResetChartOverrides,
  onResetResultInteractions,
  onClearChartFilter,
  onFollowUp,
}: QueryWorkbenchCanvasInteractionSummaryProps) {
  return (
    <>
      {(chartFilters.length > 0 || hasOverrides) ? (
        <div className="result-interaction-strip">
          <div className="result-interaction-copy">
            <Typography.Text strong>结果交互状态</Typography.Text>
            <Typography.Text type="secondary">
              {chartFilters.length > 0 ? `已启用 ${chartFilters.length} 个联动筛选` : "当前图表已被手动切换，可随时恢复系统推荐。"}
            </Typography.Text>
          </div>
          <Space wrap>
            {hasOverrides ? (
              <Button size="small" onClick={onResetChartOverrides}>
                恢复系统推荐图
              </Button>
            ) : null}
            <Button size="small" onClick={onResetResultInteractions}>
              重置结果交互
            </Button>
          </Space>
        </div>
      ) : null}

      {chartFilters.length > 0 ? (
        <Alert
          type="info"
          showIcon
          message={`图表联动筛选已生效：${chartFilterLabel}`}
          description={
            <Space direction="vertical" size={8}>
              <Typography.Text type="secondary">
                已应用结果联动筛选，可继续下钻或返回全局视图。
              </Typography.Text>
              <Breadcrumb
                items={[
                  { title: "图表联动" },
                  ...chartFilters.map((filter) => ({
                    title: `${filter.dimension}=${filter.value}`,
                  })),
                ]}
              />
              <Space wrap>
                {chartFilters.map((filter) => (
                  <Button key={filter.dimension} size="small" onClick={() => onClearChartFilter(filter.dimension)}>
                    清除 {filter.dimension}
                  </Button>
                ))}
                <Button size="small" onClick={() => onClearChartFilter()}>
                  清空筛选
                </Button>
                {canRunQueries ? (
                  <Button
                    size="small"
                    type="primary"
                    onClick={() => {
                      const latestFilter = chartFilters[chartFilters.length - 1];
                      if (latestFilter) {
                        onFollowUp(
                          latestFilter.dimension,
                          latestFilter.value,
                          latestFilter.targetDimension,
                          latestFilter.suggestedQuestion
                        );
                      }
                    }}
                  >
                    基于当前筛选继续下钻
                  </Button>
                ) : null}
              </Space>
            </Space>
          }
        />
      ) : null}

      {warnings.length > 0 ? <Alert type="info" showIcon message={warnings.join("；")} /> : null}
    </>
  );
}
