import { Card, Collapse, Descriptions } from "antd";
import { memo } from "react";

import type { TrainingOpsSummary } from "../../../types/api";
import {
  createFailureAttributionStageFormatter,
  formatFailureAttributionSample,
} from "../../../utils/failureAttribution";
import { createResultQualityWarningFormatter } from "../../../utils/resultQualityWarnings";
import {
  formatGovernanceStatus,
  formatRuntimeFeedbackExportDbRefreshMessage,
  formatRuntimeFeedbackExportDbRefreshStatus,
  formatRuntimeFeedbackGovernanceMessage,
  formatRuntimeFeedbackProvider,
} from "../../../utils/runtimeFeedbackLabels";
import {
  createTrustedEvidenceTypeFormatter,
  createTrustedReviewActionFormatter,
  createTrustedSemanticEvidenceFormatter,
} from "../../../utils/trustedObservability";

interface TrainingOpsGovernanceProps {
  payload: TrainingOpsSummary;
}

function formatGateCoverage(value: unknown, status: unknown) {
  const numericValue =
    typeof value === "number" ? value : typeof value === "string" && value.trim() !== "" ? Number(value) : Number.NaN;
  const coverage = Number.isFinite(numericValue) ? `${(numericValue * 100).toFixed(1)}%` : "未记录";
  const normalizedStatus = formatGovernanceStatus(status);
  return `${coverage} · ${normalizedStatus}`;
}

function formatCountRate(count: unknown, rate: unknown) {
  const numericCount =
    typeof count === "number" ? count : typeof count === "string" && count.trim() !== "" ? Number(count) : 0;
  const numericRate =
    typeof rate === "number" ? rate : typeof rate === "string" && rate.trim() !== "" ? Number(rate) : 0;
  const safeCount = Number.isFinite(numericCount) ? numericCount : 0;
  const safeRate = Number.isFinite(numericRate) ? numericRate : 0;
  return `${safeCount} · ${(safeRate * 100).toFixed(1)}%`;
}

function formatModelBackedQuestionSource(value: unknown) {
  if (value === "candidate_pool") {
    return "当前候选池";
  }
  if (value === "approved_holdout_dataset") {
    return "已批准评测集";
  }
  if (value === "none") {
    return "未形成";
  }
  return "未记录";
}

function readDistribution(...candidates: unknown[]): Record<string, number> {
  for (const candidate of candidates) {
    if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) {
      continue;
    }
    const distribution = Object.entries(candidate as Record<string, unknown>).reduce<Record<string, number>>(
      (acc, [key, value]) => {
        const count =
          typeof value === "number"
            ? value
            : typeof value === "string" && value.trim() !== ""
              ? Number(value)
              : Number.NaN;
        if (Number.isFinite(count) && count > 0) {
          acc[key] = count;
        }
        return acc;
      },
      {},
    );
    if (Object.keys(distribution).length > 0) {
      return distribution;
    }
  }
  return {};
}

function readRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  return value as Record<string, unknown>;
}

function formatDistribution(distribution: Record<string, number>, formatKey: (key: string) => string = (key) => key) {
  // Keep evidence text stable across operating systems and Node ICU locales.
  const entries = Object.entries(distribution).sort(([left], [right]) =>
    left < right ? -1 : left > right ? 1 : 0,
  );
  if (entries.length === 0) {
    return "未记录";
  }
  return entries.map(([key, value]) => `${formatKey(key)}: ${value}`).join(" · ");
}

function formatClearStatus(value: unknown, clearText: string, blockedText: string) {
  return value === true ? clearText : blockedText;
}

function formatOptionalBooleanStatus(value: unknown, trueText: string, falseText: string) {
  if (value === true) {
    return trueText;
  }
  if (value === false) {
    return falseText;
  }
  return "未记录";
}

function readNumber(...candidates: unknown[]) {
  for (const candidate of candidates) {
    const value =
      typeof candidate === "number"
        ? candidate
        : typeof candidate === "string" && candidate.trim() !== ""
          ? Number(candidate)
          : Number.NaN;
    if (Number.isFinite(value)) {
      return value;
    }
  }
  return 0;
}

function readString(value: unknown, fallback = "") {
  return typeof value === "string" && value.trim().length > 0 ? value.trim() : fallback;
}

function readStringList(...candidates: unknown[]) {
  for (const candidate of candidates) {
    if (!Array.isArray(candidate)) {
      continue;
    }
    const values = candidate
      .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
      .map((item) => item.trim());
    if (values.length > 0) {
      return values;
    }
  }
  return [];
}

function formatTraceFailureSamples(count: number, samples: string[], countLabel: string) {
  const displayCount = count > 0 ? count : samples.length;
  const sampleText = samples.slice(0, 3).map(formatFailureAttributionSample).join(" · ");
  return sampleText ? `${countLabel} ${displayCount} 条 · ${sampleText}` : `${countLabel} ${displayCount} 条`;
}

function TrainingOpsGovernanceComponent({ payload }: TrainingOpsGovernanceProps) {
  const summary = payload.summary;
  const runtimeFeedbackSummary = payload.runtime_feedback_summary ?? {};
  const formatFailureStage = createFailureAttributionStageFormatter(payload.failure_attribution_stage_catalog);
  const formatTrustedEvidenceType = createTrustedEvidenceTypeFormatter(
    payload.trusted_observability_evidence_type_labels,
  );
  const formatTrustedReviewAction = createTrustedReviewActionFormatter(
    payload.trusted_observability_review_action_labels,
  );
  const formatTrustedSemanticEvidence = createTrustedSemanticEvidenceFormatter(
    payload.trusted_observability_semantic_evidence_labels,
  );
  const dataGovernanceSummary = payload.data_governance_summary ?? {};
  const holdoutReviewSummary = payload.holdout_review_summary ?? {};
  const resultQualityFeedbackCount =
    summary.runtime_feedback_result_quality_feedback_record_count ??
    runtimeFeedbackSummary.result_quality_feedback_record_count ??
    0;
  const resultQualityNeedsReviewCount =
    summary.runtime_feedback_result_quality_needs_review_record_count ??
    runtimeFeedbackSummary.result_quality_needs_review_record_count ??
    0;
  const resultQualityReviewActionCount =
    summary.runtime_feedback_result_quality_review_action_record_count ??
    runtimeFeedbackSummary.result_quality_review_action_record_count ??
    0;
  const trustedObservabilityFeedbackCount =
    summary.runtime_feedback_trusted_observability_observed_record_count ??
    runtimeFeedbackSummary.trusted_observability_observed_record_count ??
    0;
  const trustedObservabilityMissingCount =
    summary.runtime_feedback_trusted_observability_missing_record_count ??
    runtimeFeedbackSummary.trusted_observability_missing_record_count ??
    0;
  const trustedObservabilityFeedbackRate =
    summary.runtime_feedback_trusted_observability_observed_rate ??
    runtimeFeedbackSummary.trusted_observability_observed_rate ??
    0;
  const trustedObservabilityCoverageClear =
    summary.runtime_feedback_trusted_observability_coverage_clear ??
    runtimeFeedbackSummary.trusted_observability_coverage_clear ??
    true;
  const trustedObservabilityEvidenceTypeDistribution = readDistribution(
    summary.runtime_feedback_trusted_observability_evidence_type_distribution,
    runtimeFeedbackSummary.trusted_observability_evidence_type_distribution,
  );
  const trustedObservabilityMissingEvidenceDistribution = readDistribution(
    summary.runtime_feedback_trusted_observability_missing_evidence_distribution,
    runtimeFeedbackSummary.trusted_observability_missing_evidence_distribution,
  );
  const trustedObservabilitySemanticEvidenceCountDistribution = readDistribution(
    summary.runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
    runtimeFeedbackSummary.trusted_observability_semantic_evidence_count_distribution,
  );
  const trainingPackTrustedObservabilityEvidenceTypeDistribution = readDistribution(
    summary.runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_evidence_type_distribution,
  );
  const trainingPackTrustedObservabilityMissingEvidenceDistribution = readDistribution(
    summary.runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_missing_evidence_distribution,
  );
  const trainingPackTrustedObservabilityCoverageClear =
    summary.runtime_feedback_training_pack_trusted_observability_coverage_clear ??
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_coverage_clear ??
    true;
  const trainingPackTrustedObservabilitySemanticEvidenceCountDistribution = readDistribution(
    summary.runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
  );
  const trainingPackTrustedObservabilityReviewActionDistribution = readDistribution(
    summary.runtime_feedback_training_pack_trusted_observability_review_action_distribution,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_review_action_distribution,
  );
  const trainingPackTrustedObservabilityTraceFailureSamples = readStringList(
    summary.runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_trace_failure_samples,
  );
  const trainingPackTrustedObservabilityTraceFailureRecordCount = readNumber(
    summary.runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
    payload.training_readiness_summary?.runtime_feedback_trusted_observability_trace_failure_record_count,
  );
  const showTrainingPackTraceFailureSamples =
    trainingPackTrustedObservabilityTraceFailureRecordCount > 0 ||
    trainingPackTrustedObservabilityTraceFailureSamples.length > 0;
  const resultQualitySkippedNeedsReviewCount =
    summary.runtime_feedback_skipped_result_quality_needs_review_count ??
    runtimeFeedbackSummary.skipped_result_quality_needs_review_count ??
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_needs_review_count ??
    0;
  const skippedWarningCodeDistribution = readDistribution(
    summary.runtime_feedback_skipped_result_quality_warning_code_distribution,
    runtimeFeedbackSummary.skipped_result_quality_warning_code_distribution,
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_warning_code_distribution,
  );
  const skippedWarningLabelDistribution = readDistribution(
    summary.runtime_feedback_skipped_result_quality_warning_label_distribution,
    runtimeFeedbackSummary.skipped_result_quality_warning_label_distribution,
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_warning_label_distribution,
  );
  const hasSkippedWarningLabelDistribution = Object.keys(skippedWarningLabelDistribution).length > 0;
  const skippedWarningDistribution = hasSkippedWarningLabelDistribution
    ? skippedWarningLabelDistribution
    : skippedWarningCodeDistribution;
  const skippedFailedTraceStageDistribution = readDistribution(
    summary.runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
    runtimeFeedbackSummary.skipped_result_quality_failed_trace_stage_distribution,
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
  );
  const skippedResultQualityTraceFailureSamples = readStringList(
    summary.runtime_feedback_skipped_result_quality_trace_failure_samples,
    runtimeFeedbackSummary.skipped_result_quality_trace_failure_samples,
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_trace_failure_samples,
  );
  const skippedResultQualityTraceFailureRecordCount = readNumber(
    summary.runtime_feedback_skipped_result_quality_trace_failure_record_count,
    runtimeFeedbackSummary.skipped_result_quality_trace_failure_record_count,
    payload.training_readiness_summary?.runtime_feedback_skipped_result_quality_trace_failure_record_count,
  );
  const showSkippedTraceFailureSamples =
    skippedResultQualityTraceFailureRecordCount > 0 || skippedResultQualityTraceFailureSamples.length > 0;
  const traceEventCoverage = formatGateCoverage(
    summary.release_scorecard_trace_event_coverage_observed,
    summary.release_scorecard_trace_event_coverage_status,
  );
  const safetyDecisionCoverage = formatGateCoverage(
    summary.release_scorecard_safety_decision_coverage_observed,
    summary.release_scorecard_safety_decision_coverage_status,
  );
  const safetyExplanationCoverage = formatGateCoverage(
    summary.release_scorecard_safety_block_explanation_coverage_observed,
    summary.release_scorecard_safety_block_explanation_coverage_status,
  );
  const repairContractCoverage = formatGateCoverage(
    summary.release_scorecard_repair_attempt_contract_coverage_observed,
    summary.release_scorecard_repair_attempt_contract_coverage_status,
  );
  const trustedObservabilityReviewCount = summary.release_scorecard_trusted_observability_review_count ?? 0;
  const releaseTrustedObservabilityMissingCount =
    summary.release_scorecard_runtime_feedback_trusted_observability_missing_record_count ?? 0;
  const releaseTrustedObservabilityCoverageClear =
    summary.release_scorecard_runtime_feedback_trusted_observability_coverage_clear ?? true;
  const releaseTrustedObservabilityEvidenceTypeDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution,
  );
  const releaseTrustedObservabilityMissingEvidenceDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution,
  );
  const releaseTrustedObservabilitySemanticEvidenceCountDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
  );
  const releaseTrainingPackTrustedObservabilityStatus = formatGovernanceStatus(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_status,
  );
  const releaseTrainingPackTrustedObservabilityMissingEvidenceCount = readNumber(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count,
  );
  const releaseTrainingPackTrustedObservabilityCoverageClear =
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear ?? true;
  const releaseTrainingPackTrustedObservabilityEvidenceTypeDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
  );
  const releaseTrainingPackTrustedObservabilityMissingEvidenceDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
  );
  const releaseTrainingPackTrustedObservabilityReviewActionDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution,
  );
  const releaseTrainingPackTrustedObservabilitySemanticEvidenceCountDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
  );
  const releaseTrainingPackTrustedObservabilityTraceFailureSamples = readStringList(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
  );
  const releaseTrainingPackTrustedObservabilityTraceFailureRecordCount = readNumber(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
    releaseTrainingPackTrustedObservabilityTraceFailureSamples.length,
  );
  const releaseTrainingPackTrustedObservabilityMessage = readString(
    summary.release_scorecard_runtime_feedback_training_pack_trusted_observability_message,
  );
  const showReleaseTrainingPackTraceFailureSamples =
    releaseTrainingPackTrustedObservabilityTraceFailureRecordCount > 0 ||
    releaseTrainingPackTrustedObservabilityTraceFailureSamples.length > 0;
  const releaseResultQualityStatus = formatGovernanceStatus(
    summary.release_scorecard_runtime_feedback_result_quality_status,
  );
  const releaseResultQualityMessage = formatRuntimeFeedbackGovernanceMessage(
    readString(summary.release_scorecard_runtime_feedback_result_quality_message),
  );
  const releaseResultQualityFeedbackCount =
    summary.release_scorecard_runtime_feedback_result_quality_feedback_count ?? 0;
  const releaseResultQualityNeedsReviewCount =
    summary.release_scorecard_runtime_feedback_result_quality_needs_review_count ?? 0;
  const releaseResultQualityReviewActionCount =
    summary.release_scorecard_runtime_feedback_result_quality_review_action_count ?? 0;
  const releaseResultQualityReviewClear = summary.release_scorecard_runtime_feedback_result_quality_review_clear;
  const releaseResultQualityQuarantinedCount =
    summary.release_scorecard_runtime_feedback_quarantined_needs_review_count ?? 0;
  const releaseResultQualityQuarantineClear =
    summary.release_scorecard_runtime_feedback_result_quality_quarantine_clear;
  const releaseResultQualityReviewCount = summary.release_scorecard_runtime_feedback_result_quality_review_count ?? 0;
  const releaseCollectionGapBlockerCount = summary.release_scorecard_runtime_feedback_collection_gap_blocker_count ?? 0;
  const releaseCollectionGapBlockers = readStringList(
    summary.release_scorecard_runtime_feedback_collection_gap_blockers,
  ).map(formatRuntimeFeedbackGovernanceMessage);
  const releaseCollectionGapMessage = formatRuntimeFeedbackGovernanceMessage(
    readString(summary.release_scorecard_runtime_feedback_collection_gap_message),
  );
  const runtimeFeedbackCollectionWorkbookSummary = payload.runtime_feedback_collection_workbook_summary ?? {};
  const runtimeFeedbackCollectionPlan = readRecord(runtimeFeedbackCollectionWorkbookSummary.collection_plan);
  const hasRuntimeFeedbackCollectionPlan = Object.keys(runtimeFeedbackCollectionPlan).length > 0;
  const collectionPlanRequiresNewSessions = runtimeFeedbackCollectionPlan.requires_new_sessions === true;
  const collectionPlanMinimumNewSessionCount = readNumber(runtimeFeedbackCollectionPlan.minimum_new_session_count);
  const collectionPlanRequiresModelBackedSessions =
    runtimeFeedbackCollectionPlan.requires_model_backed_sessions === true;
  const collectionPlanMinimumNewModelBackedSessionCount = readNumber(
    runtimeFeedbackCollectionPlan.minimum_new_model_backed_session_count,
  );
  const collectionPlanQueuedCandidateCount = readNumber(runtimeFeedbackCollectionPlan.queued_session_candidate_count);
  const collectionPlanModelBackedQueuedCandidateCount = readNumber(
    runtimeFeedbackCollectionPlan.model_backed_queued_session_candidate_count,
  );
  const collectionPlanNonModelBackedQueuedCandidateCount = readNumber(
    runtimeFeedbackCollectionPlan.non_model_backed_queued_session_candidate_count,
  );
  const collectionPlanRemainingPreferenceCount = readNumber(runtimeFeedbackCollectionPlan.remaining_preference_count);
  const collectionPlanRemainingRevisionCount = readNumber(runtimeFeedbackCollectionPlan.remaining_revision_count);
  const collectionWorkbookPlannedFeedbackCount = readNumber(
    runtimeFeedbackCollectionWorkbookSummary.planned_feedback_record_count,
  );
  const collectionWorkbookPlannedPreferenceCount = readNumber(
    runtimeFeedbackCollectionWorkbookSummary.planned_preference_label_count,
  );
  const collectionWorkbookPlannedRevisionCount = readNumber(
    runtimeFeedbackCollectionWorkbookSummary.planned_revision_label_count,
  );
  const collectionWorkbookModelBackedNewSessionTaskCount = readNumber(
    runtimeFeedbackCollectionWorkbookSummary.model_backed_new_session_task_count,
  );
  const releaseWarningCodeDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_warning_code_distribution,
  );
  const releaseWarningLabelDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_warning_label_distribution,
  );
  const hasReleaseWarningLabelDistribution = Object.keys(releaseWarningLabelDistribution).length > 0;
  const releaseWarningDistribution = hasReleaseWarningLabelDistribution
    ? releaseWarningLabelDistribution
    : releaseWarningCodeDistribution;
  const releaseFailedTraceStageDistribution = readDistribution(
    summary.release_scorecard_runtime_feedback_failed_trace_stage_distribution,
  );
  const formatResultQualityWarning = createResultQualityWarningFormatter(payload.result_quality_warning_labels);
  const releaseModelBackedPreflightReady = summary.release_scorecard_runtime_feedback_model_backed_preflight_ready;
  const releaseModelBackedPreflightBackend =
    typeof summary.release_scorecard_runtime_feedback_model_backed_preflight_backend_mode === "string" &&
    summary.release_scorecard_runtime_feedback_model_backed_preflight_backend_mode.trim() !== ""
      ? formatRuntimeFeedbackProvider(summary.release_scorecard_runtime_feedback_model_backed_preflight_backend_mode)
      : "未记录";
  const releaseModelBackedPreflightStatus =
    releaseModelBackedPreflightReady === true
      ? "通过"
      : releaseModelBackedPreflightReady === false
        ? "未通过"
        : "未评估";
  const releaseModelBackedPreflightMessage =
    typeof summary.release_scorecard_runtime_feedback_model_backed_preflight_message === "string"
      ? summary.release_scorecard_runtime_feedback_model_backed_preflight_message
      : "";
  const releaseModelBackedPreflightHint = readString(
    summary.release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint,
  );
  const releaseModelBackedLocalModel = readString(
    summary.release_scorecard_runtime_feedback_model_backed_preflight_local_model,
  );
  const releaseModelBackedLocalSelectedModelAvailable =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available;
  const releaseModelBackedLocalProjectReady =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready;
  const releaseModelBackedLocalSupportsChatCompletions =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions;
  const releaseModelBackedRemoteApiConfigured =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured;
  const releaseModelBackedRemoteApiReachable =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable;
  const releaseModelBackedRemoteApiHttpStatusCode = readNumber(
    summary.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code,
  );
  const releaseModelBackedRemoteApiErrorCodeValue =
    summary.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code;
  const releaseModelBackedRemoteApiErrorCode =
    typeof releaseModelBackedRemoteApiErrorCodeValue === "number"
      ? String(releaseModelBackedRemoteApiErrorCodeValue)
      : readString(releaseModelBackedRemoteApiErrorCodeValue);
  const runtimeFeedbackModelBackedRecordCount = readNumber(summary.runtime_feedback_model_backed_record_count);
  const runtimeFeedbackTargetModelBackedRecordCount = readNumber(
    summary.runtime_feedback_target_model_backed_record_count,
  );
  const runtimeFeedbackRemainingModelBackedRecordCount = readNumber(
    summary.runtime_feedback_remaining_model_backed_record_count,
  );
  const showReleaseModelBackedRemoteApiConfigured =
    releaseModelBackedRemoteApiConfigured !== undefined && releaseModelBackedRemoteApiConfigured !== null;
  const showReleaseModelBackedRemoteApiReachable =
    releaseModelBackedRemoteApiReachable !== undefined && releaseModelBackedRemoteApiReachable !== null;
  const showReleaseModelBackedLocalSelectedModelAvailable =
    releaseModelBackedLocalSelectedModelAvailable !== undefined &&
    releaseModelBackedLocalSelectedModelAvailable !== null;
  const showReleaseModelBackedLocalProjectReady =
    releaseModelBackedLocalProjectReady !== undefined && releaseModelBackedLocalProjectReady !== null;
  const showReleaseModelBackedLocalSupportsChatCompletions =
    releaseModelBackedLocalSupportsChatCompletions !== undefined &&
    releaseModelBackedLocalSupportsChatCompletions !== null;
  const showReleaseModelBackedRemoteApiHttpStatusCode = releaseModelBackedRemoteApiHttpStatusCode > 0;
  const showReleaseModelBackedRemoteApiErrorCode = releaseModelBackedRemoteApiErrorCode !== "";
  const releaseTrainingRuntimePreflightOk = summary.release_scorecard_training_runtime_preflight_ok;
  const releaseTrainingRuntimePreflightStatusRaw = readString(
    summary.release_scorecard_training_runtime_preflight_status,
    "not_evaluated",
  );
  const releaseTrainingRuntimePreflightStatus =
    releaseTrainingRuntimePreflightOk === true
      ? "通过"
      : releaseTrainingRuntimePreflightOk === false || releaseTrainingRuntimePreflightStatusRaw === "review"
        ? "未通过"
        : "未评估";
  const releaseTrainingRuntimePreflightExecutable = readString(
    summary.release_scorecard_training_runtime_preflight_executable,
    "未记录",
  );
  const releaseTrainingRuntimePreflightMessage = readString(
    summary.release_scorecard_training_runtime_preflight_message,
  );
  const releaseTrainingRuntimePreflightHint = readString(
    summary.release_scorecard_training_runtime_preflight_remediation_hint,
  );
  const runtimeFeedbackExportDbRefreshOk = summary.runtime_feedback_export_db_refresh_ok;
  const runtimeFeedbackExportDbRefreshErrorType = readString(
    summary.runtime_feedback_export_db_refresh_error_type,
    "unknown",
  );
  const runtimeFeedbackExportDbRefreshStatus = formatRuntimeFeedbackExportDbRefreshStatus(
    runtimeFeedbackExportDbRefreshOk,
    runtimeFeedbackExportDbRefreshErrorType,
  );
  const runtimeFeedbackExportDbRefreshMessage = formatRuntimeFeedbackExportDbRefreshMessage(
    summary.runtime_feedback_export_db_refresh_message,
  );
  const runtimeFeedbackExportSystemDatabaseUrl = readString(
    summary.runtime_feedback_export_system_database_url_redacted,
    "未记录",
  );
  const runtimeFeedbackExportRecordCount = readNumber(summary.runtime_feedback_export_record_count);
  const runtimeFeedbackExportPreferenceRecordCount = readNumber(
    summary.runtime_feedback_export_preference_record_count,
  );
  const runtimeFeedbackExportRevisionRecordCount = readNumber(summary.runtime_feedback_export_revision_record_count);
  const realHoldoutSourceSufficient = summary.real_holdout_source_sufficient;
  const realHoldoutSourceStatus = realHoldoutSourceSufficient === true ? "源池充足" : "源池不足";
  const realCandidateIncludedCount = readNumber(summary.real_candidate_included_count);
  const realCandidateIncludedUniqueQuestionCount = readNumber(summary.real_candidate_included_unique_question_count);
  const realApprovedModelBackedUniqueQuestionCount = readNumber(
    summary.real_approved_model_backed_unique_question_count,
  );
  const modelBackedUniqueQuestionSource = formatModelBackedQuestionSource(
    summary.model_backed_unique_question_source,
  );
  const realCandidateSkippedNonModelBackedCount = readNumber(summary.real_candidate_skipped_non_model_backed_count);
  const realCandidateSkippedDuplicateCount = readNumber(summary.real_candidate_skipped_duplicate_count);
  const realInvalidDerivedCandidateCount = readNumber(summary.real_invalid_derived_candidate_count);
  const realInvalidDerivedCandidateReasonDistribution =
    summary.real_invalid_derived_candidate_reason_distribution ?? {};
  const missingSessionExportDirs = readStringList(summary.missing_session_export_dirs);
  const missingSessionExportDirCount = readNumber(
    summary.missing_session_export_dir_count,
    missingSessionExportDirs.length,
  );
  const holdoutGapSummary = payload.holdout_gap_summary ?? {};
  const nestedRealSourceCollectionPlan = readRecord(holdoutGapSummary.real_source_collection_plan);
  const summaryRealSourceCollectionPlan: Record<string, unknown> = {
    target_model_backed_unique_question_count:
      summary.real_holdout_collection_plan_target_model_backed_unique_question_count,
    current_model_backed_unique_question_count:
      summary.real_holdout_collection_plan_current_model_backed_unique_question_count,
    remaining_model_backed_unique_question_count:
      summary.real_holdout_collection_plan_remaining_model_backed_unique_question_count,
    current_session_unique_question_count:
      summary.real_holdout_collection_plan_current_session_unique_question_count,
    session_only_smoke_target_record_count:
      summary.real_holdout_collection_plan_session_only_smoke_target_record_count,
    session_only_smoke_unique_question_upper_bound:
      summary.real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
    remaining_after_session_only_smoke_best_case_gap:
      summary.real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
    requires_additional_question_collection_after_smoke:
      summary.real_holdout_collection_plan_requires_additional_question_collection_after_smoke,
    requires_model_backed_session_exports:
      summary.real_holdout_collection_plan_requires_model_backed_session_exports,
    candidate_refresh_can_clear_gap:
      summary.real_holdout_collection_plan_candidate_refresh_can_clear_gap,
  };
  const hasNestedRealSourceCollectionPlan = Object.keys(nestedRealSourceCollectionPlan).length > 0;
  const hasSummaryRealSourceCollectionPlan = Object.values(summaryRealSourceCollectionPlan).some(
    (value) => value !== undefined && value !== null,
  );
  const realSourceCollectionPlan = hasNestedRealSourceCollectionPlan
    ? nestedRealSourceCollectionPlan
    : hasSummaryRealSourceCollectionPlan
      ? summaryRealSourceCollectionPlan
      : {};
  const hasRealSourceCollectionPlan = hasNestedRealSourceCollectionPlan || hasSummaryRealSourceCollectionPlan;
  const realSourceCollectionTargetCount = readNumber(
    realSourceCollectionPlan.target_model_backed_unique_question_count,
  );
  const realHoldoutTargetUniqueQuestionCount = readNumber(
    summary.real_holdout_target_unique_question_count,
    realSourceCollectionTargetCount,
  );
  const realSourceCollectionCurrentCount = readNumber(
    realSourceCollectionPlan.current_model_backed_unique_question_count,
  );
  const realSourceCollectionRemainingCount = readNumber(
    realSourceCollectionPlan.remaining_model_backed_unique_question_count,
  );
  const sessionOnlySmokeUpperBound = readNumber(
    realSourceCollectionPlan.session_only_smoke_unique_question_upper_bound,
  );
  const remainingAfterSessionOnlySmokeBestCase = readNumber(
    realSourceCollectionPlan.remaining_after_session_only_smoke_best_case_gap,
  );
  const requiresAdditionalQuestions =
    realSourceCollectionPlan.requires_additional_question_collection_after_smoke === true;
  const candidateRefreshCanClearGap = realSourceCollectionPlan.candidate_refresh_can_clear_gap === true;
  const governanceAttentionCount =
    releaseResultQualityReviewCount + releaseCollectionGapBlockerCount + trustedObservabilityReviewCount;

  return (
    <div className="training-governance-workspace">
      <Card title="治理结论" className="training-ops-section-card training-governance-summary-card">
        <div className="training-governance-metrics">
          <article>
            <span>发布门禁</span>
            <strong>{String(releaseResultQualityStatus)}</strong>
            <small>{releaseResultQualityMessage || "结果质量门禁已完成评估"}</small>
          </article>
          <article>
            <span>反馈样本</span>
            <strong>{String(releaseResultQualityFeedbackCount)}</strong>
            <small>纳入本轮发布判断</small>
          </article>
          <article className={governanceAttentionCount > 0 ? "is-warning" : ""}>
            <span>待处理</span>
            <strong>{String(governanceAttentionCount)}</strong>
            <small>{governanceAttentionCount > 0 ? "复核、采集或证据事项" : "当前没有治理积压"}</small>
          </article>
          <article>
            <span>可信观测</span>
            <strong>{releaseTrustedObservabilityCoverageClear ? "完整" : "待补齐"}</strong>
            <small>{String(releaseTrustedObservabilityMissingCount)} 条证据缺失</small>
          </article>
        </div>
      </Card>

      <Collapse
        className="training-governance-details"
        items={[
          {
            key: "full-governance-evidence",
            label: "完整治理证据",
            children: (
              <div className="training-ops-section-grid">
      <Card title="运行反馈与偏好学习" className="training-ops-section-card">
        <Descriptions bordered size="small" column={2}>
          <Descriptions.Item label="反馈记录">
            {String(summary.runtime_feedback_record_count ?? runtimeFeedbackSummary.record_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="反馈数据库刷新">{runtimeFeedbackExportDbRefreshStatus}</Descriptions.Item>
          {runtimeFeedbackExportDbRefreshMessage ? (
            <Descriptions.Item label="反馈数据库刷新原因">{runtimeFeedbackExportDbRefreshMessage}</Descriptions.Item>
          ) : null}
          <Descriptions.Item label="反馈数据源">{runtimeFeedbackExportSystemDatabaseUrl}</Descriptions.Item>
          <Descriptions.Item label="反馈导出计数">
            {`反馈 ${String(runtimeFeedbackExportRecordCount)} / 偏好 ${String(
              runtimeFeedbackExportPreferenceRecordCount,
            )} / 修订 ${String(runtimeFeedbackExportRevisionRecordCount)}`}
          </Descriptions.Item>
          <Descriptions.Item label="有帮助比例">
            {String(summary.runtime_feedback_helpful_rate ?? runtimeFeedbackSummary.helpful_rate ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="偏好样本">
            {String(payload.training_readiness_summary?.runtime_feedback_preference_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="修订样本">
            {String(payload.training_readiness_summary?.runtime_feedback_revision_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="指令样本">
            {String(summary.runtime_feedback_instruction_mix_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="多轮样本">{String(summary.runtime_feedback_chat_mix_count ?? 0)}</Descriptions.Item>
          <Descriptions.Item label="监督样本">
            {String(summary.runtime_feedback_supervised_mix_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="图表改图反馈">
            {String(runtimeFeedbackSummary.visualization_override_record_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="结果质量反馈">{String(resultQualityFeedbackCount)}</Descriptions.Item>
          <Descriptions.Item label="待复核结果">{String(resultQualityNeedsReviewCount)}</Descriptions.Item>
          <Descriptions.Item label="结果复核行动">{String(resultQualityReviewActionCount)}</Descriptions.Item>
          <Descriptions.Item label="可信观测反馈">
            {formatCountRate(trustedObservabilityFeedbackCount, trustedObservabilityFeedbackRate)}
          </Descriptions.Item>
          <Descriptions.Item label="可信观测缺失">{String(trustedObservabilityMissingCount)} 条</Descriptions.Item>
          <Descriptions.Item label="可信观测准入">
            {formatClearStatus(trustedObservabilityCoverageClear, "证据已补齐", "证据未补齐")}
          </Descriptions.Item>
          <Descriptions.Item label="可信观测证据类型">
            {formatDistribution(trustedObservabilityEvidenceTypeDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="可信观测缺失证据">
            {formatDistribution(trustedObservabilityMissingEvidenceDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="可信语义证据">
            {formatDistribution(trustedObservabilitySemanticEvidenceCountDistribution, formatTrustedSemanticEvidence)}
          </Descriptions.Item>
          <Descriptions.Item label="训练包可信证据类型">
            {formatDistribution(trainingPackTrustedObservabilityEvidenceTypeDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="训练包缺失证据">
            {formatDistribution(trainingPackTrustedObservabilityMissingEvidenceDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="训练包可信准入">
            {formatClearStatus(trainingPackTrustedObservabilityCoverageClear, "证据已补齐", "证据未补齐")}
          </Descriptions.Item>
          <Descriptions.Item label="训练包语义证据">
            {formatDistribution(
              trainingPackTrustedObservabilitySemanticEvidenceCountDistribution,
              formatTrustedSemanticEvidence,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="训练包可信审查动作">
            {formatDistribution(trainingPackTrustedObservabilityReviewActionDistribution, formatTrustedReviewAction)}
          </Descriptions.Item>
          {showTrainingPackTraceFailureSamples ? (
            <Descriptions.Item label="训练包失败轨迹样本">
              {formatTraceFailureSamples(
                trainingPackTrustedObservabilityTraceFailureRecordCount,
                trainingPackTrustedObservabilityTraceFailureSamples,
                "失败轨迹",
              )}
            </Descriptions.Item>
          ) : null}
          <Descriptions.Item label="训练隔离待复核样本">
            {String(resultQualitySkippedNeedsReviewCount)}
          </Descriptions.Item>
          <Descriptions.Item label="隔离复核信号">
            {formatDistribution(
              skippedWarningDistribution,
              hasSkippedWarningLabelDistribution ? undefined : formatResultQualityWarning,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="隔离失败阶段">
            {formatDistribution(skippedFailedTraceStageDistribution, formatFailureStage)}
          </Descriptions.Item>
          {showSkippedTraceFailureSamples ? (
            <Descriptions.Item label="隔离失败轨迹样本">
              {formatTraceFailureSamples(
                skippedResultQualityTraceFailureRecordCount,
                skippedResultQualityTraceFailureSamples,
                "隔离样本",
              )}
            </Descriptions.Item>
          ) : null}
        </Descriptions>
      </Card>

      <Card title="发布可信观测" className="training-ops-section-card">
        <Descriptions bordered size="small" column={2}>
          <Descriptions.Item label="轨迹事件覆盖">{traceEventCoverage}</Descriptions.Item>
          <Descriptions.Item label="安全决策覆盖">{safetyDecisionCoverage}</Descriptions.Item>
          <Descriptions.Item label="安全解释覆盖">{safetyExplanationCoverage}</Descriptions.Item>
          <Descriptions.Item label="修复契约覆盖">{repairContractCoverage}</Descriptions.Item>
          <Descriptions.Item label="待复核观测门禁">{String(trustedObservabilityReviewCount)} 个</Descriptions.Item>
          <Descriptions.Item label="发布可信观测缺失">
            {String(releaseTrustedObservabilityMissingCount)} 条
          </Descriptions.Item>
          <Descriptions.Item label="发布可信观测准入">
            {formatClearStatus(releaseTrustedObservabilityCoverageClear, "证据已补齐", "证据未补齐")}
          </Descriptions.Item>
          <Descriptions.Item label="发布反馈证据类型">
            {formatDistribution(releaseTrustedObservabilityEvidenceTypeDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="发布缺失证据类型">
            {formatDistribution(releaseTrustedObservabilityMissingEvidenceDistribution, formatTrustedEvidenceType)}
          </Descriptions.Item>
          <Descriptions.Item label="发布语义证据计数">
            {formatDistribution(
              releaseTrustedObservabilitySemanticEvidenceCountDistribution,
              formatTrustedSemanticEvidence,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包可信观测状态">
            {releaseTrainingPackTrustedObservabilityStatus}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包缺失证据">
            {String(releaseTrainingPackTrustedObservabilityMissingEvidenceCount)} 项
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包可信准入">
            {formatClearStatus(releaseTrainingPackTrustedObservabilityCoverageClear, "证据已补齐", "证据未补齐")}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包证据类型">
            {formatDistribution(
              releaseTrainingPackTrustedObservabilityEvidenceTypeDistribution,
              formatTrustedEvidenceType,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包缺失证据类型">
            {formatDistribution(
              releaseTrainingPackTrustedObservabilityMissingEvidenceDistribution,
              formatTrustedEvidenceType,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包复核行动">
            {formatDistribution(
              releaseTrainingPackTrustedObservabilityReviewActionDistribution,
              formatTrustedReviewAction,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="发布训练包语义证据">
            {formatDistribution(
              releaseTrainingPackTrustedObservabilitySemanticEvidenceCountDistribution,
              formatTrustedSemanticEvidence,
            )}
          </Descriptions.Item>
          {showReleaseTrainingPackTraceFailureSamples ? (
            <Descriptions.Item label="发布训练包失败轨迹样本">
              {formatTraceFailureSamples(
                releaseTrainingPackTrustedObservabilityTraceFailureRecordCount,
                releaseTrainingPackTrustedObservabilityTraceFailureSamples,
                "发布训练包",
              )}
            </Descriptions.Item>
          ) : null}
          {releaseTrainingPackTrustedObservabilityMessage ? (
            <Descriptions.Item label="发布训练包可信观测说明">
              {releaseTrainingPackTrustedObservabilityMessage}
            </Descriptions.Item>
          ) : null}
        </Descriptions>
      </Card>

      <Card title="发布反馈质量门禁" className="training-ops-section-card">
        <Descriptions bordered size="small" column={2}>
          <Descriptions.Item label="发布门禁状态">{String(releaseResultQualityStatus)}</Descriptions.Item>
          <Descriptions.Item label="门禁反馈样本">{String(releaseResultQualityFeedbackCount)}</Descriptions.Item>
          {releaseResultQualityMessage ? (
            <Descriptions.Item label="结果质量说明">{releaseResultQualityMessage}</Descriptions.Item>
          ) : null}
          <Descriptions.Item label="门禁待复核结果">{String(releaseResultQualityNeedsReviewCount)}</Descriptions.Item>
          <Descriptions.Item label="门禁复核行动">{String(releaseResultQualityReviewActionCount)}</Descriptions.Item>
          <Descriptions.Item label="门禁复核状态">
            {formatClearStatus(releaseResultQualityReviewClear, "复核已清除", "复核未清除")}
          </Descriptions.Item>
          <Descriptions.Item label="门禁训练隔离">{String(releaseResultQualityQuarantinedCount)}</Descriptions.Item>
          <Descriptions.Item label="门禁隔离状态">
            {formatClearStatus(releaseResultQualityQuarantineClear, "隔离已清除", "隔离未清除")}
          </Descriptions.Item>
          <Descriptions.Item label="门禁待复核项">{String(releaseResultQualityReviewCount)} 项</Descriptions.Item>
          <Descriptions.Item label="采集缺口">{String(releaseCollectionGapBlockerCount)} 项</Descriptions.Item>
          {releaseCollectionGapBlockers.length > 0 ? (
            <Descriptions.Item label="采集缺口明细">{releaseCollectionGapBlockers.join("；")}</Descriptions.Item>
          ) : null}
          {releaseCollectionGapMessage ? (
            <Descriptions.Item label="采集缺口说明">{releaseCollectionGapMessage}</Descriptions.Item>
          ) : null}
          <Descriptions.Item label="模型后端预检">
            {`${releaseModelBackedPreflightStatus} · ${releaseModelBackedPreflightBackend}`}
          </Descriptions.Item>
          <Descriptions.Item label="模型驱动反馈缺口">
            {`${String(runtimeFeedbackModelBackedRecordCount)} / ${String(runtimeFeedbackTargetModelBackedRecordCount)}，剩余 ${String(runtimeFeedbackRemainingModelBackedRecordCount)} 条`}
          </Descriptions.Item>
          {releaseModelBackedPreflightMessage ? (
            <Descriptions.Item label="预检原因">{releaseModelBackedPreflightMessage}</Descriptions.Item>
          ) : null}
          {releaseModelBackedPreflightHint ? (
            <Descriptions.Item label="模型预检修复提示">{releaseModelBackedPreflightHint}</Descriptions.Item>
          ) : null}
          {releaseModelBackedLocalModel ? (
            <Descriptions.Item label="兼容模型标识">{releaseModelBackedLocalModel}</Descriptions.Item>
          ) : null}
          {showReleaseModelBackedLocalSelectedModelAvailable ? (
            <Descriptions.Item label="兼容模型可用性">
              {formatOptionalBooleanStatus(releaseModelBackedLocalSelectedModelAvailable, "模型已加载", "模型未加载")}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedLocalProjectReady ? (
            <Descriptions.Item label="本地项目状态">
              {formatOptionalBooleanStatus(releaseModelBackedLocalProjectReady, "项目就绪", "项目未就绪")}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedLocalSupportsChatCompletions ? (
            <Descriptions.Item label="本地对话补全">
              {formatOptionalBooleanStatus(releaseModelBackedLocalSupportsChatCompletions, "支持", "不支持")}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedRemoteApiConfigured ? (
            <Descriptions.Item label="远程 API 配置">
              {formatOptionalBooleanStatus(releaseModelBackedRemoteApiConfigured, "已配置", "未配置")}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedRemoteApiReachable ? (
            <Descriptions.Item label="远程 API 连通性">
              {formatOptionalBooleanStatus(releaseModelBackedRemoteApiReachable, "可达", "不可达")}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedRemoteApiHttpStatusCode ? (
            <Descriptions.Item label="远程 API 状态码">
              {`HTTP ${String(releaseModelBackedRemoteApiHttpStatusCode)}`}
            </Descriptions.Item>
          ) : null}
          {showReleaseModelBackedRemoteApiErrorCode ? (
            <Descriptions.Item label="远程 API 错误码">{releaseModelBackedRemoteApiErrorCode}</Descriptions.Item>
          ) : null}
          <Descriptions.Item label="训练环境预检">
            {`${releaseTrainingRuntimePreflightStatus} · ${releaseTrainingRuntimePreflightExecutable}`}
          </Descriptions.Item>
          {releaseTrainingRuntimePreflightMessage ? (
            <Descriptions.Item label="训练环境预检说明">{releaseTrainingRuntimePreflightMessage}</Descriptions.Item>
          ) : null}
          {releaseTrainingRuntimePreflightHint ? (
            <Descriptions.Item label="训练环境修复提示">{releaseTrainingRuntimePreflightHint}</Descriptions.Item>
          ) : null}
          {hasRuntimeFeedbackCollectionPlan ? (
            <>
              <Descriptions.Item label="采集计划">
                {collectionPlanRequiresNewSessions ? "需要新增真实查询" : "继续处理队列候选"}
              </Descriptions.Item>
              <Descriptions.Item label="新增会话缺口">
                {String(collectionPlanMinimumNewSessionCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="队列候选">{String(collectionPlanQueuedCandidateCount)} 条</Descriptions.Item>
              <Descriptions.Item label="模型驱动队列候选">
                {String(collectionPlanModelBackedQueuedCandidateCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="模型驱动会话缺口">
                {collectionPlanRequiresModelBackedSessions
                  ? `至少 ${String(collectionPlanMinimumNewModelBackedSessionCount)} 条`
                  : `${String(collectionPlanMinimumNewModelBackedSessionCount)} 条`}
              </Descriptions.Item>
              <Descriptions.Item label="规则队列候选">
                {String(collectionPlanNonModelBackedQueuedCandidateCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="偏好标签缺口">
                {String(collectionPlanRemainingPreferenceCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="修订反馈缺口">
                {String(collectionPlanRemainingRevisionCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="工作簿反馈排程">
                {String(collectionWorkbookPlannedFeedbackCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="工作簿偏好标签排程">
                {String(collectionWorkbookPlannedPreferenceCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="工作簿修订反馈排程">
                {String(collectionWorkbookPlannedRevisionCount)} 条
              </Descriptions.Item>
              <Descriptions.Item label="模型工作簿任务">
                {String(collectionWorkbookModelBackedNewSessionTaskCount)} 个
              </Descriptions.Item>
            </>
          ) : null}
          <Descriptions.Item label="发布复核信号">
            {formatDistribution(
              releaseWarningDistribution,
              hasReleaseWarningLabelDistribution ? undefined : formatResultQualityWarning,
            )}
          </Descriptions.Item>
          <Descriptions.Item label="发布失败阶段">
            {formatDistribution(releaseFailedTraceStageDistribution, formatFailureStage)}
          </Descriptions.Item>
        </Descriptions>
      </Card>

      <Card title="数据治理与留出集审核" className="training-ops-section-card">
        <Descriptions bordered size="small" column={2}>
          <Descriptions.Item label="契约数量">{String(summary.contract_count ?? 0)}</Descriptions.Item>
          <Descriptions.Item label="合并训练资产">
            {String(dataGovernanceSummary.combined_record_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="真实留出集待审">
            {String(summary.real_holdout_pending_count ?? holdoutReviewSummary.real_pending_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="Demo 留出集待审">
            {String(summary.demo_holdout_pending_count ?? holdoutReviewSummary.demo_pending_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="真实异常已批准">
            {String(summary.real_holdout_invalid_approved_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="Demo 异常已批准">
            {String(summary.demo_holdout_invalid_approved_count ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="真实源池状态">{realHoldoutSourceStatus}</Descriptions.Item>
          <Descriptions.Item label="真实源池目标">
            {String(realHoldoutTargetUniqueQuestionCount)} 条
          </Descriptions.Item>
          <Descriptions.Item label="真实源池缺口">
            {String(readNumber(summary.real_holdout_source_gap))} 条
          </Descriptions.Item>
          <Descriptions.Item label="模型驱动源问题">
            {String(readNumber(summary.model_backed_unique_question_count))} 条
          </Descriptions.Item>
          <Descriptions.Item label="源问题来源">{modelBackedUniqueQuestionSource}</Descriptions.Item>
          <Descriptions.Item label="已批准模型驱动">
            {String(realApprovedModelBackedUniqueQuestionCount)} 条
          </Descriptions.Item>
          <Descriptions.Item label="真实候选纳入">
            {String(realCandidateIncludedCount)} 条 / {String(realCandidateIncludedUniqueQuestionCount)} 问
          </Descriptions.Item>
          <Descriptions.Item label="候选过滤">
            非模型驱动 {String(realCandidateSkippedNonModelBackedCount)} 条 / 重复{" "}
            {String(realCandidateSkippedDuplicateCount)} 条
          </Descriptions.Item>
          <Descriptions.Item label="派生候选无效记录">
            {String(realInvalidDerivedCandidateCount)} 条 ·{" "}
            {formatDistribution(realInvalidDerivedCandidateReasonDistribution)}
          </Descriptions.Item>
          <Descriptions.Item label="独立可用源池">
            {String(readNumber(summary.real_holdout_standalone_ready_unique_question_count))} 条 / 缺口{" "}
            {String(readNumber(summary.real_holdout_standalone_ready_source_gap))} 条
          </Descriptions.Item>
          <Descriptions.Item label="缺失会话导出">
            {missingSessionExportDirCount > 0
              ? `${missingSessionExportDirCount} 个 · ${missingSessionExportDirs.join("；")}`
              : "0 个"}
          </Descriptions.Item>
          {hasRealSourceCollectionPlan ? (
            <>
              <Descriptions.Item label="真实源池补采计划">
                {`目标 ${String(realSourceCollectionTargetCount)} / 当前 ${String(
                  realSourceCollectionCurrentCount,
                )} / 剩余 ${String(realSourceCollectionRemainingCount)}`}
              </Descriptions.Item>
              <Descriptions.Item label="会话探测上限">
                {`${String(sessionOnlySmokeUpperBound)} 条，探测后仍缺 ${String(
                  remainingAfterSessionOnlySmokeBestCase,
                )} 条`}
              </Descriptions.Item>
              <Descriptions.Item label="补采约束">
                {requiresAdditionalQuestions ? "仍需补录真实派生问题" : "会话探测可覆盖当前缺口"}
              </Descriptions.Item>
              <Descriptions.Item label="候选刷新状态">
                {candidateRefreshCanClearGap ? "候选刷新可清缺口" : "候选刷新不能单独清缺口"}
              </Descriptions.Item>
            </>
          ) : null}
          <Descriptions.Item label="原始映射覆盖率">
            {String(dataGovernanceSummary.mapping_raw_coverage_rate ?? 0)}
          </Descriptions.Item>
          <Descriptions.Item label="分析层映射覆盖率">
            {String(dataGovernanceSummary.mapping_analytics_coverage_rate ?? 0)}
          </Descriptions.Item>
        </Descriptions>
      </Card>
              </div>
            ),
          },
        ]}
      />
    </div>
  );
}

export const TrainingOpsGovernance = memo(TrainingOpsGovernanceComponent);
