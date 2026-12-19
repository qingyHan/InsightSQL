import type { QuerySession } from "../../../types/api";
import type { WorkspaceView } from "../shared";

interface QueryWorkbenchFlowStripProps {
  activeSessionStatus: QuerySession["status"];
  hasSqlDraft: boolean;
  hasExecutionDatasets: boolean;
  historicalSummaryOnly: boolean;
  datasetCount: number;
  feedbackCount: number;
  workspaceView: WorkspaceView;
  onWorkspaceViewChange: (value: WorkspaceView) => void;
}

type FlowTone = "done" | "current" | "pending" | "attention";

interface FlowStep {
  key: string;
  view: WorkspaceView;
  eyebrow: string;
  title: string;
  stateLabel: string;
  tone: FlowTone;
  disabled?: boolean;
}

function isExecutionRunning(status: QuerySession["status"]) {
  return status === "executing" || status === "post_processing" || status === "visualizing" || status === "insight_generating";
}

export function QueryWorkbenchFlowStrip({
  activeSessionStatus,
  hasSqlDraft,
  hasExecutionDatasets,
  historicalSummaryOnly,
  datasetCount,
  feedbackCount,
  workspaceView,
  onWorkspaceViewChange,
}: QueryWorkbenchFlowStripProps) {
  const steps: FlowStep[] = [
    {
      key: "overview",
      view: "overview",
      eyebrow: "01 理解校核",
      title: "理解与 SQL 草案",
      stateLabel: hasSqlDraft ? "已就绪" : activeSessionStatus === "clarify_pending" ? "待澄清" : "进行中",
      tone: workspaceView === "overview" ? "current" : hasSqlDraft ? "done" : "pending",
    },
    {
      key: "operations",
      view: "operations",
      eyebrow: "02 批准执行",
      title: "审批与执行轨迹",
      stateLabel:
        activeSessionStatus === "approval_pending"
          ? "待审批"
          : activeSessionStatus === "failed"
            ? "待复盘"
            : isExecutionRunning(activeSessionStatus)
              ? "执行中"
              : hasExecutionDatasets || historicalSummaryOnly
                ? "已执行"
                : "待执行",
      tone:
        workspaceView === "operations"
          ? "current"
          : activeSessionStatus === "failed"
            ? "attention"
            : activeSessionStatus === "approval_pending" || isExecutionRunning(activeSessionStatus) || hasExecutionDatasets || historicalSummaryOnly
              ? "done"
              : "pending",
    },
    {
      key: "canvas",
      view: "canvas",
      eyebrow: "03 结果洞察",
      title: "结果画布与下钻",
      stateLabel: hasExecutionDatasets ? `${datasetCount} 组结果` : historicalSummaryOnly ? "明细未保留" : "等待结果",
      tone: workspaceView === "canvas" ? "current" : hasExecutionDatasets ? "done" : historicalSummaryOnly ? "attention" : "pending",
      disabled: !hasExecutionDatasets && !historicalSummaryOnly,
    },
    {
      key: "feedback",
      view: "feedback",
      eyebrow: "04 反馈闭环",
      title: "反馈沉淀与导出",
      stateLabel: feedbackCount > 0 ? `${feedbackCount} 条反馈` : "待沉淀",
      tone: workspaceView === "feedback" ? "current" : feedbackCount > 0 ? "done" : "pending",
    },
  ];

  return (
    <div className="analysis-flow-strip" aria-label="分析主链导航">
      {steps.map((step) => (
        <button
          key={step.key}
          type="button"
          className={`analysis-flow-step is-${step.tone}${workspaceView === step.view ? " is-active" : ""}`}
          onClick={() => onWorkspaceViewChange(step.view)}
          disabled={step.disabled}
        >
          <div className="analysis-flow-step-head">
            <span>{step.eyebrow}</span>
            <b>{step.title}</b>
            <strong className="analysis-flow-step-state">{step.stateLabel}</strong>
          </div>
        </button>
      ))}
    </div>
  );
}
