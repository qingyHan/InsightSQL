import { CheckCircleOutlined, ReloadOutlined, WarningOutlined } from "@ant-design/icons";
import { Alert, Button, Segmented, Select, Space, Tag, message } from "antd";
import { useEffect, useState } from "react";

import { usePersistentState } from "../../../hooks/usePersistentState";
import { formatGovernanceStageLabel } from "../../../utils/governanceStageLabels";
import {
  createTrainingOpsRefreshRun,
  getTrainingOpsBriefing,
  getTrainingOpsHandoff,
  getTrainingOpsSummary,
} from "../../../services/api";
import type { TrainingOpsBriefing, TrainingOpsHandoff, TrainingOpsSummary, UserRole } from "../../../types/api";
import { DeliveryCenterPanel } from "../../delivery-center/DeliveryCenterPanel";
import { PanelState } from "../../../components/PanelState";
import { RuntimeFeedbackPanel } from "../../runtime-feedback";
import { TrainingOpsOverview } from "./TrainingOpsOverview";
import { TrainingOpsTrainingLine } from "./TrainingOpsTrainingLine";
import { TrainingOpsGovernance } from "./TrainingOpsGovernance";
import { TrainingOpsReports } from "./TrainingOpsReports";
import { formatErrorMessage } from "../../../utils/errorHandler";

interface TrainingOpsPanelProps {
  actorRole: UserRole;
  onNavigate?: (tabKey: string) => void;
}

type TrainingOpsSection = "overview" | "training" | "governance" | "feedback" | "reports" | "delivery";

const TRAINING_SECTION_OPTIONS = [
  { label: "总览", value: "overview" },
  { label: "训练资产", value: "training" },
  { label: "治理审核", value: "governance" },
  { label: "反馈闭环", value: "feedback" },
  { label: "报告导出", value: "reports" },
  { label: "交付验收", value: "delivery" },
];

export function TrainingOpsPanel({ actorRole, onNavigate }: TrainingOpsPanelProps) {
  const [payload, setPayload] = useState<TrainingOpsSummary | null>(null);
  const [briefing, setBriefing] = useState<TrainingOpsBriefing | null>(null);
  const [handoff, setHandoff] = useState<TrainingOpsHandoff | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const canViewTrainingSections = actorRole !== "business_user";
  const [storedActiveSection, setStoredActiveSection] = usePersistentState<TrainingOpsSection>(
    "insightsql-training-ops-section",
    canViewTrainingSections ? "overview" : "delivery",
  );
  const activeSection: TrainingOpsSection = !canViewTrainingSections
    ? "delivery"
    : storedActiveSection === "feedback" || storedActiveSection === "delivery"
      ? storedActiveSection
      : storedActiveSection === "training" || storedActiveSection === "governance" || storedActiveSection === "reports"
        ? storedActiveSection
        : "overview";

  useEffect(() => {
    if (storedActiveSection !== activeSection) {
      setStoredActiveSection(activeSection);
    }
  }, [activeSection, setStoredActiveSection, storedActiveSection]);
  const requiresTrainingPayload =
    activeSection === "overview" ||
    activeSection === "training" ||
    activeSection === "governance" ||
    activeSection === "reports";

  async function loadTrainingOpsData(options?: {
    refreshMode?: "online" | "none";
    allowStateUpdate?: () => boolean;
  }) {
    const refreshMode = options?.refreshMode ?? "none";
    const allowStateUpdate = options?.allowStateUpdate ?? (() => true);

    setLoading(true);
    try {
      const nextPayload =
        refreshMode === "online"
          ? await createTrainingOpsRefreshRun()
          : await getTrainingOpsSummary();
      const [nextBriefing, nextHandoff] = await Promise.all([getTrainingOpsBriefing(), getTrainingOpsHandoff()]);
      if (!allowStateUpdate()) {
        return;
      }
      setPayload(nextPayload);
      setBriefing(nextBriefing);
      setHandoff(nextHandoff);
      setLoadError(null);
    } catch (error) {
      if (!allowStateUpdate()) {
        return;
      }
      setLoadError(formatErrorMessage(error));
      const text = error instanceof Error ? error.message : "训练运营数据加载失败";
      message.error({ content: text, key: "training-ops-load" });
    } finally {
      if (allowStateUpdate()) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    if (!canViewTrainingSections) {
      return;
    }
    let cancelled = false;
    void (async () => {
      await loadTrainingOpsData({ allowStateUpdate: () => !cancelled });
    })();
    return () => {
      cancelled = true;
    };
  }, [actorRole, canViewTrainingSections]);

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await loadTrainingOpsData({ refreshMode: "online" });
    } finally {
      setRefreshing(false);
    }
  }

  if (!canViewTrainingSections) {
    return (
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <DeliveryCenterPanel actorRole={actorRole} onNavigate={onNavigate} embedded />
      </Space>
    );
  }

  const showTrainingLoadingState = requiresTrainingPayload && !payload && loading;
  const showTrainingEmptyState = requiresTrainingPayload && !payload && !loading;
  const trainingBlockerCount = Array.isArray(payload?.guidance?.blockers) ? payload.guidance.blockers.length : 0;
  const summaryReady = payload?.summary?.ready_for_training === true;
  const trainingVerdict = summaryReady ? (trainingBlockerCount > 0 ? "conditional" : "ready") : "blocked";
  const trainingVerdictTitle =
    trainingVerdict === "ready"
      ? "可以进入正式训练实验"
      : trainingVerdict === "conditional"
        ? "可有条件进入训练实验"
        : "训练前置条件尚未满足";

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className="training-workspace">
      <div className="ops-subnav-toolbar">
        <div className="training-section-desktop">
          <Segmented
            block
            value={activeSection}
            onChange={(value) => setStoredActiveSection(value as TrainingOpsSection)}
            options={TRAINING_SECTION_OPTIONS}
          />
        </div>
        <Select
          className="training-section-mobile"
          value={activeSection}
          onChange={(value) => setStoredActiveSection(value as TrainingOpsSection)}
          options={TRAINING_SECTION_OPTIONS}
          aria-label="训练与交付分区"
        />
      </div>

      {loadError && payload ? (
        <Alert showIcon type="error" message="训练摘要刷新失败" description={`${loadError} 当前仍显示最近一次成功加载的数据。`} />
      ) : null}

      {activeSection === "overview" && payload ? (
        <section className={`training-decision-panel is-${trainingVerdict}`}>
          <div className="training-decision-heading">
            <span className="training-decision-icon">
              {trainingVerdict === "ready" ? <CheckCircleOutlined /> : <WarningOutlined />}
            </span>
            <div>
              <span>训练运行判断</span>
              <h2>{trainingVerdictTitle}</h2>
              <p>
                {trainingVerdict === "ready"
                  ? "训练样本、审核状态和治理前置条件当前均满足实验要求。"
                  : trainingVerdict === "conditional"
                    ? `训练主链已满足实验条件，但仍有 ${trainingBlockerCount} 项治理事项需要在运行前确认。`
                    : `当前有 ${trainingBlockerCount} 项关键前置条件未满足，应先补齐证据再启动训练。`}
              </p>
            </div>
            <Tag
              color={trainingVerdict === "ready" ? "green" : trainingVerdict === "conditional" ? "warning" : "error"}
            >
              {trainingVerdict === "ready" ? "已就绪" : trainingVerdict === "conditional" ? "有条件" : "未就绪"}
            </Tag>
            <div className="training-decision-actions">
              <Button icon={<ReloadOutlined />} onClick={() => void handleRefresh()} loading={refreshing}>
                刷新
              </Button>
            </div>
          </div>
          <div className="training-metric-strip">
            <article>
              <span>当前阶段</span>
              <strong>{formatGovernanceStageLabel(briefing?.current_stage)}</strong>
            </article>
            <article>
              <span>训练样本</span>
              <strong>{String(payload.summary?.combined_record_count ?? 0)}</strong>
            </article>
            <article>
              <span>待审积压</span>
              <strong>
                {String(payload.summary?.real_holdout_pending_count ?? 0)} /{" "}
                {String(payload.summary?.demo_holdout_pending_count ?? 0)}
              </strong>
            </article>
            <article className={trainingBlockerCount ? "is-warning" : ""}>
              <span>就绪评分 / 阻塞</span>
              <strong>
                {String(payload.guidance?.readiness_score ?? 0)} / {trainingBlockerCount}
              </strong>
            </article>
          </div>
        </section>
      ) : null}

      {showTrainingLoadingState ? (
        <PanelState
          compact
          loading
          eyebrow="训练/交付"
          title="训练摘要加载中"
          description="正在汇总合并训练资产、反馈训练包、留出集审核和就绪状态。"
          tone="info"
        />
      ) : null}

      {showTrainingEmptyState ? (
        <PanelState
          compact
          eyebrow="训练/交付"
          title={loadError ? "训练摘要暂不可用" : "暂无训练摘要"}
          description={loadError ?? "当前还没有可展示的训练摘要。"}
          tone="warning"
          action={
            <Space wrap style={{ justifyContent: "center" }}>
              <Button type="primary" onClick={() => void loadTrainingOpsData()} loading={loading}>
                重新加载
              </Button>
            </Space>
          }
        />
      ) : null}

      {activeSection === "overview" && payload ? (
        <TrainingOpsOverview
          payload={payload}
          briefing={briefing}
          handoff={handoff}
          setActiveSection={setStoredActiveSection}
        />
      ) : null}
      {activeSection === "training" && payload ? <TrainingOpsTrainingLine payload={payload} /> : null}
      {activeSection === "governance" && payload ? <TrainingOpsGovernance payload={payload} /> : null}
      {activeSection === "feedback" ? <RuntimeFeedbackPanel actorRole={actorRole} onNavigate={onNavigate} /> : null}
      {activeSection === "reports" && payload ? <TrainingOpsReports payload={payload} /> : null}
      {activeSection === "delivery" ? (
        <DeliveryCenterPanel actorRole={actorRole} onNavigate={onNavigate} embedded />
      ) : null}
    </Space>
  );
}
