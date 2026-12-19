import { Collapse } from "antd";
import type { ComponentProps } from "react";

import type { QuerySession } from "../../../types/api";
import type { CardSize } from "../shared";
import { QueryWorkbenchCanvasOverviewSection } from "./QueryWorkbenchCanvasOverviewSection";
import { QueryWorkbenchCanvasResultsSection } from "./QueryWorkbenchCanvasResultsSection";
import { QueryWorkbenchFeedbackSection } from "../feedback/QueryWorkbenchFeedbackSection";
import { QueryWorkbenchOperationsSection } from "../operations/QueryWorkbenchOperationsSection";
import { QueryWorkbenchApprovalSection } from "../overview/QueryWorkbenchApprovalSection";
import { QueryWorkbenchSessionOverviewCard } from "../overview/QueryWorkbenchSessionOverviewCard";
import { QueryWorkbenchUnderstandingCard } from "../overview/QueryWorkbenchUnderstandingCard";

interface QueryWorkbenchActiveSessionContentProps {
  showOverview: boolean;
  showCanvas: boolean;
  showCanvasContent: boolean;
  historicalSummaryOnly: boolean;
  showFeedback: boolean;
  showOperations: boolean;
  cardSize: CardSize;
  activeSession: QuerySession;
  submitting: boolean;
  sessionOverviewProps: ComponentProps<typeof QueryWorkbenchSessionOverviewCard>;
  understandingCardProps: ComponentProps<typeof QueryWorkbenchUnderstandingCard>;
  approvalSectionProps: ComponentProps<typeof QueryWorkbenchApprovalSection>;
  canvasOverviewProps: ComponentProps<typeof QueryWorkbenchCanvasOverviewSection>;
  canvasResultsProps: ComponentProps<typeof QueryWorkbenchCanvasResultsSection>;
  operationsSectionProps: ComponentProps<typeof QueryWorkbenchOperationsSection>;
}

export function QueryWorkbenchActiveSessionContent({
  showOverview,
  showCanvas,
  showCanvasContent,
  historicalSummaryOnly,
  showFeedback,
  showOperations,
  cardSize,
  activeSession,
  submitting,
  sessionOverviewProps,
  understandingCardProps,
  approvalSectionProps,
  canvasOverviewProps,
  canvasResultsProps,
  operationsSectionProps,
}: QueryWorkbenchActiveSessionContentProps) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16, width: "100%" }}>
      {/* ① 统一头部：问题 + 状态 + 元信息 + 主链流程 */}
      <QueryWorkbenchSessionOverviewCard {...sessionOverviewProps} />

      {/* ② 审批区（需要用户操作时醒目展示） */}
      <QueryWorkbenchApprovalSection {...approvalSectionProps} />

      {/* ③ 结果区优先展示 — 核心焦点 */}
      {showCanvas && showCanvasContent ? (
        <>
          <QueryWorkbenchCanvasOverviewSection {...canvasOverviewProps} />
          <QueryWorkbenchCanvasResultsSection {...canvasResultsProps} />
        </>
      ) : null}

      {showCanvas && historicalSummaryOnly ? (
        <section className="wb-result-unavailable" aria-label="历史结果摘要说明">
          <strong>该历史会话仅保留结果摘要</strong>
          <p>执行状态、图表数量和反馈证据仍可追溯，但原始结果集未包含在恢复资产中。</p>
        </section>
      ) : null}

      {/* ④ 反馈区 */}
      {showFeedback ? (
        <QueryWorkbenchFeedbackSection
          cardSize={cardSize}
          activeSession={activeSession}
          submitting={submitting}
        />
      ) : null}

      {/* ⑤ 可折叠诊断面板 */}
      <Collapse
        ghost
        size="small"
        items={[
          ...(showOverview
            ? [
                {
                  key: "understanding",
                  label: "理解轨迹详情",
                  children: <QueryWorkbenchUnderstandingCard {...understandingCardProps} />,
                },
              ]
            : []),
          ...(showOperations
            ? [
                {
                  key: "operations",
                  label: "执行操作日志",
                  children: <QueryWorkbenchOperationsSection {...operationsSectionProps} />,
                },
              ]
            : []),
        ]}
      />
    </div>
  );
}
