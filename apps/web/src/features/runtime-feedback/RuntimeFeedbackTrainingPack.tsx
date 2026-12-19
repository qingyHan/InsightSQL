import { Card, Descriptions, Space, Tag } from "antd";
import type { RuntimeFeedbackTrainingPack } from "../../types/api";
import { formatFailureAttributionStage } from "../../utils/failureAttribution";
import { formatResultQualityWarning } from "../../utils/resultQualityWarnings";
import { formatRuntimeFeedbackProvider, formatRuntimeFeedbackTag } from "../../utils/runtimeFeedbackLabels";
import {
  formatTrustedEvidenceType,
  formatTrustedReviewAction,
  formatTrustedSemanticEvidence,
} from "../../utils/trustedObservability";

interface RuntimeFeedbackTrainingPackComponentProps {
  trainingPack: RuntimeFeedbackTrainingPack;
}

function renderReadyTag(value: unknown) {
  return value === true ? <Tag color="green">就绪</Tag> : <Tag color="orange">未就绪</Tag>;
}

function renderGateTag(value: unknown) {
  if (value === true) {
    return <Tag color="green">通过</Tag>;
  }
  if (value === false) {
    return <Tag color="orange">未通过</Tag>;
  }
  return <Tag color="default">未记录</Tag>;
}

function readNumber(value: unknown): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function readDistribution(value: unknown): Array<[string, number]> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return [];
  }
  return Object.entries(value)
    .map(([key, rawCount]): [string, number] => [key, readNumber(rawCount)])
    .filter(([, count]) => count > 0)
    .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey));
}

function renderDistributionTags(entries: Array<[string, number]>, formatKey: (key: string) => string) {
  if (entries.length === 0) {
    return <Tag color="default">暂无</Tag>;
  }
  return (
    <Space wrap>
      {entries.map(([key, count]) => (
        <Tag key={key} color="blue">
          {formatKey(key)}: {count}
        </Tag>
      ))}
    </Space>
  );
}

export function RuntimeFeedbackTrainingPack({ trainingPack }: RuntimeFeedbackTrainingPackComponentProps) {
  const trainingSummary = trainingPack.summary;
  const unmetConditions = Array.isArray(trainingSummary.unmet_conditions) ? trainingSummary.unmet_conditions : [];
  const fallbackRecordCount = readNumber(trainingSummary.fallback_record_count);
  const repairRecordCount = readNumber(trainingSummary.repair_record_count);
  const providerDistribution = readDistribution(trainingSummary.provider_distribution);
  const tagDistribution = readDistribution(trainingSummary.tag_distribution);
  const hasQualitySlices =
    fallbackRecordCount > 0 || repairRecordCount > 0 || providerDistribution.length > 0 || tagDistribution.length > 0;
  const preferenceSkippedResultQualityNeedsReviewCount = readNumber(
    trainingSummary.preference_skipped_result_quality_needs_review_count,
  );
  const revisionSkippedResultQualityNeedsReviewCount = readNumber(
    trainingSummary.revision_skipped_result_quality_needs_review_count,
  );
  const skippedResultQualityNeedsReviewCount = readNumber(trainingSummary.skipped_result_quality_needs_review_count);
  const skippedResultQualityWarningDistribution =
    readDistribution(trainingSummary.skipped_result_quality_warning_label_distribution).length > 0
      ? readDistribution(trainingSummary.skipped_result_quality_warning_label_distribution)
      : readDistribution(trainingSummary.skipped_result_quality_warning_code_distribution);
  const skippedResultQualityFailedTraceStageDistribution = readDistribution(
    trainingSummary.skipped_result_quality_failed_trace_stage_distribution,
  );
  const skippedResultQualityTraceFailureRecordCount = readNumber(
    trainingSummary.skipped_result_quality_trace_failure_record_count,
  );
  const trustedObservabilityEvidenceDistribution = readDistribution(
    trainingSummary.trusted_observability_evidence_type_distribution,
  );
  const trustedObservabilityMissingEvidenceDistribution = readDistribution(
    trainingSummary.trusted_observability_missing_evidence_distribution,
  );
  const trustedObservabilityReviewActionDistribution = readDistribution(
    trainingSummary.trusted_observability_review_action_distribution,
  );
  const trustedObservabilitySemanticEvidenceDistribution = readDistribution(
    trainingSummary.trusted_observability_semantic_evidence_count_distribution,
  );
  const trustedObservabilityTraceFailureRecordCount = readNumber(
    trainingSummary.trusted_observability_trace_failure_record_count,
  );
  const trustedObservabilityCoverageClear = trainingSummary.trusted_observability_coverage_clear;
  const hasTrustedObservabilityCoverage =
    trustedObservabilityCoverageClear !== undefined && trustedObservabilityCoverageClear !== null;
  const hasAdmissionGovernance =
    preferenceSkippedResultQualityNeedsReviewCount > 0 ||
    revisionSkippedResultQualityNeedsReviewCount > 0 ||
    skippedResultQualityNeedsReviewCount > 0 ||
    skippedResultQualityWarningDistribution.length > 0 ||
    skippedResultQualityFailedTraceStageDistribution.length > 0 ||
    skippedResultQualityTraceFailureRecordCount > 0 ||
    trustedObservabilityEvidenceDistribution.length > 0 ||
    trustedObservabilityMissingEvidenceDistribution.length > 0 ||
    trustedObservabilityReviewActionDistribution.length > 0 ||
    trustedObservabilitySemanticEvidenceDistribution.length > 0 ||
    trustedObservabilityTraceFailureRecordCount > 0 ||
    hasTrustedObservabilityCoverage;

  return (
    <div className="ops-section-grid">
      <Card title="反馈训练候选包" extra={<Tag color="blue">训练准备视图</Tag>} className="ops-section-card">
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="反馈记录">
              {String(trainingSummary?.feedback_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="偏好样本">
              {String(trainingSummary?.preference_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="修订样本">
              {String(trainingSummary?.revision_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="监督样本">
              {String(trainingSummary?.supervised_mix_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="指令样本">
              {String(trainingSummary?.instruction_mix_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="多轮样本">
              {String(trainingSummary?.chat_mix_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="图表偏好样本">
              {String(trainingSummary?.visualization_override_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="已采纳反馈">{String(trainingSummary?.accepted_count ?? 0)}</Descriptions.Item>
            <Descriptions.Item label="需修订反馈">
              {String(trainingSummary?.needs_revision_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="有帮助比例">{String(trainingSummary?.helpful_rate ?? 0)}</Descriptions.Item>
            <Descriptions.Item label="偏好训练就绪">
              {renderReadyTag(trainingSummary?.ready_for_preference_tuning)}
            </Descriptions.Item>
            <Descriptions.Item label="修订训练就绪">
              {renderReadyTag(trainingSummary?.ready_for_revision_tuning)}
            </Descriptions.Item>
            <Descriptions.Item label="监督样本就绪">
              {renderReadyTag(trainingSummary?.ready_for_supervised_mix_tuning)}
            </Descriptions.Item>
          </Descriptions>
        </Space>
      </Card>

      {hasQualitySlices ? (
        <Card title="样本质量切片" className="ops-section-card">
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="回退关联记录">{`${String(fallbackRecordCount)} 条`}</Descriptions.Item>
            <Descriptions.Item label="修复关联记录">{`${String(repairRecordCount)} 条`}</Descriptions.Item>
            <Descriptions.Item label="供应商分布" span={2}>
              {renderDistributionTags(providerDistribution, formatRuntimeFeedbackProvider)}
            </Descriptions.Item>
            <Descriptions.Item label="标签分布" span={2}>
              {renderDistributionTags(tagDistribution, formatRuntimeFeedbackTag)}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      ) : null}

      {hasAdmissionGovernance ? (
        <Card title="训练准入治理" className="ops-section-card">
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="偏好隔离待复核">
              {`${String(preferenceSkippedResultQualityNeedsReviewCount)} 条`}
            </Descriptions.Item>
            <Descriptions.Item label="修订隔离待复核">
              {`${String(revisionSkippedResultQualityNeedsReviewCount)} 条`}
            </Descriptions.Item>
            <Descriptions.Item label="隔离样本待复核">
              {`${String(skippedResultQualityNeedsReviewCount)} 条`}
            </Descriptions.Item>
            <Descriptions.Item label="隔离失败记录">
              {`${String(skippedResultQualityTraceFailureRecordCount)} 条`}
            </Descriptions.Item>
            <Descriptions.Item label="隔离复核信号" span={2}>
              {renderDistributionTags(skippedResultQualityWarningDistribution, formatResultQualityWarning)}
            </Descriptions.Item>
            <Descriptions.Item label="隔离失败阶段" span={2}>
              {renderDistributionTags(skippedResultQualityFailedTraceStageDistribution, formatFailureAttributionStage)}
            </Descriptions.Item>
            <Descriptions.Item label="可信观测准入">
              {renderGateTag(trustedObservabilityCoverageClear)}
            </Descriptions.Item>
            <Descriptions.Item label="可信观测失败记录">
              {`${String(trustedObservabilityTraceFailureRecordCount)} 条`}
            </Descriptions.Item>
            <Descriptions.Item label="可信观测证据" span={2}>
              {renderDistributionTags(trustedObservabilityEvidenceDistribution, formatTrustedEvidenceType)}
            </Descriptions.Item>
            <Descriptions.Item label="可信观测缺失证据" span={2}>
              {renderDistributionTags(trustedObservabilityMissingEvidenceDistribution, formatTrustedEvidenceType)}
            </Descriptions.Item>
            <Descriptions.Item label="可信观测复核行动" span={2}>
              {renderDistributionTags(trustedObservabilityReviewActionDistribution, formatTrustedReviewAction)}
            </Descriptions.Item>
            <Descriptions.Item label="可信语义证据" span={2}>
              {renderDistributionTags(trustedObservabilitySemanticEvidenceDistribution, formatTrustedSemanticEvidence)}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      ) : null}

      {unmetConditions.length > 0 ? (
        <Card title="未满足的条件" className="ops-section-card">
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            {unmetConditions.map((condition, index) => (
              <Tag key={index} color="warning">
                {String(condition)}
              </Tag>
            ))}
          </Space>
        </Card>
      ) : null}
    </div>
  );
}
