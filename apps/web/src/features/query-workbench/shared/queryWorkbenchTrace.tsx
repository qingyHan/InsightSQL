import { Card, Space, Tag, Typography } from "antd";
import type { ReactNode } from "react";

import type { QuerySession } from "../../../types/api";
import { formatRuntimeFeedbackProvider } from "../../../utils/runtimeFeedbackLabels";
import type { CardSize } from "./queryWorkbenchShared";

export interface QueryWorkbenchTraceAlert {
  type: "warning" | "success";
  message: string;
  description: string;
}

export function readTraceString(
  trace: Record<string, unknown> | null | undefined,
  key: string
) {
  const value = trace?.[key];
  return typeof value === "string" && value.trim() ? value : undefined;
}

export function readTraceNumber(
  trace: Record<string, unknown> | null | undefined,
  key: string
) {
  const value = trace?.[key];
  return typeof value === "number" ? value : undefined;
}

export function readTraceBoolean(
  trace: Record<string, unknown> | null | undefined,
  key: string
) {
  const value = trace?.[key];
  return typeof value === "boolean" ? value : undefined;
}

export function traceTagColor(provider?: string) {
  if (provider === "local") {
    return "green";
  }
  if (provider === "api" || provider === "compatible_api" || provider === "openai" || provider === "deepseek") {
    return "blue";
  }
  if (provider === "heuristic") {
    return "default";
  }
  return "purple";
}

export function formatTraceProviderLabel(provider?: string) {
  return provider ? formatRuntimeFeedbackProvider(provider) : "未记录";
}

export function formatTraceRouteStatusLabel(usedFallback?: boolean) {
  return usedFallback ? "回退链路" : "直接链路";
}

export function buildUnderstandingTraceAlert(
  trace: Record<string, unknown> | null | undefined
): QueryWorkbenchTraceAlert | undefined {
  if (!trace) {
    return undefined;
  }
  if (readTraceBoolean(trace, "used_fallback")) {
    return {
      type: "warning",
      message: "理解阶段已触发 API 兜底",
      description: readTraceString(trace, "reason") ?? "系统已从本地模型回退到外部模型。",
    };
  }
  if (readTraceString(trace, "provider") === "local") {
    return {
      type: "success",
      message: "理解阶段当前走本地模型主链",
      description: `${readTraceString(trace, "model") ?? "local"} 已参与本次会话理解。`,
    };
  }
  return undefined;
}

export function renderSessionProviderTag(session: QuerySession): ReactNode {
  const provider = readTraceString(session.understanding_trace, "provider");
  if (!provider) {
    return null;
  }
  return <Tag color={traceTagColor(provider)}>理解 {formatTraceProviderLabel(provider)}</Tag>;
}

export function renderSessionFallbackTag(session: QuerySession): ReactNode {
  if (readTraceBoolean(session.understanding_trace, "used_fallback")) {
    return <Tag color="orange">API 回退</Tag>;
  }
  return null;
}

interface QueryWorkbenchTraceCardProps {
  cardSize: CardSize;
  title: string;
  trace: Record<string, unknown> | null | undefined;
}

export function QueryWorkbenchTraceCard({
  cardSize,
  title,
  trace,
}: QueryWorkbenchTraceCardProps) {
  if (!trace) {
    return (
      <Card size={cardSize} type="inner" title={title} className="model-trace-card">
        <Typography.Text type="secondary">当前阶段还没有可展示的模型链路信息。</Typography.Text>
      </Card>
    );
  }

  const provider = readTraceString(trace, "provider");
  const model = readTraceString(trace, "model") ?? "未记录";
  const reason = readTraceString(trace, "reason") ?? "未提供路由原因";
  const attempts = readTraceNumber(trace, "attempts");
  const routeScore = readTraceNumber(trace, "route_score");
  const totalTokens = readTraceNumber(trace, "total_tokens");
  const usedFallback = readTraceBoolean(trace, "used_fallback");

  return (
    <Card
      size={cardSize}
      type="inner"
      title={title}
      extra={
        <Space wrap>
          <Tag color={traceTagColor(provider)}>{formatTraceProviderLabel(provider)}</Tag>
          <Tag color={usedFallback ? "red" : "green"}>{formatTraceRouteStatusLabel(usedFallback)}</Tag>
        </Space>
      }
      className="model-trace-card"
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Space wrap>
          <Tag>{model}</Tag>
          {attempts !== undefined ? <Tag>attempts {attempts}</Tag> : null}
          {routeScore !== undefined ? <Tag>route {routeScore}</Tag> : null}
          {totalTokens !== undefined ? <Tag>tokens {totalTokens}</Tag> : null}
        </Space>
        <Typography.Text type="secondary">{reason}</Typography.Text>
      </Space>
    </Card>
  );
}
