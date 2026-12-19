import type { AuditEntityType, UserRole } from "./common";
import type { components } from "./api.gen";
import type { RoleScopeFilterDefinition } from "./filters";
import type { BackgroundTask, ChartSpec } from "./querySession";

export type { AuditEntityType, QueryStatus, UserRole } from "./common";
export type { components } from "./api.gen";
export type { FilterCondition, FilterOperator, RoleScopeFilterDefinition } from "./filters";
export * from "./querySession";

export type DatasourceType = "mysql" | "postgresql" | "sqlite";
export type AuthMode =
  | "demo_session"
  | "trusted_proxy_headers"
  | "trusted_headers"
  | "default_actor_fallback"
  | "unauthenticated";
export type AlertStatus = "open" | "acknowledged" | "closed";

export interface Datasource {
  id: string;
  tenant_id: string;
  name: string;
  db_type: DatasourceType;
  host?: string | null;
  port?: number | null;
  database_name: string;
  username?: string | null;
  options: Record<string, unknown>;
  status: string;
  last_sync_at?: string | null;
  created_at: string;
  updated_at: string;
}

export type DatasourceUpdate = components["schemas"]["DatasourceUpdate"];
export type OperationalArchiveManifest = components["schemas"]["OperationalArchiveManifestRead"];
export type OperationalRecommendedCommand = components["schemas"]["OperationalRecommendedCommandRead"];

export interface DemoBootstrapItem {
  datasource_id: string;
  datasource_name: string;
  database_name: string;
  db_type: string;
  snapshot_version: number;
  table_count: number;
  semantic_model_id?: string | null;
  metric_count?: number | null;
  dimension_count?: number | null;
}

export interface DemoBootstrapResponse {
  analytics: DemoBootstrapItem;
  raw: DemoBootstrapItem;
}

export interface AuthSession {
  authenticated: boolean;
  user_id?: string | null;
  user_role?: UserRole | null;
  auth_mode: AuthMode;
  tenant_id?: string | null;
  configured_auth_mode?: "demo" | "proxy" | "hybrid";
  demo_session_available: boolean;
  client_header_auth_enabled: boolean;
  default_actor_fallback_enabled: boolean;
}

export interface RolePolicyDefinition {
  role: UserRole;
  user_ids: string[];
  filters: RoleScopeFilterDefinition[];
  description?: string | null;
}

export interface JoinRelationDefinition {
  from_table: string;
  to_table: string;
  on: Array<{ from: string; to: string }>;
  type: string;
  description?: string | null;
}

export interface SemanticConfig {
  metrics: Array<{
    name: string;
    expression: string;
    source_table: string;
    display_name?: string | null;
    synonyms: string[];
    default_time_column?: string | null;
  }>;
  dimensions: Array<{
    name: string;
    source_table: string;
    column: string;
    display_name?: string | null;
    synonyms: string[];
    drilldown_to: string[];
  }>;
  business_terms: Array<{ term: string; target_type: string; target_name: string }>;
  time_rules: Array<{ phrase: string; mode: string; value?: number | null }>;
  sensitive_fields: Array<{ table: string; field: string; access: string; mask_pattern?: string | null }>;
  drilldown_rules: Array<{ metric_name: string; dimensions: string[]; description?: string | null }>;
  role_policies: RolePolicyDefinition[];
  join_relations: JoinRelationDefinition[];
  default_entity_table?: string | null;
}

export interface ProfileValueStat {
  value: string;
  count: number;
  ratio: number;
}

export interface ColumnProfile {
  table_name: string;
  column_name: string;
  data_type: string;
  nullable: boolean;
  inferred_role: string;
  sample_size: number;
  non_null_count: number;
  null_ratio: number;
  distinct_count: number;
  distinct_ratio: number;
  sample_values: string[];
  top_values: ProfileValueStat[];
  numeric_summary: Record<string, number | null>;
  temporal_summary: Record<string, string | null>;
  notes: string[];
}

export interface TableProfile {
  table_name: string;
  row_count: number;
  sampled_row_count: number;
  suggested_time_column?: string | null;
  column_profiles: ColumnProfile[];
}

export interface DatasourceProfile {
  datasource_id: string;
  snapshot_version?: number | null;
  generated_at: string;
  table_profiles: TableProfile[];
}

export interface SemanticMetricSuggestion {
  name: string;
  expression: string;
  source_table: string;
  display_name?: string | null;
  synonyms: string[];
  default_time_column?: string | null;
  confidence: number;
  reasons: string[];
}

export interface SemanticDimensionSuggestion {
  name: string;
  source_table: string;
  column: string;
  display_name?: string | null;
  synonyms: string[];
  drilldown_to: string[];
  confidence: number;
  reasons: string[];
}

export interface SemanticSuggestion {
  datasource_id: string;
  snapshot_version?: number | null;
  generated_at: string;
  suggested_config: SemanticConfig;
  metric_suggestions: SemanticMetricSuggestion[];
  dimension_suggestions: SemanticDimensionSuggestion[];
  notes: string[];
  profile_summary: Record<string, unknown>;
}

export interface SemanticBootstrap {
  datasource_id: string;
  generated_at: string;
  industry_template?: string | null;
  industry_template_label?: string | null;
  suggested_config: SemanticConfig;
  lightweight_starter_config: SemanticConfig;
  notes: string[];
  readiness_summary: Record<string, unknown>;
  lightweight_readiness_summary: Record<string, unknown>;
  starter_questions: string[];
  analysis_templates: Array<{
    key: string;
    title: string;
    question: string;
    goal: string;
  }>;
  recommended_actions: Array<{
    key: string;
    label: string;
    description: string;
    target: string;
  }>;
}

export type SemanticRevisionDetail = components["schemas"]["SemanticRevisionDetailRead"];
export type SemanticRevisionList = components["schemas"]["SemanticRevisionListRead"];

export interface LocalLLMStatus {
  configured: boolean;
  reachable: boolean;
  backend_mode: string;
  base_url?: string | null;
  configured_model?: string | null;
  available_models: string[];
  selected_model_available: boolean;
  suggested_model?: string | null;
  detected_api_style?: string | null;
  project_ready: boolean;
  supports_chat_completions: boolean;
  latency_ms?: number | null;
  message: string;
}

export interface LLMProviderAvailability {
  provider: string;
  configured: boolean;
  reachable?: boolean | null;
  selected_model?: string | null;
  message: string;
}

export interface LLMRuntimeConfig {
  backend_mode: string;
  allowed_backends: string[];
  provider_statuses: LLMProviderAvailability[];
  message: string;
}

export interface SystemRuntimeBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  endpoints: Record<string, string>;
  metrics: Record<string, unknown>;
}

export type SystemRuntimeHandoffEvidenceSummary = Partial<
  components["schemas"]["SystemRuntimeHandoffEvidenceSummaryRead"]
> &
  Record<string, unknown>;

export interface SystemRuntimeHandoff {
  exported_at: string;
  briefing: SystemRuntimeBriefing;
  operational_highlights: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: SystemRuntimeHandoffEvidenceSummary;
}

export type CorrectionRepositoryList = components["schemas"]["CorrectionRepositoryListRead"];

export interface AccessControlSummary {
  exported_at: string;
  current_actor: Record<string, unknown>;
  overview: Record<string, unknown>;
  llm_data_policy: Record<string, unknown>;
  security_baseline: Record<string, unknown>;
  role_matrix: Array<Record<string, unknown>>;
  datasource_policies: Array<Record<string, unknown>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
}

export interface AccessControlBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  metrics: Record<string, unknown>;
}

export type AccessControlHandoffEvidenceSummary = Partial<
  components["schemas"]["AccessControlHandoffEvidenceSummaryRead"]
> &
  Record<string, unknown>;

export interface AccessControlHandoff {
  exported_at: string;
  briefing: AccessControlBriefing;
  operational_highlights: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: AccessControlHandoffEvidenceSummary;
}

export interface TaskCenterCurrentActor {
  role_label?: string;
  user_role?: string;
  scope_note?: string;
  visible_task_count?: number;
  running_count?: number;
  failed_count?: number;
}

export interface TaskCenterOverview {
  visible_task_count?: number;
  queue_count?: number;
  succeeded_count?: number;
  failed_count?: number;
  pending_count?: number;
  running_count?: number;
  query_execution_count?: number;
  monitor_rule_run_count?: number;
  avg_completion_ms?: number;
  last_failed_task_id?: string;
}

export interface TaskCenterSummary {
  exported_at: string;
  current_actor: TaskCenterCurrentActor;
  overview: TaskCenterOverview;
  recent_tasks: Array<Record<string, unknown>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
}

export interface TaskCenterBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  metrics: Record<string, unknown>;
}

export type TaskCenterHandoffEvidenceSummary = Partial<components["schemas"]["TaskCenterHandoffEvidenceSummaryRead"]> &
  Record<string, unknown>;

export interface TaskCenterHandoff {
  exported_at: string;
  briefing: TaskCenterBriefing;
  operational_highlights: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: TaskCenterHandoffEvidenceSummary;
}

export interface DeliveryCenterCurrentActor {
  role_label?: string;
  user_role?: string;
  scope_note?: string;
}

export type FailureAttributionStage = components["schemas"]["FailureAttributionStage"];

export type FailureAttributionStageDistribution = Partial<Record<FailureAttributionStage, number>> &
  Record<string, number>;

export type DeliveryCenterOverview = Partial<components["schemas"]["DeliveryCenterOverviewRead"]> & {
  full_verify_failed_gates?: string[];
  runtime_feedback_model_backed_record_count?: number;
  runtime_feedback_target_model_backed_record_count?: number;
  runtime_feedback_remaining_model_backed_record_count?: number;
  release_scorecard_runtime_feedback_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
};

export interface DeliveryCenterSecurityBaseline {
  summary?: {
    ready?: boolean;
    ready_check_count?: number;
    check_count?: number;
  };
  checks?: Array<Record<string, unknown>>;
}

export interface FailureAttributionStageCatalogItem {
  key: FailureAttributionStage;
  label: string;
}

export interface DeliveryCenterSummary {
  exported_at: string;
  current_actor: DeliveryCenterCurrentActor;
  overview: DeliveryCenterOverview;
  result_quality_warning_labels?: Record<string, string>;
  failure_attribution_stage_catalog?: FailureAttributionStageCatalogItem[];
  trusted_observability_evidence_type_labels?: Record<string, string>;
  trusted_observability_review_action_labels?: Record<string, string>;
  trusted_observability_semantic_evidence_labels?: Record<string, string>;
  security_baseline: DeliveryCenterSecurityBaseline;
  acceptance_checks: Array<Record<string, unknown>>;
  report_snapshots: Array<Record<string, unknown>>;
  documentation_assets: Array<Record<string, unknown>>;
  snapshot_drift: Array<Record<string, unknown>>;
  report_metadata_gaps: Record<string, unknown>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
}

export interface DeliveryCenterBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  documentation_targets: Array<Record<string, string>>;
  report_targets: Array<Record<string, string>>;
  metrics: Record<string, unknown>;
}

export type DeliveryCenterHandoffEvidenceSummary = Partial<
  components["schemas"]["DeliveryCenterHandoffEvidenceSummaryRead"]
> &
  Record<string, unknown> & {
    release_scorecard_runtime_feedback_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  };

export interface DeliveryCenterHandoff {
  exported_at: string;
  briefing: DeliveryCenterBriefing;
  operational_highlights: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: DeliveryCenterHandoffEvidenceSummary;
}

export interface RuntimeFeedbackDashboardDistributions {
  failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  [key: string]: Record<string, number> | undefined;
}

export type RuntimeFeedbackDashboardSummary = Partial<components["schemas"]["RuntimeFeedbackDashboardSummaryRead"]> &
  Record<string, unknown>;

type RuntimeFeedbackCollectionPlanKnownFields = Pick<
  components["schemas"]["RuntimeFeedbackCollectionPlanRead"],
  | "target_record_count"
  | "current_record_count"
  | "remaining_record_count"
  | "target_preference_count"
  | "current_preference_count"
  | "remaining_preference_count"
  | "target_revision_count"
  | "current_revision_count"
  | "remaining_revision_count"
  | "target_model_backed_record_count"
  | "current_model_backed_record_count"
  | "remaining_model_backed_record_count"
  | "requires_new_sessions"
  | "minimum_new_session_count"
  | "requires_model_backed_sessions"
  | "minimum_new_model_backed_session_count"
  | "queued_session_candidate_count"
  | "model_backed_queued_session_candidate_count"
  | "non_model_backed_queued_session_candidate_count"
  | "needs_preference_labels"
  | "needs_revision_labels"
>;

export type RuntimeFeedbackCollectionPlan = Partial<RuntimeFeedbackCollectionPlanKnownFields> & Record<string, unknown>;

type RuntimeFeedbackCollectionWorkbookSummaryKnownFields = Pick<
  components["schemas"]["RuntimeFeedbackCollectionWorkbookSummaryRead"],
  | "candidate_count"
  | "high_priority_count"
  | "model_backed_candidate_count"
  | "pending_count"
  | "completed_count"
  | "planned_feedback_record_count"
  | "planned_preference_label_count"
  | "planned_revision_label_count"
  | "new_session_task_count"
  | "model_backed_new_session_task_count"
  | "output_csv_path"
  | "source_queue_path"
>;

export type RuntimeFeedbackCollectionWorkbookSummary = Partial<RuntimeFeedbackCollectionWorkbookSummaryKnownFields> & {
  collection_plan?: RuntimeFeedbackCollectionPlan;
} & Record<string, unknown>;

export interface RuntimeFeedbackDashboard {
  summary: RuntimeFeedbackDashboardSummary;
  distributions: RuntimeFeedbackDashboardDistributions;
  collection_workbook_summary?: RuntimeFeedbackCollectionWorkbookSummary;
  result_quality_warning_labels?: Record<string, string>;
  failure_attribution_stage_catalog?: FailureAttributionStageCatalogItem[];
  trusted_observability_evidence_type_labels?: Record<string, string>;
  trusted_observability_review_action_labels?: Record<string, string>;
  trusted_observability_semantic_evidence_labels?: Record<string, string>;
  trusted_observability_trace_failure_samples?: string[];
  recent_comments: Array<{
    session_id?: string | null;
    feedback_type: string;
    helpful: boolean;
    rating?: number | null;
    comment: string;
    runtime_backend: string;
    provider: string;
    created_at?: string | null;
  }>;
}

export type RuntimeFeedbackTrainingPackSummary = Partial<
  components["schemas"]["RuntimeFeedbackTrainingPackSummaryRead"]
> &
  Record<string, unknown>;

export interface RuntimeFeedbackTrainingPack {
  summary: RuntimeFeedbackTrainingPackSummary;
  assets?: Record<string, unknown>;
}

export interface RuntimeFeedbackBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  metrics: Record<string, unknown>;
}

export type RuntimeFeedbackHandoffEvidenceSummary = Partial<
  components["schemas"]["RuntimeFeedbackHandoffEvidenceSummaryRead"]
> &
  Record<string, unknown> & {
    failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  };

export interface RuntimeFeedbackHandoff {
  exported_at: string;
  briefing: RuntimeFeedbackBriefing;
  operational_highlights: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: RuntimeFeedbackHandoffEvidenceSummary;
}

type TrainingOpsTrainingDataSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsTrainingDataSummaryRead"],
  | "synthetic_record_count"
  | "session_record_count"
  | "runtime_feedback_record_count"
  | "runtime_feedback_model_backed_record_count"
  | "runtime_feedback_model_backed_provider_count"
  | "demo_enterprise_record_count"
  | "combined_record_count"
  | "distillation_candidate_count"
  | "distilled_record_count"
  | "runtime_feedback_preference_count"
  | "runtime_feedback_revision_count"
  | "runtime_feedback_instruction_mix_count"
  | "runtime_feedback_chat_mix_count"
  | "runtime_feedback_supervised_mix_count"
  | "error_repair_record_count"
  | "demo_enterprise_error_repair_record_count"
  | "real_holdout_candidate_count"
  | "real_holdout_reviewed_count"
  | "real_holdout_approved_count"
  | "demo_enterprise_holdout_candidate_count"
  | "demo_enterprise_holdout_reviewed_count"
  | "demo_enterprise_holdout_approved_count"
  | "has_session_provider_trace"
  | "session_fallback_count"
  | "total_named_assets"
>;

export type TrainingOpsTrainingDataSummary = Partial<TrainingOpsTrainingDataSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsTrainingReadinessSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsTrainingReadinessSummaryRead"],
  | "ready_for_training"
  | "bundle_kind"
  | "variant"
  | "train_count"
  | "valid_count"
  | "test_count"
  | "missing_required_modules"
  | "gpu_ok"
  | "adapter_exact_match_rate"
  | "adapter_fallback_case_count"
  | "training_execution_report_available"
  | "latest_training_execution_confirmed"
  | "latest_training_run_label"
  | "latest_training_global_step"
  | "latest_training_adapter_artifacts_ready"
  | "runtime_feedback_record_count"
  | "runtime_feedback_preference_count"
  | "runtime_feedback_revision_count"
  | "runtime_feedback_supervised_mix_count"
  | "runtime_feedback_instruction_mix_count"
  | "runtime_feedback_chat_mix_count"
  | "runtime_feedback_preference_skipped_result_quality_needs_review_count"
  | "runtime_feedback_revision_skipped_result_quality_needs_review_count"
  | "runtime_feedback_skipped_result_quality_needs_review_count"
  | "runtime_feedback_skipped_result_quality_warning_code_distribution"
  | "runtime_feedback_skipped_result_quality_warning_label_distribution"
  | "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"
  | "runtime_feedback_skipped_result_quality_trace_failure_record_count"
  | "runtime_feedback_skipped_result_quality_trace_failure_samples"
  | "runtime_feedback_trusted_observability_evidence_type_distribution"
  | "runtime_feedback_trusted_observability_missing_evidence_distribution"
  | "runtime_feedback_trusted_observability_review_action_distribution"
  | "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
  | "runtime_feedback_trusted_observability_trace_failure_record_count"
  | "runtime_feedback_trusted_observability_trace_failure_samples"
  | "runtime_feedback_trusted_observability_coverage_clear"
  | "runtime_feedback_ready_for_tuning"
  | "runtime_feedback_ready_for_revision_tuning"
  | "runtime_feedback_ready_for_supervised_mix_tuning"
>;

export type TrainingOpsTrainingReadinessSummary = Partial<TrainingOpsTrainingReadinessSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsRuntimeFeedbackGapSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsRuntimeFeedbackGapSummaryRead"],
  | "session_count"
  | "feedback_record_count"
  | "feedback_linked_session_count"
  | "feedback_coverage_rate"
  | "uncovered_session_count"
  | "unique_question_count"
  | "model_backed_session_count"
  | "model_backed_unique_question_count"
  | "model_backed_feedback_session_count"
  | "model_backed_feedback_coverage_rate"
  | "model_backed_uncovered_session_count"
  | "model_backed_feedback_record_count"
  | "preference_record_count"
  | "revision_record_count"
  | "target_record_count"
  | "target_preference_count"
  | "target_revision_count"
  | "target_model_backed_record_count"
  | "remaining_record_count"
  | "remaining_preference_count"
  | "remaining_revision_count"
  | "remaining_model_backed_record_count"
  | "result_quality_feedback_record_count"
  | "result_quality_needs_review_record_count"
  | "result_quality_warning_code_distribution"
  | "result_quality_warning_label_distribution"
  | "result_quality_failed_trace_stage_distribution"
  | "result_quality_review_clear"
  | "trusted_observability_observed_record_count"
  | "trusted_observability_missing_record_count"
  | "trusted_observability_observed_rate"
  | "trusted_observability_coverage_clear"
  | "trusted_observability_evidence_type_distribution"
  | "trusted_observability_missing_evidence_distribution"
  | "trusted_observability_semantic_evidence_record_count"
  | "trusted_observability_semantic_evidence_count_distribution"
  | "ready_for_operational_tuning"
>;

export type TrainingOpsRuntimeFeedbackGapSummary = Partial<TrainingOpsRuntimeFeedbackGapSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsDataGovernanceSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsDataGovernanceSummaryRead"],
  | "contract_count"
  | "synthetic_record_count"
  | "session_record_count"
  | "runtime_feedback_record_count"
  | "demo_enterprise_record_count"
  | "combined_record_count"
  | "real_holdout_candidate_count"
  | "real_holdout_reviewed_count"
  | "real_holdout_approved_count"
  | "real_holdout_invalid_approved_count"
  | "demo_holdout_candidate_count"
  | "demo_holdout_reviewed_count"
  | "demo_holdout_approved_count"
  | "demo_holdout_invalid_approved_count"
  | "mapping_raw_coverage_rate"
  | "mapping_analytics_coverage_rate"
>;

export type TrainingOpsDataGovernanceSummary = Partial<TrainingOpsDataGovernanceSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsHoldoutReviewSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsHoldoutReviewSummaryRead"],
  | "real_candidate_count"
  | "real_pending_count"
  | "real_invalid_approved_count"
  | "real_evaluation_ready"
  | "real_current_review_pool_candidate_count"
  | "real_current_review_pool_pending_count"
  | "real_current_review_pool_invalid_approved_count"
  | "real_current_review_pool_evaluation_ready"
  | "real_cleanup_queue_count"
  | "real_cleanup_queue_unique_question_count"
  | "real_cleanup_queue_pending_count"
  | "real_cleanup_queue_resolved_count"
  | "real_cleanup_queue_excluded_count"
  | "real_cleanup_suggested_resolved_count"
  | "real_cleanup_suggested_excluded_count"
  | "real_cleanup_manual_review_count"
  | "real_sync_conflict_overlap_count"
  | "real_sync_orphaned_review_count"
  | "real_sync_new_candidate_count"
  | "real_rebased_candidate_count"
  | "real_rebased_excluded_candidate_count"
  | "real_rebased_orphaned_review_count"
  | "real_unarchived_orphaned_review_count"
  | "real_orphaned_review_archive_clear"
  | "real_placeholder_input_count"
  | "real_placeholder_resolution_pending_count"
  | "demo_candidate_count"
  | "demo_pending_count"
  | "demo_invalid_approved_count"
  | "demo_evaluation_ready"
>;

export type TrainingOpsHoldoutReviewSummary = Partial<TrainingOpsHoldoutReviewSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsHoldoutGapSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsHoldoutGapSummaryRead"],
  | "session_export_count"
  | "session_unique_question_count"
  | "provider_count"
  | "model_backed_unique_question_count"
  | "real_target_count"
  | "real_approved_count"
  | "real_approved_unique_question_count"
  | "real_approved_model_backed_unique_question_count"
  | "real_approved_duplicate_question_count"
  | "real_remaining_to_target"
  | "real_source_sufficient"
  | "real_source_gap"
  | "real_blocked"
  | "real_placeholder_count"
  | "real_pending_resolution_count"
  | "real_context_bound_candidate_count"
  | "real_context_bound_unique_question_count"
  | "real_standalone_ready_unique_question_count"
  | "real_standalone_ready_source_gap"
  | "real_derived_candidate_count"
  | "real_derived_unique_question_count"
  | "real_derived_model_backed_unique_question_count"
  | "real_candidate_included_count"
  | "real_candidate_included_unique_question_count"
  | "real_candidate_skipped_non_model_backed_count"
  | "real_candidate_skipped_duplicate_count"
  | "real_excluded_context_candidate_count"
  | "real_pending_context_cleanup_count"
  | "missing_session_export_dir_count"
  | "missing_session_export_dirs"
  | "demo_target_count"
  | "demo_approved_count"
  | "demo_approved_unique_question_count"
  | "demo_approved_duplicate_question_count"
  | "demo_remaining_to_target"
  | "demo_source_sufficient"
  | "demo_source_gap"
  | "demo_blocked"
  | "demo_placeholder_count"
  | "real_source_collection_plan"
>;

export type TrainingOpsHoldoutGapSummary = Partial<TrainingOpsHoldoutGapSummaryKnownFields> & Record<string, unknown>;

type TrainingOpsInsightEvidenceCalibrationSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsInsightEvidenceCalibrationSummaryRead"],
  | "case_count"
  | "passed_case_count"
  | "pass_rate"
  | "total_item_count"
  | "supported_item_count"
  | "overall_supported_rate"
  | "downgraded_item_count"
>;

export type TrainingOpsInsightEvidenceCalibrationSummary =
  Partial<TrainingOpsInsightEvidenceCalibrationSummaryKnownFields> & Record<string, unknown>;

type TrainingOpsModelRouteCalibrationSummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsModelRouteCalibrationSummaryRead"],
  | "backend"
  | "case_count"
  | "api_case_count"
  | "local_case_count"
  | "fallback_case_count"
  | "local_llm_route_score_max"
  | "hybrid_strong_model_threshold"
  | "local_hybrid_strong_model_threshold"
>;

export type TrainingOpsModelRouteCalibrationSummary = Partial<TrainingOpsModelRouteCalibrationSummaryKnownFields> &
  Record<string, unknown>;

type TrainingOpsLLMDataPolicySummaryKnownFields = Pick<
  components["schemas"]["TrainingOpsLLMDataPolicySummaryRead"],
  | "audited_event_count"
  | "compliant_event_count"
  | "violation_count"
  | "warn_event_count"
  | "block_event_count"
  | "policy_hit_event_count"
  | "last_checked_at"
  | "last_violation_at"
>;

export type TrainingOpsLLMDataPolicySummary = Partial<TrainingOpsLLMDataPolicySummaryKnownFields> &
  Record<string, unknown>;

export type TrainingOpsProjectReadinessSummary = Partial<
  components["schemas"]["TrainingOpsProjectReadinessSummaryRead"]
> &
  Record<string, unknown>;

type TrainingOpsGuidanceCommandKnownFields = Pick<
  components["schemas"]["TrainingOpsGuidanceCommandRead"],
  "label" | "command" | "reason"
>;

export type TrainingOpsGuidanceCommand = Partial<TrainingOpsGuidanceCommandKnownFields> & Record<string, unknown>;

type TrainingOpsGuidanceKnownFields = Pick<
  components["schemas"]["TrainingOpsGuidanceRead"],
  "readiness_score" | "severity" | "blocker_count" | "blockers" | "next_steps"
>;

export type TrainingOpsGuidance = Partial<TrainingOpsGuidanceKnownFields> &
  Record<string, unknown> & {
    recommended_commands?: TrainingOpsGuidanceCommand[];
  };

type TrainingOpsReportEntryKnownFields = Pick<
  components["schemas"]["TrainingOpsReportEntryRead"],
  | "key"
  | "label"
  | "kind"
  | "path"
  | "exists"
  | "updated_at"
  | "generated_at"
  | "source_revision"
  | "filename"
  | "size_bytes"
  | "download_path"
  | "markdown_download_path"
  | "markdown_filename"
>;

export type TrainingOpsReportEntry = Partial<TrainingOpsReportEntryKnownFields> & Record<string, unknown>;

export type TrainingOpsSummaryMetrics = Partial<components["schemas"]["TrainingOpsSummaryMetricsRead"]> &
  Record<string, unknown> & {
    runtime_feedback_model_backed_record_count?: number;
    runtime_feedback_target_model_backed_record_count?: number;
    runtime_feedback_remaining_model_backed_record_count?: number;
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
    release_scorecard_runtime_feedback_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  };

export interface TrainingOpsSummary {
  summary: TrainingOpsSummaryMetrics;
  training_data_summary: TrainingOpsTrainingDataSummary;
  training_readiness_summary: TrainingOpsTrainingReadinessSummary;
  project_readiness_summary: TrainingOpsProjectReadinessSummary;
  runtime_feedback_summary: RuntimeFeedbackDashboardSummary;
  runtime_feedback_collection_workbook_summary?: RuntimeFeedbackCollectionWorkbookSummary;
  runtime_feedback_gap_summary?: TrainingOpsRuntimeFeedbackGapSummary;
  data_governance_summary: TrainingOpsDataGovernanceSummary;
  holdout_review_summary: TrainingOpsHoldoutReviewSummary;
  holdout_gap_summary: TrainingOpsHoldoutGapSummary;
  insight_evidence_calibration_summary: TrainingOpsInsightEvidenceCalibrationSummary;
  model_route_calibration_summary: TrainingOpsModelRouteCalibrationSummary;
  llm_data_policy_summary: TrainingOpsLLMDataPolicySummary;
  result_quality_warning_labels?: Record<string, string>;
  failure_attribution_stage_catalog?: FailureAttributionStageCatalogItem[];
  trusted_observability_evidence_type_labels?: Record<string, string>;
  trusted_observability_review_action_labels?: Record<string, string>;
  trusted_observability_semantic_evidence_labels?: Record<string, string>;
  reports: Record<string, TrainingOpsReportEntry>;
  guidance: TrainingOpsGuidance;
}

export interface TrainingOpsBriefing {
  exported_at: string;
  current_stage: string;
  stage_summary: Array<Record<string, string>>;
  blockers: Array<Record<string, string>>;
  next_actions: Array<Record<string, string>>;
  recommended_commands: Array<Record<string, string>>;
  report_targets: Array<Record<string, string>>;
  metrics: Record<string, unknown>;
}

export type TrainingOpsHandoffEvidenceSummary = Partial<
  components["schemas"]["TrainingOpsHandoffEvidenceSummaryRead"]
> &
  Record<string, unknown> & {
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
    release_scorecard_runtime_feedback_failed_trace_stage_distribution?: FailureAttributionStageDistribution;
  };

export interface TrainingOpsHandoff {
  exported_at: string;
  briefing: TrainingOpsBriefing;
  operational_highlights: Array<Record<string, string>>;
  report_targets: Array<Record<string, string>>;
  export_targets: Array<Record<string, string>>;
  evidence_summary: TrainingOpsHandoffEvidenceSummary;
}

export interface MonitorRule {
  id: string;
  tenant_id: string;
  datasource_id: string;
  name: string;
  metric_name: string;
  dimension_name?: string | null;
  comparison_basis: string;
  period_days: number;
  threshold_ratio: number;
  top_n: number;
  schedule_minutes: number;
  dedup_window_minutes: number;
  min_consecutive_runs: number;
  forecast_window_count: number;
  status: "active" | "paused";
  config: Record<string, unknown>;
  last_run_at?: string | null;
  created_at: string;
  updated_at: string;
}

export type MonitorRuleUpdate = components["schemas"]["MonitorRuleUpdate"];

export interface MonitorRunRecord {
  id: string;
  tenant_id: string;
  datasource_id: string;
  rule_id: string;
  trigger_source: string;
  triggered_by_user_id?: string | null;
  triggered_by_role?: string | null;
  status: "running" | "succeeded" | "failed";
  started_at: string;
  finished_at?: string | null;
  generated_alert_count: number;
  error_message?: string | null;
  summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MonitorRunTaskResponse {
  task: BackgroundTask;
}

export interface AlertRecord {
  id: string;
  tenant_id: string;
  datasource_id: string;
  rule_id: string;
  run_record_id?: string | null;
  severity: "info" | "warning" | "critical";
  status: AlertStatus;
  title: string;
  summary: string;
  dimension_value?: string | null;
  metric_value?: number | null;
  baseline_value?: number | null;
  delta_ratio?: number | null;
  occurrence_count: number;
  first_triggered_at?: string | null;
  last_triggered_at?: string | null;
  evidence: Record<string, unknown>;
  chart_specs: ChartSpec[];
  acknowledged: boolean;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  closed_by?: string | null;
  closed_at?: string | null;
  resolution_note?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditLog {
  id: string;
  tenant_id: string;
  datasource_id?: string | null;
  actor_user_id: string;
  actor_role: UserRole;
  action: string;
  entity_type: AuditEntityType;
  entity_id: string;
  detail: Record<string, unknown>;
  created_at: string;
}
