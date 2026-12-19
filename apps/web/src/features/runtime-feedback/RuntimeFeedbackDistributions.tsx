import { Card, Space, Tag, Typography } from "antd";
import type { RuntimeFeedbackDashboard } from "../../types/api";
import { PanelState } from "../../components/PanelState";
import { createFailureAttributionStageFormatter, formatFailureAttributionSample } from "../../utils/failureAttribution";
import {
  createResultQualityWarningFormatter,
  formatResultQualityReviewAction,
} from "../../utils/resultQualityWarnings";
import {
  formatRuntimeFeedbackProvider,
  formatRuntimeFeedbackRating,
  formatRuntimeFeedbackResolution,
  formatRuntimeFeedbackTag,
  formatRuntimeFeedbackType,
} from "../../utils/runtimeFeedbackLabels";
import {
  createTrustedEvidenceTypeFormatter,
  createTrustedReviewActionFormatter,
  createTrustedSemanticEvidenceFormatter,
} from "../../utils/trustedObservability";

interface RuntimeFeedbackDistributionsProps {
  dashboard: RuntimeFeedbackDashboard;
}

function renderDistribution(
  title: string,
  distribution: Record<string, number> | undefined,
  formatKey: (key: string) => string = (key) => key,
) {
  const entries = Object.entries(distribution ?? {});
  return (
    <Card size="small" type="inner" title={title}>
      {entries.length === 0 ? (
        <PanelState
          compact
          embedded
          eyebrow="分布概览"
          title="暂无数据"
          description="当前还没有可展示的分布信息。"
          tone="warning"
        />
      ) : (
        <Space wrap>
          {entries.map(([key, value]) => (
            <Tag key={key} color="blue">
              {formatKey(key)}: {value}
            </Tag>
          ))}
        </Space>
      )}
    </Card>
  );
}

function readStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    .map((item) => item.trim());
}

function renderTraceFailureSamples(samples: string[]) {
  return (
    <Card size="small" type="inner" title="可信观测失败轨迹样本">
      {samples.length === 0 ? (
        <PanelState
          compact
          embedded
          eyebrow="可信观测"
          title="暂无失败轨迹样本"
          description="当前没有可展示的失败或阻断轨迹样本。"
          tone="success"
        />
      ) : (
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          {samples.slice(0, 10).map((sample) => (
            <Typography.Text code key={sample}>
              {formatFailureAttributionSample(sample)}
            </Typography.Text>
          ))}
        </Space>
      )}
    </Card>
  );
}

export function RuntimeFeedbackDistributions({ dashboard }: RuntimeFeedbackDistributionsProps) {
  const formatResultQualityWarning = createResultQualityWarningFormatter(dashboard.result_quality_warning_labels);
  const formatFailureStage = createFailureAttributionStageFormatter(dashboard.failure_attribution_stage_catalog);
  const formatTrustedEvidenceType = createTrustedEvidenceTypeFormatter(
    dashboard.trusted_observability_evidence_type_labels,
  );
  const formatTrustedReviewAction = createTrustedReviewActionFormatter(
    dashboard.trusted_observability_review_action_labels,
  );
  const formatTrustedSemanticEvidence = createTrustedSemanticEvidenceFormatter(
    dashboard.trusted_observability_semantic_evidence_labels,
  );
  const traceFailureSamples = readStringList(dashboard.trusted_observability_trace_failure_samples);

  return (
    <div className="ops-section-grid">
      {renderDistribution(
        "反馈类型分布",
        dashboard.distributions?.feedback_type_distribution,
        formatRuntimeFeedbackType,
      )}
      {renderDistribution(
        "模型提供方分布",
        dashboard.distributions?.provider_distribution,
        formatRuntimeFeedbackProvider,
      )}
      {renderDistribution(
        "运行后端分布",
        dashboard.distributions?.runtime_backend_distribution,
        formatRuntimeFeedbackProvider,
      )}
      {renderDistribution("反馈标签分布", dashboard.distributions?.tag_distribution, formatRuntimeFeedbackTag)}
      {renderDistribution(
        "结果质量告警分布",
        dashboard.distributions?.result_quality_warning_code_distribution,
        formatResultQualityWarning,
      )}
      {renderDistribution(
        "结果质量复核行动分布",
        dashboard.distributions?.result_quality_review_action_distribution,
        formatResultQualityReviewAction,
      )}
      {renderDistribution(
        "结果质量失败阶段分布",
        dashboard.distributions?.failed_trace_stage_distribution,
        formatFailureStage,
      )}
      {renderDistribution(
        "可信观测证据类型",
        dashboard.distributions?.trusted_observability_evidence_type_distribution,
        formatTrustedEvidenceType,
      )}
      {renderDistribution(
        "可信观测缺失证据",
        dashboard.distributions?.trusted_observability_missing_evidence_distribution,
        formatTrustedEvidenceType,
      )}
      {renderDistribution(
        "可信观测审查动作",
        dashboard.distributions?.trusted_observability_review_action_distribution,
        formatTrustedReviewAction,
      )}
      {renderDistribution(
        "可信语义证据计数",
        dashboard.distributions?.trusted_observability_semantic_evidence_count_distribution,
        formatTrustedSemanticEvidence,
      )}
      {renderTraceFailureSamples(traceFailureSamples)}
      {renderDistribution("评分分布", dashboard.distributions?.rating_distribution, formatRuntimeFeedbackRating)}
      {renderDistribution(
        "反馈处理结果分布",
        dashboard.distributions?.resolution_distribution,
        formatRuntimeFeedbackResolution,
      )}
    </div>
  );
}
