import { Tag, Typography } from "antd";
import type { QuerySession } from "../../../types/api";
import { QueryWorkbenchFlowStrip } from "./QueryWorkbenchFlowStrip";
import { formatQuerySessionStatusLabel, type WorkspaceView } from "../shared";

interface QueryWorkbenchSessionOverviewCardProps {
  question: string;
  blockedAction: string;
  status: QuerySession["status"];
  datasourceName?: string;
  datasetCount: number;
  hasSqlDraft: boolean;
  hasExecutionDatasets: boolean;
  historicalSummaryOnly?: boolean;
  feedbackCount: number;
  totalElapsed: string;
  workspaceView: WorkspaceView;
  onWorkspaceViewChange: (value: WorkspaceView) => void;
}

function resolveStatusColor(status: QuerySession["status"]) {
  if (status === "failed") {
    return "red";
  }
  if (status === "completed") {
    return "green";
  }
  return "blue";
}

export function QueryWorkbenchSessionOverviewCard({
  question,
  blockedAction,
  status,
  datasourceName,
  datasetCount,
  hasSqlDraft,
  hasExecutionDatasets,
  historicalSummaryOnly = false,
  feedbackCount,
  totalElapsed,
  workspaceView,
  onWorkspaceViewChange,
}: QueryWorkbenchSessionOverviewCardProps) {
  return (
    <div className="session-summary-bar">
      <div className="session-summary-main">
        <Typography.Title level={5} style={{ margin: 0, flex: 1, minWidth: 0 }} ellipsis>
          {question}
        </Typography.Title>
        <Tag color={resolveStatusColor(status)} style={{ margin: 0, flexShrink: 0 }}>
          {formatQuerySessionStatusLabel(status)}
        </Tag>
      </div>

      <div className="session-summary-meta">
        {datasourceName ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {datasourceName}
          </Typography.Text>
        ) : null}
        {totalElapsed !== "待记录" ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            耗时 {totalElapsed}
          </Typography.Text>
        ) : null}
        {datasetCount > 0 ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {datasetCount} 个数据集
          </Typography.Text>
        ) : null}
        {historicalSummaryOnly ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            仅保留结果摘要
          </Typography.Text>
        ) : null}
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {blockedAction}
        </Typography.Text>
      </div>

      <QueryWorkbenchFlowStrip
        activeSessionStatus={status}
        hasSqlDraft={hasSqlDraft}
        hasExecutionDatasets={hasExecutionDatasets}
        historicalSummaryOnly={historicalSummaryOnly}
        datasetCount={datasetCount}
        feedbackCount={feedbackCount}
        workspaceView={workspaceView}
        onWorkspaceViewChange={onWorkspaceViewChange}
      />
    </div>
  );
}
