import { Alert, Card, Space, Table, Typography } from "antd";

import type { QuerySession } from "../../../types/api";
import type { CardSize, ChartSelectionFilter } from "../shared";

interface QueryWorkbenchCanvasDatasetSectionProps {
  cardSize: CardSize;
  datasets: NonNullable<NonNullable<QuerySession["execution_result"]>["datasets"]>;
  chartFilters: ChartSelectionFilter[];
}

function applyChartFilters(
  rows: Record<string, unknown>[],
  columns: string[],
  chartFilters: ChartSelectionFilter[]
) {
  return rows.filter((row) =>
    chartFilters.every((filter) => !columns.includes(filter.dimension) || String(row[filter.dimension]) === filter.value)
  );
}

export function QueryWorkbenchCanvasDatasetSection({
  cardSize,
  datasets,
  chartFilters,
}: QueryWorkbenchCanvasDatasetSectionProps) {
  const safeDatasets = datasets ?? [];
  return (
    <Card
      size={cardSize}
      type="inner"
      title="结果数据明细"
      extra={`${safeDatasets.length} 组数据`}
    >
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        <Typography.Text type="secondary">
          这里先核对原始结果、筛选后行数和脱敏字段，确认数据本身没有跑偏，再进入图表联动分析。
        </Typography.Text>
        {safeDatasets.map((dataset) => {
          const filteredRows = applyChartFilters(dataset.rows, dataset.columns, chartFilters);
          const maskedFields = dataset.masked_fields ?? [];
          return (
            <Card key={dataset.step_id} size={cardSize} type="inner" title={dataset.title}>
              {chartFilters.length > 0 ? (
                <Typography.Text type="secondary">
                  当前筛选后显示 {filteredRows.length} / {dataset.row_count} 行
                </Typography.Text>
              ) : null}
              {maskedFields.length > 0 ? (
                <Alert
                  type="warning"
                  showIcon
                  style={{ marginBottom: 12 }}
                  message={`以下字段已按权限脱敏：${maskedFields.join("、")}`}
                />
              ) : null}
              <Table
                size="small"
                pagination={false}
                scroll={{ x: true }}
                rowKey={(_, index) => `${dataset.step_id}-${index}`}
                dataSource={filteredRows}
                columns={dataset.columns.map((column) => ({ title: column, dataIndex: column, key: column }))}
              />
            </Card>
          );
        })}
      </Space>
    </Card>
  );
}
