from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.application.governance_labels import (
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.query_runtime.failure_attribution import FailureAttributionStage


class FailureAttributionStageCatalogItemRead(BaseModel):
    key: FailureAttributionStage
    label: str


class OperationalRecommendedCommandRead(BaseModel):
    label: str = ""
    command: str = ""
    reason: str = ""


class OperationalArchiveManifestRead(BaseModel):
    title: str = ""
    intro: str = ""
    current_stage: str = ""
    exported_at: str = ""
    headline: str = ""
    summary_items: list[dict[str, Any]] = Field(default_factory=list)
    recommended_open_order: list[str] = Field(default_factory=list)
    landing_paths: list[dict[str, Any]] = Field(default_factory=list)
    operational_highlights: list[dict[str, Any]] = Field(default_factory=list)
    next_actions: list[dict[str, Any]] = Field(default_factory=list)
    recommended_commands: list[OperationalRecommendedCommandRead] = Field(
        default_factory=list
    )
    artifacts: list[dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackDashboardDistributionsRead(BaseModel):
    failed_trace_stage_distribution: dict[FailureAttributionStage, int] = Field(
        default_factory=dict
    )

    model_config = ConfigDict(extra="allow")


class ReleaseRuntimeFeedbackGateMetricsRead(BaseModel):
    release_scorecard_training_runtime_preflight_status: str = "not_evaluated"
    release_scorecard_training_runtime_preflight_ok: bool | None = None
    release_scorecard_training_runtime_preflight_reason: str = ""
    release_scorecard_training_runtime_preflight_executable: str = ""
    release_scorecard_training_runtime_preflight_message: str = ""
    release_scorecard_training_runtime_preflight_remediation_hint: str = ""
    release_scorecard_runtime_feedback_model_backed_preflight_ready: bool | None = None
    release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: str | None = None
    release_scorecard_runtime_feedback_model_backed_preflight_message: str = ""
    release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: str = ""
    release_scorecard_runtime_feedback_model_backed_preflight_local_model: (
        str | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: (
        int | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: (
        str | int | None
    ) = None
    runtime_feedback_export_db_refresh_ok: bool | None = None
    runtime_feedback_export_db_refresh_error_type: str | None = None
    runtime_feedback_export_db_refresh_message: str = ""
    runtime_feedback_export_system_database_url_redacted: str | None = None
    runtime_feedback_export_system_database_driver: str | None = None
    runtime_feedback_export_system_database_database: str | None = None
    runtime_feedback_export_record_count: int = 0
    runtime_feedback_export_preference_record_count: int = 0
    runtime_feedback_export_revision_record_count: int = 0

    release_scorecard_runtime_feedback_result_quality_status: str = "missing"
    release_scorecard_runtime_feedback_result_quality_feedback_count: int = 0
    release_scorecard_runtime_feedback_result_quality_needs_review_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_action_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_clear: bool = False
    release_scorecard_runtime_feedback_quarantined_needs_review_count: int = 0
    release_scorecard_runtime_feedback_warning_code_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    release_scorecard_runtime_feedback_warning_label_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    release_scorecard_runtime_feedback_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_result_quality_quarantine_clear: bool = False
    release_scorecard_runtime_feedback_result_quality_message: str = ""
    release_scorecard_runtime_feedback_result_quality_review_count: int = 0

    release_scorecard_runtime_feedback_trusted_observability_status: str = "missing"
    release_scorecard_runtime_feedback_trusted_observability_observed: float | None = None
    release_scorecard_runtime_feedback_trusted_observability_threshold: (
        str | float | None
    ) = None
    release_scorecard_runtime_feedback_trusted_observability_observed_count: int = 0
    release_scorecard_runtime_feedback_trusted_observability_missing_record_count: int = 0
    release_scorecard_runtime_feedback_trusted_observability_record_count: int = 0
    release_scorecard_runtime_feedback_trusted_observability_coverage_clear: bool = True
    release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_trusted_observability_message: str = ""

    release_scorecard_runtime_feedback_training_pack_trusted_observability_status: str = (
        "missing"
    )
    release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count: int = 0
    release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear: bool = (
        True
    )
    release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_message: str = ""

    release_scorecard_runtime_feedback_collection_gap_status: str = "missing"
    release_scorecard_runtime_feedback_collection_gap_blocker_count: int = 0
    release_scorecard_runtime_feedback_collection_gap_blockers: list[str] = Field(
        default_factory=list
    )
    release_scorecard_runtime_feedback_collection_gap_message: str = ""
    release_scorecard_runtime_feedback_collection_gap_clear: bool = True
    release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: int = (
        0
    )
    release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_record_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_preference_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_revision_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_needs_preference_labels: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_needs_revision_labels: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: int = 0
    release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: int = 0
    release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: int = 0
    runtime_feedback_model_backed_record_count: int = 0
    runtime_feedback_target_model_backed_record_count: int = 0
    runtime_feedback_remaining_model_backed_record_count: int = 0
    model_config = ConfigDict(extra="allow")


class TrainingOpsSummaryMetricsRead(ReleaseRuntimeFeedbackGateMetricsRead):
    system_verify_ok: bool = False
    release_scorecard_status: str = "missing"
    release_scorecard_blocker_count: int = 0
    release_scorecard_review_note_count: int = 0
    latest_training_execution_state_observed: bool = False
    latest_training_execution_evidence_observed: bool = False
    latest_training_execution_confirmed: bool = False
    combined_record_count: int = 0
    train_count: int = 0
    valid_count: int = 0
    test_count: int = 0
    ready_for_training: bool = False
    runtime_feedback_instruction_mix_count: int = 0
    runtime_feedback_chat_mix_count: int = 0
    runtime_feedback_supervised_mix_count: int = 0
    adapter_exact_match_rate: float = 0.0
    adapter_fallback_case_count: int = 0
    missing_required_modules: list[str] = Field(default_factory=list)
    latest_training_run_label: str | None = None
    latest_training_global_step: int = 0
    runtime_feedback_training_pack_ready_for_tuning: bool = False
    runtime_feedback_provider_mix_ready: bool = False
    runtime_feedback_ready_for_operational_tuning: bool = False
    runtime_feedback_ready_for_tuning: bool = False
    runtime_feedback_ready_for_revision_tuning: bool = False
    runtime_feedback_ready_for_supervised_mix_tuning: bool = False
    runtime_feedback_record_count: int = 0
    runtime_feedback_helpful_rate: float = 0.0
    runtime_feedback_result_quality_feedback_record_count: int = 0
    runtime_feedback_result_quality_needs_review_record_count: int = 0
    runtime_feedback_result_quality_review_action_record_count: int = 0
    runtime_feedback_trusted_observability_observed_record_count: int = 0
    runtime_feedback_trusted_observability_missing_record_count: int = 0
    runtime_feedback_trusted_observability_observed_rate: float = 0.0
    runtime_feedback_trusted_observability_coverage_clear: bool = True
    runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_coverage_clear: bool = True
    runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: int = 0
    runtime_feedback_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_warning_code_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_warning_label_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    release_scorecard_trace_event_coverage_status: str = "missing"
    release_scorecard_trace_event_coverage_observed: float | None = None
    release_scorecard_safety_decision_coverage_status: str = "missing"
    release_scorecard_safety_decision_coverage_observed: float | None = None
    release_scorecard_safety_block_explanation_coverage_status: str = "missing"
    release_scorecard_safety_block_explanation_coverage_observed: float | None = None
    release_scorecard_repair_attempt_contract_coverage_status: str = "missing"
    release_scorecard_repair_attempt_contract_coverage_observed: float | None = None
    release_scorecard_trusted_observability_review_count: int = 0
    real_holdout_source_sufficient: bool | None = None
    real_holdout_target_unique_question_count: int = 0
    real_holdout_source_gap: int = 0
    demo_holdout_source_sufficient: bool | None = None
    demo_holdout_source_gap: int = 0
    real_approved_model_backed_unique_question_count: int = 0
    real_holdout_pending_count: int = 0
    demo_holdout_pending_count: int = 0
    real_holdout_invalid_approved_count: int = 0
    demo_holdout_invalid_approved_count: int = 0
    contract_count: int = 0
    real_holdout_standalone_ready_unique_question_count: int = 0
    real_holdout_standalone_ready_source_gap: int = 0
    real_holdout_collection_plan_target_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_current_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_remaining_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_current_session_unique_question_count: int = 0
    real_holdout_collection_plan_session_only_smoke_target_record_count: int = 0
    real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: int = 0
    real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: int = 0
    real_holdout_collection_plan_requires_additional_question_collection_after_smoke: bool = False
    real_holdout_collection_plan_requires_model_backed_session_exports: bool = False
    real_holdout_collection_plan_candidate_refresh_can_clear_gap: bool = False
    real_candidate_model_backed_unique_question_count: int = 0
    model_backed_unique_question_count: int = 0
    model_backed_unique_question_source: str = ""
    real_candidate_included_count: int = 0
    real_candidate_included_unique_question_count: int = 0
    real_candidate_skipped_non_model_backed_count: int = 0
    real_candidate_skipped_duplicate_count: int = 0
    real_invalid_derived_candidate_count: int = 0
    real_invalid_derived_candidate_reason_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    missing_session_export_dir_count: int = 0
    missing_session_export_dirs: list[str] = Field(default_factory=list)
    real_holdout_sync_orphaned_review_count: int = 0
    real_holdout_unarchived_orphaned_review_count: int = 0
    real_holdout_orphaned_review_archive_clear: bool = True


class DeliveryCenterOverviewRead(ReleaseRuntimeFeedbackGateMetricsRead):
    delivery_ready: bool = False
    system_verify_ok: bool = False
    full_verify_ok: bool = False
    full_verify_failed_gates: list[str] = Field(default_factory=list)
    acceptance_check_count: int = 0
    acceptance_passed_count: int = 0
    report_snapshot_count: int = 0
    documentation_asset_count: int = 0
    snapshot_drift_count: int = 0
    stale_report_count: int = 0
    report_missing_generated_at_count: int = 0
    report_missing_revision_count: int = 0
    report_revision_mismatch_count: int = 0
    current_source_revision: str | None = None
    security_baseline_ready: bool = False
    security_baseline_check_count: int = 0
    security_baseline_ready_check_count: int = 0
    latest_full_verify_generated_at: str | None = None
    latest_project_readiness_updated_at: str | None = None
    latest_training_ops_refresh_updated_at: str | None = None
    release_scorecard_status: str = "missing"
    release_scorecard_blocker_count: int = 0
    release_scorecard_review_note_count: int = 0
    latest_training_execution_state_observed: bool = False
    latest_training_execution_evidence_observed: bool = False
    latest_training_execution_confirmed: bool = False
    release_scorecard_runtime_feedback_quality_gate_clear: bool = True
    full_verify_release_scorecard_ready: bool | None = None
    full_verify_release_scorecard_status: str = "missing"
    full_verify_release_scorecard_blocker_count: int = 0
    full_verify_release_scorecard_blockers: list[str] = Field(default_factory=list)
    full_verify_release_scorecard_review_note_count: int = 0
    full_verify_release_scorecard_review_notes: list[str] = Field(default_factory=list)
    full_verify_release_scorecard_recommended_actions: list[dict[str, str]] = Field(
        default_factory=list
    )
    release_scorecard_recommended_actions: list[dict[str, str]] = Field(
        default_factory=list
    )
    full_verify_release_scorecard_real_holdout_target_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_source_gap: int = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_available: bool = (
        False
    )
    full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_pending_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready: (
        bool
    ) = False
    full_verify_release_scorecard_real_approved_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_candidate_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_standalone_ready_unique_question_count: int = 0
    full_verify_release_scorecard_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_model_backed_unique_question_source: str = ""
    full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke: bool = False
    full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports: bool = False
    full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap: bool = False
    full_verify_release_scorecard_runtime_feedback_gap_blocker_count: int = 0
    full_verify_release_scorecard_runtime_feedback_gap_blockers: list[str] = Field(
        default_factory=list
    )
    full_verify_release_scorecard_runtime_feedback_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_provider_mix_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_message: str = ""
    full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_system_database_driver: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_system_database_database: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_export_preference_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_export_revision_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: int = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message: (
        str
    ) = ""
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: (
        str
    ) = ""
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: (
        int | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: (
        str | int | None
    ) = None
    real_holdout_source_sufficient: bool | None = None
    real_holdout_target_unique_question_count: int = 0
    real_holdout_source_gap: int = 0
    demo_holdout_source_sufficient: bool | None = None
    demo_holdout_source_gap: int = 0
    real_approved_model_backed_unique_question_count: int = 0
    real_holdout_standalone_ready_unique_question_count: int = 0
    real_holdout_standalone_ready_source_gap: int = 0
    real_candidate_model_backed_unique_question_count: int = 0
    model_backed_unique_question_count: int = 0
    model_backed_unique_question_source: str = ""
    real_candidate_included_count: int = 0
    real_candidate_included_unique_question_count: int = 0
    real_candidate_skipped_non_model_backed_count: int = 0
    real_candidate_skipped_duplicate_count: int = 0
    real_invalid_derived_candidate_count: int = 0
    real_invalid_derived_candidate_reason_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    missing_session_export_dir_count: int = 0
    missing_session_export_dirs: list[str] = Field(default_factory=list)
    real_holdout_sync_orphaned_review_count: int = 0
    real_holdout_unarchived_orphaned_review_count: int = 0
    real_holdout_orphaned_review_archive_clear: bool = True
    release_scorecard_runtime_feedback_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(
        default_factory=dict
    )
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)


class SystemRuntimeBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    endpoints: dict[str, str] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class SystemRuntimeHandoffEvidenceSummaryRead(BaseModel):
    current_stage: str = ""
    datasource_count: int = 0
    active_datasource_count: int = 0
    session_count: int = 0
    completed_session_count: int = 0
    open_alert_count: int = 0
    backend_mode: str = ""
    local_llm_reachable: bool = False
    event_broker_configured_backend: str = "memory"
    event_broker_active_backend: str = "memory"
    event_broker_supports_multi_instance: bool = False
    event_broker_failure_count: int = 0
    event_broker_last_error: str | None = None
    scheduler_enabled: bool = False
    scheduler_configured_backend: str = "auto"
    scheduler_active_backend: str = "disabled"
    scheduler_running: bool = False
    scheduler_poll_seconds: float | None = None
    scheduler_total_tick_count: int = 0
    scheduler_total_dispatch_count: int = 0
    scheduler_total_failure_count: int = 0
    scheduler_last_tick_duration_ms: float | None = None
    scheduler_last_rule_scan_count: int = 0
    scheduler_last_dispatch_rule_count: int = 0
    scheduler_last_failure_count: int = 0
    scheduler_last_failed_rule_id: str | None = None
    scheduler_owner_id: str | None = None
    scheduler_last_tick_owner_id: str | None = None
    scheduler_lock_skip_count: int = 0
    scheduler_last_error: str | None = None
    avg_time_to_completion_ms: float | None = None
    completion_sla_rate_pct: float | None = None
    repair_activation_session_count: int = 0
    repair_activation_rate_pct: float | None = None
    repair_recovered_session_count: int = 0
    repair_recovery_rate_pct: float | None = None
    repair_pending_followup_session_count: int = 0
    preflight_repair_activation_session_count: int = 0
    preflight_repair_recovered_session_count: int = 0
    preflight_repair_recovery_rate_pct: float | None = None
    runtime_repair_activation_session_count: int = 0
    runtime_repair_recovered_session_count: int = 0
    runtime_repair_recovery_rate_pct: float | None = None
    preflight_repair_session_count: int = 0
    runtime_repair_session_count: int = 0
    top_repair_category: str | None = None
    top_runtime_repair_category: str | None = None
    repair_category_counts: dict[str, int] = Field(default_factory=dict)
    failed_session_count: int = 0
    stale_async_failed_session_count: int = 0
    approval_pending_session_count: int = 0
    approval_review_required_session_count: int = 0
    approval_high_risk_session_count: int = 0
    approval_high_scan_session_count: int = 0
    approval_sensitive_session_count: int = 0
    approval_runtime_binding_session_count: int = 0
    approval_join_path_risk_session_count: int = 0
    approval_duplicate_question_cluster_count: int = 0
    approval_duplicate_session_count: int = 0
    approval_semantic_misaligned_session_count: int = 0
    approval_default_metric_fallback_session_count: int = 0
    approval_raw_business_object_session_count: int = 0
    approval_recommended_reject_session_count: int = 0
    clarify_pending_session_count: int = 0
    clarify_stale_session_count: int = 0

    model_config = ConfigDict(extra="allow")


class SystemRuntimeHandoffRead(BaseModel):
    exported_at: datetime
    briefing: SystemRuntimeBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: SystemRuntimeHandoffEvidenceSummaryRead = Field(
        default_factory=SystemRuntimeHandoffEvidenceSummaryRead
    )


class RuntimeFeedbackDashboardSummaryRead(BaseModel):
    record_count: int = 0
    helpful_count: int = 0
    unhelpful_count: int = 0
    helpful_rate: float = 0.0
    comment_count: int = 0
    average_rating: float = 0.0
    preference_record_count: int = 0
    revision_record_count: int = 0
    accepted_count: int = 0
    needs_revision_count: int = 0
    accepted_rate: float = 0.0
    average_preference_score: float = 0.0
    visualization_override_record_count: int = 0
    result_quality_feedback_record_count: int = 0
    result_quality_needs_review_record_count: int = 0
    result_quality_review_action_record_count: int = 0
    result_quality_review_clear: bool = True
    trusted_observability_observed_record_count: int = 0
    trusted_observability_observed_rate: float = 0.0
    trusted_observability_missing_record_count: int = 0
    trusted_observability_coverage_clear: bool = True
    trusted_observability_semantic_evidence_record_count: int = 0
    trusted_observability_trace_failure_record_count: int = 0
    model_backed_feedback_record_count: int = 0
    model_backed_feedback_rate: float = 0.0
    feedback_consumed_record_count: int = 0
    feedback_consumed_rate: float = 0.0
    understanding_feedback_consumed_record_count: int = 0
    model_backed_provider_count: int = 0
    target_record_count: int = 0
    target_preference_count: int = 0
    target_revision_count: int = 0
    target_model_backed_record_count: int = 0
    remaining_record_count: int = 0
    remaining_preference_count: int = 0
    remaining_revision_count: int = 0
    remaining_model_backed_record_count: int = 0
    provider_mix_ready: bool = False
    ready_for_operational_tuning: bool = False

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackCollectionPlanRead(BaseModel):
    target_record_count: int = 0
    current_record_count: int = 0
    remaining_record_count: int = 0
    target_preference_count: int = 0
    current_preference_count: int = 0
    remaining_preference_count: int = 0
    target_revision_count: int = 0
    current_revision_count: int = 0
    remaining_revision_count: int = 0
    target_model_backed_record_count: int = 0
    current_model_backed_record_count: int = 0
    remaining_model_backed_record_count: int = 0
    requires_new_sessions: bool = False
    minimum_new_session_count: int = 0
    requires_model_backed_sessions: bool = False
    minimum_new_model_backed_session_count: int = 0
    queued_session_candidate_count: int = 0
    model_backed_queued_session_candidate_count: int = 0
    non_model_backed_queued_session_candidate_count: int = 0
    needs_preference_labels: bool = False
    needs_revision_labels: bool = False

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackCollectionWorkbookSummaryRead(BaseModel):
    candidate_count: int = 0
    high_priority_count: int = 0
    model_backed_candidate_count: int = 0
    pending_count: int = 0
    completed_count: int = 0
    planned_feedback_record_count: int = 0
    planned_preference_label_count: int = 0
    planned_revision_label_count: int = 0
    new_session_task_count: int = 0
    model_backed_new_session_task_count: int = 0
    output_csv_path: str | None = None
    source_queue_path: str | None = None
    collection_plan: RuntimeFeedbackCollectionPlanRead = Field(
        default_factory=RuntimeFeedbackCollectionPlanRead
    )

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackDashboardRead(BaseModel):
    summary: RuntimeFeedbackDashboardSummaryRead = Field(
        default_factory=RuntimeFeedbackDashboardSummaryRead
    )
    distributions: RuntimeFeedbackDashboardDistributionsRead = Field(
        default_factory=RuntimeFeedbackDashboardDistributionsRead
    )
    collection_workbook_summary: RuntimeFeedbackCollectionWorkbookSummaryRead = Field(
        default_factory=RuntimeFeedbackCollectionWorkbookSummaryRead
    )
    result_quality_warning_labels: dict[str, str] = Field(default_factory=dict)
    failure_attribution_stage_catalog: list[
        FailureAttributionStageCatalogItemRead
    ] = Field(default_factory=list)
    trusted_observability_evidence_type_labels: dict[str, str] = Field(
        default_factory=trusted_observability_evidence_type_labels
    )
    trusted_observability_review_action_labels: dict[str, str] = Field(
        default_factory=trusted_observability_review_action_labels
    )
    trusted_observability_semantic_evidence_labels: dict[str, str] = Field(
        default_factory=trusted_observability_semantic_evidence_labels
    )
    trusted_observability_trace_failure_samples: list[str] = Field(default_factory=list)
    recent_comments: list[dict[str, Any]] = Field(default_factory=list)


class RuntimeFeedbackTrainingPackSummaryRead(BaseModel):
    feedback_record_count: int = 0
    preference_record_count: int = 0
    revision_record_count: int = 0
    supervised_mix_record_count: int = 0
    instruction_mix_record_count: int = 0
    chat_mix_record_count: int = 0
    visualization_override_record_count: int = 0
    accepted_count: int = 0
    needs_revision_count: int = 0
    helpful_rate: float = 0.0
    ready_for_preference_tuning: bool = False
    ready_for_revision_tuning: bool = False
    ready_for_supervised_mix_tuning: bool = False
    unmet_conditions: list[str] = Field(default_factory=list)
    fallback_record_count: int = 0
    repair_record_count: int = 0
    provider_distribution: dict[str, int] = Field(default_factory=dict)
    tag_distribution: dict[str, int] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackTrainingPackRead(BaseModel):
    summary: RuntimeFeedbackTrainingPackSummaryRead = Field(
        default_factory=RuntimeFeedbackTrainingPackSummaryRead
    )
    assets: dict[str, Any] = Field(default_factory=dict)


class TrainingOpsTrainingDataSummaryRead(BaseModel):
    synthetic_record_count: int = 0
    session_record_count: int = 0
    runtime_feedback_record_count: int = 0
    runtime_feedback_model_backed_record_count: int = 0
    runtime_feedback_model_backed_provider_count: int = 0
    demo_enterprise_record_count: int = 0
    combined_record_count: int = 0
    distillation_candidate_count: int = 0
    distilled_record_count: int = 0
    runtime_feedback_preference_count: int = 0
    runtime_feedback_revision_count: int = 0
    runtime_feedback_instruction_mix_count: int = 0
    runtime_feedback_chat_mix_count: int = 0
    runtime_feedback_supervised_mix_count: int = 0
    error_repair_record_count: int = 0
    demo_enterprise_error_repair_record_count: int = 0
    real_holdout_candidate_count: int = 0
    real_holdout_reviewed_count: int = 0
    real_holdout_approved_count: int = 0
    demo_enterprise_holdout_candidate_count: int = 0
    demo_enterprise_holdout_reviewed_count: int = 0
    demo_enterprise_holdout_approved_count: int = 0
    has_session_provider_trace: bool = False
    session_fallback_count: int = 0
    total_named_assets: int = 0

    model_config = ConfigDict(extra="allow")


class TrainingOpsTrainingReadinessSummaryRead(BaseModel):
    ready_for_training: bool = False
    bundle_kind: str = "unknown"
    variant: str = "unknown"
    train_count: int = 0
    valid_count: int = 0
    test_count: int = 0
    missing_required_modules: list[str] = Field(default_factory=list)
    gpu_ok: bool = False
    adapter_exact_match_rate: float = 0.0
    adapter_fallback_case_count: int = 0
    training_execution_report_available: bool = False
    latest_training_execution_confirmed: bool = False
    latest_training_run_label: str | None = None
    latest_training_global_step: int = 0
    latest_training_adapter_artifacts_ready: bool = False
    runtime_feedback_record_count: int = 0
    runtime_feedback_preference_count: int = 0
    runtime_feedback_revision_count: int = 0
    runtime_feedback_supervised_mix_count: int = 0
    runtime_feedback_instruction_mix_count: int = 0
    runtime_feedback_chat_mix_count: int = 0
    runtime_feedback_preference_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_revision_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_warning_code_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_warning_label_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    runtime_feedback_skipped_result_quality_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_trace_failure_record_count: int = 0
    runtime_feedback_trusted_observability_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    runtime_feedback_trusted_observability_coverage_clear: bool = True
    runtime_feedback_ready_for_tuning: bool = False
    runtime_feedback_ready_for_revision_tuning: bool = False
    runtime_feedback_ready_for_supervised_mix_tuning: bool = False

    model_config = ConfigDict(extra="allow")


class TrainingOpsProjectReadinessSummaryRead(BaseModel):
    system_verify_ok: bool = False
    training_ready: bool = False
    training_missing_required_modules: list[str] = Field(default_factory=list)
    combined_train_count: int = 0
    adapter_exact_match_rate: float = 0.0
    adapter_fallback_case_count: int = 0
    latest_training_execution_confirmed: bool = False
    latest_training_run_label: str | None = None
    latest_training_global_step: int = 0
    latest_training_adapter_artifacts_ready: bool = False
    runtime_feedback_preference_count: int = 0
    runtime_feedback_revision_count: int = 0
    runtime_feedback_supervised_mix_count: int = 0
    runtime_feedback_instruction_mix_count: int = 0
    runtime_feedback_chat_mix_count: int = 0
    runtime_feedback_training_pack_ready_for_tuning: bool = False
    runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: int = 0
    runtime_feedback_training_pack_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    runtime_feedback_training_pack_trusted_observability_coverage_clear: bool = True
    runtime_feedback_provider_mix_ready: bool = False
    runtime_feedback_model_backed_record_count: int = 0
    runtime_feedback_target_model_backed_record_count: int = 0
    runtime_feedback_remaining_model_backed_record_count: int = 0
    runtime_feedback_collection_plan_queued_session_candidate_count: int = 0
    runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: int = 0
    runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: int = 0
    runtime_feedback_collection_plan_requires_new_sessions: bool = False
    runtime_feedback_collection_plan_minimum_new_session_count: int = 0
    runtime_feedback_collection_plan_requires_model_backed_sessions: bool = False
    runtime_feedback_collection_plan_minimum_new_model_backed_session_count: int = 0
    runtime_feedback_collection_plan_remaining_record_count: int = 0
    runtime_feedback_collection_plan_remaining_preference_count: int = 0
    runtime_feedback_collection_plan_remaining_revision_count: int = 0
    runtime_feedback_collection_plan_needs_preference_labels: bool = False
    runtime_feedback_collection_plan_needs_revision_labels: bool = False
    runtime_feedback_trusted_observability_observed_record_count: int = 0
    runtime_feedback_trusted_observability_missing_record_count: int = 0
    runtime_feedback_trusted_observability_observed_rate: float = 0.0
    runtime_feedback_trusted_observability_coverage_clear: bool = True
    runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_trace_failure_record_count: int = 0
    runtime_feedback_trusted_observability_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    runtime_feedback_result_quality_feedback_record_count: int = 0
    runtime_feedback_result_quality_needs_review_record_count: int = 0
    runtime_feedback_result_quality_review_action_record_count: int = 0
    runtime_feedback_result_quality_review_clear: bool = True
    runtime_feedback_preference_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_revision_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_warning_code_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_warning_label_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    runtime_feedback_skipped_result_quality_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    runtime_feedback_result_quality_quarantine_clear: bool = True
    runtime_feedback_ready_for_operational_tuning: bool = False
    runtime_feedback_ready_for_tuning: bool = False
    runtime_feedback_ready_for_revision_tuning: bool = False
    runtime_feedback_ready_for_supervised_mix_tuning: bool = False
    real_holdout_target_unique_question_count: int = 0
    real_holdout_pending_count: int = 0
    real_holdout_historical_pending_count: int = 0
    real_holdout_current_review_pool_available: bool = False
    real_holdout_current_review_pool_candidate_count: int = 0
    real_holdout_current_review_pool_pending_count: int = 0
    real_holdout_current_review_pool_invalid_approved_count: int = 0
    real_holdout_current_review_pool_evaluation_ready: bool = False
    real_holdout_cleanup_queue_count: int = 0
    real_holdout_cleanup_queue_unique_question_count: int = 0
    real_holdout_cleanup_queue_pending_count: int = 0
    real_holdout_cleanup_queue_resolved_count: int = 0
    real_holdout_cleanup_queue_excluded_count: int = 0
    real_holdout_cleanup_suggested_resolved_count: int = 0
    real_holdout_cleanup_suggested_excluded_count: int = 0
    real_holdout_cleanup_manual_review_count: int = 0
    real_holdout_sync_conflict_overlap_count: int = 0
    real_holdout_sync_orphaned_review_count: int = 0
    real_holdout_unarchived_orphaned_review_count: int = 0
    real_holdout_orphaned_review_archive_clear: bool = True
    demo_holdout_pending_count: int = 0
    real_holdout_invalid_approved_count: int = 0
    demo_holdout_invalid_approved_count: int = 0
    contract_count: int = 0
    combined_record_count: int = 0
    mapping_raw_coverage_rate: float = 0.0
    mapping_analytics_coverage_rate: float = 0.0
    runtime_feedback_record_count: int = 0
    runtime_feedback_gap_blocker_count: int = 0
    runtime_feedback_gap_blockers: list[str] = Field(default_factory=list)
    runtime_feedback_helpful_rate: float = 0.0
    runtime_feedback_accepted_rate: float = 0.0

    model_config = ConfigDict(extra="allow")


class TrainingOpsRuntimeFeedbackGapSummaryRead(BaseModel):
    session_count: int = 0
    feedback_record_count: int = 0
    feedback_linked_session_count: int = 0
    feedback_coverage_rate: float = 0.0
    uncovered_session_count: int = 0
    unique_question_count: int = 0
    model_backed_session_count: int = 0
    model_backed_unique_question_count: int = 0
    model_backed_feedback_session_count: int = 0
    model_backed_feedback_coverage_rate: float = 0.0
    model_backed_uncovered_session_count: int = 0
    model_backed_feedback_record_count: int = 0
    preference_record_count: int = 0
    revision_record_count: int = 0
    target_record_count: int = 0
    target_preference_count: int = 0
    target_revision_count: int = 0
    target_model_backed_record_count: int = 0
    remaining_record_count: int = 0
    remaining_preference_count: int = 0
    remaining_revision_count: int = 0
    remaining_model_backed_record_count: int = 0
    result_quality_feedback_record_count: int = 0
    result_quality_needs_review_record_count: int = 0
    result_quality_warning_code_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    result_quality_warning_label_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    result_quality_review_clear: bool = True
    trusted_observability_observed_record_count: int = 0
    trusted_observability_missing_record_count: int = 0
    trusted_observability_observed_rate: float = 0.0
    trusted_observability_coverage_clear: bool = True
    trusted_observability_evidence_type_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    trusted_observability_missing_evidence_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    trusted_observability_semantic_evidence_record_count: int = 0
    trusted_observability_semantic_evidence_count_distribution: dict[str, int] = (
        Field(default_factory=dict)
    )
    ready_for_operational_tuning: bool = False

    model_config = ConfigDict(extra="allow")


class TrainingOpsDataGovernanceSummaryRead(BaseModel):
    contract_count: int = 0
    synthetic_record_count: int = 0
    session_record_count: int = 0
    runtime_feedback_record_count: int = 0
    demo_enterprise_record_count: int = 0
    combined_record_count: int = 0
    real_holdout_candidate_count: int = 0
    real_holdout_reviewed_count: int = 0
    real_holdout_approved_count: int = 0
    real_holdout_invalid_approved_count: int = 0
    demo_holdout_candidate_count: int = 0
    demo_holdout_reviewed_count: int = 0
    demo_holdout_approved_count: int = 0
    demo_holdout_invalid_approved_count: int = 0
    mapping_raw_coverage_rate: float = 0.0
    mapping_analytics_coverage_rate: float = 0.0

    model_config = ConfigDict(extra="allow")


class TrainingOpsHoldoutReviewSummaryRead(BaseModel):
    real_candidate_count: int = 0
    real_pending_count: int = 0
    real_invalid_approved_count: int = 0
    real_evaluation_ready: bool = False
    real_current_review_pool_candidate_count: int = 0
    real_current_review_pool_pending_count: int = 0
    real_current_review_pool_invalid_approved_count: int = 0
    real_current_review_pool_evaluation_ready: bool = False
    real_cleanup_queue_count: int = 0
    real_cleanup_queue_unique_question_count: int = 0
    real_cleanup_queue_pending_count: int = 0
    real_cleanup_queue_resolved_count: int = 0
    real_cleanup_queue_excluded_count: int = 0
    real_cleanup_suggested_resolved_count: int = 0
    real_cleanup_suggested_excluded_count: int = 0
    real_cleanup_manual_review_count: int = 0
    real_sync_conflict_overlap_count: int = 0
    real_sync_orphaned_review_count: int = 0
    real_sync_new_candidate_count: int = 0
    real_rebased_candidate_count: int = 0
    real_rebased_excluded_candidate_count: int = 0
    real_rebased_orphaned_review_count: int = 0
    real_unarchived_orphaned_review_count: int = 0
    real_orphaned_review_archive_clear: bool = True
    real_placeholder_input_count: int = 0
    real_placeholder_resolution_pending_count: int = 0
    demo_candidate_count: int = 0
    demo_pending_count: int = 0
    demo_invalid_approved_count: int = 0
    demo_evaluation_ready: bool = False

    model_config = ConfigDict(extra="allow")


class TrainingOpsHoldoutGapSummaryRead(BaseModel):
    session_export_count: int = 0
    session_unique_question_count: int = 0
    provider_count: int = 0
    real_candidate_model_backed_unique_question_count: int = 0
    model_backed_unique_question_count: int = 0
    model_backed_unique_question_source: str = ""
    real_target_count: int = 0
    real_approved_count: int = 0
    real_approved_unique_question_count: int = 0
    real_approved_model_backed_unique_question_count: int = 0
    real_approved_duplicate_question_count: int = 0
    real_remaining_to_target: int = 0
    real_source_sufficient: bool = False
    real_source_gap: int = 0
    real_blocked: bool = False
    real_placeholder_count: int = 0
    real_pending_resolution_count: int = 0
    real_context_bound_candidate_count: int = 0
    real_context_bound_unique_question_count: int = 0
    real_standalone_ready_unique_question_count: int = 0
    real_standalone_ready_source_gap: int = 0
    real_derived_candidate_count: int = 0
    real_derived_unique_question_count: int = 0
    real_derived_model_backed_unique_question_count: int = 0
    real_invalid_derived_candidate_count: int = 0
    real_invalid_derived_candidate_reason_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    real_candidate_included_count: int = 0
    real_candidate_included_unique_question_count: int = 0
    real_candidate_skipped_non_model_backed_count: int = 0
    real_candidate_skipped_duplicate_count: int = 0
    real_excluded_context_candidate_count: int = 0
    real_pending_context_cleanup_count: int = 0
    missing_session_export_dir_count: int = 0
    missing_session_export_dirs: list[str] = Field(default_factory=list)
    demo_target_count: int = 0
    demo_approved_count: int = 0
    demo_approved_unique_question_count: int = 0
    demo_approved_duplicate_question_count: int = 0
    demo_remaining_to_target: int = 0
    demo_source_sufficient: bool = False
    demo_source_gap: int = 0
    demo_blocked: bool = False
    demo_placeholder_count: int = 0
    real_source_collection_plan: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")


class TrainingOpsInsightEvidenceCalibrationSummaryRead(BaseModel):
    case_count: int = 0
    passed_case_count: int = 0
    pass_rate: float = 0.0
    total_item_count: int = 0
    supported_item_count: int = 0
    overall_supported_rate: float = 0.0
    downgraded_item_count: int = 0

    model_config = ConfigDict(extra="allow")


class TrainingOpsModelRouteCalibrationSummaryRead(BaseModel):
    backend: str = ""
    case_count: int = 0
    api_case_count: int = 0
    local_case_count: int = 0
    fallback_case_count: int = 0
    local_llm_route_score_max: int = 0
    hybrid_strong_model_threshold: int = 0
    local_hybrid_strong_model_threshold: int = 0

    model_config = ConfigDict(extra="allow")


class TrainingOpsLLMDataPolicySummaryRead(BaseModel):
    audited_event_count: int = 0
    compliant_event_count: int = 0
    violation_count: int = 0
    warn_event_count: int = 0
    block_event_count: int = 0
    policy_hit_event_count: int = 0
    last_checked_at: datetime | None = None
    last_violation_at: datetime | None = None

    model_config = ConfigDict(extra="allow")


class TrainingOpsGuidanceCommandRead(BaseModel):
    label: str = ""
    command: str = ""
    reason: str = ""

    model_config = ConfigDict(extra="allow")


class TrainingOpsGuidanceRead(BaseModel):
    readiness_score: int = 0
    severity: str = "low"
    blocker_count: int = 0
    blockers: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    recommended_commands: list[TrainingOpsGuidanceCommandRead] = Field(
        default_factory=list
    )

    model_config = ConfigDict(extra="allow")


class TrainingOpsReportEntryRead(BaseModel):
    key: str = ""
    label: str = ""
    kind: str = ""
    path: str = ""
    exists: bool = False
    updated_at: str | None = None
    generated_at: str | None = None
    source_revision: str | None = None
    filename: str = ""
    size_bytes: int = 0
    download_path: str | None = None
    markdown_download_path: str | None = None
    markdown_filename: str | None = None

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class RuntimeFeedbackHandoffEvidenceSummaryRead(BaseModel):
    record_count: int = 0
    helpful_rate: float = 0.0
    accepted_rate: float = 0.0
    preference_record_count: int = 0
    revision_record_count: int = 0
    supervised_mix_record_count: int = 0
    trusted_observability_observed_record_count: int = 0
    trusted_observability_observed_rate: float = 0.0
    trusted_observability_missing_record_count: int = 0
    trusted_observability_coverage_clear: bool = True
    trusted_observability_semantic_evidence_record_count: int = 0
    trusted_observability_evidence_type_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    trusted_observability_missing_evidence_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    trusted_observability_review_action_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    trusted_observability_semantic_evidence_count_distribution: dict[str, int] = (
        Field(default_factory=dict)
    )
    trusted_observability_trace_failure_record_count: int = 0
    trusted_observability_trace_failure_samples: list[str] = Field(default_factory=list)
    result_quality_feedback_record_count: int = 0
    result_quality_needs_review_record_count: int = 0
    result_quality_review_action_record_count: int = 0
    result_quality_review_clear: bool = True
    result_quality_warning_code_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    result_quality_warning_label_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    result_quality_review_action_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    failed_trace_stage_distribution: dict[FailureAttributionStage, int] = Field(
        default_factory=dict
    )

    model_config = ConfigDict(extra="allow")


class RuntimeFeedbackHandoffRead(BaseModel):
    exported_at: datetime
    briefing: RuntimeFeedbackBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: RuntimeFeedbackHandoffEvidenceSummaryRead = Field(
        default_factory=RuntimeFeedbackHandoffEvidenceSummaryRead
    )


class TrainingOpsSummaryRead(BaseModel):
    summary: TrainingOpsSummaryMetricsRead = Field(
        default_factory=TrainingOpsSummaryMetricsRead
    )
    training_data_summary: TrainingOpsTrainingDataSummaryRead = Field(
        default_factory=TrainingOpsTrainingDataSummaryRead
    )
    training_readiness_summary: TrainingOpsTrainingReadinessSummaryRead = Field(
        default_factory=TrainingOpsTrainingReadinessSummaryRead
    )
    project_readiness_summary: TrainingOpsProjectReadinessSummaryRead = Field(
        default_factory=TrainingOpsProjectReadinessSummaryRead
    )
    runtime_feedback_summary: RuntimeFeedbackDashboardSummaryRead = Field(
        default_factory=RuntimeFeedbackDashboardSummaryRead
    )
    runtime_feedback_gap_summary: TrainingOpsRuntimeFeedbackGapSummaryRead = Field(
        default_factory=TrainingOpsRuntimeFeedbackGapSummaryRead
    )
    runtime_feedback_collection_workbook_summary: RuntimeFeedbackCollectionWorkbookSummaryRead = (
        Field(default_factory=RuntimeFeedbackCollectionWorkbookSummaryRead)
    )
    data_governance_summary: TrainingOpsDataGovernanceSummaryRead = Field(
        default_factory=TrainingOpsDataGovernanceSummaryRead
    )
    holdout_review_summary: TrainingOpsHoldoutReviewSummaryRead = Field(
        default_factory=TrainingOpsHoldoutReviewSummaryRead
    )
    holdout_gap_summary: TrainingOpsHoldoutGapSummaryRead = Field(
        default_factory=TrainingOpsHoldoutGapSummaryRead
    )
    insight_evidence_calibration_summary: TrainingOpsInsightEvidenceCalibrationSummaryRead = Field(
        default_factory=TrainingOpsInsightEvidenceCalibrationSummaryRead
    )
    model_route_calibration_summary: TrainingOpsModelRouteCalibrationSummaryRead = Field(
        default_factory=TrainingOpsModelRouteCalibrationSummaryRead
    )
    llm_data_policy_summary: TrainingOpsLLMDataPolicySummaryRead = Field(
        default_factory=TrainingOpsLLMDataPolicySummaryRead
    )
    result_quality_warning_labels: dict[str, str] = Field(default_factory=dict)
    failure_attribution_stage_catalog: list[
        FailureAttributionStageCatalogItemRead
    ] = Field(default_factory=list)
    trusted_observability_evidence_type_labels: dict[str, str] = Field(
        default_factory=trusted_observability_evidence_type_labels
    )
    trusted_observability_review_action_labels: dict[str, str] = Field(
        default_factory=trusted_observability_review_action_labels
    )
    trusted_observability_semantic_evidence_labels: dict[str, str] = Field(
        default_factory=trusted_observability_semantic_evidence_labels
    )
    reports: dict[str, TrainingOpsReportEntryRead] = Field(default_factory=dict)
    guidance: TrainingOpsGuidanceRead = Field(default_factory=TrainingOpsGuidanceRead)


class TrainingOpsBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    report_targets: list[dict[str, str]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class TrainingOpsHandoffEvidenceSummaryRead(BaseModel):
    readiness_score: int = 0
    blocker_count: int = 0
    combined_record_count: int = 0
    runtime_feedback_record_count: int = 0
    runtime_feedback_result_quality_quarantine_clear: bool = False
    runtime_feedback_skipped_result_quality_needs_review_count: int = 0
    runtime_feedback_skipped_result_quality_warning_code_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_warning_label_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_trusted_observability_missing_record_count: int = 0
    runtime_feedback_trusted_observability_coverage_clear: bool = True
    runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_coverage_clear: bool = True
    runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: int = 0
    runtime_feedback_training_pack_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    runtime_feedback_training_pack_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    runtime_feedback_skipped_result_quality_trace_failure_samples: list[str] = Field(
        default_factory=list
    )
    release_scorecard_runtime_feedback_collection_gap_status: str = "missing"
    release_scorecard_runtime_feedback_collection_gap_blocker_count: int = 0
    release_scorecard_runtime_feedback_collection_gap_blockers: list[str] = Field(
        default_factory=list
    )
    release_scorecard_runtime_feedback_collection_gap_clear: bool = True
    release_scorecard_runtime_feedback_result_quality_status: str = "missing"
    release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_missing_record_count: int = (
        0
    )
    release_scorecard_runtime_feedback_trusted_observability_coverage_clear: bool = True
    release_scorecard_runtime_feedback_trusted_observability_status: str = "missing"
    release_scorecard_runtime_feedback_trusted_observability_message: str = ""
    release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_result_quality_feedback_count: int = 0
    release_scorecard_runtime_feedback_result_quality_needs_review_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_action_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_clear: bool = False
    release_scorecard_runtime_feedback_quarantined_needs_review_count: int = 0
    release_scorecard_runtime_feedback_warning_code_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    release_scorecard_runtime_feedback_warning_label_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    release_scorecard_runtime_feedback_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_result_quality_quarantine_clear: bool = False
    release_scorecard_runtime_feedback_result_quality_review_count: int = 0
    adapter_exact_match_rate: float = 0.0
    adapter_fallback_case_count: int = 0
    latest_training_execution_confirmed: bool = False
    latest_training_global_step: int = 0
    real_holdout_pending_count: int = 0
    real_holdout_historical_pending_count: int = 0
    real_holdout_current_review_pool_candidate_count: int = 0
    real_holdout_cleanup_queue_count: int = 0
    real_holdout_cleanup_queue_pending_count: int = 0
    real_holdout_cleanup_suggested_resolved_count: int = 0
    real_holdout_cleanup_suggested_excluded_count: int = 0
    real_holdout_sync_conflict_overlap_count: int = 0
    insight_evidence_calibration_case_count: int = 0
    insight_evidence_calibration_pass_rate: float = 0.0
    insight_evidence_calibration_downgraded_item_count: int = 0
    llm_policy_audited_event_count: int = 0
    llm_policy_violation_count: int = 0
    llm_policy_warn_event_count: int = 0
    llm_policy_block_event_count: int = 0
    llm_policy_hit_event_count: int = 0
    model_route_calibration_case_count: int = 0
    model_route_fallback_case_count: int = 0

    model_config = ConfigDict(extra="allow")


class TrainingOpsHandoffRead(BaseModel):
    exported_at: datetime
    briefing: TrainingOpsBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    report_targets: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: TrainingOpsHandoffEvidenceSummaryRead = Field(
        default_factory=TrainingOpsHandoffEvidenceSummaryRead
    )


class AccessControlSummaryRead(BaseModel):
    exported_at: datetime
    current_actor: dict[str, Any] = Field(default_factory=dict)
    overview: dict[str, Any] = Field(default_factory=dict)
    llm_data_policy: dict[str, Any] = Field(default_factory=dict)
    security_baseline: dict[str, Any] = Field(default_factory=dict)
    role_matrix: list[dict[str, Any]] = Field(default_factory=list)
    datasource_policies: list[dict[str, Any]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)


class AccessControlBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class AccessControlHandoffEvidenceSummaryRead(BaseModel):
    datasource_count: int = 0
    active_datasource_count: int = 0
    semantic_ready_count: int = 0
    datasource_without_semantic_count: int = 0
    datasource_without_role_policy_count: int = 0
    datasource_without_sensitive_policy_count: int = 0
    policy_count: int = 0
    scoped_role_count: int = 0
    filter_count: int = 0
    business_user_policy_count: int = 0
    sensitive_field_count: int = 0
    masked_sensitive_field_count: int = 0
    denied_sensitive_field_count: int = 0
    invalid_policy_count: int = 0
    access_audit_log_count: int = 0
    last_access_audit_at: datetime | None = None
    llm_policy_audited_event_count: int = 0
    llm_policy_compliant_event_count: int = 0
    llm_policy_violation_count: int = 0
    llm_policy_last_checked_at: datetime | None = None
    security_baseline_ready: bool = False
    security_baseline_check_count: int = 0
    security_baseline_ready_check_count: int = 0
    configured_auth_mode: str | None = None
    auth_mode: str = ""
    client_header_auth_enabled: bool = False
    demo_session_available: bool = False
    current_actor_role: str = ""
    current_actor_label: str = ""
    current_actor_workspace_count: int = 0
    current_actor_scoped_datasource_count: int = 0
    current_actor_scoped_filter_count: int = 0
    role_matrix_role_count: int = 0

    model_config = ConfigDict(extra="allow")


class AccessControlHandoffRead(BaseModel):
    exported_at: datetime
    briefing: AccessControlBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: AccessControlHandoffEvidenceSummaryRead = Field(
        default_factory=AccessControlHandoffEvidenceSummaryRead
    )


class TaskCenterSummaryRead(BaseModel):
    exported_at: datetime
    current_actor: dict[str, Any] = Field(default_factory=dict)
    overview: dict[str, Any] = Field(default_factory=dict)
    recent_tasks: list[dict[str, Any]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)


class TaskCenterBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class TaskCenterHandoffEvidenceSummaryRead(BaseModel):
    visible_task_count: int = 0
    pending_count: int = 0
    running_count: int = 0
    succeeded_count: int = 0
    failed_count: int = 0
    queue_count: int = 0
    query_execution_count: int = 0
    monitor_rule_run_count: int = 0
    avg_completion_ms: int | None = None
    last_task_created_at: datetime | None = None
    last_finished_task_at: datetime | None = None
    last_failed_task_id: str | None = None
    last_failed_task_type: str | None = None
    last_failed_error: str | None = None
    failed_without_error_detail_count: int = 0
    current_actor_role: str = ""
    current_actor_visible_task_count: int = 0
    current_actor_running_count: int = 0
    current_actor_failed_count: int = 0
    recent_task_count: int = 0

    model_config = ConfigDict(extra="allow")


class TaskCenterHandoffRead(BaseModel):
    exported_at: datetime
    briefing: TaskCenterBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: TaskCenterHandoffEvidenceSummaryRead = Field(
        default_factory=TaskCenterHandoffEvidenceSummaryRead
    )


class DeliveryCenterSummaryRead(BaseModel):
    exported_at: datetime
    current_actor: dict[str, Any] = Field(default_factory=dict)
    overview: DeliveryCenterOverviewRead = Field(default_factory=DeliveryCenterOverviewRead)
    result_quality_warning_labels: dict[str, str] = Field(default_factory=dict)
    failure_attribution_stage_catalog: list[
        FailureAttributionStageCatalogItemRead
    ] = Field(default_factory=list)
    trusted_observability_evidence_type_labels: dict[str, str] = Field(
        default_factory=trusted_observability_evidence_type_labels
    )
    trusted_observability_review_action_labels: dict[str, str] = Field(
        default_factory=trusted_observability_review_action_labels
    )
    trusted_observability_semantic_evidence_labels: dict[str, str] = Field(
        default_factory=trusted_observability_semantic_evidence_labels
    )
    security_baseline: dict[str, Any] = Field(default_factory=dict)
    acceptance_checks: list[dict[str, Any]] = Field(default_factory=list)
    report_snapshots: list[dict[str, Any]] = Field(default_factory=list)
    documentation_assets: list[dict[str, Any]] = Field(default_factory=list)
    snapshot_drift: list[dict[str, Any]] = Field(default_factory=list)
    report_metadata_gaps: dict[str, Any] = Field(default_factory=dict)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)


class DeliveryCenterBriefingRead(BaseModel):
    exported_at: datetime
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_commands: list[dict[str, str]] = Field(default_factory=list)
    documentation_targets: list[dict[str, str]] = Field(default_factory=list)
    report_targets: list[dict[str, str]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class DeliveryCenterHandoffEvidenceSummaryRead(BaseModel):
    delivery_ready: bool = False
    full_verify_ok: bool = False
    system_verify_ok: bool = False
    full_verify_failed_gates: list[str] = Field(default_factory=list)
    acceptance_check_count: int = 0
    acceptance_passed_count: int = 0
    report_snapshot_count: int = 0
    documentation_asset_count: int = 0
    snapshot_drift_count: int = 0
    stale_report_count: int = 0
    report_missing_generated_at_count: int = 0
    report_missing_revision_count: int = 0
    report_revision_mismatch_count: int = 0
    security_baseline_ready: bool = False
    security_baseline_check_count: int = 0
    security_baseline_ready_check_count: int = 0
    latest_training_execution_state_observed: bool = False
    latest_training_execution_evidence_observed: bool = False
    latest_training_execution_confirmed: bool = False
    full_verify_release_scorecard_ready: bool | None = None
    full_verify_release_scorecard_status: str = "missing"
    full_verify_release_scorecard_blocker_count: int = 0
    full_verify_release_scorecard_blockers: list[str] = Field(default_factory=list)
    full_verify_release_scorecard_review_note_count: int = 0
    full_verify_release_scorecard_review_notes: list[str] = Field(default_factory=list)
    full_verify_release_scorecard_recommended_actions: list[dict[str, str]] = Field(
        default_factory=list
    )
    release_scorecard_recommended_actions: list[dict[str, str]] = Field(
        default_factory=list
    )
    full_verify_release_scorecard_real_holdout_target_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_source_gap: int = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_available: bool = (
        False
    )
    full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_pending_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count: (
        int
    ) = 0
    full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready: (
        bool
    ) = False
    full_verify_release_scorecard_real_approved_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_candidate_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_standalone_ready_unique_question_count: int = 0
    full_verify_release_scorecard_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_model_backed_unique_question_source: str = ""
    full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: int = 0
    full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke: bool = False
    full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports: bool = False
    full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap: bool = False
    full_verify_release_scorecard_runtime_feedback_gap_blocker_count: int = 0
    full_verify_release_scorecard_runtime_feedback_gap_blockers: list[str] = Field(
        default_factory=list
    )
    full_verify_release_scorecard_runtime_feedback_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_provider_mix_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_db_refresh_message: str = ""
    full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_system_database_driver: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_system_database_database: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_export_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_export_preference_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_export_revision_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count: int = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: int = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: (
        int
    ) = 0
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message: (
        str
    ) = ""
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: (
        str
    ) = ""
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model: (
        str | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: (
        bool | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: (
        int | None
    ) = None
    full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: (
        str | int | None
    ) = None
    release_scorecard_runtime_feedback_result_quality_status: str = "missing"
    release_scorecard_runtime_feedback_result_quality_message: str = ""
    release_scorecard_runtime_feedback_result_quality_feedback_count: int = 0
    release_scorecard_runtime_feedback_result_quality_needs_review_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_action_count: int = 0
    release_scorecard_runtime_feedback_result_quality_review_clear: bool = True
    release_scorecard_runtime_feedback_quarantined_needs_review_count: int = 0
    release_scorecard_runtime_feedback_collection_gap_status: str = "missing"
    release_scorecard_runtime_feedback_collection_gap_blocker_count: int = 0
    release_scorecard_runtime_feedback_collection_gap_blockers: list[str] = Field(
        default_factory=list
    )
    release_scorecard_runtime_feedback_collection_gap_message: str = ""
    release_scorecard_runtime_feedback_collection_gap_clear: bool = True
    release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: (
        int
    ) = 0
    release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_record_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_preference_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_remaining_revision_count: int = 0
    release_scorecard_runtime_feedback_collection_plan_needs_preference_labels: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_plan_needs_revision_labels: bool = (
        False
    )
    release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: int = 0
    release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: int = 0
    release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: int = 0
    release_scorecard_runtime_feedback_warning_code_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_warning_label_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_missing_record_count: int = (
        0
    )
    release_scorecard_runtime_feedback_trusted_observability_coverage_clear: bool = True
    release_scorecard_runtime_feedback_trusted_observability_status: str = "missing"
    release_scorecard_runtime_feedback_trusted_observability_message: str = ""
    release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count: int = 0
    release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear: bool = (
        True
    )
    release_scorecard_runtime_feedback_training_pack_trusted_observability_status: str = (
        "missing"
    )
    release_scorecard_runtime_feedback_training_pack_trusted_observability_message: str = (
        ""
    )
    release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution: dict[
        str, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count: int = 0
    release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples: list[
        str
    ] = Field(default_factory=list)
    release_scorecard_runtime_feedback_failed_trace_stage_distribution: dict[
        FailureAttributionStage, int
    ] = Field(default_factory=dict)
    release_scorecard_runtime_feedback_result_quality_quarantine_clear: bool = True
    release_scorecard_runtime_feedback_result_quality_review_count: int = 0
    release_scorecard_runtime_feedback_quality_gate_clear: bool = True
    release_scorecard_runtime_feedback_model_backed_preflight_ready: bool | None = None
    release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: (
        str | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_message: str = ""
    release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint: str = ""
    release_scorecard_runtime_feedback_model_backed_preflight_local_model: (
        str | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable: (
        bool | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: (
        int | None
    ) = None
    release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: (
        str | int | None
    ) = None
    runtime_feedback_export_db_refresh_ok: bool | None = None
    runtime_feedback_export_db_refresh_error_type: str | None = None
    runtime_feedback_export_db_refresh_message: str = ""
    runtime_feedback_export_system_database_url_redacted: str | None = None
    runtime_feedback_export_system_database_driver: str | None = None
    runtime_feedback_export_system_database_database: str | None = None
    runtime_feedback_export_record_count: int = 0
    runtime_feedback_export_preference_record_count: int = 0
    runtime_feedback_export_revision_record_count: int = 0
    real_holdout_source_sufficient: bool | None = None
    real_holdout_target_unique_question_count: int = 0
    real_holdout_source_gap: int = 0
    demo_holdout_source_sufficient: bool | None = None
    demo_holdout_source_gap: int = 0
    real_approved_model_backed_unique_question_count: int = 0
    real_candidate_model_backed_unique_question_count: int = 0
    model_backed_unique_question_count: int = 0
    model_backed_unique_question_source: str = ""
    real_candidate_included_count: int = 0
    real_candidate_included_unique_question_count: int = 0
    real_candidate_skipped_non_model_backed_count: int = 0
    real_candidate_skipped_duplicate_count: int = 0
    real_invalid_derived_candidate_count: int = 0
    real_invalid_derived_candidate_reason_distribution: dict[str, int] = Field(
        default_factory=dict
    )
    real_holdout_standalone_ready_unique_question_count: int = 0
    real_holdout_standalone_ready_source_gap: int = 0
    real_holdout_collection_plan_target_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_current_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_remaining_model_backed_unique_question_count: int = 0
    real_holdout_collection_plan_current_session_unique_question_count: int = 0
    real_holdout_collection_plan_session_only_smoke_target_record_count: int = 0
    real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: int = 0
    real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: int = 0
    real_holdout_collection_plan_requires_additional_question_collection_after_smoke: bool = False
    real_holdout_collection_plan_requires_model_backed_session_exports: bool = False
    real_holdout_collection_plan_candidate_refresh_can_clear_gap: bool = False
    real_holdout_sync_orphaned_review_count: int = 0
    real_holdout_unarchived_orphaned_review_count: int = 0
    real_holdout_orphaned_review_archive_clear: bool = True
    missing_session_export_dir_count: int = 0
    missing_session_export_dirs: list[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="allow")


class DeliveryCenterHandoffRead(BaseModel):
    exported_at: datetime
    briefing: DeliveryCenterBriefingRead
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
    evidence_summary: DeliveryCenterHandoffEvidenceSummaryRead = Field(
        default_factory=DeliveryCenterHandoffEvidenceSummaryRead
    )
