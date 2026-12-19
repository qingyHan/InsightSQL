import { Alert, Button, Card, Descriptions, List, Space, Tag, Typography } from "antd";
import { CheckCircleFilled, ExclamationCircleFilled, InfoCircleFilled } from "@ant-design/icons";
import { useEffect, useState } from "react";

import {
  downloadDeliveryCenterArchiveManifestJson,
  downloadDeliveryCenterArchiveZip,
  downloadDeliveryCenterBriefingMarkdown,
  downloadDeliveryCenterHandoffJson,
  downloadDeliveryCenterHandoffMarkdown,
  downloadDeliveryCenterShareMarkdown,
  createDeliveryCenterRefreshRun,
  getDeliveryCenterBriefing,
  getDeliveryCenterHandoff,
  getDeliveryCenterSummary,
} from "../../services/api";
import type { DeliveryCenterBriefing, DeliveryCenterHandoff, DeliveryCenterSummary, UserRole } from "../../types/api";
import { createExportActions } from "../../utils/createExportActions";
import { readNumber, readString, isRecord } from "../../utils/recordHelpers";
import { createFailureAttributionStageFormatter, formatFailureAttributionSample } from "../../utils/failureAttribution";
import { createResultQualityWarningFormatter } from "../../utils/resultQualityWarnings";
import {
  formatBooleanLabel,
  formatGovernanceStatus,
  formatRuntimeFeedbackExportDbRefreshMessage,
  formatRuntimeFeedbackExportDbRefreshStatus,
  formatRuntimeFeedbackGovernanceMessage,
  formatRuntimeFeedbackProvider,
} from "../../utils/runtimeFeedbackLabels";
import {
  createTrustedEvidenceTypeFormatter,
  createTrustedReviewActionFormatter,
  createTrustedSemanticEvidenceFormatter,
} from "../../utils/trustedObservability";
import { formatErrorMessage, showError, showSuccess } from "../../utils/errorHandler";
import { formatGovernanceStageLabel } from "../../utils/governanceStageLabels";
import { PanelState } from "../../components/PanelState";
import { WorkspaceExportActions } from "../../components/WorkspaceExportActions";
import {
  canViewWorkspaceTarget,
  navigateToWorkspaceTarget,
  type WorkspaceTargetOptions,
} from "../../utils/workspaceNavigation";
import styles from "./DeliveryCenterPanel.module.css";

interface DeliveryCenterPanelProps {
  actorRole: UserRole;
  onNavigate?: (tabKey: string) => void;
  embedded?: boolean;
}

function formatDistribution(value: unknown, formatKey: (key: string) => string = (key) => key): string {
  if (!isRecord(value)) {
    return "暂无";
  }
  const entries = Object.entries(value)
    .map(([key, count]) => [key, readNumber(count)] as const)
    .filter(([, count]) => count > 0);
  if (entries.length === 0) {
    return "暂无";
  }
  return entries.map(([key, count]) => `${formatKey(key)}: ${String(count)}`).join(" · ");
}

function formatModelBackedQuestionSource(value: unknown): string {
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

function readStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    .map((item) => item.trim());
}

function formatTrainingExecutionState(value: unknown): string {
  if (value === true) {
    return "状态已记录";
  }
  if (value === false) {
    return "状态未记录";
  }
  return "未记录";
}

function formatTrainingExecutionEvidence(value: unknown): string {
  if (value === true) {
    return "证据已观察";
  }
  if (value === false) {
    return "证据未观察";
  }
  return "证据未记录";
}

function formatTrainingExecutionConfirmed(value: unknown): string {
  if (value === true) {
    return "已确认";
  }
  if (value === false) {
    return "未确认";
  }
  return "未记录";
}

function formatOptionalBooleanStatus(value: unknown, trueText: string, falseText: string): string {
  if (value === true) {
    return trueText;
  }
  if (value === false) {
    return falseText;
  }
  return "未记录";
}

function formatDeliveryTimestamp(value: unknown, fallback = "待记录"): string {
  const text = readString(value);
  if (!text) {
    return fallback;
  }
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? text : date.toLocaleString();
}

function formatFileSize(value: unknown): string {
  const bytes = readNumber(value);
  if (bytes <= 0) {
    return "0 KB";
  }
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function renderTraceFailureSamples(count: number, samples: string[], countLabel: string) {
  const displayCount = count > 0 ? count : samples.length;
  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Tag color={displayCount > 0 ? "orange" : "default"}>{`${countLabel} ${String(displayCount)} 条`}</Tag>
      {samples.length > 0 ? (
        samples.slice(0, 3).map((sample) => (
          <Typography.Text code key={sample}>
            {formatFailureAttributionSample(sample)}
          </Typography.Text>
        ))
      ) : (
        <Typography.Text type="secondary">暂无样本</Typography.Text>
      )}
    </Space>
  );
}

export function DeliveryCenterPanel({ actorRole, onNavigate, embedded = false }: DeliveryCenterPanelProps) {
  const [summary, setSummary] = useState<DeliveryCenterSummary | null>(null);
  const [briefing, setBriefing] = useState<DeliveryCenterBriefing | null>(null);
  const [handoff, setHandoff] = useState<DeliveryCenterHandoff | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  async function loadDeliveryCenterData(options?: {
    refresh?: boolean;
    announce?: boolean;
    allowStateUpdate?: () => boolean;
  }) {
    const refresh = options?.refresh ?? false;
    const announce = options?.announce ?? false;
    const allowStateUpdate = options?.allowStateUpdate ?? (() => true);

    setLoading(true);
    try {
      const nextSummary = refresh ? await createDeliveryCenterRefreshRun() : await getDeliveryCenterSummary();
      const [nextBriefing, nextHandoff] = await Promise.all([getDeliveryCenterBriefing(), getDeliveryCenterHandoff()]);
      if (!allowStateUpdate()) {
        return;
      }
      setSummary(nextSummary);
      setBriefing(nextBriefing);
      setHandoff(nextHandoff);
      setLoadError(null);
      if (announce) {
        showSuccess(refresh ? "交付中心快照已刷新" : "交付中心已更新");
      }
    } catch (error) {
      if (allowStateUpdate()) {
        setLoadError(formatErrorMessage(error));
        showError(error, refresh ? "交付中心刷新失败" : "交付中心加载失败");
      }
    } finally {
      if (allowStateUpdate()) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      await loadDeliveryCenterData({ allowStateUpdate: () => !cancelled });
    })();

    return () => {
      cancelled = true;
    };
  }, [actorRole]);

  function navigateTo(target?: string, options?: WorkspaceTargetOptions) {
    if (!canViewWorkspaceTarget(target, actorRole, options)) {
      navigateToWorkspaceTarget(onNavigate, "workbench");
      return;
    }
    navigateToWorkspaceTarget(onNavigate, target, options);
  }

  if (!summary && loading) {
    return (
      <PanelState
        compact
        loading
        eyebrow="交付中心"
        title="交付中心加载中"
        description="正在汇总验收结果、报告快照和交付资产。"
        tone="info"
      />
    );
  }

  if (!summary) {
    return (
      <PanelState
        compact
        eyebrow="交付中心"
        title={loadError ? "交付中心暂不可用" : "暂无交付中心快照"}
        description={loadError ?? "当前还没有可展示的交付摘要。"}
        tone="warning"
        action={
          <Button type="primary" onClick={() => void loadDeliveryCenterData()} loading={loading}>
            重新加载
          </Button>
        }
      />
    );
  }

  const overview = summary.overview ?? {};
  const formatFailureStage = createFailureAttributionStageFormatter(summary.failure_attribution_stage_catalog);
  const formatTrustedEvidenceType = createTrustedEvidenceTypeFormatter(
    summary.trusted_observability_evidence_type_labels,
  );
  const formatTrustedReviewAction = createTrustedReviewActionFormatter(
    summary.trusted_observability_review_action_labels,
  );
  const formatTrustedSemanticEvidence = createTrustedSemanticEvidenceFormatter(
    summary.trusted_observability_semantic_evidence_labels,
  );
  const securityBaseline = isRecord(summary.security_baseline) ? summary.security_baseline : {};
  const securityBaselineSummary = isRecord(securityBaseline.summary) ? securityBaseline.summary : {};
  const securityChecks = Array.isArray(securityBaseline.checks) ? securityBaseline.checks.filter(isRecord) : [];
  const currentActor = summary.current_actor ?? {};
  const acceptanceChecks = Array.isArray(summary.acceptance_checks) ? summary.acceptance_checks.filter(isRecord) : [];
  const reportSnapshots = Array.isArray(summary.report_snapshots) ? summary.report_snapshots.filter(isRecord) : [];
  const snapshotDrift = Array.isArray(summary.snapshot_drift) ? summary.snapshot_drift.filter(isRecord) : [];
  const blockers = Array.isArray(summary.blockers) ? summary.blockers.filter(isRecord) : [];
  const nextActions = Array.isArray(summary.next_actions) ? summary.next_actions.filter(isRecord) : [];
  const highlights = Array.isArray(handoff?.operational_highlights)
    ? handoff.operational_highlights.filter(isRecord)
    : [];
  const handoffHighlights = highlights.filter((item) =>
    ["delivery_ready", "full_verify_ok", "security_baseline_ready", "docs_ready"].includes(readString(item.key)),
  );
  const fullVerifyReleaseScorecardReady = overview.full_verify_release_scorecard_ready;
  const fullVerifyReleaseScorecardStatusRaw = readString(overview.full_verify_release_scorecard_status, "missing");
  const fullVerifyReleaseScorecardStatus = formatGovernanceStatus(fullVerifyReleaseScorecardStatusRaw);
  const fullVerifyReleaseScorecardDisplay =
    fullVerifyReleaseScorecardReady === true ? "通过" : fullVerifyReleaseScorecardReady === false ? "未通过" : "未评估";
  const fullVerifyReleaseScorecardBlockerCount = readNumber(overview.full_verify_release_scorecard_blocker_count);
  const fullVerifyReleaseScorecardBlockers = readStringList(overview.full_verify_release_scorecard_blockers).map(
    formatRuntimeFeedbackGovernanceMessage,
  );
  const fullVerifyReleaseScorecardReviewNoteCount = readNumber(
    overview.full_verify_release_scorecard_review_note_count,
  );
  const fullVerifyReleaseScorecardReviewNotes = readStringList(overview.full_verify_release_scorecard_review_notes).map(
    formatRuntimeFeedbackGovernanceMessage,
  );
  const fullVerifyReleaseScorecardRealHoldoutSourceGap = readNumber(
    overview.full_verify_release_scorecard_real_holdout_source_gap,
  );
  const fullVerifyReleaseScorecardRealHoldoutTargetUniqueQuestionCount = readNumber(
    overview.full_verify_release_scorecard_real_holdout_target_unique_question_count,
  );
  const fullVerifyReleaseScorecardCurrentReviewPoolAvailable =
    overview.full_verify_release_scorecard_real_holdout_current_review_pool_available;
  const fullVerifyReleaseScorecardCurrentReviewPoolCandidateCount = readNumber(
    overview.full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count,
  );
  const fullVerifyReleaseScorecardCurrentReviewPoolPendingCount = readNumber(
    overview.full_verify_release_scorecard_real_holdout_current_review_pool_pending_count,
  );
  const fullVerifyReleaseScorecardCurrentReviewPoolInvalidApprovedCount = readNumber(
    overview.full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count,
  );
  const fullVerifyReleaseScorecardCurrentReviewPoolEvaluationReady =
    overview.full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready;
  const fullVerifyReleaseScorecardCurrentReviewPoolStatus =
    fullVerifyReleaseScorecardCurrentReviewPoolEvaluationReady === true ? "已就绪" : "未就绪";
  const fullVerifyReleaseScorecardRealApprovedModelBackedUniqueQuestionCount = readNumber(
    overview.full_verify_release_scorecard_real_approved_model_backed_unique_question_count,
  );
  const fullVerifyReleaseScorecardRealStandaloneReadyUniqueQuestionCount = readNumber(
    overview.full_verify_release_scorecard_real_standalone_ready_unique_question_count,
  );
  const fullVerifyReleaseScorecardModelBackedUniqueQuestionCount = readNumber(
    overview.full_verify_release_scorecard_model_backed_unique_question_count,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanTarget = readNumber(
    overview.full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanCurrent = readNumber(
    overview.full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanRemaining = readNumber(
    overview.full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanSmokeUpperBound = readNumber(
    overview.full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanBestCaseGap = readNumber(
    overview.full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
  );
  const fullVerifyReleaseScorecardRealHoldoutPlanRequiresAdditionalQuestions =
    overview.full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke;
  const fullVerifyReleaseScorecardRealHoldoutPlanRequiresModelBackedExports =
    overview.full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports;
  const fullVerifyReleaseScorecardRealHoldoutPlanCandidateRefreshCanClear =
    overview.full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap;
  const showFullVerifyReleaseScorecardRealHoldoutPlan =
    fullVerifyReleaseScorecardRealHoldoutPlanTarget > 0 ||
    fullVerifyReleaseScorecardRealHoldoutPlanRemaining > 0 ||
    fullVerifyReleaseScorecardRealHoldoutPlanSmokeUpperBound > 0 ||
    fullVerifyReleaseScorecardRealHoldoutPlanBestCaseGap > 0 ||
    fullVerifyReleaseScorecardRealHoldoutPlanRequiresAdditionalQuestions !== undefined ||
    fullVerifyReleaseScorecardRealHoldoutPlanRequiresModelBackedExports !== undefined ||
    fullVerifyReleaseScorecardRealHoldoutPlanCandidateRefreshCanClear !== undefined;
  const fullVerifyReleaseScorecardRuntimeFeedbackGapBlockerCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_gap_blocker_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackGapBlockers = readStringList(
    overview.full_verify_release_scorecard_runtime_feedback_gap_blockers,
  ).map(formatRuntimeFeedbackGovernanceMessage);
  const fullVerifyReleaseScorecardRuntimeFeedbackRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackProviderMixReady =
    overview.full_verify_release_scorecard_runtime_feedback_provider_mix_ready;
  const fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshOk =
    overview.full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok;
  const fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshErrorType = readString(
    overview.full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type,
    "unknown",
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshStatus = formatRuntimeFeedbackExportDbRefreshStatus(
    fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshOk,
    fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshErrorType,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshMessage = formatRuntimeFeedbackExportDbRefreshMessage(
    overview.full_verify_release_scorecard_runtime_feedback_export_db_refresh_message,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportSystemDatabaseUrl = readString(
    overview.full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted,
    "未记录",
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_export_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportPreferenceRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_export_preference_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackExportRevisionRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_export_revision_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackProviderMixDisplay =
    fullVerifyReleaseScorecardRuntimeFeedbackProviderMixReady === true
      ? "来源就绪"
      : fullVerifyReleaseScorecardRuntimeFeedbackProviderMixReady === false
        ? "来源未就绪"
        : "未记录";
  const fullVerifyReleaseScorecardRuntimeFeedbackModelBackedRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackTargetModelBackedRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackRemainingModelBackedRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackRequiresNewSessions =
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions;
  const fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewSessionCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackQueuedSessionCandidateCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackModelBackedQueuedSessionCandidateCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackNonModelBackedQueuedSessionCandidateCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackRequiresModelBackedSessions =
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions;
  const fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewModelBackedSessionCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedFeedbackRecordCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedPreferenceLabelCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count,
  );
  const fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedRevisionLabelCount = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count,
  );
  const showFullVerifyReleaseScorecardRuntimeFeedbackProviderMix =
    fullVerifyReleaseScorecardRuntimeFeedbackProviderMixReady !== undefined &&
    fullVerifyReleaseScorecardRuntimeFeedbackProviderMixReady !== null;
  const showFullVerifyReleaseScorecardRuntimeFeedbackExport =
    (fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshOk !== undefined &&
      fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshOk !== null) ||
    fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshMessage.length > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackExportSystemDatabaseUrl !== "未记录" ||
    fullVerifyReleaseScorecardRuntimeFeedbackExportRecordCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackExportPreferenceRecordCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackExportRevisionRecordCount > 0;
  const showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedGap =
    fullVerifyReleaseScorecardRuntimeFeedbackModelBackedRecordCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackTargetModelBackedRecordCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackRemainingModelBackedRecordCount > 0;
  const showFullVerifyReleaseScorecardRuntimeFeedbackQueue =
    fullVerifyReleaseScorecardRuntimeFeedbackQueuedSessionCandidateCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackModelBackedQueuedSessionCandidateCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackNonModelBackedQueuedSessionCandidateCount > 0;
  const showFullVerifyReleaseScorecardRuntimeFeedbackSessionGap =
    fullVerifyReleaseScorecardRuntimeFeedbackRequiresNewSessions === true ||
    fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewSessionCount > 0;
  const showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedSessionGap =
    fullVerifyReleaseScorecardRuntimeFeedbackRequiresModelBackedSessions === true ||
    fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewModelBackedSessionCount > 0;
  const showFullVerifyReleaseScorecardRuntimeFeedbackWorkbook =
    fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedFeedbackRecordCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedPreferenceLabelCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedRevisionLabelCount > 0;
  const showFullVerifyReleaseScorecardCurrentReviewPool =
    fullVerifyReleaseScorecardCurrentReviewPoolAvailable === true ||
    fullVerifyReleaseScorecardCurrentReviewPoolCandidateCount > 0 ||
    fullVerifyReleaseScorecardCurrentReviewPoolPendingCount > 0 ||
    fullVerifyReleaseScorecardCurrentReviewPoolInvalidApprovedCount > 0;
  const fullVerifyReleaseScorecardModelBackedPreflightReady =
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready;
  const fullVerifyReleaseScorecardModelBackedPreflightBackend = readString(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode,
    "未记录",
  );
  const fullVerifyReleaseScorecardModelBackedPreflightBackendDisplay =
    fullVerifyReleaseScorecardModelBackedPreflightBackend === "未记录"
      ? fullVerifyReleaseScorecardModelBackedPreflightBackend
      : formatRuntimeFeedbackProvider(fullVerifyReleaseScorecardModelBackedPreflightBackend);
  const fullVerifyReleaseScorecardModelBackedPreflightDisplay =
    fullVerifyReleaseScorecardModelBackedPreflightReady === true
      ? "通过"
      : fullVerifyReleaseScorecardModelBackedPreflightReady === false
        ? "未通过"
        : "未评估";
  const fullVerifyReleaseScorecardModelBackedPreflightMessage = readString(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message,
    "",
  );
  const fullVerifyReleaseScorecardModelBackedPreflightHint = readString(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint,
    "",
  );
  const fullVerifyReleaseScorecardModelBackedLocalModel = readString(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model,
    "",
  );
  const fullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable =
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available;
  const fullVerifyReleaseScorecardModelBackedLocalProjectReady =
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready;
  const fullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions =
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions;
  const fullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode = readNumber(
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code,
  );
  const fullVerifyReleaseScorecardModelBackedRemoteApiErrorCodeValue =
    overview.full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code;
  const fullVerifyReleaseScorecardModelBackedRemoteApiErrorCode =
    typeof fullVerifyReleaseScorecardModelBackedRemoteApiErrorCodeValue === "number"
      ? String(fullVerifyReleaseScorecardModelBackedRemoteApiErrorCodeValue)
      : readString(fullVerifyReleaseScorecardModelBackedRemoteApiErrorCodeValue, "");
  const showFullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode =
    fullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode > 0;
  const showFullVerifyReleaseScorecardModelBackedRemoteApiErrorCode =
    fullVerifyReleaseScorecardModelBackedRemoteApiErrorCode !== "";
  const showFullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable =
    fullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable !== undefined &&
    fullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable !== null;
  const showFullVerifyReleaseScorecardModelBackedLocalProjectReady =
    fullVerifyReleaseScorecardModelBackedLocalProjectReady !== undefined &&
    fullVerifyReleaseScorecardModelBackedLocalProjectReady !== null;
  const showFullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions =
    fullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions !== undefined &&
    fullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions !== null;
  const showFullVerifyReleaseScorecardGate =
    (fullVerifyReleaseScorecardReady !== undefined && fullVerifyReleaseScorecardReady !== null) ||
    fullVerifyReleaseScorecardStatusRaw !== "missing" ||
    fullVerifyReleaseScorecardBlockerCount > 0 ||
    fullVerifyReleaseScorecardBlockers.length > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackGapBlockerCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackGapBlockers.length > 0 ||
    fullVerifyReleaseScorecardReviewNoteCount > 0 ||
    fullVerifyReleaseScorecardReviewNotes.length > 0 ||
    fullVerifyReleaseScorecardRealHoldoutTargetUniqueQuestionCount > 0 ||
    fullVerifyReleaseScorecardRealHoldoutSourceGap > 0 ||
    showFullVerifyReleaseScorecardCurrentReviewPool ||
    fullVerifyReleaseScorecardRealApprovedModelBackedUniqueQuestionCount > 0 ||
    fullVerifyReleaseScorecardRealStandaloneReadyUniqueQuestionCount > 0 ||
    fullVerifyReleaseScorecardRuntimeFeedbackRecordCount > 0 ||
    showFullVerifyReleaseScorecardRuntimeFeedbackExport ||
    showFullVerifyReleaseScorecardRuntimeFeedbackProviderMix ||
    showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedGap ||
    showFullVerifyReleaseScorecardRuntimeFeedbackQueue ||
    showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedSessionGap ||
    fullVerifyReleaseScorecardModelBackedPreflightMessage.length > 0 ||
    fullVerifyReleaseScorecardModelBackedPreflightHint.length > 0 ||
    fullVerifyReleaseScorecardModelBackedLocalModel.length > 0 ||
    showFullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable ||
    showFullVerifyReleaseScorecardModelBackedLocalProjectReady ||
    showFullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions ||
    showFullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode ||
    showFullVerifyReleaseScorecardModelBackedRemoteApiErrorCode;
  const releaseFeedbackGateStatusRaw = readString(
    overview.release_scorecard_runtime_feedback_result_quality_status,
    "missing",
  );
  const releaseFeedbackGateStatus = formatGovernanceStatus(releaseFeedbackGateStatusRaw);
  const releaseFeedbackResultQualityMessage = readString(
    overview.release_scorecard_runtime_feedback_result_quality_message,
  );
  const releaseFeedbackGateClear = overview.release_scorecard_runtime_feedback_quality_gate_clear !== false;
  const releaseFeedbackQuarantineClear =
    overview.release_scorecard_runtime_feedback_result_quality_quarantine_clear !== false;
  const releaseFeedbackReviewClear = overview.release_scorecard_runtime_feedback_result_quality_review_clear !== false;
  const releaseCollectionGapBlockerCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_gap_blocker_count,
  );
  const releaseCollectionGapBlockers = readStringList(
    overview.release_scorecard_runtime_feedback_collection_gap_blockers,
  ).map(formatRuntimeFeedbackGovernanceMessage);
  const releaseCollectionGapMessage = formatRuntimeFeedbackGovernanceMessage(
    readString(overview.release_scorecard_runtime_feedback_collection_gap_message),
  );
  const releaseCollectionPlanRequiresNewSessions =
    overview.release_scorecard_runtime_feedback_collection_plan_requires_new_sessions === true;
  const releaseCollectionPlanMinimumNewSessionCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count,
  );
  const releaseCollectionPlanRequiresModelBackedSessions =
    overview.release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions === true;
  const releaseCollectionPlanMinimumNewModelBackedSessionCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count,
  );
  const releaseCollectionPlanQueuedSessionCandidateCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count,
  );
  const releaseCollectionPlanModelBackedQueuedSessionCandidateCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count,
  );
  const releaseCollectionPlanNonModelBackedQueuedSessionCandidateCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count,
  );
  const releaseCollectionPlanRemainingRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_remaining_record_count,
  );
  const releaseCollectionPlanRemainingPreferenceCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_remaining_preference_count,
  );
  const releaseCollectionPlanRemainingRevisionCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_plan_remaining_revision_count,
  );
  const releaseCollectionWorkbookPlannedFeedbackRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count,
  );
  const releaseCollectionWorkbookPlannedPreferenceLabelCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count,
  );
  const releaseCollectionWorkbookPlannedRevisionLabelCount = readNumber(
    overview.release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count,
  );
  const releaseCollectionPlanNeedsPreferenceLabels =
    overview.release_scorecard_runtime_feedback_collection_plan_needs_preference_labels === true;
  const releaseCollectionPlanNeedsRevisionLabels =
    overview.release_scorecard_runtime_feedback_collection_plan_needs_revision_labels === true;
  const releaseModelBackedPreflightReady = overview.release_scorecard_runtime_feedback_model_backed_preflight_ready;
  const releaseModelBackedPreflightBackend = readString(
    overview.release_scorecard_runtime_feedback_model_backed_preflight_backend_mode,
    "未记录",
  );
  const releaseModelBackedPreflightBackendDisplay =
    releaseModelBackedPreflightBackend === "未记录"
      ? releaseModelBackedPreflightBackend
      : formatRuntimeFeedbackProvider(releaseModelBackedPreflightBackend);
  const releaseModelBackedPreflightStatus =
    releaseModelBackedPreflightReady === true
      ? "通过"
      : releaseModelBackedPreflightReady === false
        ? "未通过"
        : "未评估";
  const releaseModelBackedPreflightMessage = readString(
    overview.release_scorecard_runtime_feedback_model_backed_preflight_message,
    "",
  );
  const releaseModelBackedPreflightHint = readString(
    overview.release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint,
    "",
  );
  const releaseModelBackedLocalModel = readString(
    overview.release_scorecard_runtime_feedback_model_backed_preflight_local_model,
    "",
  );
  const releaseModelBackedLocalSelectedModelAvailable =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available;
  const releaseModelBackedLocalProjectReady =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready;
  const releaseModelBackedLocalSupportsChatCompletions =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions;
  const releaseModelBackedRemoteApiConfigured =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured;
  const releaseModelBackedRemoteApiReachable =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable;
  const releaseModelBackedRemoteApiHttpStatusCode = readNumber(
    overview.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code,
  );
  const releaseModelBackedRemoteApiErrorCodeValue =
    overview.release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code;
  const releaseModelBackedRemoteApiErrorCode =
    typeof releaseModelBackedRemoteApiErrorCodeValue === "number"
      ? String(releaseModelBackedRemoteApiErrorCodeValue)
      : readString(releaseModelBackedRemoteApiErrorCodeValue, "");
  const runtimeFeedbackModelBackedRecordCount = readNumber(overview.runtime_feedback_model_backed_record_count);
  const runtimeFeedbackTargetModelBackedRecordCount = readNumber(
    overview.runtime_feedback_target_model_backed_record_count,
  );
  const runtimeFeedbackRemainingModelBackedRecordCount = readNumber(
    overview.runtime_feedback_remaining_model_backed_record_count,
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
  const runtimeFeedbackExportDbRefreshOk = overview.runtime_feedback_export_db_refresh_ok;
  const runtimeFeedbackExportDbRefreshErrorType = readString(
    overview.runtime_feedback_export_db_refresh_error_type,
    "unknown",
  );
  const runtimeFeedbackExportDbRefreshStatus = formatRuntimeFeedbackExportDbRefreshStatus(
    runtimeFeedbackExportDbRefreshOk,
    runtimeFeedbackExportDbRefreshErrorType,
  );
  const runtimeFeedbackExportDbRefreshMessage = formatRuntimeFeedbackExportDbRefreshMessage(
    overview.runtime_feedback_export_db_refresh_message,
  );
  const runtimeFeedbackExportSystemDatabaseUrl = readString(
    overview.runtime_feedback_export_system_database_url_redacted,
    "未记录",
  );
  const runtimeFeedbackExportRecordCount = readNumber(overview.runtime_feedback_export_record_count);
  const runtimeFeedbackExportPreferenceRecordCount = readNumber(
    overview.runtime_feedback_export_preference_record_count,
  );
  const runtimeFeedbackExportRevisionRecordCount = readNumber(overview.runtime_feedback_export_revision_record_count);
  const showReleaseModelBackedPreflight =
    (releaseModelBackedPreflightReady !== undefined && releaseModelBackedPreflightReady !== null) ||
    releaseModelBackedPreflightBackend !== "未记录" ||
    releaseModelBackedPreflightMessage.length > 0 ||
    releaseModelBackedLocalModel.length > 0 ||
    showReleaseModelBackedLocalSelectedModelAvailable ||
    showReleaseModelBackedLocalProjectReady ||
    showReleaseModelBackedLocalSupportsChatCompletions ||
    showReleaseModelBackedRemoteApiConfigured ||
    showReleaseModelBackedRemoteApiReachable;
  const realHoldoutSourceSufficient = overview.real_holdout_source_sufficient;
  const realHoldoutSourceGap = readNumber(overview.real_holdout_source_gap);
  const modelBackedUniqueQuestionCount = readNumber(overview.model_backed_unique_question_count);
  const modelBackedUniqueQuestionSource = formatModelBackedQuestionSource(overview.model_backed_unique_question_source);
  const realApprovedModelBackedUniqueQuestionCount = readNumber(
    overview.real_approved_model_backed_unique_question_count,
  );
  const realCandidateIncludedCount = readNumber(overview.real_candidate_included_count);
  const realCandidateIncludedUniqueQuestionCount = readNumber(overview.real_candidate_included_unique_question_count);
  const realCandidateSkippedNonModelBackedCount = readNumber(overview.real_candidate_skipped_non_model_backed_count);
  const realCandidateSkippedDuplicateCount = readNumber(overview.real_candidate_skipped_duplicate_count);
  const realInvalidDerivedCandidateCount = readNumber(overview.real_invalid_derived_candidate_count);
  const realInvalidDerivedCandidateReasonDistribution =
    overview.real_invalid_derived_candidate_reason_distribution ?? {};
  const realHoldoutStandaloneReadyUniqueQuestionCount = readNumber(
    overview.real_holdout_standalone_ready_unique_question_count,
  );
  const realHoldoutStandaloneReadySourceGap = readNumber(overview.real_holdout_standalone_ready_source_gap);
  const realHoldoutCollectionPlanTarget = readNumber(
    overview.real_holdout_collection_plan_target_model_backed_unique_question_count,
  );
  const realHoldoutCollectionPlanCurrent = readNumber(
    overview.real_holdout_collection_plan_current_model_backed_unique_question_count,
  );
  const realHoldoutCollectionPlanRemaining = readNumber(
    overview.real_holdout_collection_plan_remaining_model_backed_unique_question_count,
  );
  const realHoldoutCollectionPlanSmokeUpperBound = readNumber(
    overview.real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
  );
  const realHoldoutCollectionPlanBestCaseGap = readNumber(
    overview.real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
  );
  const missingSessionExportDirs = readStringList(overview.missing_session_export_dirs);
  const explicitMissingSessionExportDirCount = readNumber(overview.missing_session_export_dir_count);
  const missingSessionExportDirCount =
    explicitMissingSessionExportDirCount > 0 ? explicitMissingSessionExportDirCount : missingSessionExportDirs.length;
  const showReleaseHoldoutSourceGap =
    (realHoldoutSourceSufficient !== undefined && realHoldoutSourceSufficient !== null) ||
    realHoldoutSourceGap > 0 ||
    modelBackedUniqueQuestionCount > 0 ||
    realApprovedModelBackedUniqueQuestionCount > 0 ||
    realCandidateIncludedCount > 0 ||
    realCandidateIncludedUniqueQuestionCount > 0 ||
    realCandidateSkippedNonModelBackedCount > 0 ||
    realCandidateSkippedDuplicateCount > 0 ||
    realHoldoutStandaloneReadyUniqueQuestionCount > 0 ||
    realHoldoutStandaloneReadySourceGap > 0 ||
    realHoldoutCollectionPlanTarget > 0 ||
    realHoldoutCollectionPlanRemaining > 0 ||
    realHoldoutCollectionPlanSmokeUpperBound > 0 ||
    realHoldoutCollectionPlanBestCaseGap > 0 ||
    missingSessionExportDirCount > 0 ||
    missingSessionExportDirs.length > 0;
  const showReleaseCollectionPlan =
    releaseCollectionPlanRequiresNewSessions ||
    releaseCollectionPlanMinimumNewSessionCount > 0 ||
    releaseCollectionPlanRequiresModelBackedSessions ||
    releaseCollectionPlanMinimumNewModelBackedSessionCount > 0 ||
    releaseCollectionPlanQueuedSessionCandidateCount > 0 ||
    releaseCollectionPlanModelBackedQueuedSessionCandidateCount > 0 ||
    releaseCollectionPlanNonModelBackedQueuedSessionCandidateCount > 0 ||
    releaseCollectionPlanRemainingRecordCount > 0 ||
    releaseCollectionPlanRemainingPreferenceCount > 0 ||
    releaseCollectionPlanRemainingRevisionCount > 0 ||
    releaseCollectionWorkbookPlannedFeedbackRecordCount > 0 ||
    releaseCollectionWorkbookPlannedPreferenceLabelCount > 0 ||
    releaseCollectionWorkbookPlannedRevisionLabelCount > 0 ||
    releaseCollectionPlanNeedsPreferenceLabels ||
    releaseCollectionPlanNeedsRevisionLabels;
  const formatResultQualityWarning = createResultQualityWarningFormatter(summary.result_quality_warning_labels);
  const releaseWarningLabelDistribution = overview.release_scorecard_runtime_feedback_warning_label_distribution;
  const releaseWarningDistribution =
    releaseWarningLabelDistribution && Object.keys(releaseWarningLabelDistribution).length > 0
      ? releaseWarningLabelDistribution
      : overview.release_scorecard_runtime_feedback_warning_code_distribution;
  const formatReleaseWarning =
    releaseWarningDistribution === releaseWarningLabelDistribution ? undefined : formatResultQualityWarning;
  const releaseTrustedObservabilityEvidenceTypeDistribution =
    overview.release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution;
  const releaseTrustedObservabilityMissingEvidenceDistribution =
    overview.release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution;
  const releaseTrustedObservabilityMissingRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_trusted_observability_missing_record_count,
  );
  const releaseTrustedObservabilityCoverageClear =
    overview.release_scorecard_runtime_feedback_trusted_observability_coverage_clear !== false;
  const releaseTrustedObservabilitySemanticEvidenceCountDistribution =
    overview.release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution;
  const releaseTrustedObservabilityStatusRaw = readString(
    overview.release_scorecard_runtime_feedback_trusted_observability_status,
    "missing",
  );
  const releaseTrustedObservabilityStatus = formatGovernanceStatus(releaseTrustedObservabilityStatusRaw);
  const releaseTrustedObservabilityMessage = readString(
    overview.release_scorecard_runtime_feedback_trusted_observability_message,
  );
  const releaseTrustedObservabilityTraceFailureRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count,
  );
  const releaseTrustedObservabilityTraceFailureSamples = readStringList(
    overview.release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples,
  );
  const releaseTrainingPackTrustedObservabilityEvidenceTypeDistribution =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution;
  const releaseTrainingPackTrustedObservabilityMissingEvidenceDistribution =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution;
  const releaseTrainingPackTrustedObservabilityMissingEvidenceCount = readNumber(
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count,
  );
  const releaseTrainingPackTrustedObservabilityCoverageClear =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear !== false;
  const releaseTrainingPackTrustedObservabilitySemanticEvidenceCountDistribution =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution;
  const releaseTrainingPackTrustedObservabilityReviewActionDistribution =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution;
  const releaseTrainingPackTrustedObservabilityStatusRaw = readString(
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_status,
    "missing",
  );
  const releaseTrainingPackTrustedObservabilityStatus = formatGovernanceStatus(
    releaseTrainingPackTrustedObservabilityStatusRaw,
  );
  const releaseTrainingPackTrustedObservabilityMessage = readString(
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_message,
  );
  const releaseTrainingPackTrustedObservabilityTraceFailureRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
  );
  const releaseTrainingPackTrustedObservabilityTraceFailureSamples = readStringList(
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
  );
  const releaseSkippedResultQualityTraceFailureRecordCount = readNumber(
    overview.release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count,
  );
  const releaseSkippedResultQualityTraceFailureSamples = readStringList(
    overview.release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples,
  );
  const showReleaseTrainingPackTraceFailureSamples =
    releaseTrainingPackTrustedObservabilityTraceFailureRecordCount > 0 ||
    releaseTrainingPackTrustedObservabilityTraceFailureSamples.length > 0;
  const showReleaseTrustedObservabilityTraceFailureSamples =
    releaseTrustedObservabilityTraceFailureRecordCount > 0 || releaseTrustedObservabilityTraceFailureSamples.length > 0;
  const showReleaseSkippedTraceFailureSamples =
    releaseSkippedResultQualityTraceFailureRecordCount > 0 || releaseSkippedResultQualityTraceFailureSamples.length > 0;
  const showReleaseTrainingPackTrustedObservability =
    overview.release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear !== undefined ||
    Boolean(releaseTrainingPackTrustedObservabilityEvidenceTypeDistribution) ||
    Boolean(releaseTrainingPackTrustedObservabilityMissingEvidenceDistribution) ||
    Boolean(releaseTrainingPackTrustedObservabilitySemanticEvidenceCountDistribution) ||
    Boolean(releaseTrainingPackTrustedObservabilityReviewActionDistribution) ||
    releaseTrainingPackTrustedObservabilityStatusRaw !== "missing" ||
    releaseTrainingPackTrustedObservabilityMessage.length > 0 ||
    showReleaseTrainingPackTraceFailureSamples;
  const showReleaseFeedbackGate =
    releaseFeedbackGateStatusRaw !== "missing" ||
    releaseFeedbackResultQualityMessage.length > 0 ||
    readNumber(overview.release_scorecard_runtime_feedback_result_quality_feedback_count) > 0 ||
    readNumber(overview.release_scorecard_runtime_feedback_quarantined_needs_review_count) > 0 ||
    readNumber(overview.release_scorecard_runtime_feedback_result_quality_review_count) > 0 ||
    releaseCollectionGapBlockerCount > 0 ||
    releaseCollectionGapBlockers.length > 0 ||
    releaseCollectionGapMessage.length > 0 ||
    showReleaseCollectionPlan ||
    showReleaseModelBackedPreflight ||
    showReleaseHoldoutSourceGap ||
    showReleaseTrustedObservabilityTraceFailureSamples ||
    showReleaseTrainingPackTrustedObservability ||
    showReleaseSkippedTraceFailureSamples;
  const stageTone =
    briefing?.current_stage === "delivery_ready"
      ? "success"
      : briefing?.current_stage === "snapshot_resync_required" ||
          briefing?.current_stage === "security_baseline_review_required" ||
          briefing?.current_stage === "release_quality_review_required"
        ? "warning"
        : "info";
  const currentStageLabel = formatGovernanceStageLabel(briefing?.current_stage);
  const summaryExportActions = createExportActions([
    {
      key: "share",
      label: "导出分享摘要",
      download: downloadDeliveryCenterShareMarkdown,
      filename: "delivery-center-share-latest.md",
      successLabel: "交付中心分享摘要",
      primary: true,
    },
    {
      key: "archive",
      label: "导出完整归档",
      download: downloadDeliveryCenterArchiveZip,
      filename: "delivery-center-archive-latest.zip",
      successLabel: "交付中心归档",
    },
  ]);
  const handoffExportActions = createExportActions([
    {
      key: "briefing",
      label: "导出简报",
      download: downloadDeliveryCenterBriefingMarkdown,
      filename: "delivery-center-briefing-latest.md",
      successLabel: "交付中心简报",
    },
    {
      key: "handoff-md",
      label: "导出交接 MD",
      download: downloadDeliveryCenterHandoffMarkdown,
      filename: "delivery-center-handoff-latest.md",
      successLabel: "交付中心交接单 MD",
    },
    {
      key: "handoff-json",
      label: "导出交接 JSON",
      download: downloadDeliveryCenterHandoffJson,
      filename: "delivery-center-handoff-latest.json",
      successLabel: "交付中心交接 JSON",
    },
    {
      key: "manifest",
      label: "导出归档清单",
      download: downloadDeliveryCenterArchiveManifestJson,
      filename: "delivery-center-archive-manifest-latest.json",
      successLabel: "交付中心归档清单",
    },
  ]);
  const deliveryVerdict =
    overview.delivery_ready === true
      ? "ready"
      : overview.system_verify_ok === true && overview.full_verify_ok === true
        ? "conditional"
        : "blocked";
  const deliveryVerdictTitle =
    deliveryVerdict === "ready"
      ? "当前版本可以交付"
      : deliveryVerdict === "conditional"
        ? "当前版本可有条件交付"
        : "当前版本不建议交付";
  const primaryNextAction = nextActions[0];
  const actorLabel = readString(currentActor.role_label, readString(currentActor.user_role, "当前责任人"));

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className={styles.deliveryWorkspace}>
      {loadError ? (
        <Alert showIcon type="error" message="交付快照刷新失败" description={`${loadError} 当前仍显示最近一次成功加载的数据。`} />
      ) : null}
      <section
        className={`${styles.deliveryDecisionPanel} ${styles[`is${deliveryVerdict[0].toUpperCase()}${deliveryVerdict.slice(1)}`]}`}
      >
        <div className={styles.deliveryDecisionHeading}>
          <span className={styles.deliveryDecisionIcon}>
            {deliveryVerdict === "ready" ? <CheckCircleFilled /> : <ExclamationCircleFilled />}
          </span>
          <div>
            <span>唯一交付判断</span>
            <h2>{deliveryVerdictTitle}</h2>
            <p>
              {deliveryVerdict === "ready"
                ? "系统验收、发布门禁和交付前置条件均已满足。"
                : deliveryVerdict === "conditional"
                  ? `系统验收已通过，但仍有 ${blockers.length} 项报告或安全治理事项需要在交接前确认。`
                  : `核心验收或发布门禁尚未通过，当前共有 ${blockers.length} 项阻塞。`}
            </p>
          </div>
          <Tag color={deliveryVerdict === "ready" ? "green" : deliveryVerdict === "conditional" ? "warning" : "error"}>
            {deliveryVerdict === "ready" ? "可交付" : deliveryVerdict === "conditional" ? "有条件" : "不可交付"}
          </Tag>
          <div className={styles.deliveryDecisionActions}>
            {actorRole === "admin" ? (
              <Button loading={loading} onClick={() => void loadDeliveryCenterData({ refresh: true, announce: true })}>
                刷新快照
              </Button>
            ) : null}
            <WorkspaceExportActions actions={summaryExportActions} />
          </div>
        </div>

        <div className={styles.deliveryMetricStrip}>
          <article>
            <span>系统验收</span>
            <strong>
              {readNumber(overview.acceptance_passed_count)} / {readNumber(overview.acceptance_check_count)}
            </strong>
          </article>
          <article>
            <span>发布门禁</span>
            <strong>{fullVerifyReleaseScorecardDisplay}</strong>
          </article>
          <article>
            <span>安全基线</span>
            <strong>
              {readNumber(overview.security_baseline_ready_check_count)} /{" "}
              {readNumber(overview.security_baseline_check_count)}
            </strong>
          </article>
          <article className={blockers.length ? styles.metricWarning : ""}>
            <span>待处理</span>
            <strong>{blockers.length}</strong>
          </article>
        </div>

        <div className={styles.deliveryDecisionBody}>
          <section className={styles.deliveryBlockerQueue}>
            <div className={styles.deliverySectionHeading}>
              <span>当前阻塞</span>
              <strong>{blockers.length ? `${blockers.length} 个待处理` : "无"}</strong>
            </div>
            {blockers.length > 0 ? (
              blockers.slice(0, 3).map((item, index) => (
                <article key={`${readString(item.key, "blocker")}-${index}`}>
                  <ExclamationCircleFilled />
                  <div>
                    <strong>{readString(item.title, "交付阻塞")}</strong>
                    <p>{readString(item.description, "")}</p>
                  </div>
                </article>
              ))
            ) : (
              <p className={styles.deliveryEmptyCopy}>没有待处理的交付阻塞。</p>
            )}
          </section>

          <section className={styles.deliveryNextAction}>
            <span>下一步动作</span>
            <h3>{primaryNextAction ? readString(primaryNextAction.label, "继续推进交付") : "完成交付归档与交接"}</h3>
            <p>
              {primaryNextAction
                ? readString(primaryNextAction.reason, "处理当前最高优先级交付事项。")
                : "当前没有额外处理动作，可导出交接材料并完成签收。"}
            </p>
            {primaryNextAction ? (
              <Button type="primary" onClick={() => navigateTo(readString(primaryNextAction.target, "training-ops"))}>
                前往处理
              </Button>
            ) : null}
          </section>
        </div>

        <div className={styles.deliveryDecisionMeta}>
          <span>
            责任角色 <strong>{actorLabel}</strong>
          </span>
          <span>
            快照状态 <strong>{`${currentStageLabel} · 当前`}</strong>
          </span>
          <span>
            最近验收 <strong>{formatDeliveryTimestamp(overview.latest_full_verify_generated_at)}</strong>
          </span>
        </div>
      </section>

      <details className={styles.deliveryEvidenceDisclosure}>
        <summary>
          <span>完整门禁、验收与报告证据</span>
          <small>查看门禁结果、验收检查与报告状态</small>
        </summary>
        <div className={styles.deliveryEvidenceContent}>
          <Card
            title={embedded ? "交付摘要" : "交付中心"}
            className={styles.opsSectionCard}
            extra={
              <Space wrap>
                {actorRole === "admin" ? (
                  <Button
                    loading={loading}
                    onClick={() => void loadDeliveryCenterData({ refresh: true, announce: true })}
                  >
                    刷新交付快照
                  </Button>
                ) : null}
                <WorkspaceExportActions actions={summaryExportActions} />
              </Space>
            }
          >
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <div className={styles.trainingOpsGrid}>
                <div className={styles.trainingOpsTile}>
                  <span>验收通过</span>
                  <strong>{`${String(readNumber(overview.acceptance_passed_count))} / ${String(readNumber(overview.acceptance_check_count))}`}</strong>
                </div>
                <div className={styles.trainingOpsTile}>
                  <span>报告快照</span>
                  <strong>{String(readNumber(overview.report_snapshot_count))}</strong>
                </div>
                <div className={styles.trainingOpsTile}>
                  <span>文档资产</span>
                  <strong>{String(readNumber(overview.documentation_asset_count))}</strong>
                </div>
                <div className={styles.trainingOpsTile}>
                  <span>快照漂移</span>
                  <strong>{String(snapshotDrift.length)}</strong>
                </div>
                <div className={styles.trainingOpsTile}>
                  <span>安全基线</span>
                  <strong>{`${String(readNumber(overview.security_baseline_ready_check_count))} / ${String(readNumber(overview.security_baseline_check_count))}`}</strong>
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "12px 24px",
                  padding: "8px 0",
                  fontSize: 13,
                  color: "var(--app-text-secondary)",
                }}
              >
                <span>
                  阶段{" "}
                  <Tag color={stageTone === "success" ? "green" : stageTone === "warning" ? "orange" : "blue"}>
                    {currentStageLabel}
                  </Tag>
                </span>
                <span>
                  身份 <Tag>{readString(currentActor.role_label, readString(currentActor.user_role))}</Tag>
                </span>
                <span>
                  就绪{" "}
                  <Tag color={overview.delivery_ready ? "green" : "default"}>
                    {overview.delivery_ready ? "是" : "否"}
                  </Tag>
                </span>
              </div>

              <Descriptions bordered size="small" column={2}>
                <Descriptions.Item label="交付就绪">{formatBooleanLabel(overview.delivery_ready)}</Descriptions.Item>
                <Descriptions.Item label="系统验证">{formatBooleanLabel(overview.system_verify_ok)}</Descriptions.Item>
                <Descriptions.Item label="完整发布门禁">
                  {formatBooleanLabel(overview.full_verify_ok)}
                </Descriptions.Item>
                {showFullVerifyReleaseScorecardGate ? (
                  <>
                    <Descriptions.Item label="全链验收发布门禁">
                      {`${fullVerifyReleaseScorecardDisplay} · ${fullVerifyReleaseScorecardStatus}`}
                    </Descriptions.Item>
                    <Descriptions.Item label="发布门禁复核项">
                      {`${String(fullVerifyReleaseScorecardReviewNoteCount)} 项`}
                    </Descriptions.Item>
                    <Descriptions.Item label="发布门禁阻塞项">
                      {`${String(fullVerifyReleaseScorecardBlockerCount)} 项`}
                    </Descriptions.Item>
                    <Descriptions.Item label="运行反馈阻塞项">
                      {`${String(fullVerifyReleaseScorecardRuntimeFeedbackGapBlockerCount)} 项`}
                    </Descriptions.Item>
                    <Descriptions.Item label="发布门禁源池缺口">
                      {`${String(fullVerifyReleaseScorecardRealHoldoutSourceGap)} 条`}
                    </Descriptions.Item>
                    {fullVerifyReleaseScorecardRealHoldoutTargetUniqueQuestionCount > 0 ? (
                      <Descriptions.Item label="发布门禁源池目标">
                        {`${String(fullVerifyReleaseScorecardRealHoldoutTargetUniqueQuestionCount)} 条`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardCurrentReviewPool ? (
                      <Descriptions.Item label="发布门禁当前审核池">
                        {`${String(fullVerifyReleaseScorecardCurrentReviewPoolCandidateCount)} 条，待审 ${String(
                          fullVerifyReleaseScorecardCurrentReviewPoolPendingCount,
                        )} 条，异常批准 ${String(
                          fullVerifyReleaseScorecardCurrentReviewPoolInvalidApprovedCount,
                        )} 条，${fullVerifyReleaseScorecardCurrentReviewPoolStatus}`}
                      </Descriptions.Item>
                    ) : null}
                    <Descriptions.Item label="发布门禁模型样本">
                      {`${String(fullVerifyReleaseScorecardModelBackedUniqueQuestionCount)} 条`}
                    </Descriptions.Item>
                    <Descriptions.Item label="发布门禁已批准模型驱动">
                      {`${String(fullVerifyReleaseScorecardRealApprovedModelBackedUniqueQuestionCount)} 条`}
                    </Descriptions.Item>
                    <Descriptions.Item label="发布门禁独立可用">
                      {`${String(fullVerifyReleaseScorecardRealStandaloneReadyUniqueQuestionCount)} 条`}
                    </Descriptions.Item>
                    {showFullVerifyReleaseScorecardRealHoldoutPlan ? (
                      <>
                        <Descriptions.Item label="发布门禁真实源池采集计划">
                          {`目标 ${String(fullVerifyReleaseScorecardRealHoldoutPlanTarget)} 条，当前 ${String(
                            fullVerifyReleaseScorecardRealHoldoutPlanCurrent,
                          )} 条，剩余 ${String(
                            fullVerifyReleaseScorecardRealHoldoutPlanRemaining,
                          )} 条；探测最多新增 ${String(
                            fullVerifyReleaseScorecardRealHoldoutPlanSmokeUpperBound,
                          )} 条，最好仍缺 ${String(fullVerifyReleaseScorecardRealHoldoutPlanBestCaseGap)} 条`}
                        </Descriptions.Item>
                        <Descriptions.Item label="发布门禁真实源池采集判断">
                          {`需模型驱动会话导出，${formatBooleanLabel(
                            fullVerifyReleaseScorecardRealHoldoutPlanRequiresModelBackedExports,
                          )}；需继续补题，${formatBooleanLabel(
                            fullVerifyReleaseScorecardRealHoldoutPlanRequiresAdditionalQuestions,
                          )}；候选刷新可清缺口，${formatBooleanLabel(
                            fullVerifyReleaseScorecardRealHoldoutPlanCandidateRefreshCanClear,
                          )}`}
                        </Descriptions.Item>
                      </>
                    ) : null}
                    {fullVerifyReleaseScorecardRuntimeFeedbackRecordCount > 0 ? (
                      <Descriptions.Item label="发布门禁反馈总量">
                        {`${String(fullVerifyReleaseScorecardRuntimeFeedbackRecordCount)} 条`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackExport ? (
                      <>
                        <Descriptions.Item label="发布门禁反馈数据库刷新">
                          {fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshStatus}
                        </Descriptions.Item>
                        {fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshMessage ? (
                          <Descriptions.Item label="发布门禁反馈数据库刷新原因">
                            {fullVerifyReleaseScorecardRuntimeFeedbackExportDbRefreshMessage}
                          </Descriptions.Item>
                        ) : null}
                        <Descriptions.Item label="发布门禁反馈数据源">
                          {fullVerifyReleaseScorecardRuntimeFeedbackExportSystemDatabaseUrl}
                        </Descriptions.Item>
                        <Descriptions.Item label="发布门禁反馈导出计数">
                          {`反馈 ${String(fullVerifyReleaseScorecardRuntimeFeedbackExportRecordCount)} / 偏好 ${String(
                            fullVerifyReleaseScorecardRuntimeFeedbackExportPreferenceRecordCount,
                          )} / 修订 ${String(fullVerifyReleaseScorecardRuntimeFeedbackExportRevisionRecordCount)}`}
                        </Descriptions.Item>
                      </>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedGap ? (
                      <Descriptions.Item label="发布门禁模型驱动反馈">
                        {`${String(fullVerifyReleaseScorecardRuntimeFeedbackModelBackedRecordCount)} / ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackTargetModelBackedRecordCount,
                        )}，剩余 ${String(fullVerifyReleaseScorecardRuntimeFeedbackRemainingModelBackedRecordCount)} 条`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackProviderMix ? (
                      <Descriptions.Item label="发布门禁反馈来源">
                        {fullVerifyReleaseScorecardRuntimeFeedbackProviderMixDisplay}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackQueue ? (
                      <Descriptions.Item label="发布门禁采集队列">
                        {`${String(fullVerifyReleaseScorecardRuntimeFeedbackQueuedSessionCandidateCount)} 个，模型驱动 ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackModelBackedQueuedSessionCandidateCount,
                        )} 个，非模型驱动 ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackNonModelBackedQueuedSessionCandidateCount,
                        )} 个`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackSessionGap ? (
                      <Descriptions.Item label="发布门禁会话缺口">
                        {fullVerifyReleaseScorecardRuntimeFeedbackRequiresNewSessions === true
                          ? `至少 ${String(fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewSessionCount)} 个`
                          : `${String(fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewSessionCount)} 个`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackModelBackedSessionGap ? (
                      <Descriptions.Item label="发布门禁模型驱动会话缺口">
                        {fullVerifyReleaseScorecardRuntimeFeedbackRequiresModelBackedSessions === true
                          ? `至少 ${String(fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewModelBackedSessionCount)} 个`
                          : `${String(fullVerifyReleaseScorecardRuntimeFeedbackMinimumNewModelBackedSessionCount)} 个`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardRuntimeFeedbackWorkbook ? (
                      <Descriptions.Item label="发布门禁工作簿排程">
                        {`反馈 ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedFeedbackRecordCount,
                        )} 条，偏好 ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedPreferenceLabelCount,
                        )} 条，修订 ${String(
                          fullVerifyReleaseScorecardRuntimeFeedbackWorkbookPlannedRevisionLabelCount,
                        )} 条`}
                      </Descriptions.Item>
                    ) : null}
                    <Descriptions.Item label="发布门禁模型预检">
                      {`${fullVerifyReleaseScorecardModelBackedPreflightDisplay} · ${fullVerifyReleaseScorecardModelBackedPreflightBackendDisplay}`}
                    </Descriptions.Item>
                    {fullVerifyReleaseScorecardModelBackedPreflightMessage ? (
                      <Descriptions.Item label="发布门禁预检原因">
                        {fullVerifyReleaseScorecardModelBackedPreflightMessage}
                      </Descriptions.Item>
                    ) : null}
                    {fullVerifyReleaseScorecardModelBackedPreflightHint ? (
                      <Descriptions.Item label="发布门禁预检修复建议">
                        {fullVerifyReleaseScorecardModelBackedPreflightHint}
                      </Descriptions.Item>
                    ) : null}
                    {fullVerifyReleaseScorecardModelBackedLocalModel ? (
                      <Descriptions.Item label="发布门禁兼容模型">
                        {fullVerifyReleaseScorecardModelBackedLocalModel}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable ? (
                      <Descriptions.Item label="发布门禁兼容模型可用性">
                        {formatOptionalBooleanStatus(
                          fullVerifyReleaseScorecardModelBackedLocalSelectedModelAvailable,
                          "模型已加载",
                          "模型未加载",
                        )}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardModelBackedLocalProjectReady ? (
                      <Descriptions.Item label="发布门禁兼容运行环境">
                        {formatOptionalBooleanStatus(
                          fullVerifyReleaseScorecardModelBackedLocalProjectReady,
                          "项目就绪",
                          "项目未就绪",
                        )}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions ? (
                      <Descriptions.Item label="发布门禁兼容对话接口">
                        {formatOptionalBooleanStatus(
                          fullVerifyReleaseScorecardModelBackedLocalSupportsChatCompletions,
                          "支持",
                          "不支持",
                        )}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode ? (
                      <Descriptions.Item label="发布门禁远程 API 状态码">
                        {`HTTP ${String(fullVerifyReleaseScorecardModelBackedRemoteApiHttpStatusCode)}`}
                      </Descriptions.Item>
                    ) : null}
                    {showFullVerifyReleaseScorecardModelBackedRemoteApiErrorCode ? (
                      <Descriptions.Item label="发布门禁远程 API 错误码">
                        {fullVerifyReleaseScorecardModelBackedRemoteApiErrorCode}
                      </Descriptions.Item>
                    ) : null}
                    {fullVerifyReleaseScorecardBlockers.length > 0 ? (
                      <Descriptions.Item label="发布门禁阻塞明细">
                        {fullVerifyReleaseScorecardBlockers.join("；")}
                      </Descriptions.Item>
                    ) : null}
                    {fullVerifyReleaseScorecardReviewNotes.length > 0 ? (
                      <Descriptions.Item label="发布门禁复核说明">
                        {fullVerifyReleaseScorecardReviewNotes.join("；")}
                      </Descriptions.Item>
                    ) : null}
                    {fullVerifyReleaseScorecardRuntimeFeedbackGapBlockers.length > 0 ? (
                      <Descriptions.Item label="运行反馈阻塞明细">
                        {fullVerifyReleaseScorecardRuntimeFeedbackGapBlockers.join("；")}
                      </Descriptions.Item>
                    ) : null}
                  </>
                ) : null}
                <Descriptions.Item label="最近全链验收">
                  {formatDeliveryTimestamp(overview.latest_full_verify_generated_at)}
                </Descriptions.Item>
                <Descriptions.Item label="项目就绪更新">
                  {formatDeliveryTimestamp(overview.latest_project_readiness_updated_at)}
                </Descriptions.Item>
                <Descriptions.Item label="训练运营刷新">
                  {formatDeliveryTimestamp(overview.latest_training_ops_refresh_updated_at)}
                </Descriptions.Item>
                <Descriptions.Item label="训练执行状态">
                  <Tag color={overview.latest_training_execution_state_observed === true ? "blue" : "orange"}>
                    {formatTrainingExecutionState(overview.latest_training_execution_state_observed)}
                  </Tag>
                </Descriptions.Item>
                <Descriptions.Item label="训练执行证据">
                  <Tag color={overview.latest_training_execution_evidence_observed === true ? "green" : "orange"}>
                    {formatTrainingExecutionEvidence(overview.latest_training_execution_evidence_observed)}
                  </Tag>
                </Descriptions.Item>
                <Descriptions.Item label="训练执行确认">
                  <Tag color={overview.latest_training_execution_confirmed === true ? "green" : "orange"}>
                    {formatTrainingExecutionConfirmed(overview.latest_training_execution_confirmed)}
                  </Tag>
                </Descriptions.Item>
                <Descriptions.Item label="安全基线">
                  {formatBooleanLabel(overview.security_baseline_ready)}
                </Descriptions.Item>
              </Descriptions>
            </Space>
          </Card>

          {showReleaseFeedbackGate ? (
            <Card
              title="发布反馈质量门禁"
              className={styles.opsSectionCard}
              extra={
                <Space wrap>
                  <Tag color={releaseFeedbackGateClear ? "green" : "orange"}>
                    {releaseFeedbackGateClear ? "已清除" : "待处理"}
                  </Tag>
                  <Button size="small" onClick={() => navigateTo("training-ops")}>
                    前往处理
                  </Button>
                </Space>
              }
            >
              <Space direction="vertical" size={14} style={{ width: "100%" }}>
                <div className={styles.trainingOpsGrid}>
                  <div className={styles.trainingOpsTile}>
                    <span>发布门禁状态</span>
                    <strong>{releaseFeedbackGateStatus}</strong>
                  </div>
                  <div className={styles.trainingOpsTile}>
                    <span>门禁反馈样本</span>
                    <strong>
                      {String(readNumber(overview.release_scorecard_runtime_feedback_result_quality_feedback_count))}
                    </strong>
                  </div>
                  {releaseFeedbackResultQualityMessage ? (
                    <div className={styles.trainingOpsTile}>
                      <span>结果质量说明</span>
                      <strong>{releaseFeedbackResultQualityMessage}</strong>
                    </div>
                  ) : null}
                  <div className={styles.trainingOpsTile}>
                    <span>门禁复核行动</span>
                    <strong>
                      {String(
                        readNumber(overview.release_scorecard_runtime_feedback_result_quality_review_action_count),
                      )}
                    </strong>
                  </div>
                  <div className={styles.trainingOpsTile}>
                    <span>门禁训练隔离</span>
                    <strong>{`${String(readNumber(overview.release_scorecard_runtime_feedback_quarantined_needs_review_count))} 条`}</strong>
                  </div>
                  <div className={styles.trainingOpsTile}>
                    <span>门禁待复核项</span>
                    <strong>{`${String(readNumber(overview.release_scorecard_runtime_feedback_result_quality_review_count))} 项`}</strong>
                  </div>
                  <div className={styles.trainingOpsTile}>
                    <span>采集缺口</span>
                    <strong>{`${String(releaseCollectionGapBlockerCount)} 项`}</strong>
                  </div>
                  {showReleaseModelBackedPreflight ? (
                    <div className={styles.trainingOpsTile}>
                      <span>模型后端预检</span>
                      <strong>
                        {`${releaseModelBackedPreflightStatus} · ${releaseModelBackedPreflightBackendDisplay}`}
                      </strong>
                    </div>
                  ) : null}
                  {releaseModelBackedLocalModel ? (
                    <div className={styles.trainingOpsTile}>
                      <span>兼容模型</span>
                      <strong>{releaseModelBackedLocalModel}</strong>
                    </div>
                  ) : null}
                  {showReleaseModelBackedLocalSelectedModelAvailable ? (
                    <div className={styles.trainingOpsTile}>
                      <span>兼容模型可用性</span>
                      <strong>
                        {formatOptionalBooleanStatus(
                          releaseModelBackedLocalSelectedModelAvailable,
                          "模型已加载",
                          "模型未加载",
                        )}
                      </strong>
                    </div>
                  ) : null}
                  {showReleaseModelBackedLocalProjectReady ? (
                    <div className={styles.trainingOpsTile}>
                      <span>兼容运行环境</span>
                      <strong>
                        {formatOptionalBooleanStatus(releaseModelBackedLocalProjectReady, "项目就绪", "项目未就绪")}
                      </strong>
                    </div>
                  ) : null}
                  {showReleaseModelBackedLocalSupportsChatCompletions ? (
                    <div className={styles.trainingOpsTile}>
                      <span>兼容对话接口</span>
                      <strong>
                        {formatOptionalBooleanStatus(releaseModelBackedLocalSupportsChatCompletions, "支持", "不支持")}
                      </strong>
                    </div>
                  ) : null}
                  <div className={styles.trainingOpsTile}>
                    <span>模型驱动反馈缺口</span>
                    <strong>
                      {`${String(runtimeFeedbackModelBackedRecordCount)} / ${String(runtimeFeedbackTargetModelBackedRecordCount)}，剩余 ${String(runtimeFeedbackRemainingModelBackedRecordCount)} 条`}
                    </strong>
                  </div>
                  {showReleaseHoldoutSourceGap ? (
                    <>
                      <div className={styles.trainingOpsTile}>
                        <span>真实源池状态</span>
                        <strong>{realHoldoutSourceSufficient === true ? "源池充足" : "源池不足"}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>真实源池缺口</span>
                        <strong>{`${String(realHoldoutSourceGap)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>模型驱动源问题</span>
                        <strong>{`${String(modelBackedUniqueQuestionCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>源问题来源</span>
                        <strong>{modelBackedUniqueQuestionSource}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>已批准模型驱动</span>
                        <strong>{`${String(realApprovedModelBackedUniqueQuestionCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>真实候选纳入</span>
                        <strong>
                          {`${String(realCandidateIncludedCount)} 条 / ${String(realCandidateIncludedUniqueQuestionCount)} 问`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>候选过滤</span>
                        <strong>
                          {`非模型驱动 ${String(realCandidateSkippedNonModelBackedCount)} 条 / 重复 ${String(realCandidateSkippedDuplicateCount)} 条`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>派生候选无效记录</span>
                        <strong>
                          {`${String(realInvalidDerivedCandidateCount)} 条 · ${formatDistribution(
                            realInvalidDerivedCandidateReasonDistribution,
                          )}`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>独立可用源池</span>
                        <strong>
                          {`${String(realHoldoutStandaloneReadyUniqueQuestionCount)} 条 / 缺口 ${String(realHoldoutStandaloneReadySourceGap)} 条`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>真实源池采集计划</span>
                        <strong>
                          {`目标 ${String(realHoldoutCollectionPlanTarget)} 条，当前 ${String(
                            realHoldoutCollectionPlanCurrent,
                          )} 条，剩余 ${String(realHoldoutCollectionPlanRemaining)} 条；探测最多新增 ${String(
                            realHoldoutCollectionPlanSmokeUpperBound,
                          )} 条，最好仍缺 ${String(realHoldoutCollectionPlanBestCaseGap)} 条`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>缺失会话导出</span>
                        <strong>{`${String(missingSessionExportDirCount)} 个`}</strong>
                      </div>
                    </>
                  ) : null}
                  {showReleaseCollectionPlan ? (
                    <>
                      <div className={styles.trainingOpsTile}>
                        <span>采集计划</span>
                        <strong>
                          {releaseCollectionPlanRequiresNewSessions ? "需要新增真实查询" : "继续处理队列候选"}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>新增会话缺口</span>
                        <strong>{`至少 ${String(releaseCollectionPlanMinimumNewSessionCount)} 个`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>队列候选</span>
                        <strong>{`${String(releaseCollectionPlanQueuedSessionCandidateCount)} 个`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>模型驱动队列候选</span>
                        <strong>{`${String(releaseCollectionPlanModelBackedQueuedSessionCandidateCount)} 个`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>模型驱动会话缺口</span>
                        <strong>
                          {releaseCollectionPlanRequiresModelBackedSessions
                            ? `至少 ${String(releaseCollectionPlanMinimumNewModelBackedSessionCount)} 个`
                            : `${String(releaseCollectionPlanMinimumNewModelBackedSessionCount)} 个`}
                        </strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>规则队列候选</span>
                        <strong>{`${String(releaseCollectionPlanNonModelBackedQueuedSessionCandidateCount)} 个`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>偏好标签缺口</span>
                        <strong>{`${String(releaseCollectionPlanRemainingPreferenceCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>修订反馈缺口</span>
                        <strong>{`${String(releaseCollectionPlanRemainingRevisionCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>反馈排程</span>
                        <strong>{`${String(releaseCollectionWorkbookPlannedFeedbackRecordCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>偏好标签排程</span>
                        <strong>{`${String(releaseCollectionWorkbookPlannedPreferenceLabelCount)} 条`}</strong>
                      </div>
                      <div className={styles.trainingOpsTile}>
                        <span>修订反馈排程</span>
                        <strong>{`${String(releaseCollectionWorkbookPlannedRevisionLabelCount)} 条`}</strong>
                      </div>
                    </>
                  ) : null}
                </div>

                <Descriptions bordered size="small" column={2}>
                  <Descriptions.Item label="结果复核">
                    {releaseFeedbackReviewClear ? "结果复核已清除" : "结果复核未清除"}
                  </Descriptions.Item>
                  <Descriptions.Item label="训练隔离">
                    {releaseFeedbackQuarantineClear ? "隔离已清除" : "隔离未清除"}
                  </Descriptions.Item>
                  {showReleaseModelBackedPreflight && releaseModelBackedPreflightMessage ? (
                    <Descriptions.Item label="预检原因">{releaseModelBackedPreflightMessage}</Descriptions.Item>
                  ) : null}
                  {showReleaseModelBackedPreflight && releaseModelBackedPreflightHint ? (
                    <Descriptions.Item label="预检修复建议">{releaseModelBackedPreflightHint}</Descriptions.Item>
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
                    <Descriptions.Item label="远程 API 错误码">
                      {releaseModelBackedRemoteApiErrorCode}
                    </Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="反馈数据库刷新">{runtimeFeedbackExportDbRefreshStatus}</Descriptions.Item>
                  {runtimeFeedbackExportDbRefreshMessage ? (
                    <Descriptions.Item label="反馈数据库刷新原因">
                      {runtimeFeedbackExportDbRefreshMessage}
                    </Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="反馈数据源">{runtimeFeedbackExportSystemDatabaseUrl}</Descriptions.Item>
                  <Descriptions.Item label="反馈导出计数">
                    {`反馈 ${String(runtimeFeedbackExportRecordCount)} / 偏好 ${String(
                      runtimeFeedbackExportPreferenceRecordCount,
                    )} / 修订 ${String(runtimeFeedbackExportRevisionRecordCount)}`}
                  </Descriptions.Item>
                  {missingSessionExportDirs.length > 0 ? (
                    <Descriptions.Item label="会话导出目录">{missingSessionExportDirs.join("；")}</Descriptions.Item>
                  ) : null}
                  {releaseCollectionGapBlockers.length > 0 ? (
                    <Descriptions.Item label="采集缺口明细">
                      {releaseCollectionGapBlockers.join("；")}
                    </Descriptions.Item>
                  ) : null}
                  {releaseCollectionGapMessage ? (
                    <Descriptions.Item label="采集缺口说明">{releaseCollectionGapMessage}</Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="发布复核信号">
                    {formatDistribution(releaseWarningDistribution, formatReleaseWarning)}
                  </Descriptions.Item>
                  {releaseTrustedObservabilityStatusRaw !== "missing" ? (
                    <Descriptions.Item label="可信观测状态">{releaseTrustedObservabilityStatus}</Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="可信观测证据类型">
                    {formatDistribution(releaseTrustedObservabilityEvidenceTypeDistribution, formatTrustedEvidenceType)}
                  </Descriptions.Item>
                  <Descriptions.Item label="可信观测缺失">
                    {`${String(releaseTrustedObservabilityMissingRecordCount)} 条`}
                  </Descriptions.Item>
                  <Descriptions.Item label="可信观测缺失证据">
                    {formatDistribution(
                      releaseTrustedObservabilityMissingEvidenceDistribution,
                      formatTrustedEvidenceType,
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="可信观测准入">
                    {releaseTrustedObservabilityCoverageClear ? "证据已补齐" : "证据未补齐"}
                  </Descriptions.Item>
                  <Descriptions.Item label="发布语义证据计数">
                    {formatDistribution(
                      releaseTrustedObservabilitySemanticEvidenceCountDistribution,
                      formatTrustedSemanticEvidence,
                    )}
                  </Descriptions.Item>
                  {showReleaseTrustedObservabilityTraceFailureSamples ? (
                    <Descriptions.Item label="可信观测失败轨迹样本">
                      {renderTraceFailureSamples(
                        releaseTrustedObservabilityTraceFailureRecordCount,
                        releaseTrustedObservabilityTraceFailureSamples,
                        "失败轨迹",
                      )}
                    </Descriptions.Item>
                  ) : null}
                  {releaseTrustedObservabilityMessage ? (
                    <Descriptions.Item label="可信观测说明">{releaseTrustedObservabilityMessage}</Descriptions.Item>
                  ) : null}
                  {showReleaseTrainingPackTrustedObservability ? (
                    <>
                      {releaseTrainingPackTrustedObservabilityStatusRaw !== "missing" ? (
                        <Descriptions.Item label="训练包可信观测状态">
                          {releaseTrainingPackTrustedObservabilityStatus}
                        </Descriptions.Item>
                      ) : null}
                      <Descriptions.Item label="训练包可信准入">
                        {releaseTrainingPackTrustedObservabilityCoverageClear ? "训练包证据已补齐" : "训练包证据未补齐"}
                      </Descriptions.Item>
                      <Descriptions.Item label="训练包缺失证据">
                        {`${String(releaseTrainingPackTrustedObservabilityMissingEvidenceCount)} 条 · ${formatDistribution(
                          releaseTrainingPackTrustedObservabilityMissingEvidenceDistribution,
                          formatTrustedEvidenceType,
                        )}`}
                      </Descriptions.Item>
                      <Descriptions.Item label="训练包证据类型">
                        {formatDistribution(
                          releaseTrainingPackTrustedObservabilityEvidenceTypeDistribution,
                          formatTrustedEvidenceType,
                        )}
                      </Descriptions.Item>
                      <Descriptions.Item label="训练包语义证据计数">
                        {formatDistribution(
                          releaseTrainingPackTrustedObservabilitySemanticEvidenceCountDistribution,
                          formatTrustedSemanticEvidence,
                        )}
                      </Descriptions.Item>
                      <Descriptions.Item label="训练包可信审查动作">
                        {formatDistribution(
                          releaseTrainingPackTrustedObservabilityReviewActionDistribution,
                          formatTrustedReviewAction,
                        )}
                      </Descriptions.Item>
                      {showReleaseTrainingPackTraceFailureSamples ? (
                        <Descriptions.Item label="训练包失败轨迹样本">
                          {renderTraceFailureSamples(
                            releaseTrainingPackTrustedObservabilityTraceFailureRecordCount,
                            releaseTrainingPackTrustedObservabilityTraceFailureSamples,
                            "失败轨迹",
                          )}
                        </Descriptions.Item>
                      ) : null}
                      {releaseTrainingPackTrustedObservabilityMessage ? (
                        <Descriptions.Item label="训练包可信观测说明">
                          {releaseTrainingPackTrustedObservabilityMessage}
                        </Descriptions.Item>
                      ) : null}
                    </>
                  ) : null}
                  {showReleaseSkippedTraceFailureSamples ? (
                    <Descriptions.Item label="隔离失败轨迹样本">
                      {renderTraceFailureSamples(
                        releaseSkippedResultQualityTraceFailureRecordCount,
                        releaseSkippedResultQualityTraceFailureSamples,
                        "隔离样本",
                      )}
                    </Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="发布失败阶段">
                    {formatDistribution(
                      overview.release_scorecard_runtime_feedback_failed_trace_stage_distribution,
                      formatFailureStage,
                    )}
                  </Descriptions.Item>
                </Descriptions>
              </Space>
            </Card>
          ) : null}

          <Card
            title="交付前安全基线"
            className={styles.opsSectionCard}
            extra={
              <Tag
                color={securityBaselineSummary.ready ? "green" : "orange"}
              >{`${String(readNumber(securityBaselineSummary.ready_check_count))} / ${String(readNumber(securityBaselineSummary.check_count))} 通过`}</Tag>
            }
          >
            <List
              dataSource={securityChecks}
              renderItem={(item, index) => {
                const status = readString(item.status, "review");
                return (
                  <List.Item key={`${String(item.key ?? "security-check")}-${index}`}>
                    <div style={{ display: "flex", gap: 10, alignItems: "flex-start", width: "100%" }}>
                      {status === "ready" ? (
                        <CheckCircleFilled style={{ color: "var(--app-success)", marginTop: 4 }} />
                      ) : status === "attention" ? (
                        <ExclamationCircleFilled style={{ color: "var(--app-warning)", marginTop: 4 }} />
                      ) : (
                        <InfoCircleFilled style={{ color: "var(--app-info)", marginTop: 4 }} />
                      )}
                      <div style={{ flex: 1 }}>
                        <Typography.Text strong style={{ display: "block" }}>
                          {readString(item.label, "安全检查")}
                        </Typography.Text>
                        <Typography.Text type="secondary">{readString(item.detail, "")}</Typography.Text>
                      </div>
                    </div>
                  </List.Item>
                );
              }}
            />
          </Card>

          <div className={styles.trainingOpsSection}>
            <Card title="验收检查" className={styles.opsSectionCard}>
              <List
                dataSource={acceptanceChecks}
                renderItem={(item) => (
                  <List.Item>
                    <List.Item.Meta
                      title={
                        <Space wrap>
                          <Typography.Text strong>{readString(item.label)}</Typography.Text>
                          <Tag color={item.ok === true ? "green" : "red"}>{item.ok === true ? "通过" : "未通过"}</Tag>
                          {readNumber(item.duration_seconds) > 0 ? (
                            <Tag>{`${String(readNumber(item.duration_seconds))} s`}</Tag>
                          ) : null}
                        </Space>
                      }
                      description={
                        <Typography.Text type="secondary">
                          {readString(item.summary, "暂无额外摘要")}
                        </Typography.Text>
                      }
                    />
                  </List.Item>
                )}
              />
            </Card>

            <Card title="快照漂移" className={styles.opsSectionCard}>
              {snapshotDrift.length > 0 ? (
                <Space direction="vertical" size={8} style={{ width: "100%" }}>
                  {snapshotDrift.map((item, index) => (
                    <div
                      key={`${String(item.key ?? "drift")}-${index}`}
                      style={{ display: "flex", gap: 10, alignItems: "center" }}
                    >
                      <ExclamationCircleFilled style={{ color: "var(--app-warning)" }} />
                      <Typography.Text>{readString(item.label)}</Typography.Text>
                      <Tag>{`${String(item.project_value ?? "null")} → ${String(item.refresh_value ?? "null")}`}</Tag>
                    </div>
                  ))}
                </Space>
              ) : (
                <Typography.Text type="secondary">暂无漂移</Typography.Text>
              )}
            </Card>
          </div>

          <div className={styles.trainingOpsSection}>
            <Card title="报告快照" className={styles.opsSectionCard}>
              <List
                dataSource={reportSnapshots}
                renderItem={(item) => (
                  <List.Item>
                    <List.Item.Meta
                      title={
                        <Space wrap>
                          <Typography.Text strong>{readString(item.label)}</Typography.Text>
                          <Tag color={item.exists === true ? "green" : "red"}>
                            {item.exists === true ? "已生成" : "缺失"}
                          </Tag>
                        </Space>
                      }
                      description={
                        <Typography.Text type="secondary">
                          {`${formatDeliveryTimestamp(item.updated_at, "未生成")} · ${formatFileSize(item.size_bytes)}`}
                        </Typography.Text>
                      }
                    />
                  </List.Item>
                )}
              />
            </Card>
          </div>
        </div>
      </details>

      <Card title="交接材料" className={styles.opsSectionCard}>
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          {handoffHighlights.length > 0 ? (
            <Space direction="vertical" size={8} style={{ width: "100%" }}>
              {handoffHighlights.map((item, index) => (
                <div
                  key={`${String(item.key ?? "highlight")}-${index}`}
                  style={{ display: "flex", gap: 10, alignItems: "flex-start" }}
                >
                  <CheckCircleFilled style={{ color: "var(--app-success)", marginTop: 4 }} />
                  <div style={{ flex: 1 }}>
                    <Typography.Text strong style={{ display: "block" }}>
                      {readString(item.title, "交付高亮")}
                    </Typography.Text>
                    <Typography.Text type="secondary">{readString(item.detail, "")}</Typography.Text>
                  </div>
                </div>
              ))}
            </Space>
          ) : (
            <Typography.Text type="secondary">当前交接资产已汇总，可按需导出归档。</Typography.Text>
          )}

          <WorkspaceExportActions actions={handoffExportActions} />
        </Space>
      </Card>
    </Space>
  );
}
