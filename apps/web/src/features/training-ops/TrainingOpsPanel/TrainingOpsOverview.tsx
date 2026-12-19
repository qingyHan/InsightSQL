import { Button, Space, Typography } from "antd";
import { WorkspaceExportActions } from "../../../components/WorkspaceExportActions";
import { downloadTrainingOpsHandoffJson, downloadTrainingOpsHandoffMarkdown } from "../../../services/api";
import type { TrainingOpsBriefing, TrainingOpsHandoff, TrainingOpsSummary } from "../../../types/api";
import { createExportActions } from "../../../utils/createExportActions";

interface TrainingOpsOverviewProps {
  payload: TrainingOpsSummary;
  briefing: TrainingOpsBriefing | null;
  handoff: TrainingOpsHandoff | null;
  setActiveSection: (section: "overview" | "training" | "governance" | "feedback" | "reports" | "delivery") => void;
}

export function TrainingOpsOverview({
  payload,
  briefing: _briefing,
  handoff,
  setActiveSection,
}: TrainingOpsOverviewProps) {
  const summary = payload.summary;
  const blockers = Array.isArray(summary.blockers ?? payload.guidance?.blockers)
    ? ((summary.blockers ?? payload.guidance?.blockers) as unknown[]).map((item) => String(item))
    : [];
  const handoffExportActions = createExportActions([
    {
      key: "handoff-json-primary",
      label: "导出交接 JSON",
      download: downloadTrainingOpsHandoffJson,
      filename: "training-ops-handoff-latest.json",
      successLabel: "训练运营交接 JSON",
      primary: true,
    },
    {
      key: "handoff-md-secondary",
      label: "导出交接 MD",
      download: downloadTrainingOpsHandoffMarkdown,
      filename: "training-ops-handoff-latest.md",
      successLabel: "训练运营交接单 MD",
    },
  ]);

  return (
    <div className="training-overview-layout">
      <section className="training-next-step">
        <span>下一步</span>
        <h3>
          {blockers.length > 0
            ? "先清阻塞项再推进训练"
            : !(summary.ready_for_training as boolean)
              ? "继续补样本与治理数据"
              : "可以继续进入正式训练实验"}
        </h3>
        <p>
          {blockers.length > 0
            ? `${blockers.length} 项依赖仍需确认，先完成报告与证据复核。`
            : "当前没有前置阻塞，可继续检查治理结果并安排训练运行。"}
        </p>
        <Button type="primary" onClick={() => setActiveSection(blockers.length > 0 ? "reports" : "governance")}>
          {blockers.length > 0 ? "查看阻塞与报告" : "检查治理状态"}
        </Button>
      </section>

      <section className="training-signal-panel">
        <div className="training-section-heading">
          <div>
            <span>运行上下文</span>
            <h3>训练准备信号</h3>
          </div>
          <strong>{blockers.length > 0 ? `${blockers.length} 项缺失` : "依赖就绪"}</strong>
        </div>
        <div className="training-signal-grid">
          <article>
            <span>主链状态</span>
            <strong>{Number(summary.adapter_fallback_case_count ?? 0) > 0 ? "仍有回退样本" : "主链稳定"}</strong>
          </article>
          <article>
            <span>审核积压</span>
            <strong>
              {String(summary.real_holdout_pending_count ?? 0)} + {String(summary.demo_holdout_pending_count ?? 0)}
            </strong>
          </article>
          <article>
            <span>下一检查点</span>
            <strong>{(summary.ready_for_training as boolean) ? "进入正式训练" : "补齐前置条件"}</strong>
          </article>
        </div>
      </section>

      {handoff ? (
        <details className="training-evidence-disclosure">
          <summary>查看运营高亮与交接证据</summary>
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            {handoff.operational_highlights?.length > 0 ? (
              handoff.operational_highlights.map((item, index) => (
                <div key={`${item.key ?? item.title ?? "highlight"}-${index + 1}`} className="training-evidence-row">
                  <span>运营高亮</span>
                  <strong>{String(item.title ?? "运营高亮")}</strong>
                </div>
              ))
            ) : (
              <Typography.Text type="secondary">暂无运营高亮</Typography.Text>
            )}
            <WorkspaceExportActions actions={handoffExportActions} />
          </Space>
        </details>
      ) : null}
    </div>
  );
}
