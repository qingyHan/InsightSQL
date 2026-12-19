// 前端契约测试：覆盖手写 API DTO 与 OpenAPI 生成 schema 的关键发布字段同步。
import { describe, expect, expectTypeOf, it } from "vitest";

import trainingOpsGovernanceSource from "../features/training-ops/TrainingOpsPanel/TrainingOpsGovernance.tsx?raw";
import trainingOpsOverviewSource from "../features/training-ops/TrainingOpsPanel/TrainingOpsOverview.tsx?raw";
import trainingOpsTrainingLineSource from "../features/training-ops/TrainingOpsPanel/TrainingOpsTrainingLine.tsx?raw";
import apiTypeSource from "./api.ts?raw";
import generatedTypeSource from "./api.gen.ts?raw";
import type {
  AccessControlHandoff,
  AccessControlHandoffEvidenceSummary,
  DeliveryCenterHandoff,
  DeliveryCenterHandoffEvidenceSummary,
  DeliveryCenterOverview,
  FailureAttributionStageDistribution,
  OperationalArchiveManifest,
  OperationalRecommendedCommand,
  RuntimeFeedbackDashboard,
  RuntimeFeedbackDashboardSummary,
  RuntimeFeedbackCollectionWorkbookSummary,
  RuntimeFeedbackHandoff,
  RuntimeFeedbackHandoffEvidenceSummary,
  RuntimeFeedbackTrainingPack,
  SystemRuntimeHandoff,
  SystemRuntimeHandoffEvidenceSummary,
  TaskCenterHandoff,
  TaskCenterHandoffEvidenceSummary,
  TrainingOpsInsightEvidenceCalibrationSummary,
  TrainingOpsLLMDataPolicySummary,
  TrainingOpsModelRouteCalibrationSummary,
  TrainingOpsProjectReadinessSummary,
  TrainingOpsReportEntry,
  TrainingOpsDataGovernanceSummary,
  TrainingOpsGuidance,
  TrainingOpsGuidanceCommand,
  TrainingOpsHoldoutGapSummary,
  TrainingOpsHoldoutReviewSummary,
  TrainingOpsHandoff,
  TrainingOpsHandoffEvidenceSummary,
  TrainingOpsRuntimeFeedbackGapSummary,
  TrainingOpsSummary,
  TrainingOpsTrainingDataSummary,
  TrainingOpsTrainingReadinessSummary,
} from "./api";

const deliveryCenterOverviewFields = [
  { name: "system_verify_ok", handWritten: "system_verify_ok?: boolean;", generated: "system_verify_ok: boolean;" },
  { name: "full_verify_ok", handWritten: "full_verify_ok?: boolean;", generated: "full_verify_ok: boolean;" },
  {
    name: "full_verify_failed_gates",
    handWritten: "full_verify_failed_gates?: string[];",
    generated: "full_verify_failed_gates?: string[];",
  },
  {
    name: "release_scorecard_status",
    handWritten: "release_scorecard_status?: string;",
    generated: "release_scorecard_status: string;",
  },
  {
    name: "release_scorecard_blocker_count",
    handWritten: "release_scorecard_blocker_count?: number;",
    generated: "release_scorecard_blocker_count: number;",
  },
  {
    name: "release_scorecard_review_note_count",
    handWritten: "release_scorecard_review_note_count?: number;",
    generated: "release_scorecard_review_note_count: number;",
  },
  {
    name: "latest_training_execution_evidence_observed",
    handWritten: "latest_training_execution_evidence_observed?: boolean;",
    generated: "latest_training_execution_evidence_observed: boolean;",
  },
  {
    name: "latest_training_execution_state_observed",
    handWritten: "latest_training_execution_state_observed?: boolean;",
    generated: "latest_training_execution_state_observed: boolean;",
  },
  {
    name: "latest_training_execution_confirmed",
    handWritten: "latest_training_execution_confirmed?: boolean;",
    generated: "latest_training_execution_confirmed: boolean;",
  },
  {
    name: "full_verify_release_scorecard_real_approved_model_backed_unique_question_count",
    handWritten:
      "full_verify_release_scorecard_real_approved_model_backed_unique_question_count?: number;",
    generated: "full_verify_release_scorecard_real_approved_model_backed_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_standalone_ready_unique_question_count",
    handWritten: "full_verify_release_scorecard_real_standalone_ready_unique_question_count?: number;",
    generated: "full_verify_release_scorecard_real_standalone_ready_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_target_unique_question_count",
    generated: "full_verify_release_scorecard_real_holdout_target_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_available",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_available: boolean;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready: boolean;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count",
    generated:
      "full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count",
    generated:
      "full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap",
    generated:
      "full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke",
    generated:
      "full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke: boolean;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message?: string;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message: string;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model?: string | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_record_count",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_model_backed_record_count?: number;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count?: number;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count?: number;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count?: number;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count?: number;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint?: string;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: string;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code?: number | null;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code?: number | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
    handWritten:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code?: string | number | null;",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code?: string | number | null;",
  },
  {
    name: "real_approved_model_backed_unique_question_count",
    handWritten: "real_approved_model_backed_unique_question_count?: number;",
    generated: "real_approved_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_target_unique_question_count",
    handWritten: "real_holdout_target_unique_question_count?: number;",
    generated: "real_holdout_target_unique_question_count: number;",
  },
  {
    name: "real_holdout_collection_plan_target_model_backed_unique_question_count",
    generated: "real_holdout_collection_plan_target_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_collection_plan_remaining_model_backed_unique_question_count",
    generated: "real_holdout_collection_plan_remaining_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap",
    generated: "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: number;",
  },
  {
    name: "real_holdout_collection_plan_requires_additional_question_collection_after_smoke",
    generated: "real_holdout_collection_plan_requires_additional_question_collection_after_smoke: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count?: number;",
    generated:
      "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count?: number;",
    generated:
      "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions",
    handWritten: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions?: boolean;",
    generated: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count?: number;",
    generated: "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: number;",
  },
  {
    name: "runtime_feedback_model_backed_record_count",
    handWritten: "runtime_feedback_model_backed_record_count?: number;",
    generated: "runtime_feedback_model_backed_record_count: number;",
  },
  {
    name: "runtime_feedback_target_model_backed_record_count",
    handWritten: "runtime_feedback_target_model_backed_record_count?: number;",
    generated: "runtime_feedback_target_model_backed_record_count: number;",
  },
  {
    name: "runtime_feedback_remaining_model_backed_record_count",
    handWritten: "runtime_feedback_remaining_model_backed_record_count?: number;",
    generated: "runtime_feedback_remaining_model_backed_record_count: number;",
  },
] as const;

const deliveryCenterHandoffEvidenceSummaryFields = [
  { name: "delivery_ready", generated: "delivery_ready: boolean;" },
  { name: "full_verify_ok", generated: "full_verify_ok: boolean;" },
  { name: "full_verify_failed_gates", generated: "full_verify_failed_gates?: string[];" },
  { name: "system_verify_ok", generated: "system_verify_ok: boolean;" },
  { name: "security_baseline_ready", generated: "security_baseline_ready: boolean;" },
  {
    name: "latest_training_execution_evidence_observed",
    generated: "latest_training_execution_evidence_observed: boolean;",
  },
  {
    name: "latest_training_execution_state_observed",
    generated: "latest_training_execution_state_observed: boolean;",
  },
  { name: "latest_training_execution_confirmed", generated: "latest_training_execution_confirmed: boolean;" },
  {
    name: "full_verify_release_scorecard_ready",
    generated: "full_verify_release_scorecard_ready?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_gap_blockers",
    generated: "full_verify_release_scorecard_runtime_feedback_gap_blockers?: string[];",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_gap_blockers",
    generated: "release_scorecard_runtime_feedback_collection_gap_blockers?: string[];",
  },
  {
    name: "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
    generated: "release_scorecard_runtime_feedback_failed_trace_stage_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured?: boolean | null;",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable?: boolean | null;",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_local_model",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_local_model?: string | null;",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready?: boolean | null;",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available?: boolean | null;",
  },
  {
    name: "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
    generated:
      "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions?: boolean | null;",
  },
  {
    name: "real_holdout_source_sufficient",
    generated: "real_holdout_source_sufficient?: boolean | null;",
  },
  { name: "real_holdout_source_gap", generated: "real_holdout_source_gap: number;" },
  {
    name: "real_holdout_collection_plan_target_model_backed_unique_question_count",
    generated: "real_holdout_collection_plan_target_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_collection_plan_remaining_model_backed_unique_question_count",
    generated: "real_holdout_collection_plan_remaining_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap",
    generated: "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: number;",
  },
  {
    name: "real_holdout_collection_plan_requires_additional_question_collection_after_smoke",
    generated: "real_holdout_collection_plan_requires_additional_question_collection_after_smoke: boolean;",
  },
  {
    name: "full_verify_release_scorecard_real_approved_model_backed_unique_question_count",
    generated: "full_verify_release_scorecard_real_approved_model_backed_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_standalone_ready_unique_question_count",
    generated: "full_verify_release_scorecard_real_standalone_ready_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_target_unique_question_count",
    generated: "full_verify_release_scorecard_real_holdout_target_unique_question_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_available",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_available: boolean;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count: number;",
  },
  {
    name: "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready",
    generated: "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready: boolean;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message: string;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model?: string | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_record_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions?: boolean | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count",
    generated:
      "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: number;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: string;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code?: number | null;",
  },
  {
    name: "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
    generated:
      "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code?: string | number | null;",
  },
  {
    name: "real_approved_model_backed_unique_question_count",
    generated: "real_approved_model_backed_unique_question_count: number;",
  },
  {
    name: "real_holdout_target_unique_question_count",
    generated: "real_holdout_target_unique_question_count: number;",
  },
  { name: "missing_session_export_dirs", generated: "missing_session_export_dirs?: string[];" },
] as const;

const forbiddenReleasePreflightRemoteDiagnosticFields = [
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
] as const;

const publicReleasePreflightRemoteStatusFields = [
  "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
  "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
] as const;

const publicReleasePreflightLocalStatusFields = [
  "release_scorecard_runtime_feedback_model_backed_preflight_local_model",
  "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
  "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
  "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
] as const;

const systemRuntimeHandoffEvidenceSummaryFields = [
  { name: "current_stage", generated: "current_stage: string;" },
  { name: "datasource_count", generated: "datasource_count: number;" },
  { name: "active_datasource_count", generated: "active_datasource_count: number;" },
  { name: "session_count", generated: "session_count: number;" },
  { name: "completed_session_count", generated: "completed_session_count: number;" },
  { name: "open_alert_count", generated: "open_alert_count: number;" },
  { name: "backend_mode", generated: "backend_mode: string;" },
  { name: "local_llm_reachable", generated: "local_llm_reachable: boolean;" },
  { name: "event_broker_active_backend", generated: "event_broker_active_backend: string;" },
  {
    name: "event_broker_supports_multi_instance",
    generated: "event_broker_supports_multi_instance: boolean;",
  },
  { name: "scheduler_active_backend", generated: "scheduler_active_backend: string;" },
  { name: "scheduler_owner_id", generated: "scheduler_owner_id?: string | null;" },
  { name: "scheduler_lock_skip_count", generated: "scheduler_lock_skip_count: number;" },
  { name: "completion_sla_rate_pct", generated: "completion_sla_rate_pct?: number | null;" },
  { name: "repair_recovery_rate_pct", generated: "repair_recovery_rate_pct?: number | null;" },
  { name: "runtime_repair_recovery_rate_pct", generated: "runtime_repair_recovery_rate_pct?: number | null;" },
  { name: "repair_category_counts", generated: "repair_category_counts?: {" },
  {
    name: "approval_review_required_session_count",
    generated: "approval_review_required_session_count: number;",
  },
  { name: "clarify_stale_session_count", generated: "clarify_stale_session_count: number;" },
] as const;

const accessControlHandoffEvidenceSummaryFields = [
  { name: "datasource_count", generated: "datasource_count: number;" },
  { name: "active_datasource_count", generated: "active_datasource_count: number;" },
  { name: "semantic_ready_count", generated: "semantic_ready_count: number;" },
  { name: "datasource_without_semantic_count", generated: "datasource_without_semantic_count: number;" },
  {
    name: "datasource_without_role_policy_count",
    generated: "datasource_without_role_policy_count: number;",
  },
  {
    name: "datasource_without_sensitive_policy_count",
    generated: "datasource_without_sensitive_policy_count: number;",
  },
  { name: "invalid_policy_count", generated: "invalid_policy_count: number;" },
  { name: "access_audit_log_count", generated: "access_audit_log_count: number;" },
  { name: "last_access_audit_at", generated: "last_access_audit_at?: string | null;" },
  { name: "llm_policy_audited_event_count", generated: "llm_policy_audited_event_count: number;" },
  { name: "llm_policy_violation_count", generated: "llm_policy_violation_count: number;" },
  { name: "llm_policy_last_checked_at", generated: "llm_policy_last_checked_at?: string | null;" },
  { name: "security_baseline_ready", generated: "security_baseline_ready: boolean;" },
  { name: "current_actor_role", generated: "current_actor_role: string;" },
  {
    name: "current_actor_scoped_datasource_count",
    generated: "current_actor_scoped_datasource_count: number;",
  },
  { name: "role_matrix_role_count", generated: "role_matrix_role_count: number;" },
] as const;

const taskCenterHandoffEvidenceSummaryFields = [
  { name: "visible_task_count", generated: "visible_task_count: number;" },
  { name: "queue_count", generated: "queue_count: number;" },
  { name: "pending_count", generated: "pending_count: number;" },
  { name: "running_count", generated: "running_count: number;" },
  { name: "failed_count", generated: "failed_count: number;" },
  { name: "query_execution_count", generated: "query_execution_count: number;" },
  { name: "monitor_rule_run_count", generated: "monitor_rule_run_count: number;" },
  { name: "avg_completion_ms", generated: "avg_completion_ms?: number | null;" },
  { name: "last_task_created_at", generated: "last_task_created_at?: string | null;" },
  { name: "last_failed_task_id", generated: "last_failed_task_id?: string | null;" },
  { name: "failed_without_error_detail_count", generated: "failed_without_error_detail_count: number;" },
  { name: "current_actor_role", generated: "current_actor_role: string;" },
  { name: "current_actor_visible_task_count", generated: "current_actor_visible_task_count: number;" },
  { name: "recent_task_count", generated: "recent_task_count: number;" },
] as const;

const trainingOpsSummaryMetricFields = [
  { name: "system_verify_ok", handWritten: "system_verify_ok?: boolean;", generated: "system_verify_ok: boolean;" },
  {
    name: "release_scorecard_status",
    handWritten: "release_scorecard_status?: string;",
    generated: "release_scorecard_status: string;",
  },
  {
    name: "release_scorecard_blocker_count",
    handWritten: "release_scorecard_blocker_count?: number;",
    generated: "release_scorecard_blocker_count: number;",
  },
  {
    name: "release_scorecard_review_note_count",
    handWritten: "release_scorecard_review_note_count?: number;",
    generated: "release_scorecard_review_note_count: number;",
  },
  {
    name: "latest_training_execution_evidence_observed",
    handWritten: "latest_training_execution_evidence_observed?: boolean;",
    generated: "latest_training_execution_evidence_observed: boolean;",
  },
  {
    name: "latest_training_execution_state_observed",
    handWritten: "latest_training_execution_state_observed?: boolean;",
    generated: "latest_training_execution_state_observed: boolean;",
  },
  {
    name: "latest_training_execution_confirmed",
    handWritten: "latest_training_execution_confirmed?: boolean;",
    generated: "latest_training_execution_confirmed: boolean;",
  },
  {
    name: "real_approved_model_backed_unique_question_count",
    handWritten: "real_approved_model_backed_unique_question_count?: number;",
    generated: "real_approved_model_backed_unique_question_count: number;",
  },
  {
    name: "combined_record_count",
    handWritten: "combined_record_count?: number;",
    generated: "combined_record_count: number;",
  },
  { name: "train_count", handWritten: "train_count?: number;", generated: "train_count: number;" },
  { name: "valid_count", handWritten: "valid_count?: number;", generated: "valid_count: number;" },
  { name: "test_count", handWritten: "test_count?: number;", generated: "test_count: number;" },
  {
    name: "runtime_feedback_instruction_mix_count",
    handWritten: "runtime_feedback_instruction_mix_count?: number;",
    generated: "runtime_feedback_instruction_mix_count: number;",
  },
  {
    name: "runtime_feedback_chat_mix_count",
    handWritten: "runtime_feedback_chat_mix_count?: number;",
    generated: "runtime_feedback_chat_mix_count: number;",
  },
  {
    name: "runtime_feedback_supervised_mix_count",
    handWritten: "runtime_feedback_supervised_mix_count?: number;",
    generated: "runtime_feedback_supervised_mix_count: number;",
  },
  {
    name: "adapter_exact_match_rate",
    handWritten: "adapter_exact_match_rate?: number;",
    generated: "adapter_exact_match_rate: number;",
  },
  {
    name: "adapter_fallback_case_count",
    handWritten: "adapter_fallback_case_count?: number;",
    generated: "adapter_fallback_case_count: number;",
  },
  {
    name: "missing_required_modules",
    handWritten: "missing_required_modules?: string[];",
    generated: "missing_required_modules?: string[];",
  },
  {
    name: "latest_training_run_label",
    handWritten: "latest_training_run_label?: string | null;",
    generated: "latest_training_run_label?: string | null;",
  },
  {
    name: "latest_training_global_step",
    handWritten: "latest_training_global_step?: number;",
    generated: "latest_training_global_step: number;",
  },
  {
    name: "runtime_feedback_training_pack_ready_for_tuning",
    handWritten: "runtime_feedback_training_pack_ready_for_tuning?: boolean;",
    generated: "runtime_feedback_training_pack_ready_for_tuning: boolean;",
  },
  {
    name: "runtime_feedback_provider_mix_ready",
    handWritten: "runtime_feedback_provider_mix_ready?: boolean;",
    generated: "runtime_feedback_provider_mix_ready: boolean;",
  },
  {
    name: "runtime_feedback_ready_for_operational_tuning",
    handWritten: "runtime_feedback_ready_for_operational_tuning?: boolean;",
    generated: "runtime_feedback_ready_for_operational_tuning: boolean;",
  },
  {
    name: "runtime_feedback_ready_for_tuning",
    handWritten: "runtime_feedback_ready_for_tuning?: boolean;",
    generated: "runtime_feedback_ready_for_tuning: boolean;",
  },
  {
    name: "runtime_feedback_ready_for_revision_tuning",
    handWritten: "runtime_feedback_ready_for_revision_tuning?: boolean;",
    generated: "runtime_feedback_ready_for_revision_tuning: boolean;",
  },
  {
    name: "runtime_feedback_ready_for_supervised_mix_tuning",
    handWritten: "runtime_feedback_ready_for_supervised_mix_tuning?: boolean;",
    generated: "runtime_feedback_ready_for_supervised_mix_tuning: boolean;",
  },
] as const;

const trainingOpsRuntimeFeedbackMetricFields = [
  {
    name: "runtime_feedback_record_count",
    handWritten: "runtime_feedback_record_count?: number;",
    generated: "runtime_feedback_record_count: number;",
  },
  {
    name: "runtime_feedback_helpful_rate",
    handWritten: "runtime_feedback_helpful_rate?: number;",
    generated: "runtime_feedback_helpful_rate: number;",
  },
  {
    name: "runtime_feedback_result_quality_feedback_record_count",
    handWritten: "runtime_feedback_result_quality_feedback_record_count?: number;",
    generated: "runtime_feedback_result_quality_feedback_record_count: number;",
  },
  {
    name: "runtime_feedback_result_quality_needs_review_record_count",
    handWritten: "runtime_feedback_result_quality_needs_review_record_count?: number;",
    generated: "runtime_feedback_result_quality_needs_review_record_count: number;",
  },
  {
    name: "runtime_feedback_result_quality_review_action_record_count",
    handWritten: "runtime_feedback_result_quality_review_action_record_count?: number;",
    generated: "runtime_feedback_result_quality_review_action_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_observed_record_count",
    handWritten: "runtime_feedback_trusted_observability_observed_record_count?: number;",
    generated: "runtime_feedback_trusted_observability_observed_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_record_count",
    handWritten: "runtime_feedback_trusted_observability_missing_record_count?: number;",
    generated: "runtime_feedback_trusted_observability_missing_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_observed_rate",
    handWritten: "runtime_feedback_trusted_observability_observed_rate?: number;",
    generated: "runtime_feedback_trusted_observability_observed_rate: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_coverage_clear",
    handWritten: "runtime_feedback_trusted_observability_coverage_clear?: boolean;",
    generated: "runtime_feedback_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "runtime_feedback_trusted_observability_evidence_type_distribution",
    handWritten: "runtime_feedback_trusted_observability_evidence_type_distribution?: Record<string, number>;",
    generated: "runtime_feedback_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_evidence_distribution",
    handWritten: "runtime_feedback_trusted_observability_missing_evidence_distribution?: Record<string, number>;",
    generated: "runtime_feedback_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
    handWritten:
      "runtime_feedback_trusted_observability_semantic_evidence_count_distribution?: Record<string, number>;",
    generated: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
    handWritten:
      "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution?: Record<string, number>;",
    generated: "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
    handWritten:
      "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution?: Record<string, number>;",
    generated: "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_coverage_clear",
    handWritten: "runtime_feedback_training_pack_trusted_observability_coverage_clear?: boolean;",
    generated: "runtime_feedback_training_pack_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
    handWritten:
      "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution?: Record<string, number>;",
    generated: "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
    handWritten:
      "runtime_feedback_training_pack_trusted_observability_review_action_distribution?: Record<string, number>;",
    generated: "runtime_feedback_training_pack_trusted_observability_review_action_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
    handWritten: "runtime_feedback_training_pack_trusted_observability_trace_failure_samples?: string[];",
    generated: "runtime_feedback_training_pack_trusted_observability_trace_failure_samples?: string[];",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
    handWritten: "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count?: number;",
    generated: "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_needs_review_count",
    handWritten: "runtime_feedback_skipped_result_quality_needs_review_count?: number;",
    generated: "runtime_feedback_skipped_result_quality_needs_review_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_code_distribution",
    handWritten: "runtime_feedback_skipped_result_quality_warning_code_distribution?: Record<string, number>;",
    generated: "runtime_feedback_skipped_result_quality_warning_code_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_label_distribution",
    handWritten: "runtime_feedback_skipped_result_quality_warning_label_distribution?: Record<string, number>;",
    generated: "runtime_feedback_skipped_result_quality_warning_label_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_samples",
    handWritten: "runtime_feedback_skipped_result_quality_trace_failure_samples?: string[];",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_samples?: string[];",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_record_count",
    handWritten: "runtime_feedback_skipped_result_quality_trace_failure_record_count?: number;",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_record_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count?: number;",
    generated:
      "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count?: number;",
    generated:
      "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions",
    handWritten: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions?: boolean;",
    generated: "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count",
    handWritten:
      "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count?: number;",
    generated: "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: number;",
  },
  {
    name: "runtime_feedback_model_backed_record_count",
    handWritten: "runtime_feedback_model_backed_record_count?: number;",
    generated: "runtime_feedback_model_backed_record_count: number;",
  },
  {
    name: "runtime_feedback_target_model_backed_record_count",
    handWritten: "runtime_feedback_target_model_backed_record_count?: number;",
    generated: "runtime_feedback_target_model_backed_record_count: number;",
  },
  {
    name: "runtime_feedback_remaining_model_backed_record_count",
    handWritten: "runtime_feedback_remaining_model_backed_record_count?: number;",
    generated: "runtime_feedback_remaining_model_backed_record_count: number;",
  },
] as const;

const trainingOpsTrainingDataSummaryFields = [
  { name: "synthetic_record_count", generated: "synthetic_record_count: number;" },
  { name: "session_record_count", generated: "session_record_count: number;" },
  { name: "runtime_feedback_record_count", generated: "runtime_feedback_record_count: number;" },
  {
    name: "runtime_feedback_model_backed_record_count",
    generated: "runtime_feedback_model_backed_record_count: number;",
  },
  {
    name: "runtime_feedback_model_backed_provider_count",
    generated: "runtime_feedback_model_backed_provider_count: number;",
  },
  { name: "demo_enterprise_record_count", generated: "demo_enterprise_record_count: number;" },
  { name: "combined_record_count", generated: "combined_record_count: number;" },
  { name: "distillation_candidate_count", generated: "distillation_candidate_count: number;" },
  { name: "distilled_record_count", generated: "distilled_record_count: number;" },
  { name: "runtime_feedback_preference_count", generated: "runtime_feedback_preference_count: number;" },
  { name: "runtime_feedback_revision_count", generated: "runtime_feedback_revision_count: number;" },
  { name: "runtime_feedback_instruction_mix_count", generated: "runtime_feedback_instruction_mix_count: number;" },
  { name: "runtime_feedback_chat_mix_count", generated: "runtime_feedback_chat_mix_count: number;" },
  { name: "runtime_feedback_supervised_mix_count", generated: "runtime_feedback_supervised_mix_count: number;" },
  { name: "error_repair_record_count", generated: "error_repair_record_count: number;" },
  {
    name: "demo_enterprise_error_repair_record_count",
    generated: "demo_enterprise_error_repair_record_count: number;",
  },
  { name: "real_holdout_candidate_count", generated: "real_holdout_candidate_count: number;" },
  { name: "real_holdout_reviewed_count", generated: "real_holdout_reviewed_count: number;" },
  { name: "real_holdout_approved_count", generated: "real_holdout_approved_count: number;" },
  {
    name: "demo_enterprise_holdout_candidate_count",
    generated: "demo_enterprise_holdout_candidate_count: number;",
  },
  {
    name: "demo_enterprise_holdout_reviewed_count",
    generated: "demo_enterprise_holdout_reviewed_count: number;",
  },
  {
    name: "demo_enterprise_holdout_approved_count",
    generated: "demo_enterprise_holdout_approved_count: number;",
  },
  { name: "has_session_provider_trace", generated: "has_session_provider_trace: boolean;" },
  { name: "session_fallback_count", generated: "session_fallback_count: number;" },
  { name: "total_named_assets", generated: "total_named_assets: number;" },
] as const;

const trainingOpsTrainingReadinessSummaryFields = [
  { name: "ready_for_training", generated: "ready_for_training: boolean;" },
  { name: "bundle_kind", generated: "bundle_kind: string;" },
  { name: "variant", generated: "variant: string;" },
  { name: "train_count", generated: "train_count: number;" },
  { name: "valid_count", generated: "valid_count: number;" },
  { name: "test_count", generated: "test_count: number;" },
  { name: "missing_required_modules", generated: "missing_required_modules?: string[];" },
  { name: "gpu_ok", generated: "gpu_ok: boolean;" },
  { name: "adapter_exact_match_rate", generated: "adapter_exact_match_rate: number;" },
  { name: "adapter_fallback_case_count", generated: "adapter_fallback_case_count: number;" },
  {
    name: "training_execution_report_available",
    generated: "training_execution_report_available: boolean;",
  },
  { name: "latest_training_execution_confirmed", generated: "latest_training_execution_confirmed: boolean;" },
  { name: "latest_training_run_label", generated: "latest_training_run_label?: string | null;" },
  { name: "latest_training_global_step", generated: "latest_training_global_step: number;" },
  {
    name: "latest_training_adapter_artifacts_ready",
    generated: "latest_training_adapter_artifacts_ready: boolean;",
  },
  { name: "runtime_feedback_record_count", generated: "runtime_feedback_record_count: number;" },
  { name: "runtime_feedback_preference_count", generated: "runtime_feedback_preference_count: number;" },
  { name: "runtime_feedback_revision_count", generated: "runtime_feedback_revision_count: number;" },
  { name: "runtime_feedback_supervised_mix_count", generated: "runtime_feedback_supervised_mix_count: number;" },
  { name: "runtime_feedback_instruction_mix_count", generated: "runtime_feedback_instruction_mix_count: number;" },
  { name: "runtime_feedback_chat_mix_count", generated: "runtime_feedback_chat_mix_count: number;" },
  {
    name: "runtime_feedback_preference_skipped_result_quality_needs_review_count",
    generated: "runtime_feedback_preference_skipped_result_quality_needs_review_count: number;",
  },
  {
    name: "runtime_feedback_revision_skipped_result_quality_needs_review_count",
    generated: "runtime_feedback_revision_skipped_result_quality_needs_review_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_needs_review_count",
    generated: "runtime_feedback_skipped_result_quality_needs_review_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_code_distribution",
    generated: "runtime_feedback_skipped_result_quality_warning_code_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_label_distribution",
    generated: "runtime_feedback_skipped_result_quality_warning_label_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
    generated: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_record_count",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_record_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_samples",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_samples?: string[];",
  },
  {
    name: "runtime_feedback_trusted_observability_evidence_type_distribution",
    generated: "runtime_feedback_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_evidence_distribution",
    generated: "runtime_feedback_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_review_action_distribution",
    generated: "runtime_feedback_trusted_observability_review_action_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
    generated: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_trace_failure_record_count",
    generated: "runtime_feedback_trusted_observability_trace_failure_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_trace_failure_samples",
    generated: "runtime_feedback_trusted_observability_trace_failure_samples?: string[];",
  },
  {
    name: "runtime_feedback_trusted_observability_coverage_clear",
    generated: "runtime_feedback_trusted_observability_coverage_clear: boolean;",
  },
  { name: "runtime_feedback_ready_for_tuning", generated: "runtime_feedback_ready_for_tuning: boolean;" },
  {
    name: "runtime_feedback_ready_for_revision_tuning",
    generated: "runtime_feedback_ready_for_revision_tuning: boolean;",
  },
  {
    name: "runtime_feedback_ready_for_supervised_mix_tuning",
    generated: "runtime_feedback_ready_for_supervised_mix_tuning: boolean;",
  },
] as const;

const trainingOpsProjectReadinessSummaryFields = [
  { name: "system_verify_ok", generated: "system_verify_ok: boolean;" },
  { name: "training_ready", generated: "training_ready: boolean;" },
  { name: "training_missing_required_modules", generated: "training_missing_required_modules?: string[];" },
  { name: "combined_train_count", generated: "combined_train_count: number;" },
  { name: "adapter_exact_match_rate", generated: "adapter_exact_match_rate: number;" },
  { name: "adapter_fallback_case_count", generated: "adapter_fallback_case_count: number;" },
  { name: "latest_training_execution_confirmed", generated: "latest_training_execution_confirmed: boolean;" },
  { name: "latest_training_run_label", generated: "latest_training_run_label?: string | null;" },
  { name: "latest_training_global_step", generated: "latest_training_global_step: number;" },
  {
    name: "latest_training_adapter_artifacts_ready",
    generated: "latest_training_adapter_artifacts_ready: boolean;",
  },
  { name: "runtime_feedback_record_count", generated: "runtime_feedback_record_count: number;" },
  { name: "runtime_feedback_gap_blocker_count", generated: "runtime_feedback_gap_blocker_count: number;" },
  { name: "runtime_feedback_gap_blockers", generated: "runtime_feedback_gap_blockers?: string[];" },
  {
    name: "runtime_feedback_collection_plan_queued_session_candidate_count",
    generated: "runtime_feedback_collection_plan_queued_session_candidate_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
    generated: "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
    generated: "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_requires_new_sessions",
    generated: "runtime_feedback_collection_plan_requires_new_sessions: boolean;",
  },
  {
    name: "runtime_feedback_collection_plan_minimum_new_session_count",
    generated: "runtime_feedback_collection_plan_minimum_new_session_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_requires_model_backed_sessions",
    generated: "runtime_feedback_collection_plan_requires_model_backed_sessions: boolean;",
  },
  {
    name: "runtime_feedback_collection_plan_minimum_new_model_backed_session_count",
    generated: "runtime_feedback_collection_plan_minimum_new_model_backed_session_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_remaining_record_count",
    generated: "runtime_feedback_collection_plan_remaining_record_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_remaining_preference_count",
    generated: "runtime_feedback_collection_plan_remaining_preference_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_remaining_revision_count",
    generated: "runtime_feedback_collection_plan_remaining_revision_count: number;",
  },
  {
    name: "runtime_feedback_collection_plan_needs_preference_labels",
    generated: "runtime_feedback_collection_plan_needs_preference_labels: boolean;",
  },
  {
    name: "runtime_feedback_collection_plan_needs_revision_labels",
    generated: "runtime_feedback_collection_plan_needs_revision_labels: boolean;",
  },
  {
    name: "runtime_feedback_trusted_observability_observed_record_count",
    generated: "runtime_feedback_trusted_observability_observed_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_record_count",
    generated: "runtime_feedback_trusted_observability_missing_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_observed_rate",
    generated: "runtime_feedback_trusted_observability_observed_rate: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_coverage_clear",
    generated: "runtime_feedback_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "runtime_feedback_trusted_observability_evidence_type_distribution",
    generated: "runtime_feedback_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_evidence_distribution",
    generated: "runtime_feedback_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
    generated: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_trace_failure_record_count",
    generated: "runtime_feedback_trusted_observability_trace_failure_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_trace_failure_samples",
    generated: "runtime_feedback_trusted_observability_trace_failure_samples?: string[];",
  },
  {
    name: "runtime_feedback_result_quality_review_clear",
    generated: "runtime_feedback_result_quality_review_clear: boolean;",
  },
  {
    name: "runtime_feedback_result_quality_quarantine_clear",
    generated: "runtime_feedback_result_quality_quarantine_clear: boolean;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_label_distribution",
    generated: "runtime_feedback_skipped_result_quality_warning_label_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
    generated: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: {",
  },
  {
    name: "runtime_feedback_ready_for_operational_tuning",
    generated: "runtime_feedback_ready_for_operational_tuning: boolean;",
  },
  { name: "runtime_feedback_ready_for_tuning", generated: "runtime_feedback_ready_for_tuning: boolean;" },
  {
    name: "real_holdout_target_unique_question_count",
    generated: "real_holdout_target_unique_question_count: number;",
  },
  { name: "real_holdout_pending_count", generated: "real_holdout_pending_count: number;" },
  {
    name: "real_holdout_current_review_pool_available",
    generated: "real_holdout_current_review_pool_available: boolean;",
  },
  {
    name: "real_holdout_current_review_pool_evaluation_ready",
    generated: "real_holdout_current_review_pool_evaluation_ready: boolean;",
  },
  {
    name: "real_holdout_orphaned_review_archive_clear",
    generated: "real_holdout_orphaned_review_archive_clear: boolean;",
  },
  { name: "demo_holdout_pending_count", generated: "demo_holdout_pending_count: number;" },
  { name: "contract_count", generated: "contract_count: number;" },
  { name: "combined_record_count", generated: "combined_record_count: number;" },
  { name: "mapping_raw_coverage_rate", generated: "mapping_raw_coverage_rate: number;" },
  { name: "mapping_analytics_coverage_rate", generated: "mapping_analytics_coverage_rate: number;" },
] as const;

const trainingOpsRuntimeFeedbackGapSummaryFields = [
  { name: "session_count", generated: "session_count: number;" },
  { name: "feedback_record_count", generated: "feedback_record_count: number;" },
  { name: "feedback_linked_session_count", generated: "feedback_linked_session_count: number;" },
  { name: "feedback_coverage_rate", generated: "feedback_coverage_rate: number;" },
  { name: "uncovered_session_count", generated: "uncovered_session_count: number;" },
  { name: "unique_question_count", generated: "unique_question_count: number;" },
  { name: "model_backed_session_count", generated: "model_backed_session_count: number;" },
  { name: "model_backed_unique_question_count", generated: "model_backed_unique_question_count: number;" },
  { name: "model_backed_feedback_session_count", generated: "model_backed_feedback_session_count: number;" },
  {
    name: "model_backed_feedback_coverage_rate",
    generated: "model_backed_feedback_coverage_rate: number;",
  },
  { name: "model_backed_uncovered_session_count", generated: "model_backed_uncovered_session_count: number;" },
  { name: "preference_record_count", generated: "preference_record_count: number;" },
  { name: "revision_record_count", generated: "revision_record_count: number;" },
  { name: "target_record_count", generated: "target_record_count: number;" },
  { name: "target_preference_count", generated: "target_preference_count: number;" },
  { name: "target_revision_count", generated: "target_revision_count: number;" },
  { name: "remaining_record_count", generated: "remaining_record_count: number;" },
  { name: "remaining_preference_count", generated: "remaining_preference_count: number;" },
  { name: "remaining_revision_count", generated: "remaining_revision_count: number;" },
  { name: "result_quality_feedback_record_count", generated: "result_quality_feedback_record_count: number;" },
  {
    name: "result_quality_needs_review_record_count",
    generated: "result_quality_needs_review_record_count: number;",
  },
  {
    name: "result_quality_warning_code_distribution",
    generated: "result_quality_warning_code_distribution?: {",
  },
  {
    name: "result_quality_warning_label_distribution",
    generated: "result_quality_warning_label_distribution?: {",
  },
  {
    name: "result_quality_failed_trace_stage_distribution",
    generated: "result_quality_failed_trace_stage_distribution?: {",
  },
  { name: "result_quality_review_clear", generated: "result_quality_review_clear: boolean;" },
  {
    name: "trusted_observability_observed_record_count",
    generated: "trusted_observability_observed_record_count: number;",
  },
  {
    name: "trusted_observability_missing_record_count",
    generated: "trusted_observability_missing_record_count: number;",
  },
  { name: "trusted_observability_observed_rate", generated: "trusted_observability_observed_rate: number;" },
  { name: "trusted_observability_coverage_clear", generated: "trusted_observability_coverage_clear: boolean;" },
  {
    name: "trusted_observability_evidence_type_distribution",
    generated: "trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "trusted_observability_missing_evidence_distribution",
    generated: "trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "trusted_observability_semantic_evidence_record_count",
    generated: "trusted_observability_semantic_evidence_record_count: number;",
  },
  {
    name: "trusted_observability_semantic_evidence_count_distribution",
    generated: "trusted_observability_semantic_evidence_count_distribution?: {",
  },
  { name: "ready_for_operational_tuning", generated: "ready_for_operational_tuning: boolean;" },
] as const;

const trainingOpsOverviewAndObservabilityMetricFields = [
  {
    name: "ready_for_training",
    handWritten: "ready_for_training?: boolean;",
    generated: "ready_for_training: boolean;",
  },
  {
    name: "real_holdout_pending_count",
    handWritten: "real_holdout_pending_count?: number;",
    generated: "real_holdout_pending_count: number;",
  },
  {
    name: "demo_holdout_pending_count",
    handWritten: "demo_holdout_pending_count?: number;",
    generated: "demo_holdout_pending_count: number;",
  },
  {
    name: "real_holdout_invalid_approved_count",
    handWritten: "real_holdout_invalid_approved_count?: number;",
    generated: "real_holdout_invalid_approved_count: number;",
  },
  {
    name: "demo_holdout_invalid_approved_count",
    handWritten: "demo_holdout_invalid_approved_count?: number;",
    generated: "demo_holdout_invalid_approved_count: number;",
  },
  {
    name: "contract_count",
    handWritten: "contract_count?: number;",
    generated: "contract_count: number;",
  },
  {
    name: "release_scorecard_trace_event_coverage_status",
    handWritten: "release_scorecard_trace_event_coverage_status?: string;",
    generated: "release_scorecard_trace_event_coverage_status: string;",
  },
  {
    name: "release_scorecard_trace_event_coverage_observed",
    handWritten: "release_scorecard_trace_event_coverage_observed?: number | null;",
    generated: "release_scorecard_trace_event_coverage_observed?: number | null;",
  },
  {
    name: "release_scorecard_safety_decision_coverage_status",
    handWritten: "release_scorecard_safety_decision_coverage_status?: string;",
    generated: "release_scorecard_safety_decision_coverage_status: string;",
  },
  {
    name: "release_scorecard_safety_decision_coverage_observed",
    handWritten: "release_scorecard_safety_decision_coverage_observed?: number | null;",
    generated: "release_scorecard_safety_decision_coverage_observed?: number | null;",
  },
  {
    name: "release_scorecard_safety_block_explanation_coverage_status",
    handWritten: "release_scorecard_safety_block_explanation_coverage_status?: string;",
    generated: "release_scorecard_safety_block_explanation_coverage_status: string;",
  },
  {
    name: "release_scorecard_safety_block_explanation_coverage_observed",
    handWritten: "release_scorecard_safety_block_explanation_coverage_observed?: number | null;",
    generated: "release_scorecard_safety_block_explanation_coverage_observed?: number | null;",
  },
  {
    name: "release_scorecard_repair_attempt_contract_coverage_status",
    handWritten: "release_scorecard_repair_attempt_contract_coverage_status?: string;",
    generated: "release_scorecard_repair_attempt_contract_coverage_status: string;",
  },
  {
    name: "release_scorecard_repair_attempt_contract_coverage_observed",
    handWritten: "release_scorecard_repair_attempt_contract_coverage_observed?: number | null;",
    generated: "release_scorecard_repair_attempt_contract_coverage_observed?: number | null;",
  },
  {
    name: "release_scorecard_trusted_observability_review_count",
    handWritten: "release_scorecard_trusted_observability_review_count?: number;",
    generated: "release_scorecard_trusted_observability_review_count: number;",
  },
] as const;

const trainingOpsDataGovernanceSummaryFields = [
  { name: "contract_count", generated: "contract_count: number;" },
  { name: "synthetic_record_count", generated: "synthetic_record_count: number;" },
  { name: "session_record_count", generated: "session_record_count: number;" },
  { name: "runtime_feedback_record_count", generated: "runtime_feedback_record_count: number;" },
  { name: "demo_enterprise_record_count", generated: "demo_enterprise_record_count: number;" },
  { name: "combined_record_count", generated: "combined_record_count: number;" },
  { name: "real_holdout_candidate_count", generated: "real_holdout_candidate_count: number;" },
  { name: "real_holdout_reviewed_count", generated: "real_holdout_reviewed_count: number;" },
  { name: "real_holdout_approved_count", generated: "real_holdout_approved_count: number;" },
  {
    name: "real_holdout_invalid_approved_count",
    generated: "real_holdout_invalid_approved_count: number;",
  },
  { name: "demo_holdout_candidate_count", generated: "demo_holdout_candidate_count: number;" },
  { name: "demo_holdout_reviewed_count", generated: "demo_holdout_reviewed_count: number;" },
  { name: "demo_holdout_approved_count", generated: "demo_holdout_approved_count: number;" },
  {
    name: "demo_holdout_invalid_approved_count",
    generated: "demo_holdout_invalid_approved_count: number;",
  },
  { name: "mapping_raw_coverage_rate", generated: "mapping_raw_coverage_rate: number;" },
  { name: "mapping_analytics_coverage_rate", generated: "mapping_analytics_coverage_rate: number;" },
] as const;

const trainingOpsHoldoutReviewSummaryFields = [
  { name: "real_candidate_count", generated: "real_candidate_count: number;" },
  { name: "real_pending_count", generated: "real_pending_count: number;" },
  { name: "real_invalid_approved_count", generated: "real_invalid_approved_count: number;" },
  { name: "real_evaluation_ready", generated: "real_evaluation_ready: boolean;" },
  { name: "real_current_review_pool_candidate_count", generated: "real_current_review_pool_candidate_count: number;" },
  { name: "real_current_review_pool_pending_count", generated: "real_current_review_pool_pending_count: number;" },
  {
    name: "real_current_review_pool_invalid_approved_count",
    generated: "real_current_review_pool_invalid_approved_count: number;",
  },
  {
    name: "real_current_review_pool_evaluation_ready",
    generated: "real_current_review_pool_evaluation_ready: boolean;",
  },
  { name: "real_cleanup_queue_count", generated: "real_cleanup_queue_count: number;" },
  { name: "real_cleanup_queue_unique_question_count", generated: "real_cleanup_queue_unique_question_count: number;" },
  { name: "real_cleanup_queue_pending_count", generated: "real_cleanup_queue_pending_count: number;" },
  { name: "real_cleanup_queue_resolved_count", generated: "real_cleanup_queue_resolved_count: number;" },
  { name: "real_cleanup_queue_excluded_count", generated: "real_cleanup_queue_excluded_count: number;" },
  { name: "real_cleanup_suggested_resolved_count", generated: "real_cleanup_suggested_resolved_count: number;" },
  { name: "real_cleanup_suggested_excluded_count", generated: "real_cleanup_suggested_excluded_count: number;" },
  { name: "real_cleanup_manual_review_count", generated: "real_cleanup_manual_review_count: number;" },
  { name: "real_sync_conflict_overlap_count", generated: "real_sync_conflict_overlap_count: number;" },
  { name: "real_sync_orphaned_review_count", generated: "real_sync_orphaned_review_count: number;" },
  { name: "real_sync_new_candidate_count", generated: "real_sync_new_candidate_count: number;" },
  { name: "real_rebased_candidate_count", generated: "real_rebased_candidate_count: number;" },
  { name: "real_rebased_excluded_candidate_count", generated: "real_rebased_excluded_candidate_count: number;" },
  { name: "real_rebased_orphaned_review_count", generated: "real_rebased_orphaned_review_count: number;" },
  { name: "real_unarchived_orphaned_review_count", generated: "real_unarchived_orphaned_review_count: number;" },
  { name: "real_orphaned_review_archive_clear", generated: "real_orphaned_review_archive_clear: boolean;" },
  { name: "real_placeholder_input_count", generated: "real_placeholder_input_count: number;" },
  {
    name: "real_placeholder_resolution_pending_count",
    generated: "real_placeholder_resolution_pending_count: number;",
  },
  { name: "demo_candidate_count", generated: "demo_candidate_count: number;" },
  { name: "demo_pending_count", generated: "demo_pending_count: number;" },
  { name: "demo_invalid_approved_count", generated: "demo_invalid_approved_count: number;" },
  { name: "demo_evaluation_ready", generated: "demo_evaluation_ready: boolean;" },
] as const;

const trainingOpsHoldoutGapSummaryFields = [
  { name: "session_export_count", generated: "session_export_count: number;" },
  { name: "session_unique_question_count", generated: "session_unique_question_count: number;" },
  { name: "provider_count", generated: "provider_count: number;" },
  { name: "model_backed_unique_question_count", generated: "model_backed_unique_question_count: number;" },
  { name: "real_target_count", generated: "real_target_count: number;" },
  { name: "real_approved_count", generated: "real_approved_count: number;" },
  { name: "real_approved_unique_question_count", generated: "real_approved_unique_question_count: number;" },
  {
    name: "real_approved_model_backed_unique_question_count",
    generated: "real_approved_model_backed_unique_question_count: number;",
  },
  { name: "real_approved_duplicate_question_count", generated: "real_approved_duplicate_question_count: number;" },
  { name: "real_remaining_to_target", generated: "real_remaining_to_target: number;" },
  { name: "real_source_sufficient", generated: "real_source_sufficient: boolean;" },
  { name: "real_source_gap", generated: "real_source_gap: number;" },
  { name: "real_blocked", generated: "real_blocked: boolean;" },
  { name: "real_placeholder_count", generated: "real_placeholder_count: number;" },
  { name: "real_pending_resolution_count", generated: "real_pending_resolution_count: number;" },
  { name: "real_context_bound_candidate_count", generated: "real_context_bound_candidate_count: number;" },
  { name: "real_context_bound_unique_question_count", generated: "real_context_bound_unique_question_count: number;" },
  {
    name: "real_standalone_ready_unique_question_count",
    generated: "real_standalone_ready_unique_question_count: number;",
  },
  { name: "real_standalone_ready_source_gap", generated: "real_standalone_ready_source_gap: number;" },
  { name: "real_derived_candidate_count", generated: "real_derived_candidate_count: number;" },
  { name: "real_derived_unique_question_count", generated: "real_derived_unique_question_count: number;" },
  {
    name: "real_derived_model_backed_unique_question_count",
    generated: "real_derived_model_backed_unique_question_count: number;",
  },
  { name: "real_candidate_included_count", generated: "real_candidate_included_count: number;" },
  {
    name: "real_candidate_included_unique_question_count",
    generated: "real_candidate_included_unique_question_count: number;",
  },
  {
    name: "real_candidate_skipped_non_model_backed_count",
    generated: "real_candidate_skipped_non_model_backed_count: number;",
  },
  { name: "real_candidate_skipped_duplicate_count", generated: "real_candidate_skipped_duplicate_count: number;" },
  { name: "real_excluded_context_candidate_count", generated: "real_excluded_context_candidate_count: number;" },
  { name: "real_pending_context_cleanup_count", generated: "real_pending_context_cleanup_count: number;" },
  { name: "missing_session_export_dir_count", generated: "missing_session_export_dir_count: number;" },
  { name: "missing_session_export_dirs", generated: "missing_session_export_dirs?: string[];" },
  { name: "demo_target_count", generated: "demo_target_count: number;" },
  { name: "demo_approved_count", generated: "demo_approved_count: number;" },
  { name: "demo_approved_unique_question_count", generated: "demo_approved_unique_question_count: number;" },
  { name: "demo_approved_duplicate_question_count", generated: "demo_approved_duplicate_question_count: number;" },
  { name: "demo_remaining_to_target", generated: "demo_remaining_to_target: number;" },
  { name: "demo_source_sufficient", generated: "demo_source_sufficient: boolean;" },
  { name: "demo_source_gap", generated: "demo_source_gap: number;" },
  { name: "demo_blocked", generated: "demo_blocked: boolean;" },
  { name: "demo_placeholder_count", generated: "demo_placeholder_count: number;" },
] as const;

const trainingOpsGuidanceFields = [
  { name: "readiness_score", generated: "readiness_score: number;" },
  { name: "severity", generated: "severity: string;" },
  { name: "blocker_count", generated: "blocker_count: number;" },
  { name: "blockers", generated: "blockers?: string[];" },
  { name: "next_steps", generated: "next_steps?: string[];" },
  {
    name: "recommended_commands",
    generated: 'recommended_commands?: components["schemas"]["TrainingOpsGuidanceCommandRead"][];',
  },
] as const;

const trainingOpsGuidanceCommandFields = [
  { name: "label", generated: "label: string;" },
  { name: "command", generated: "command: string;" },
  { name: "reason", generated: "reason: string;" },
] as const;

const operationalRecommendedCommandFields = [
  { name: "label", generated: "label: string;" },
  { name: "command", generated: "command: string;" },
  { name: "reason", generated: "reason: string;" },
] as const;

const operationalArchiveManifestFields = [
  { name: "title", generated: "title: string;" },
  { name: "intro", generated: "intro: string;" },
  { name: "current_stage", generated: "current_stage: string;" },
  { name: "exported_at", generated: "exported_at: string;" },
  { name: "headline", generated: "headline: string;" },
  { name: "recommended_open_order", generated: "recommended_open_order?: string[];" },
  {
    name: "recommended_commands",
    generated: 'recommended_commands?: components["schemas"]["OperationalRecommendedCommandRead"][];',
  },
] as const;

const trainingOpsReportEntryFields = [
  { name: "key", generated: "key: string;" },
  { name: "label", generated: "label: string;" },
  { name: "kind", generated: "kind: string;" },
  { name: "path", generated: "path: string;" },
  { name: "exists", generated: "exists: boolean;" },
  { name: "updated_at", generated: "updated_at?: string | null;" },
  { name: "generated_at", generated: "generated_at?: string | null;" },
  { name: "source_revision", generated: "source_revision?: string | null;" },
  { name: "filename", generated: "filename: string;" },
  { name: "size_bytes", generated: "size_bytes: number;" },
  { name: "download_path", generated: "download_path?: string | null;" },
  { name: "markdown_download_path", generated: "markdown_download_path?: string | null;" },
  { name: "markdown_filename", generated: "markdown_filename?: string | null;" },
] as const;

const trainingOpsInsightEvidenceCalibrationSummaryFields = [
  { name: "case_count", generated: "case_count: number;" },
  { name: "passed_case_count", generated: "passed_case_count: number;" },
  { name: "pass_rate", generated: "pass_rate: number;" },
  { name: "total_item_count", generated: "total_item_count: number;" },
  { name: "supported_item_count", generated: "supported_item_count: number;" },
  { name: "overall_supported_rate", generated: "overall_supported_rate: number;" },
  { name: "downgraded_item_count", generated: "downgraded_item_count: number;" },
] as const;

const trainingOpsModelRouteCalibrationSummaryFields = [
  { name: "backend", generated: "backend: string;" },
  { name: "case_count", generated: "case_count: number;" },
  { name: "api_case_count", generated: "api_case_count: number;" },
  { name: "local_case_count", generated: "local_case_count: number;" },
  { name: "fallback_case_count", generated: "fallback_case_count: number;" },
  { name: "local_llm_route_score_max", generated: "local_llm_route_score_max: number;" },
  { name: "hybrid_strong_model_threshold", generated: "hybrid_strong_model_threshold: number;" },
  { name: "local_hybrid_strong_model_threshold", generated: "local_hybrid_strong_model_threshold: number;" },
] as const;

const trainingOpsLLMDataPolicySummaryFields = [
  { name: "audited_event_count", generated: "audited_event_count: number;" },
  { name: "compliant_event_count", generated: "compliant_event_count: number;" },
  { name: "violation_count", generated: "violation_count: number;" },
  { name: "warn_event_count", generated: "warn_event_count: number;" },
  { name: "block_event_count", generated: "block_event_count: number;" },
  { name: "policy_hit_event_count", generated: "policy_hit_event_count: number;" },
  { name: "last_checked_at", generated: "last_checked_at?: string | null;" },
  { name: "last_violation_at", generated: "last_violation_at?: string | null;" },
] as const;

const trainingOpsHandoffEvidenceSummaryFields = [
  { name: "readiness_score", generated: "readiness_score: number;" },
  { name: "blocker_count", generated: "blocker_count: number;" },
  { name: "combined_record_count", generated: "combined_record_count: number;" },
  { name: "runtime_feedback_record_count", generated: "runtime_feedback_record_count: number;" },
  {
    name: "runtime_feedback_result_quality_quarantine_clear",
    generated: "runtime_feedback_result_quality_quarantine_clear: boolean;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_needs_review_count",
    generated: "runtime_feedback_skipped_result_quality_needs_review_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_code_distribution",
    generated: "runtime_feedback_skipped_result_quality_warning_code_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_warning_label_distribution",
    generated: "runtime_feedback_skipped_result_quality_warning_label_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
    generated: "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_evidence_type_distribution",
    generated: "runtime_feedback_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_evidence_distribution",
    generated: "runtime_feedback_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_trusted_observability_missing_record_count",
    generated: "runtime_feedback_trusted_observability_missing_record_count: number;",
  },
  {
    name: "runtime_feedback_trusted_observability_coverage_clear",
    generated: "runtime_feedback_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
    generated: "runtime_feedback_trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
    generated: "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
    generated: "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_coverage_clear",
    generated: "runtime_feedback_training_pack_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
    generated: "runtime_feedback_training_pack_trusted_observability_review_action_distribution?: {",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_record_count",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_record_count: number;",
  },
  {
    name: "runtime_feedback_skipped_result_quality_trace_failure_samples",
    generated: "runtime_feedback_skipped_result_quality_trace_failure_samples?: string[];",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_gap_status",
    generated: "release_scorecard_runtime_feedback_collection_gap_status: string;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_gap_blocker_count",
    generated: "release_scorecard_runtime_feedback_collection_gap_blocker_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_gap_blockers",
    generated: "release_scorecard_runtime_feedback_collection_gap_blockers?: string[];",
  },
  {
    name: "release_scorecard_runtime_feedback_collection_gap_clear",
    generated: "release_scorecard_runtime_feedback_collection_gap_clear: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_status",
    generated: "release_scorecard_runtime_feedback_result_quality_status: string;",
  },
  {
    name: "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
    generated: "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
    generated: "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
    generated: "release_scorecard_runtime_feedback_trusted_observability_missing_record_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
    generated: "release_scorecard_runtime_feedback_trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_feedback_count",
    generated: "release_scorecard_runtime_feedback_result_quality_feedback_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_needs_review_count",
    generated: "release_scorecard_runtime_feedback_result_quality_needs_review_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_review_action_count",
    generated: "release_scorecard_runtime_feedback_result_quality_review_action_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_review_clear",
    generated: "release_scorecard_runtime_feedback_result_quality_review_clear: boolean;",
  },
  {
    name: "release_scorecard_runtime_feedback_quarantined_needs_review_count",
    generated: "release_scorecard_runtime_feedback_quarantined_needs_review_count: number;",
  },
  {
    name: "release_scorecard_runtime_feedback_warning_code_distribution",
    generated: "release_scorecard_runtime_feedback_warning_code_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_warning_label_distribution",
    generated: "release_scorecard_runtime_feedback_warning_label_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
    generated: "release_scorecard_runtime_feedback_failed_trace_stage_distribution?: {",
  },
  {
    name: "release_scorecard_runtime_feedback_result_quality_quarantine_clear",
    generated: "release_scorecard_runtime_feedback_result_quality_quarantine_clear: boolean;",
  },
  { name: "adapter_exact_match_rate", generated: "adapter_exact_match_rate: number;" },
  { name: "adapter_fallback_case_count", generated: "adapter_fallback_case_count: number;" },
  { name: "latest_training_execution_confirmed", generated: "latest_training_execution_confirmed: boolean;" },
  { name: "latest_training_global_step", generated: "latest_training_global_step: number;" },
  { name: "real_holdout_pending_count", generated: "real_holdout_pending_count: number;" },
  { name: "real_holdout_cleanup_queue_count", generated: "real_holdout_cleanup_queue_count: number;" },
  { name: "real_holdout_sync_conflict_overlap_count", generated: "real_holdout_sync_conflict_overlap_count: number;" },
  { name: "insight_evidence_calibration_case_count", generated: "insight_evidence_calibration_case_count: number;" },
  { name: "insight_evidence_calibration_pass_rate", generated: "insight_evidence_calibration_pass_rate: number;" },
  {
    name: "insight_evidence_calibration_downgraded_item_count",
    generated: "insight_evidence_calibration_downgraded_item_count: number;",
  },
  { name: "llm_policy_audited_event_count", generated: "llm_policy_audited_event_count: number;" },
  { name: "llm_policy_violation_count", generated: "llm_policy_violation_count: number;" },
  { name: "llm_policy_warn_event_count", generated: "llm_policy_warn_event_count: number;" },
  { name: "llm_policy_block_event_count", generated: "llm_policy_block_event_count: number;" },
  { name: "llm_policy_hit_event_count", generated: "llm_policy_hit_event_count: number;" },
  { name: "model_route_calibration_case_count", generated: "model_route_calibration_case_count: number;" },
  { name: "model_route_fallback_case_count", generated: "model_route_fallback_case_count: number;" },
] as const;

const runtimeFeedbackTrainingPackSummaryFields = [
  {
    name: "feedback_record_count",
    handWritten: "feedback_record_count?: number;",
    generated: "feedback_record_count: number;",
  },
  {
    name: "preference_record_count",
    handWritten: "preference_record_count?: number;",
    generated: "preference_record_count: number;",
  },
  {
    name: "revision_record_count",
    handWritten: "revision_record_count?: number;",
    generated: "revision_record_count: number;",
  },
  {
    name: "supervised_mix_record_count",
    handWritten: "supervised_mix_record_count?: number;",
    generated: "supervised_mix_record_count: number;",
  },
  {
    name: "instruction_mix_record_count",
    handWritten: "instruction_mix_record_count?: number;",
    generated: "instruction_mix_record_count: number;",
  },
  {
    name: "chat_mix_record_count",
    handWritten: "chat_mix_record_count?: number;",
    generated: "chat_mix_record_count: number;",
  },
  {
    name: "visualization_override_record_count",
    handWritten: "visualization_override_record_count?: number;",
    generated: "visualization_override_record_count: number;",
  },
  {
    name: "accepted_count",
    handWritten: "accepted_count?: number;",
    generated: "accepted_count: number;",
  },
  {
    name: "needs_revision_count",
    handWritten: "needs_revision_count?: number;",
    generated: "needs_revision_count: number;",
  },
  {
    name: "helpful_rate",
    handWritten: "helpful_rate?: number;",
    generated: "helpful_rate: number;",
  },
  {
    name: "ready_for_preference_tuning",
    handWritten: "ready_for_preference_tuning?: boolean;",
    generated: "ready_for_preference_tuning: boolean;",
  },
  {
    name: "ready_for_revision_tuning",
    handWritten: "ready_for_revision_tuning?: boolean;",
    generated: "ready_for_revision_tuning: boolean;",
  },
  {
    name: "ready_for_supervised_mix_tuning",
    handWritten: "ready_for_supervised_mix_tuning?: boolean;",
    generated: "ready_for_supervised_mix_tuning: boolean;",
  },
  {
    name: "unmet_conditions",
    handWritten: "unmet_conditions?: string[];",
    generated: "unmet_conditions?: string[];",
  },
] as const;

const runtimeFeedbackDashboardSummaryFields = [
  { name: "record_count", handWritten: "record_count?: number;", generated: "record_count: number;" },
  { name: "helpful_rate", handWritten: "helpful_rate?: number;", generated: "helpful_rate: number;" },
  { name: "accepted_rate", handWritten: "accepted_rate?: number;", generated: "accepted_rate: number;" },
  {
    name: "preference_record_count",
    handWritten: "preference_record_count?: number;",
    generated: "preference_record_count: number;",
  },
  {
    name: "revision_record_count",
    handWritten: "revision_record_count?: number;",
    generated: "revision_record_count: number;",
  },
  {
    name: "visualization_override_record_count",
    handWritten: "visualization_override_record_count?: number;",
    generated: "visualization_override_record_count: number;",
  },
  {
    name: "result_quality_feedback_record_count",
    handWritten: "result_quality_feedback_record_count?: number;",
    generated: "result_quality_feedback_record_count: number;",
  },
  {
    name: "result_quality_needs_review_record_count",
    handWritten: "result_quality_needs_review_record_count?: number;",
    generated: "result_quality_needs_review_record_count: number;",
  },
  {
    name: "result_quality_review_action_record_count",
    handWritten: "result_quality_review_action_record_count?: number;",
    generated: "result_quality_review_action_record_count: number;",
  },
  {
    name: "result_quality_review_clear",
    handWritten: "result_quality_review_clear?: boolean;",
    generated: "result_quality_review_clear: boolean;",
  },
  {
    name: "trusted_observability_observed_record_count",
    handWritten: "trusted_observability_observed_record_count?: number;",
    generated: "trusted_observability_observed_record_count: number;",
  },
  {
    name: "trusted_observability_observed_rate",
    handWritten: "trusted_observability_observed_rate?: number;",
    generated: "trusted_observability_observed_rate: number;",
  },
  {
    name: "trusted_observability_missing_record_count",
    handWritten: "trusted_observability_missing_record_count?: number;",
    generated: "trusted_observability_missing_record_count: number;",
  },
  {
    name: "trusted_observability_coverage_clear",
    handWritten: "trusted_observability_coverage_clear?: boolean;",
    generated: "trusted_observability_coverage_clear: boolean;",
  },
  {
    name: "trusted_observability_trace_failure_record_count",
    handWritten: "trusted_observability_trace_failure_record_count?: number;",
    generated: "trusted_observability_trace_failure_record_count: number;",
  },
  {
    name: "model_backed_feedback_record_count",
    handWritten: "model_backed_feedback_record_count?: number;",
    generated: "model_backed_feedback_record_count: number;",
  },
  {
    name: "feedback_consumed_record_count",
    handWritten: "feedback_consumed_record_count?: number;",
    generated: "feedback_consumed_record_count: number;",
  },
  {
    name: "remaining_record_count",
    handWritten: "remaining_record_count?: number;",
    generated: "remaining_record_count: number;",
  },
  {
    name: "remaining_preference_count",
    handWritten: "remaining_preference_count?: number;",
    generated: "remaining_preference_count: number;",
  },
  {
    name: "remaining_revision_count",
    handWritten: "remaining_revision_count?: number;",
    generated: "remaining_revision_count: number;",
  },
  {
    name: "provider_mix_ready",
    handWritten: "provider_mix_ready?: boolean;",
    generated: "provider_mix_ready: boolean;",
  },
  {
    name: "ready_for_operational_tuning",
    handWritten: "ready_for_operational_tuning?: boolean;",
    generated: "ready_for_operational_tuning: boolean;",
  },
] as const;

const runtimeFeedbackHandoffEvidenceSummaryFields = [
  { name: "record_count", generated: "record_count: number;" },
  { name: "helpful_rate", generated: "helpful_rate: number;" },
  { name: "accepted_rate", generated: "accepted_rate: number;" },
  { name: "preference_record_count", generated: "preference_record_count: number;" },
  { name: "revision_record_count", generated: "revision_record_count: number;" },
  { name: "supervised_mix_record_count", generated: "supervised_mix_record_count: number;" },
  {
    name: "trusted_observability_observed_record_count",
    generated: "trusted_observability_observed_record_count: number;",
  },
  { name: "trusted_observability_observed_rate", generated: "trusted_observability_observed_rate: number;" },
  {
    name: "trusted_observability_missing_record_count",
    generated: "trusted_observability_missing_record_count: number;",
  },
  { name: "trusted_observability_coverage_clear", generated: "trusted_observability_coverage_clear: boolean;" },
  {
    name: "trusted_observability_semantic_evidence_record_count",
    generated: "trusted_observability_semantic_evidence_record_count: number;",
  },
  {
    name: "trusted_observability_evidence_type_distribution",
    generated: "trusted_observability_evidence_type_distribution?: {",
  },
  {
    name: "trusted_observability_missing_evidence_distribution",
    generated: "trusted_observability_missing_evidence_distribution?: {",
  },
  {
    name: "trusted_observability_review_action_distribution",
    generated: "trusted_observability_review_action_distribution?: {",
  },
  {
    name: "trusted_observability_semantic_evidence_count_distribution",
    generated: "trusted_observability_semantic_evidence_count_distribution?: {",
  },
  {
    name: "trusted_observability_trace_failure_record_count",
    generated: "trusted_observability_trace_failure_record_count: number;",
  },
  {
    name: "trusted_observability_trace_failure_samples",
    generated: "trusted_observability_trace_failure_samples?: string[];",
  },
  {
    name: "result_quality_feedback_record_count",
    generated: "result_quality_feedback_record_count: number;",
  },
  {
    name: "result_quality_needs_review_record_count",
    generated: "result_quality_needs_review_record_count: number;",
  },
  {
    name: "result_quality_review_action_record_count",
    generated: "result_quality_review_action_record_count: number;",
  },
  { name: "result_quality_review_clear", generated: "result_quality_review_clear: boolean;" },
  {
    name: "result_quality_warning_code_distribution",
    generated: "result_quality_warning_code_distribution?: {",
  },
  {
    name: "result_quality_warning_label_distribution",
    generated: "result_quality_warning_label_distribution?: {",
  },
  {
    name: "result_quality_review_action_distribution",
    generated: "result_quality_review_action_distribution?: {",
  },
  { name: "failed_trace_stage_distribution", generated: "failed_trace_stage_distribution?: {" },
] as const;

const runtimeFeedbackCollectionWorkbookFields = [
  { name: "candidate_count", handWritten: "candidate_count?: number;", generated: "candidate_count: number;" },
  {
    name: "high_priority_count",
    handWritten: "high_priority_count?: number;",
    generated: "high_priority_count: number;",
  },
  {
    name: "model_backed_candidate_count",
    handWritten: "model_backed_candidate_count?: number;",
    generated: "model_backed_candidate_count: number;",
  },
  { name: "pending_count", handWritten: "pending_count?: number;", generated: "pending_count: number;" },
  { name: "completed_count", handWritten: "completed_count?: number;", generated: "completed_count: number;" },
  {
    name: "planned_feedback_record_count",
    handWritten: "planned_feedback_record_count?: number;",
    generated: "planned_feedback_record_count: number;",
  },
  {
    name: "planned_preference_label_count",
    handWritten: "planned_preference_label_count?: number;",
    generated: "planned_preference_label_count: number;",
  },
  {
    name: "planned_revision_label_count",
    handWritten: "planned_revision_label_count?: number;",
    generated: "planned_revision_label_count: number;",
  },
  {
    name: "new_session_task_count",
    handWritten: "new_session_task_count?: number;",
    generated: "new_session_task_count: number;",
  },
  {
    name: "model_backed_new_session_task_count",
    handWritten: "model_backed_new_session_task_count?: number;",
    generated: "model_backed_new_session_task_count: number;",
  },
  {
    name: "output_csv_path",
    handWritten: "output_csv_path?: string | null;",
    generated: "output_csv_path?: string | null;",
  },
  {
    name: "source_queue_path",
    handWritten: "source_queue_path?: string | null;",
    generated: "source_queue_path?: string | null;",
  },
  {
    name: "collection_plan",
    handWritten: "collection_plan?: RuntimeFeedbackCollectionPlan;",
    generated: 'collection_plan?: components["schemas"]["RuntimeFeedbackCollectionPlanRead"];',
  },
] as const;

const runtimeFeedbackCollectionPlanFields = [
  {
    name: "target_record_count",
    handWritten: "target_record_count?: number;",
    generated: "target_record_count: number;",
  },
  {
    name: "current_record_count",
    handWritten: "current_record_count?: number;",
    generated: "current_record_count: number;",
  },
  {
    name: "remaining_record_count",
    handWritten: "remaining_record_count?: number;",
    generated: "remaining_record_count: number;",
  },
  {
    name: "target_preference_count",
    handWritten: "target_preference_count?: number;",
    generated: "target_preference_count: number;",
  },
  {
    name: "current_preference_count",
    handWritten: "current_preference_count?: number;",
    generated: "current_preference_count: number;",
  },
  {
    name: "remaining_preference_count",
    handWritten: "remaining_preference_count?: number;",
    generated: "remaining_preference_count: number;",
  },
  {
    name: "target_revision_count",
    handWritten: "target_revision_count?: number;",
    generated: "target_revision_count: number;",
  },
  {
    name: "current_revision_count",
    handWritten: "current_revision_count?: number;",
    generated: "current_revision_count: number;",
  },
  {
    name: "remaining_revision_count",
    handWritten: "remaining_revision_count?: number;",
    generated: "remaining_revision_count: number;",
  },
  {
    name: "target_model_backed_record_count",
    handWritten: "target_model_backed_record_count?: number;",
    generated: "target_model_backed_record_count: number;",
  },
  {
    name: "current_model_backed_record_count",
    handWritten: "current_model_backed_record_count?: number;",
    generated: "current_model_backed_record_count: number;",
  },
  {
    name: "remaining_model_backed_record_count",
    handWritten: "remaining_model_backed_record_count?: number;",
    generated: "remaining_model_backed_record_count: number;",
  },
  {
    name: "requires_new_sessions",
    handWritten: "requires_new_sessions?: boolean;",
    generated: "requires_new_sessions: boolean;",
  },
  {
    name: "minimum_new_session_count",
    handWritten: "minimum_new_session_count?: number;",
    generated: "minimum_new_session_count: number;",
  },
  {
    name: "requires_model_backed_sessions",
    handWritten: "requires_model_backed_sessions?: boolean;",
    generated: "requires_model_backed_sessions: boolean;",
  },
  {
    name: "minimum_new_model_backed_session_count",
    handWritten: "minimum_new_model_backed_session_count?: number;",
    generated: "minimum_new_model_backed_session_count: number;",
  },
  {
    name: "queued_session_candidate_count",
    handWritten: "queued_session_candidate_count?: number;",
    generated: "queued_session_candidate_count: number;",
  },
  {
    name: "model_backed_queued_session_candidate_count",
    handWritten: "model_backed_queued_session_candidate_count?: number;",
    generated: "model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "non_model_backed_queued_session_candidate_count",
    handWritten: "non_model_backed_queued_session_candidate_count?: number;",
    generated: "non_model_backed_queued_session_candidate_count: number;",
  },
  {
    name: "needs_preference_labels",
    handWritten: "needs_preference_labels?: boolean;",
    generated: "needs_preference_labels: boolean;",
  },
  {
    name: "needs_revision_labels",
    handWritten: "needs_revision_labels?: boolean;",
    generated: "needs_revision_labels: boolean;",
  },
] as const;

const trainingOpsSummaryFieldFallbacks = new Set(["blockers"]);

function sourceBlockAfter(source: string, marker: string): string {
  const markerIndex = source.indexOf(marker);
  if (markerIndex < 0) {
    throw new Error(`Missing source marker: ${marker}`);
  }

  const openingBraceIndex = source.indexOf("{", markerIndex);
  if (openingBraceIndex < 0) {
    throw new Error(`Missing opening brace after source marker: ${marker}`);
  }

  let depth = 0;
  for (let index = openingBraceIndex; index < source.length; index += 1) {
    const character = source[index];
    if (character === "{") {
      depth += 1;
    }
    if (character === "}") {
      depth -= 1;
      if (depth === 0) {
        return source.slice(openingBraceIndex, index + 1);
      }
    }
  }

  throw new Error(`Missing closing brace after source marker: ${marker}`);
}

function sourceFieldNames(block: string): string[] {
  return Array.from(block.matchAll(/^\s*([A-Za-z_][A-Za-z0-9_]*)(?:\?|):/gm)).map((match) => match[1]);
}

function trainingOpsUiSummaryFieldNames(): string[] {
  return Array.from(
    new Set(
      [trainingOpsGovernanceSource, trainingOpsOverviewSource, trainingOpsTrainingLineSource].flatMap((source) =>
        Array.from(source.matchAll(/summary\.([A-Za-z_][A-Za-z0-9_]*)/g)).map((match) => match[1]),
      ),
    ),
  ).sort();
}

function apiTypeDerivesFromGeneratedSchema(typeName: string, schemaName: string): boolean {
  const typeDeclaration = `export type ${typeName}`;
  const schemaReference = `components["schemas"]["${schemaName}"]`;
  return apiTypeSource.includes(typeDeclaration) && apiTypeSource.includes(schemaReference);
}

function missingGeneratedOperationalFields(typeName: string, schemaName: string): string[] {
  if (apiTypeDerivesFromGeneratedSchema(typeName, schemaName)) {
    return [];
  }

  const generatedFields = sourceFieldNames(sourceBlockAfter(generatedTypeSource, `${schemaName}: {`)).filter(
    (field) =>
      field.includes("runtime_feedback") ||
      field === "release_scorecard_status" ||
      field === "release_scorecard_blocker_count" ||
      field === "release_scorecard_review_note_count",
  );
  const handWrittenFields = new Set(sourceFieldNames(sourceBlockAfter(apiTypeSource, `export interface ${typeName}`)));

  return generatedFields.filter((field) => !handWrittenFields.has(field)).sort();
}

function missingGeneratedTopLevelFields(typeName: string, schemaName: string): string[] {
  if (apiTypeDerivesFromGeneratedSchema(typeName, schemaName)) {
    return [];
  }

  const generatedFields = sourceFieldNames(sourceBlockAfter(generatedTypeSource, `${schemaName}: {`));
  const handWrittenFields = new Set(sourceFieldNames(sourceBlockAfter(apiTypeSource, `export interface ${typeName}`)));

  return generatedFields.filter((field) => !handWrittenFields.has(field)).sort();
}

function expectApiTypeFieldsAligned(
  typeName: string,
  schemaName: string,
  fields: ReadonlyArray<{ name?: string; handWritten?: string; generated: string }>,
): void {
  const generatedBlock = sourceBlockAfter(generatedTypeSource, `${schemaName}: {`);

  if (apiTypeDerivesFromGeneratedSchema(typeName, schemaName)) {
    for (const field of fields) {
      expect(generatedBlock).toContain(field.generated);
    }
    return;
  }

  const handWrittenBlock = sourceBlockAfter(apiTypeSource, `export interface ${typeName} {`);
  for (const field of fields) {
    if (field.handWritten === undefined) {
      throw new Error(`${typeName}.${field.name ?? field.generated} missing hand-written contract`);
    }
    expect(handWrittenBlock).toContain(field.handWritten);
    expect(generatedBlock).toContain(field.generated);
  }
}

describe("frontend API hand-written type contracts", () => {
  it("keeps operational archive manifest exports aligned with generated schemas", () => {
    expect(apiTypeDerivesFromGeneratedSchema("OperationalArchiveManifest", "OperationalArchiveManifestRead")).toBe(
      true,
    );
    expect(apiTypeDerivesFromGeneratedSchema("OperationalRecommendedCommand", "OperationalRecommendedCommandRead")).toBe(
      true,
    );
    expectApiTypeFieldsAligned(
      "OperationalArchiveManifest",
      "OperationalArchiveManifestRead",
      operationalArchiveManifestFields,
    );
    expectApiTypeFieldsAligned(
      "OperationalRecommendedCommand",
      "OperationalRecommendedCommandRead",
      operationalRecommendedCommandFields,
    );
    expect(generatedTypeSource).toContain(
      '"application/json": components["schemas"]["OperationalArchiveManifestRead"];',
    );
    expectTypeOf<OperationalArchiveManifest["recommended_commands"]>().toEqualTypeOf<
      OperationalRecommendedCommand[] | undefined
    >();
  });

  it("keeps delivery center release scorecard summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("DeliveryCenterOverview", "DeliveryCenterOverviewRead", deliveryCenterOverviewFields);
    expect(apiTypeDerivesFromGeneratedSchema("DeliveryCenterOverview", "DeliveryCenterOverviewRead")).toBe(true);
    expectTypeOf<DeliveryCenterOverview["system_verify_ok"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<DeliveryCenterOverview["full_verify_ok"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<DeliveryCenterOverview["full_verify_failed_gates"]>().toEqualTypeOf<string[] | undefined>();
    expectTypeOf<DeliveryCenterOverview["delivery_ready"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<DeliveryCenterOverview["acceptance_check_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["acceptance_passed_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["report_snapshot_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["documentation_asset_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["security_baseline_ready"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<DeliveryCenterOverview["latest_training_execution_state_observed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<DeliveryCenterOverview["latest_training_execution_evidence_observed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<DeliveryCenterOverview["security_baseline_check_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["release_scorecard_status"]>().toEqualTypeOf<string | undefined>();
    expectTypeOf<DeliveryCenterOverview["release_scorecard_blocker_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["release_scorecard_review_note_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<DeliveryCenterOverview["latest_training_execution_evidence_observed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<DeliveryCenterOverview["latest_training_execution_confirmed"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<DeliveryCenterOverview["current_source_revision"]>().toEqualTypeOf<string | null | undefined>();
    expectTypeOf<DeliveryCenterOverview["latest_full_verify_generated_at"]>().toEqualTypeOf<
      string | null | undefined
    >();
  });

  it("keeps delivery center handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("DeliveryCenterHandoff", "DeliveryCenterHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: DeliveryCenterHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["DeliveryCenterHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "DeliveryCenterHandoffEvidenceSummary",
        "DeliveryCenterHandoffEvidenceSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "DeliveryCenterHandoffEvidenceSummary",
      "DeliveryCenterHandoffEvidenceSummaryRead",
      deliveryCenterHandoffEvidenceSummaryFields,
    );
    expectTypeOf<DeliveryCenterHandoff["evidence_summary"]>().toEqualTypeOf<DeliveryCenterHandoffEvidenceSummary>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_failed_trace_stage_distribution"]
    >().toEqualTypeOf<FailureAttributionStageDistribution | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"]
    >().toEqualTypeOf<string | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_model"]
    >().toEqualTypeOf<string | null | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterHandoff["evidence_summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"]
    >().toEqualTypeOf<boolean | null | undefined>();
  });

  it("keeps release preflight remote diagnostics out of public generated schemas", () => {
    for (const field of forbiddenReleasePreflightRemoteDiagnosticFields) {
      expect(generatedTypeSource).not.toContain(field);
      expect(apiTypeSource).not.toContain(field);
    }
    for (const field of publicReleasePreflightRemoteStatusFields) {
      expect(generatedTypeSource).toContain(field);
    }
    for (const field of publicReleasePreflightLocalStatusFields) {
      expect(generatedTypeSource).toContain(field);
    }
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"]
    >().toEqualTypeOf<string | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_local_model"]
    >().toEqualTypeOf<string | null | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      DeliveryCenterOverview["release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"]
    >().toEqualTypeOf<string | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_model"]
    >().toEqualTypeOf<string | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"]
    >().toEqualTypeOf<boolean | null | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"]
    >().toEqualTypeOf<boolean | null | undefined>();
  });

  it("keeps system runtime handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("SystemRuntimeHandoff", "SystemRuntimeHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: SystemRuntimeHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["SystemRuntimeHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "SystemRuntimeHandoffEvidenceSummary",
        "SystemRuntimeHandoffEvidenceSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "SystemRuntimeHandoffEvidenceSummary",
      "SystemRuntimeHandoffEvidenceSummaryRead",
      systemRuntimeHandoffEvidenceSummaryFields,
    );
    expectTypeOf<SystemRuntimeHandoff["evidence_summary"]>().toEqualTypeOf<SystemRuntimeHandoffEvidenceSummary>();
    expectTypeOf<SystemRuntimeHandoff["evidence_summary"]["completion_sla_rate_pct"]>().toEqualTypeOf<
      number | null | undefined
    >();
  });

  it("keeps access control handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("AccessControlHandoff", "AccessControlHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: AccessControlHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["AccessControlHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "AccessControlHandoffEvidenceSummary",
        "AccessControlHandoffEvidenceSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "AccessControlHandoffEvidenceSummary",
      "AccessControlHandoffEvidenceSummaryRead",
      accessControlHandoffEvidenceSummaryFields,
    );
    expectTypeOf<AccessControlHandoff["evidence_summary"]>().toEqualTypeOf<AccessControlHandoffEvidenceSummary>();
    expectTypeOf<AccessControlHandoff["evidence_summary"]["last_access_audit_at"]>().toEqualTypeOf<
      string | null | undefined
    >();
  });

  it("keeps task center handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("TaskCenterHandoff", "TaskCenterHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: TaskCenterHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["TaskCenterHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema("TaskCenterHandoffEvidenceSummary", "TaskCenterHandoffEvidenceSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TaskCenterHandoffEvidenceSummary",
      "TaskCenterHandoffEvidenceSummaryRead",
      taskCenterHandoffEvidenceSummaryFields,
    );
    expectTypeOf<TaskCenterHandoff["evidence_summary"]>().toEqualTypeOf<TaskCenterHandoffEvidenceSummary>();
    expectTypeOf<TaskCenterHandoff["evidence_summary"]["last_failed_task_id"]>().toEqualTypeOf<
      string | null | undefined
    >();
  });

  it("keeps training ops release scorecard summary fields aligned with generated schemas", () => {
    expect(missingGeneratedTopLevelFields("TrainingOpsSummary", "TrainingOpsSummaryRead")).toEqual([]);
    expectApiTypeFieldsAligned("TrainingOpsSummary", "TrainingOpsSummaryRead", [
      {
        name: "training_data_summary",
        handWritten: "training_data_summary: TrainingOpsTrainingDataSummary;",
        generated: 'training_data_summary?: components["schemas"]["TrainingOpsTrainingDataSummaryRead"];',
      },
      {
        name: "training_readiness_summary",
        handWritten: "training_readiness_summary: TrainingOpsTrainingReadinessSummary;",
        generated: 'training_readiness_summary?: components["schemas"]["TrainingOpsTrainingReadinessSummaryRead"];',
      },
      {
        name: "project_readiness_summary",
        handWritten: "project_readiness_summary: TrainingOpsProjectReadinessSummary;",
        generated: 'project_readiness_summary?: components["schemas"]["TrainingOpsProjectReadinessSummaryRead"];',
      },
      {
        name: "runtime_feedback_summary",
        handWritten: "runtime_feedback_summary: RuntimeFeedbackDashboardSummary;",
        generated: 'runtime_feedback_summary?: components["schemas"]["RuntimeFeedbackDashboardSummaryRead"];',
      },
      {
        name: "runtime_feedback_gap_summary",
        handWritten: "runtime_feedback_gap_summary?: TrainingOpsRuntimeFeedbackGapSummary;",
        generated: 'runtime_feedback_gap_summary?: components["schemas"]["TrainingOpsRuntimeFeedbackGapSummaryRead"];',
      },
      {
        name: "runtime_feedback_collection_workbook_summary",
        handWritten: "runtime_feedback_collection_workbook_summary?: RuntimeFeedbackCollectionWorkbookSummary;",
        generated:
          'runtime_feedback_collection_workbook_summary?: components["schemas"]["RuntimeFeedbackCollectionWorkbookSummaryRead"];',
      },
      {
        name: "data_governance_summary",
        handWritten: "data_governance_summary: TrainingOpsDataGovernanceSummary;",
        generated: 'data_governance_summary?: components["schemas"]["TrainingOpsDataGovernanceSummaryRead"];',
      },
      {
        name: "holdout_review_summary",
        handWritten: "holdout_review_summary: TrainingOpsHoldoutReviewSummary;",
        generated: 'holdout_review_summary?: components["schemas"]["TrainingOpsHoldoutReviewSummaryRead"];',
      },
      {
        name: "holdout_gap_summary",
        handWritten: "holdout_gap_summary: TrainingOpsHoldoutGapSummary;",
        generated: 'holdout_gap_summary?: components["schemas"]["TrainingOpsHoldoutGapSummaryRead"];',
      },
      {
        name: "insight_evidence_calibration_summary",
        handWritten: "insight_evidence_calibration_summary: TrainingOpsInsightEvidenceCalibrationSummary;",
        generated:
          'insight_evidence_calibration_summary?: components["schemas"]["TrainingOpsInsightEvidenceCalibrationSummaryRead"];',
      },
      {
        name: "model_route_calibration_summary",
        handWritten: "model_route_calibration_summary: TrainingOpsModelRouteCalibrationSummary;",
        generated:
          'model_route_calibration_summary?: components["schemas"]["TrainingOpsModelRouteCalibrationSummaryRead"];',
      },
      {
        name: "llm_data_policy_summary",
        handWritten: "llm_data_policy_summary: TrainingOpsLLMDataPolicySummary;",
        generated: 'llm_data_policy_summary?: components["schemas"]["TrainingOpsLLMDataPolicySummaryRead"];',
      },
      {
        name: "guidance",
        handWritten: "guidance: TrainingOpsGuidance;",
        generated: 'guidance?: components["schemas"]["TrainingOpsGuidanceRead"];',
      },
      {
        name: "reports",
        handWritten: "reports: Record<string, TrainingOpsReportEntry>;",
        generated: "reports?: {",
      },
    ]);
    expectApiTypeFieldsAligned(
      "TrainingOpsSummaryMetrics",
      "TrainingOpsSummaryMetricsRead",
      trainingOpsSummaryMetricFields,
    );
    expectTypeOf<TrainingOpsSummary["summary"]["system_verify_ok"]>().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<TrainingOpsSummary["summary"]["release_scorecard_status"]>().toEqualTypeOf<string | undefined>();
    expectTypeOf<TrainingOpsSummary["summary"]["release_scorecard_blocker_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expectTypeOf<TrainingOpsSummary["summary"]["release_scorecard_review_note_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expectTypeOf<TrainingOpsSummary["summary"]["latest_training_execution_evidence_observed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<TrainingOpsSummary["summary"]["latest_training_execution_state_observed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<TrainingOpsSummary["summary"]["latest_training_execution_confirmed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<
      NonNullable<TrainingOpsSummary["runtime_feedback_collection_workbook_summary"]>
    >().toEqualTypeOf<RuntimeFeedbackCollectionWorkbookSummary>();
    expectTypeOf<TrainingOpsSummary["runtime_feedback_summary"]>().toEqualTypeOf<RuntimeFeedbackDashboardSummary>();
    expectTypeOf<TrainingOpsSummary["runtime_feedback_summary"]["record_count"]>().toEqualTypeOf<number | undefined>();
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "TrainingOpsRuntimeFeedbackGapSummary",
        "TrainingOpsRuntimeFeedbackGapSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsRuntimeFeedbackGapSummary",
      "TrainingOpsRuntimeFeedbackGapSummaryRead",
      trainingOpsRuntimeFeedbackGapSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["runtime_feedback_gap_summary"]>().toEqualTypeOf<
      TrainingOpsRuntimeFeedbackGapSummary | undefined
    >();
    expectTypeOf<
      NonNullable<TrainingOpsSummary["runtime_feedback_gap_summary"]>["remaining_record_count"]
    >().toEqualTypeOf<number | undefined>();
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsDataGovernanceSummary", "TrainingOpsDataGovernanceSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsDataGovernanceSummary",
      "TrainingOpsDataGovernanceSummaryRead",
      trainingOpsDataGovernanceSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["data_governance_summary"]>().toEqualTypeOf<TrainingOpsDataGovernanceSummary>();
    expectTypeOf<TrainingOpsSummary["data_governance_summary"]["mapping_raw_coverage_rate"]>().toEqualTypeOf<
      number | undefined
    >();
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsHoldoutReviewSummary", "TrainingOpsHoldoutReviewSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsHoldoutReviewSummary",
      "TrainingOpsHoldoutReviewSummaryRead",
      trainingOpsHoldoutReviewSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["holdout_review_summary"]>().toEqualTypeOf<TrainingOpsHoldoutReviewSummary>();
    expectTypeOf<TrainingOpsSummary["holdout_review_summary"]["real_pending_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expectTypeOf<TrainingOpsSummary["holdout_review_summary"]["demo_pending_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expect(apiTypeDerivesFromGeneratedSchema("TrainingOpsHoldoutGapSummary", "TrainingOpsHoldoutGapSummaryRead")).toBe(
      true,
    );
    expectApiTypeFieldsAligned(
      "TrainingOpsHoldoutGapSummary",
      "TrainingOpsHoldoutGapSummaryRead",
      trainingOpsHoldoutGapSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["holdout_gap_summary"]>().toEqualTypeOf<TrainingOpsHoldoutGapSummary>();
    expectTypeOf<TrainingOpsSummary["holdout_gap_summary"]["real_source_sufficient"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<TrainingOpsSummary["holdout_gap_summary"]["missing_session_export_dirs"]>().toEqualTypeOf<
      string[] | undefined
    >();
    expect(apiTypeDerivesFromGeneratedSchema("TrainingOpsGuidance", "TrainingOpsGuidanceRead")).toBe(true);
    expectApiTypeFieldsAligned("TrainingOpsGuidance", "TrainingOpsGuidanceRead", trainingOpsGuidanceFields);
    expect(apiTypeDerivesFromGeneratedSchema("TrainingOpsGuidanceCommand", "TrainingOpsGuidanceCommandRead")).toBe(
      true,
    );
    expectApiTypeFieldsAligned(
      "TrainingOpsGuidanceCommand",
      "TrainingOpsGuidanceCommandRead",
      trainingOpsGuidanceCommandFields,
    );
    expectTypeOf<TrainingOpsSummary["guidance"]>().toEqualTypeOf<TrainingOpsGuidance>();
    expectTypeOf<TrainingOpsSummary["guidance"]["readiness_score"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      NonNullable<TrainingOpsSummary["guidance"]["recommended_commands"]>[number]
    >().toEqualTypeOf<TrainingOpsGuidanceCommand>();
    expect(apiTypeDerivesFromGeneratedSchema("TrainingOpsReportEntry", "TrainingOpsReportEntryRead")).toBe(true);
    expectApiTypeFieldsAligned("TrainingOpsReportEntry", "TrainingOpsReportEntryRead", trainingOpsReportEntryFields);
    expectTypeOf<TrainingOpsSummary["reports"]>().toEqualTypeOf<Record<string, TrainingOpsReportEntry>>();
    expectTypeOf<TrainingOpsSummary["reports"][string]["download_path"]>().toEqualTypeOf<string | null | undefined>();
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "TrainingOpsInsightEvidenceCalibrationSummary",
        "TrainingOpsInsightEvidenceCalibrationSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsInsightEvidenceCalibrationSummary",
      "TrainingOpsInsightEvidenceCalibrationSummaryRead",
      trainingOpsInsightEvidenceCalibrationSummaryFields,
    );
    expectTypeOf<
      TrainingOpsSummary["insight_evidence_calibration_summary"]
    >().toEqualTypeOf<TrainingOpsInsightEvidenceCalibrationSummary>();
    expectTypeOf<TrainingOpsSummary["insight_evidence_calibration_summary"]["pass_rate"]>().toEqualTypeOf<
      number | undefined
    >();
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "TrainingOpsModelRouteCalibrationSummary",
        "TrainingOpsModelRouteCalibrationSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsModelRouteCalibrationSummary",
      "TrainingOpsModelRouteCalibrationSummaryRead",
      trainingOpsModelRouteCalibrationSummaryFields,
    );
    expectTypeOf<
      TrainingOpsSummary["model_route_calibration_summary"]
    >().toEqualTypeOf<TrainingOpsModelRouteCalibrationSummary>();
    expectTypeOf<TrainingOpsSummary["model_route_calibration_summary"]["backend"]>().toEqualTypeOf<
      string | undefined
    >();
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsLLMDataPolicySummary", "TrainingOpsLLMDataPolicySummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsLLMDataPolicySummary",
      "TrainingOpsLLMDataPolicySummaryRead",
      trainingOpsLLMDataPolicySummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["llm_data_policy_summary"]>().toEqualTypeOf<TrainingOpsLLMDataPolicySummary>();
    expectTypeOf<TrainingOpsSummary["llm_data_policy_summary"]["policy_hit_event_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsTrainingDataSummary", "TrainingOpsTrainingDataSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsTrainingDataSummary",
      "TrainingOpsTrainingDataSummaryRead",
      trainingOpsTrainingDataSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["training_data_summary"]>().toEqualTypeOf<TrainingOpsTrainingDataSummary>();
    expectTypeOf<TrainingOpsSummary["training_data_summary"]["synthetic_record_count"]>().toEqualTypeOf<
      number | undefined
    >();
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "TrainingOpsTrainingReadinessSummary",
        "TrainingOpsTrainingReadinessSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsTrainingReadinessSummary",
      "TrainingOpsTrainingReadinessSummaryRead",
      trainingOpsTrainingReadinessSummaryFields,
    );
    expectTypeOf<
      TrainingOpsSummary["training_readiness_summary"]
    >().toEqualTypeOf<TrainingOpsTrainingReadinessSummary>();
    expectTypeOf<
      TrainingOpsSummary["training_readiness_summary"]["runtime_feedback_trusted_observability_coverage_clear"]
    >().toEqualTypeOf<boolean | undefined>();
    expectTypeOf<
      TrainingOpsSummary["training_readiness_summary"]["runtime_feedback_skipped_result_quality_trace_failure_samples"]
    >().toEqualTypeOf<string[] | undefined>();
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsProjectReadinessSummary", "TrainingOpsProjectReadinessSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsProjectReadinessSummary",
      "TrainingOpsProjectReadinessSummaryRead",
      trainingOpsProjectReadinessSummaryFields,
    );
    expectTypeOf<TrainingOpsSummary["project_readiness_summary"]>().toEqualTypeOf<TrainingOpsProjectReadinessSummary>();
    expectTypeOf<TrainingOpsSummary["project_readiness_summary"]["system_verify_ok"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<TrainingOpsSummary["project_readiness_summary"]["runtime_feedback_gap_blockers"]>().toEqualTypeOf<
      string[] | undefined
    >();
  });

  it("keeps training ops handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("TrainingOpsHandoff", "TrainingOpsHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: TrainingOpsHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["TrainingOpsHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema("TrainingOpsHandoffEvidenceSummary", "TrainingOpsHandoffEvidenceSummaryRead"),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "TrainingOpsHandoffEvidenceSummary",
      "TrainingOpsHandoffEvidenceSummaryRead",
      trainingOpsHandoffEvidenceSummaryFields,
    );
    expectTypeOf<TrainingOpsHandoff["evidence_summary"]>().toEqualTypeOf<TrainingOpsHandoffEvidenceSummary>();
    expectTypeOf<
      TrainingOpsHandoff["evidence_summary"]["runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"]
    >().toEqualTypeOf<FailureAttributionStageDistribution | undefined>();
    expectTypeOf<
      TrainingOpsHandoff["evidence_summary"]["release_scorecard_runtime_feedback_failed_trace_stage_distribution"]
    >().toEqualTypeOf<FailureAttributionStageDistribution | undefined>();
  });

  it("keeps training ops runtime feedback metrics aligned with generated schemas", () => {
    expectApiTypeFieldsAligned(
      "TrainingOpsSummaryMetrics",
      "TrainingOpsSummaryMetricsRead",
      trainingOpsRuntimeFeedbackMetricFields,
    );
    expect(missingGeneratedOperationalFields("TrainingOpsSummaryMetrics", "TrainingOpsSummaryMetricsRead")).toEqual([]);
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_trusted_observability_status"]
    >().toEqualTypeOf<string | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_collection_plan_remaining_record_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      TrainingOpsSummary["summary"]["release_scorecard_runtime_feedback_training_pack_trusted_observability_message"]
    >().toEqualTypeOf<string | undefined>();
  });

  it("keeps training ops UI summary reads declared in generated schemas", () => {
    expectApiTypeFieldsAligned(
      "TrainingOpsSummaryMetrics",
      "TrainingOpsSummaryMetricsRead",
      trainingOpsOverviewAndObservabilityMetricFields,
    );
    const generatedFields = new Set(
      sourceFieldNames(sourceBlockAfter(generatedTypeSource, "TrainingOpsSummaryMetricsRead: {")),
    );
    const missingUiFields = trainingOpsUiSummaryFieldNames().filter(
      (field) => !generatedFields.has(field) && !trainingOpsSummaryFieldFallbacks.has(field),
    );
    expect(missingUiFields).toEqual([]);
  });

  it("keeps runtime feedback training pack summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("RuntimeFeedbackTrainingPack", "RuntimeFeedbackTrainingPackRead", [
      {
        name: "summary",
        handWritten: "summary: RuntimeFeedbackTrainingPackSummary;",
        generated: 'summary?: components["schemas"]["RuntimeFeedbackTrainingPackSummaryRead"];',
      },
    ]);
    expectApiTypeFieldsAligned(
      "RuntimeFeedbackTrainingPackSummary",
      "RuntimeFeedbackTrainingPackSummaryRead",
      runtimeFeedbackTrainingPackSummaryFields,
    );
    expectTypeOf<RuntimeFeedbackTrainingPack["summary"]["ready_for_preference_tuning"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<RuntimeFeedbackTrainingPack["summary"]["preference_record_count"]>().toEqualTypeOf<
      number | undefined
    >();
  });

  it("keeps runtime feedback dashboard summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("RuntimeFeedbackDashboard", "RuntimeFeedbackDashboardRead", [
      {
        name: "summary",
        handWritten: "summary: RuntimeFeedbackDashboardSummary;",
        generated: 'summary?: components["schemas"]["RuntimeFeedbackDashboardSummaryRead"];',
      },
    ]);
    expectApiTypeFieldsAligned(
      "RuntimeFeedbackDashboardSummary",
      "RuntimeFeedbackDashboardSummaryRead",
      runtimeFeedbackDashboardSummaryFields,
    );
    expectTypeOf<RuntimeFeedbackDashboard["summary"]["record_count"]>().toEqualTypeOf<number | undefined>();
    expectTypeOf<RuntimeFeedbackDashboard["summary"]["trusted_observability_missing_record_count"]>().toEqualTypeOf<
      number | undefined
    >();
  });

  it("keeps runtime feedback handoff evidence summary fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("RuntimeFeedbackHandoff", "RuntimeFeedbackHandoffRead", [
      {
        name: "evidence_summary",
        handWritten: "evidence_summary: RuntimeFeedbackHandoffEvidenceSummary;",
        generated: 'evidence_summary?: components["schemas"]["RuntimeFeedbackHandoffEvidenceSummaryRead"];',
      },
    ]);
    expect(
      apiTypeDerivesFromGeneratedSchema(
        "RuntimeFeedbackHandoffEvidenceSummary",
        "RuntimeFeedbackHandoffEvidenceSummaryRead",
      ),
    ).toBe(true);
    expectApiTypeFieldsAligned(
      "RuntimeFeedbackHandoffEvidenceSummary",
      "RuntimeFeedbackHandoffEvidenceSummaryRead",
      runtimeFeedbackHandoffEvidenceSummaryFields,
    );
    expectTypeOf<RuntimeFeedbackHandoff["evidence_summary"]>().toEqualTypeOf<RuntimeFeedbackHandoffEvidenceSummary>();
    expectTypeOf<RuntimeFeedbackHandoff["evidence_summary"]["trusted_observability_coverage_clear"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<RuntimeFeedbackHandoff["evidence_summary"]["failed_trace_stage_distribution"]>().toEqualTypeOf<
      FailureAttributionStageDistribution | undefined
    >();
  });

  it("keeps runtime feedback collection workbook fields aligned with generated schemas", () => {
    expectApiTypeFieldsAligned("RuntimeFeedbackDashboard", "RuntimeFeedbackDashboardRead", [
      {
        name: "collection_workbook_summary",
        handWritten: "collection_workbook_summary?: RuntimeFeedbackCollectionWorkbookSummary;",
        generated:
          'collection_workbook_summary?: components["schemas"]["RuntimeFeedbackCollectionWorkbookSummaryRead"];',
      },
    ]);
    expectApiTypeFieldsAligned(
      "RuntimeFeedbackCollectionWorkbookSummary",
      "RuntimeFeedbackCollectionWorkbookSummaryRead",
      runtimeFeedbackCollectionWorkbookFields,
    );
    expectApiTypeFieldsAligned(
      "RuntimeFeedbackCollectionPlan",
      "RuntimeFeedbackCollectionPlanRead",
      runtimeFeedbackCollectionPlanFields,
    );
    expectTypeOf<
      NonNullable<RuntimeFeedbackDashboard["collection_workbook_summary"]>["planned_feedback_record_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      NonNullable<
        NonNullable<RuntimeFeedbackDashboard["collection_workbook_summary"]>["collection_plan"]
      >["queued_session_candidate_count"]
    >().toEqualTypeOf<number | undefined>();
    expectTypeOf<
      NonNullable<
        NonNullable<RuntimeFeedbackDashboard["collection_workbook_summary"]>["collection_plan"]
      >["remaining_model_backed_record_count"]
    >().toEqualTypeOf<number | undefined>();
  });
});
