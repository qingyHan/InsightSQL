"""training-ops API 测试。

覆盖训练运营摘要、简报、交接、刷新运行、报告下载和归档导出端点。

职责边界：验证 training-ops API 层对服务依赖、报告产物、导出归档和状态摘要的
路由契约。
不覆盖：离线训练资产生成脚本的全部数据加工规则，也不执行真实训练流程。
"""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.routes import training_ops as training_ops_route
from app.application.training_ops import TrainingOpsService
from app.application.training_ops.dependencies import TrainingOpsBuilderDependencies
from app.application.training_ops.paths import TRAINING_OPS_PATHS, TrainingOpsPaths
from app.core.database import SessionLocal
from app.main import app
from app.models.db import AuditLogModel
from app.models.enums import AuditEntityType
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS


def _build_training_ops_paths(root: Path) -> TrainingOpsPaths:
    reports = root / "modeling" / "reports"
    return TrainingOpsPaths(
        root=root,
        training_data_report=reports / "training-data-report-latest.json",
        training_readiness_report=reports / "training-readiness-bundle-latest.json",
        project_readiness_report=reports / "project-readiness-report-latest.json",
        training_ops_refresh_report=reports / "training-ops-refresh-latest.json",
        runtime_feedback_dashboard=reports / "runtime-feedback-dashboard-latest.json",
        runtime_feedback_gap_report=reports / "runtime-feedback-gap-report-latest.json",
        runtime_feedback_training_pack=reports / "runtime-feedback-training-pack-latest.json",
        runtime_feedback_collection_workbook_manifest=(
            root
            / "datasets"
            / "labels"
            / "runtime_feedback"
            / "runtime_feedback_collection_workbook_manifest.json"
        ),
        data_governance_report=reports / "data-governance-report-latest.json",
        holdout_review_dashboard=reports / "holdout-review-dashboard-latest.json",
        holdout_gap_report=reports / "holdout-gap-report-latest.json",
        training_execution_report=reports / "combined-training-execution-report-latest.json",
        release_scorecard_report=reports / "release-scorecard-latest.json",
        insight_evidence_calibration_report=reports / "insight-evidence-calibration-latest.json",
        model_route_calibration_report=reports / "model-route-calibration-latest.json",
    )


def _copy_training_ops_artifacts(paths: TrainingOpsPaths) -> None:
    for key, (_label, source_path) in TRAINING_OPS_PATHS.report_paths.items():
        target_path = paths.report_paths[key][1]
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if source_path.exists():
            shutil.copy2(source_path, target_path)
        markdown_source_path = source_path.with_suffix(".md")
        markdown_target_path = target_path.with_suffix(".md")
        if markdown_source_path.exists():
            shutil.copy2(markdown_source_path, markdown_target_path)

    training_data_payload = json.loads(paths.training_data_report.read_text(encoding="utf-8"))
    training_data_payload["_test_artifact_root"] = str(paths.root)
    paths.training_data_report.write_text(
        json.dumps(training_data_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    runtime_feedback_dashboard_markdown = paths.runtime_feedback_dashboard.with_suffix(".md")
    runtime_feedback_dashboard_markdown.write_text(
        runtime_feedback_dashboard_markdown.read_text(encoding="utf-8")
        + f"\n\nTEST_ARTIFACT_ROOT: {paths.root}\n",
        encoding="utf-8",
    )


def _build_training_ops_service(paths: TrainingOpsPaths) -> TrainingOpsService:
    service = TrainingOpsService(refresh_runner=lambda: {"summary": {"refreshed": True}})
    service.dependencies = TrainingOpsBuilderDependencies(
        paths=paths,
        report_paths=paths.report_paths,
        training_artifact_store=service.training_artifact_store,
        operational_export_service=service.operational_export_service,
        llm_data_policy_service=service.llm_data_policy_service,
    )
    return service


@pytest.fixture(autouse=True)
def isolated_training_ops_service(tmp_path: Path):
    paths = _build_training_ops_paths(tmp_path)
    _copy_training_ops_artifacts(paths)
    service = _build_training_ops_service(paths)
    app.dependency_overrides[training_ops_route.get_training_ops_service] = lambda: service
    try:
        yield paths
    finally:
        app.dependency_overrides.pop(training_ops_route.get_training_ops_service, None)


def _write_runtime_feedback_gap_csv_fixtures(paths: TrainingOpsPaths) -> None:
    paths.runtime_feedback_result_quality_gap_csv.parent.mkdir(parents=True, exist_ok=True)
    paths.runtime_feedback_result_quality_gap_csv.write_text(
        "session_id,feedback_id,warning_codes,warning_labels\n"
        "s1,f1,chart_dataset_ref_drift,图表数据集引用漂移\n",
        encoding="utf-8",
    )
    paths.runtime_feedback_trusted_observability_gap_csv.write_text(
        "session_id,feedback_id,missing_evidence\ns1,f1,semantic_context\n",
        encoding="utf-8",
    )


def test_training_ops_openapi_uses_export_paths_without_reports_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        openapi = response.json()
        paths = set(openapi.get("paths", {}))
        assert "/api/training-ops/export/archive.zip" in paths
        assert "/api/training-ops/refresh-runs" in paths
        assert "/api/training-ops/offline-refresh-runs" in paths
        assert not any(path.startswith("/api/training-ops/reports") for path in paths)
        assert "/api/training-ops/refresh" not in paths
        assert "/api/training-ops/refresh-offline" not in paths
        summary_schema = openapi["components"]["schemas"]["TrainingOpsSummaryRead"]
        handoff_schema = openapi["components"]["schemas"]["TrainingOpsHandoffRead"]
        handoff_evidence_schema = openapi["components"]["schemas"].get(
            "TrainingOpsHandoffEvidenceSummaryRead", {}
        )
        summary_metrics_schema = openapi["components"]["schemas"].get(
            "TrainingOpsSummaryMetricsRead", {}
        )
        assert summary_schema["properties"]["summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsSummaryMetricsRead"
        )
        assert summary_schema["properties"]["training_data_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsTrainingDataSummaryRead"
        )
        assert summary_schema["properties"]["training_readiness_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsTrainingReadinessSummaryRead"
        )
        assert summary_schema["properties"]["project_readiness_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsProjectReadinessSummaryRead"
        )
        assert summary_schema["properties"]["runtime_feedback_summary"]["$ref"] == (
            "#/components/schemas/RuntimeFeedbackDashboardSummaryRead"
        )
        assert summary_schema["properties"]["runtime_feedback_gap_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsRuntimeFeedbackGapSummaryRead"
        )
        assert summary_schema["properties"]["runtime_feedback_collection_workbook_summary"][
            "$ref"
        ] == "#/components/schemas/RuntimeFeedbackCollectionWorkbookSummaryRead"
        assert summary_schema["properties"]["data_governance_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsDataGovernanceSummaryRead"
        )
        assert summary_schema["properties"]["holdout_review_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsHoldoutReviewSummaryRead"
        )
        assert summary_schema["properties"]["holdout_gap_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsHoldoutGapSummaryRead"
        )
        assert summary_schema["properties"]["insight_evidence_calibration_summary"][
            "$ref"
        ] == "#/components/schemas/TrainingOpsInsightEvidenceCalibrationSummaryRead"
        assert summary_schema["properties"]["model_route_calibration_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsModelRouteCalibrationSummaryRead"
        )
        assert summary_schema["properties"]["llm_data_policy_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsLLMDataPolicySummaryRead"
        )
        assert summary_schema["properties"]["guidance"]["$ref"] == (
            "#/components/schemas/TrainingOpsGuidanceRead"
        )
        assert handoff_schema["properties"]["evidence_summary"]["$ref"] == (
            "#/components/schemas/TrainingOpsHandoffEvidenceSummaryRead"
        )
        reports_additional_properties = summary_schema["properties"]["reports"][
            "additionalProperties"
        ]
        assert isinstance(reports_additional_properties, dict)
        assert reports_additional_properties["$ref"] == (
            "#/components/schemas/TrainingOpsReportEntryRead"
        )
        training_data_schema = openapi["components"]["schemas"].get(
            "TrainingOpsTrainingDataSummaryRead", {}
        )
        training_data_contract_fields = {
            "synthetic_record_count",
            "session_record_count",
            "demo_enterprise_record_count",
            "distilled_record_count",
        }
        assert training_data_contract_fields <= set(
            training_data_schema.get("properties", {})
        )
        training_readiness_schema = openapi["components"]["schemas"].get(
            "TrainingOpsTrainingReadinessSummaryRead", {}
        )
        training_readiness_contract_fields = {
            "ready_for_training",
            "runtime_feedback_preference_count",
            "runtime_feedback_revision_count",
            "runtime_feedback_trusted_observability_evidence_type_distribution",
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_trusted_observability_review_action_distribution",
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "runtime_feedback_trusted_observability_trace_failure_record_count",
            "runtime_feedback_trusted_observability_trace_failure_samples",
            "runtime_feedback_skipped_result_quality_needs_review_count",
            "runtime_feedback_skipped_result_quality_warning_code_distribution",
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
            "runtime_feedback_skipped_result_quality_trace_failure_record_count",
            "runtime_feedback_skipped_result_quality_trace_failure_samples",
        }
        assert training_readiness_contract_fields <= set(
            training_readiness_schema.get("properties", {})
        )
        project_readiness_schema = openapi["components"]["schemas"].get(
            "TrainingOpsProjectReadinessSummaryRead", {}
        )
        project_readiness_contract_fields = {
            "system_verify_ok",
            "training_ready",
            "training_missing_required_modules",
            "combined_train_count",
            "adapter_exact_match_rate",
            "adapter_fallback_case_count",
            "latest_training_execution_confirmed",
            "latest_training_run_label",
            "latest_training_global_step",
            "latest_training_adapter_artifacts_ready",
            "runtime_feedback_record_count",
            "runtime_feedback_gap_blocker_count",
            "runtime_feedback_gap_blockers",
            "runtime_feedback_trusted_observability_observed_record_count",
            "runtime_feedback_trusted_observability_missing_record_count",
            "runtime_feedback_trusted_observability_observed_rate",
            "runtime_feedback_trusted_observability_coverage_clear",
            "runtime_feedback_trusted_observability_evidence_type_distribution",
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "runtime_feedback_trusted_observability_trace_failure_record_count",
            "runtime_feedback_trusted_observability_trace_failure_samples",
            "runtime_feedback_result_quality_review_clear",
            "runtime_feedback_result_quality_quarantine_clear",
            "runtime_feedback_skipped_result_quality_warning_label_distribution",
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
            "runtime_feedback_ready_for_operational_tuning",
            "runtime_feedback_ready_for_tuning",
            "real_holdout_pending_count",
            "real_holdout_current_review_pool_available",
            "real_holdout_current_review_pool_evaluation_ready",
            "real_holdout_orphaned_review_archive_clear",
            "demo_holdout_pending_count",
            "contract_count",
            "combined_record_count",
            "mapping_raw_coverage_rate",
            "mapping_analytics_coverage_rate",
        }
        assert project_readiness_contract_fields <= set(
            project_readiness_schema.get("properties", {})
        )
        runtime_feedback_gap_schema = openapi["components"]["schemas"].get(
            "TrainingOpsRuntimeFeedbackGapSummaryRead", {}
        )
        runtime_feedback_gap_contract_fields = {
            "session_count",
            "feedback_record_count",
            "target_record_count",
            "remaining_record_count",
            "model_backed_feedback_record_count",
            "target_model_backed_record_count",
            "remaining_model_backed_record_count",
            "result_quality_feedback_record_count",
            "result_quality_needs_review_record_count",
            "result_quality_failed_trace_stage_distribution",
            "result_quality_review_clear",
            "trusted_observability_observed_record_count",
            "trusted_observability_missing_record_count",
            "trusted_observability_observed_rate",
            "trusted_observability_coverage_clear",
            "trusted_observability_evidence_type_distribution",
            "trusted_observability_missing_evidence_distribution",
            "trusted_observability_semantic_evidence_count_distribution",
            "ready_for_operational_tuning",
        }
        assert runtime_feedback_gap_contract_fields <= set(
            runtime_feedback_gap_schema.get("properties", {})
        )
        data_governance_schema = openapi["components"]["schemas"].get(
            "TrainingOpsDataGovernanceSummaryRead", {}
        )
        data_governance_contract_fields = {
            "contract_count",
            "combined_record_count",
            "real_holdout_invalid_approved_count",
            "demo_holdout_invalid_approved_count",
            "mapping_raw_coverage_rate",
            "mapping_analytics_coverage_rate",
        }
        assert data_governance_contract_fields <= set(
            data_governance_schema.get("properties", {})
        )
        holdout_review_schema = openapi["components"]["schemas"].get(
            "TrainingOpsHoldoutReviewSummaryRead", {}
        )
        holdout_review_contract_fields = {
            "real_pending_count",
            "demo_pending_count",
            "real_current_review_pool_pending_count",
            "real_current_review_pool_evaluation_ready",
            "real_cleanup_queue_pending_count",
            "real_cleanup_suggested_resolved_count",
            "real_sync_orphaned_review_count",
            "real_unarchived_orphaned_review_count",
            "real_orphaned_review_archive_clear",
            "real_placeholder_resolution_pending_count",
        }
        assert holdout_review_contract_fields <= set(
            holdout_review_schema.get("properties", {})
        )
        holdout_gap_schema = openapi["components"]["schemas"].get(
            "TrainingOpsHoldoutGapSummaryRead", {}
        )
        holdout_gap_contract_fields = {
            "real_remaining_to_target",
            "real_source_sufficient",
            "real_standalone_ready_unique_question_count",
            "real_standalone_ready_source_gap",
            "real_candidate_skipped_non_model_backed_count",
            "real_invalid_derived_candidate_count",
            "real_invalid_derived_candidate_reason_distribution",
            "missing_session_export_dirs",
            "demo_remaining_to_target",
            "demo_source_sufficient",
        }
        assert holdout_gap_contract_fields <= set(
            holdout_gap_schema.get("properties", {})
        )
        insight_calibration_schema = openapi["components"]["schemas"].get(
            "TrainingOpsInsightEvidenceCalibrationSummaryRead", {}
        )
        insight_calibration_contract_fields = {
            "case_count",
            "passed_case_count",
            "pass_rate",
            "total_item_count",
            "supported_item_count",
            "overall_supported_rate",
            "downgraded_item_count",
        }
        assert insight_calibration_contract_fields <= set(
            insight_calibration_schema.get("properties", {})
        )
        model_route_schema = openapi["components"]["schemas"].get(
            "TrainingOpsModelRouteCalibrationSummaryRead", {}
        )
        model_route_contract_fields = {
            "backend",
            "case_count",
            "api_case_count",
            "local_case_count",
            "fallback_case_count",
            "local_llm_route_score_max",
            "hybrid_strong_model_threshold",
            "local_hybrid_strong_model_threshold",
        }
        assert model_route_contract_fields <= set(
            model_route_schema.get("properties", {})
        )
        llm_policy_schema = openapi["components"]["schemas"].get(
            "TrainingOpsLLMDataPolicySummaryRead", {}
        )
        llm_policy_contract_fields = {
            "audited_event_count",
            "compliant_event_count",
            "violation_count",
            "warn_event_count",
            "block_event_count",
            "policy_hit_event_count",
            "last_checked_at",
            "last_violation_at",
        }
        assert llm_policy_contract_fields <= set(
            llm_policy_schema.get("properties", {})
        )
        handoff_evidence_contract_fields = {
            "readiness_score",
            "blocker_count",
            "combined_record_count",
            "runtime_feedback_record_count",
            "runtime_feedback_result_quality_quarantine_clear",
            "runtime_feedback_skipped_result_quality_needs_review_count",
            "runtime_feedback_skipped_result_quality_warning_code_distribution",
            "runtime_feedback_skipped_result_quality_warning_label_distribution",
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
            "runtime_feedback_trusted_observability_evidence_type_distribution",
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_trusted_observability_missing_record_count",
            "runtime_feedback_trusted_observability_coverage_clear",
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_training_pack_trusted_observability_coverage_clear",
            "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            "runtime_feedback_skipped_result_quality_trace_failure_record_count",
            "runtime_feedback_skipped_result_quality_trace_failure_samples",
            "release_scorecard_runtime_feedback_collection_gap_status",
            "release_scorecard_runtime_feedback_collection_gap_blocker_count",
            "release_scorecard_runtime_feedback_collection_gap_blockers",
            "release_scorecard_runtime_feedback_collection_gap_clear",
            "release_scorecard_runtime_feedback_result_quality_status",
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            "release_scorecard_runtime_feedback_warning_code_distribution",
            "release_scorecard_runtime_feedback_warning_label_distribution",
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear",
            "adapter_exact_match_rate",
            "adapter_fallback_case_count",
            "latest_training_execution_confirmed",
            "latest_training_global_step",
            "real_holdout_pending_count",
            "real_holdout_cleanup_queue_count",
            "real_holdout_sync_conflict_overlap_count",
            "insight_evidence_calibration_case_count",
            "insight_evidence_calibration_pass_rate",
            "insight_evidence_calibration_downgraded_item_count",
            "llm_policy_audited_event_count",
            "llm_policy_violation_count",
            "llm_policy_warn_event_count",
            "llm_policy_block_event_count",
            "llm_policy_hit_event_count",
            "model_route_calibration_case_count",
            "model_route_fallback_case_count",
        }
        assert handoff_evidence_contract_fields <= set(
            handoff_evidence_schema.get("properties", {})
        )
        guidance_schema = openapi["components"]["schemas"].get(
            "TrainingOpsGuidanceRead", {}
        )
        guidance_contract_fields = {
            "readiness_score",
            "severity",
            "blocker_count",
            "blockers",
            "next_steps",
            "recommended_commands",
        }
        assert guidance_contract_fields <= set(guidance_schema.get("properties", {}))
        guidance_command_schema = openapi["components"]["schemas"].get(
            "TrainingOpsGuidanceCommandRead", {}
        )
        guidance_command_contract_fields = {"label", "command", "reason"}
        assert guidance_command_contract_fields <= set(
            guidance_command_schema.get("properties", {})
        )
        report_entry_schema = openapi["components"]["schemas"].get(
            "TrainingOpsReportEntryRead", {}
        )
        report_entry_contract_fields = {
            "key",
            "label",
            "kind",
            "path",
            "exists",
            "updated_at",
            "generated_at",
            "source_revision",
            "filename",
            "size_bytes",
            "download_path",
            "markdown_download_path",
            "markdown_filename",
        }
        assert report_entry_contract_fields <= set(
            report_entry_schema.get("properties", {})
        )
        assert (
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"
            in summary_metrics_schema.get("properties", {})
        )
        assert (
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
            in summary_metrics_schema.get("properties", {})
        )
        trusted_label_fields = {
            "trusted_observability_evidence_type_labels",
            "trusted_observability_review_action_labels",
            "trusted_observability_semantic_evidence_labels",
        }
        assert trusted_label_fields <= set(summary_schema["properties"])
        governance_contract_fields = {
            "system_verify_ok",
            "release_scorecard_status",
            "release_scorecard_blocker_count",
            "release_scorecard_review_note_count",
            "latest_training_execution_evidence_observed",
            "latest_training_execution_confirmed",
        }
        assert governance_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        training_line_contract_fields = {
            "combined_record_count",
            "train_count",
            "valid_count",
            "test_count",
            "runtime_feedback_instruction_mix_count",
            "runtime_feedback_chat_mix_count",
            "runtime_feedback_supervised_mix_count",
            "adapter_exact_match_rate",
            "adapter_fallback_case_count",
            "missing_required_modules",
            "latest_training_run_label",
            "latest_training_global_step",
            "runtime_feedback_training_pack_ready_for_tuning",
            "runtime_feedback_provider_mix_ready",
            "runtime_feedback_model_backed_record_count",
            "runtime_feedback_target_model_backed_record_count",
            "runtime_feedback_remaining_model_backed_record_count",
            "runtime_feedback_ready_for_operational_tuning",
            "runtime_feedback_ready_for_tuning",
            "runtime_feedback_ready_for_revision_tuning",
            "runtime_feedback_ready_for_supervised_mix_tuning",
        }
        assert training_line_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        model_preflight_contract_fields = {
            "release_scorecard_runtime_feedback_model_backed_preflight_ready",
            "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode",
            "release_scorecard_runtime_feedback_model_backed_preflight_message",
            "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
        }
        assert model_preflight_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        release_feedback_contract_fields = {
            "release_scorecard_runtime_feedback_result_quality_status",
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            "release_scorecard_runtime_feedback_warning_code_distribution",
            "release_scorecard_runtime_feedback_warning_label_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_status",
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            "release_scorecard_runtime_feedback_collection_gap_status",
            "release_scorecard_runtime_feedback_collection_gap_message",
            "release_scorecard_runtime_feedback_collection_gap_clear",
            "release_scorecard_runtime_feedback_model_backed_preflight_ready",
            "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode",
            "release_scorecard_runtime_feedback_model_backed_preflight_message",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
            "runtime_feedback_export_db_refresh_ok",
            "runtime_feedback_export_db_refresh_error_type",
            "runtime_feedback_export_db_refresh_message",
            "runtime_feedback_export_system_database_url_redacted",
            "runtime_feedback_export_system_database_driver",
            "runtime_feedback_export_system_database_database",
            "runtime_feedback_export_record_count",
            "runtime_feedback_export_preference_record_count",
            "runtime_feedback_export_revision_record_count",
        }
        assert release_feedback_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        forbidden_remote_diagnostic_fields = {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
        }
        assert forbidden_remote_diagnostic_fields.isdisjoint(
            summary_metrics_schema.get("properties", {})
        )
        runtime_feedback_governance_contract_fields = {
            "runtime_feedback_record_count",
            "runtime_feedback_helpful_rate",
            "runtime_feedback_result_quality_feedback_record_count",
            "runtime_feedback_result_quality_needs_review_record_count",
            "runtime_feedback_result_quality_review_action_record_count",
            "runtime_feedback_trusted_observability_observed_record_count",
            "runtime_feedback_trusted_observability_missing_record_count",
            "runtime_feedback_trusted_observability_observed_rate",
            "runtime_feedback_trusted_observability_coverage_clear",
            "runtime_feedback_trusted_observability_evidence_type_distribution",
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            "runtime_feedback_training_pack_trusted_observability_coverage_clear",
            "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
            "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
            "runtime_feedback_skipped_result_quality_needs_review_count",
            "runtime_feedback_skipped_result_quality_warning_code_distribution",
            "runtime_feedback_skipped_result_quality_warning_label_distribution",
            "runtime_feedback_skipped_result_quality_trace_failure_samples",
            "runtime_feedback_skipped_result_quality_trace_failure_record_count",
        }
        assert runtime_feedback_governance_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        overview_and_observability_contract_fields = {
            "ready_for_training",
            "real_holdout_pending_count",
            "demo_holdout_pending_count",
            "real_holdout_invalid_approved_count",
            "demo_holdout_invalid_approved_count",
            "contract_count",
            "release_scorecard_trace_event_coverage_status",
            "release_scorecard_trace_event_coverage_observed",
            "release_scorecard_safety_decision_coverage_status",
            "release_scorecard_safety_decision_coverage_observed",
            "release_scorecard_safety_block_explanation_coverage_status",
            "release_scorecard_safety_block_explanation_coverage_observed",
            "release_scorecard_repair_attempt_contract_coverage_status",
            "release_scorecard_repair_attempt_contract_coverage_observed",
            "release_scorecard_trusted_observability_review_count",
        }
        assert overview_and_observability_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        holdout_source_contract_fields = {
            "real_holdout_source_sufficient",
            "real_holdout_source_gap",
            "demo_holdout_source_sufficient",
            "demo_holdout_source_gap",
            "real_approved_model_backed_unique_question_count",
            "real_candidate_model_backed_unique_question_count",
            "real_holdout_standalone_ready_unique_question_count",
            "real_holdout_standalone_ready_source_gap",
            "model_backed_unique_question_count",
            "model_backed_unique_question_source",
            "real_candidate_included_count",
            "real_candidate_included_unique_question_count",
            "real_candidate_skipped_non_model_backed_count",
            "real_candidate_skipped_duplicate_count",
            "real_invalid_derived_candidate_count",
            "real_invalid_derived_candidate_reason_distribution",
            "missing_session_export_dir_count",
            "missing_session_export_dirs",
            "real_holdout_sync_orphaned_review_count",
            "real_holdout_unarchived_orphaned_review_count",
            "real_holdout_orphaned_review_archive_clear",
        }
        assert holdout_source_contract_fields <= set(
            summary_metrics_schema.get("properties", {})
        )
        holdout_gap_summary_schema = openapi["components"]["schemas"].get(
            "TrainingOpsHoldoutGapSummaryRead", {}
        )
        assert "real_source_collection_plan" in holdout_gap_summary_schema.get(
            "properties", {}
        )


def test_training_ops_summary_api_returns_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "summary" in payload
        assert "training_data_summary" in payload
        assert "training_readiness_summary" in payload
        assert "project_readiness_summary" in payload
        assert "runtime_feedback_summary" in payload
        assert "runtime_feedback_gap_summary" in payload
        runtime_feedback_gap_summary = payload["runtime_feedback_gap_summary"]
        for current_field, target_field, remaining_field in (
            ("feedback_record_count", "target_record_count", "remaining_record_count"),
            ("preference_record_count", "target_preference_count", "remaining_preference_count"),
            ("revision_record_count", "target_revision_count", "remaining_revision_count"),
            (
                "model_backed_feedback_record_count",
                "target_model_backed_record_count",
                "remaining_model_backed_record_count",
            ),
        ):
            assert runtime_feedback_gap_summary[remaining_field] == max(
                runtime_feedback_gap_summary[target_field]
                - runtime_feedback_gap_summary[current_field],
                0,
            )
        if runtime_feedback_gap_summary["remaining_model_backed_record_count"] > 0:
            assert runtime_feedback_gap_summary["ready_for_operational_tuning"] is False
            assert payload["summary"]["runtime_feedback_gap_blockers"]
        assert "runtime_feedback_collection_workbook_summary" in payload
        assert "data_governance_summary" in payload
        assert "holdout_review_summary" in payload
        assert "holdout_gap_summary" in payload
        assert "real_source_collection_plan" in payload["holdout_gap_summary"]
        collection_plan = payload["holdout_gap_summary"]["real_source_collection_plan"]
        assert collection_plan["target_model_backed_unique_question_count"] == 40
        assert (
            collection_plan["current_model_backed_unique_question_count"]
            >= collection_plan["target_model_backed_unique_question_count"]
        )
        assert collection_plan["remaining_model_backed_unique_question_count"] == 0
        assert collection_plan["remaining_after_session_only_smoke_best_case_gap"] == 0
        assert collection_plan["requires_additional_question_collection_after_smoke"] is False
        assert "insight_evidence_calibration_summary" in payload
        assert "model_route_calibration_summary" in payload
        assert "llm_data_policy_summary" in payload
        assert "reports" in payload
        assert payload["result_quality_warning_labels"]["chart_dataset_ref_drift"] == (
            "图表数据集引用漂移"
        )
        assert {"key": "sql_execution", "label": "SQL 执行"} in payload[
            "failure_attribution_stage_catalog"
        ]
        assert payload["trusted_observability_evidence_type_labels"][
            "semantic_context"
        ] == "语义上下文"
        assert payload["trusted_observability_review_action_labels"][
            "fill_safety_decisions"
        ] == "补齐安全决策"
        assert payload["trusted_observability_semantic_evidence_labels"][
            "semantic_schema_warning_count"
        ] == "Schema 告警"
        assert "training_execution_report" in payload["reports"]
        assert "release_scorecard_report" in payload["reports"]
        assert "holdout_gap_report" in payload["reports"]
        assert "runtime_feedback_gap_report" in payload["reports"]
        assert "runtime_feedback_result_quality_gap_csv" in payload["reports"]
        assert "runtime_feedback_trusted_observability_gap_csv" in payload["reports"]
        assert "runtime_feedback_collection_workbook_manifest" in payload["reports"]
        assert "insight_evidence_calibration_report" in payload["reports"]
        assert "model_route_calibration_report" in payload["reports"]
        assert "release_scorecard_status" in payload["summary"]
        assert "combined_record_count" in payload["summary"]
        assert "train_count" in payload["summary"]
        assert "valid_count" in payload["summary"]
        assert "test_count" in payload["summary"]
        assert "runtime_feedback_instruction_mix_count" in payload["summary"]
        assert "runtime_feedback_chat_mix_count" in payload["summary"]
        assert "runtime_feedback_supervised_mix_count" in payload["summary"]
        assert "adapter_exact_match_rate" in payload["summary"]
        assert "adapter_fallback_case_count" in payload["summary"]
        assert "missing_required_modules" in payload["summary"]
        assert "latest_training_run_label" in payload["summary"]
        assert "latest_training_global_step" in payload["summary"]
        assert "latest_training_execution_evidence_observed" in payload["summary"]
        assert "latest_training_execution_confirmed" in payload["summary"]
        assert "release_scorecard_trace_event_coverage_status" in payload["summary"]
        assert "release_scorecard_trace_event_coverage_observed" in payload["summary"]
        assert "release_scorecard_safety_decision_coverage_status" in payload["summary"]
        assert "release_scorecard_safety_decision_coverage_observed" in payload["summary"]
        assert "release_scorecard_trusted_observability_review_count" in payload["summary"]
        assert "release_scorecard_runtime_feedback_result_quality_status" in payload["summary"]
        assert (
            "release_scorecard_runtime_feedback_result_quality_feedback_count" in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_needs_review_count"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_action_count"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_clear" in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_quarantined_needs_review_count"
            in payload["summary"]
        )
        assert "release_scorecard_runtime_feedback_warning_code_distribution" in payload["summary"]
        assert (
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_count" in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
            in payload["summary"]
        )
        assert "real_holdout_performance_available" in payload["summary"]
        assert "real_holdout_target_gap" in payload["summary"]
        assert "real_holdout_source_sufficient" in payload["summary"]
        assert "real_holdout_source_gap" in payload["summary"]
        assert "real_approved_model_backed_unique_question_count" in payload["summary"]
        assert "real_candidate_model_backed_unique_question_count" in payload["summary"]
        assert "real_holdout_duplicate_question_count" in payload["summary"]
        assert "real_holdout_context_bound_unique_question_count" in payload["summary"]
        assert "real_holdout_standalone_ready_unique_question_count" in payload["summary"]
        assert "real_holdout_standalone_ready_source_gap" in payload["summary"]
        assert "model_backed_unique_question_count" in payload["summary"]
        assert "model_backed_unique_question_source" in payload["summary"]
        assert "real_candidate_included_count" in payload["summary"]
        assert "real_candidate_included_unique_question_count" in payload["summary"]
        assert "real_candidate_skipped_non_model_backed_count" in payload["summary"]
        assert "real_candidate_skipped_duplicate_count" in payload["summary"]
        assert "real_invalid_derived_candidate_count" in payload["summary"]
        assert "real_invalid_derived_candidate_reason_distribution" in payload["summary"]
        assert "missing_session_export_dir_count" in payload["summary"]
        assert "missing_session_export_dirs" in payload["summary"]
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_ready"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_message"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_local_model"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
            in payload["summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
            in payload["summary"]
        )
        forbidden_remote_diagnostic_keys = {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
        }
        assert forbidden_remote_diagnostic_keys.isdisjoint(payload["summary"])
        assert "real_holdout_historical_pending_count" in payload["summary"]
        assert "real_holdout_current_review_pool_available" in payload["summary"]
        assert "real_holdout_current_review_pool_pending_count" in payload["summary"]
        assert "real_holdout_cleanup_queue_count" in payload["summary"]
        assert "real_holdout_cleanup_queue_pending_count" in payload["summary"]
        assert "real_holdout_cleanup_suggested_resolved_count" in payload["summary"]
        assert "real_holdout_cleanup_suggested_excluded_count" in payload["summary"]
        assert "real_holdout_sync_conflict_overlap_count" in payload["summary"]
        assert "real_holdout_sync_orphaned_review_count" in payload["summary"]
        assert "real_holdout_unarchived_orphaned_review_count" in payload["summary"]
        assert "real_holdout_orphaned_review_archive_clear" in payload["summary"]
        assert "runtime_feedback_remaining_record_count" in payload["summary"]
        assert "runtime_feedback_consumed_record_count" in payload["summary"]
        assert "runtime_feedback_consumed_rate" in payload["summary"]
        assert "runtime_feedback_understanding_consumed_record_count" in payload["summary"]
        assert "runtime_feedback_training_pack_ready_for_tuning" in payload["summary"]
        assert "runtime_feedback_ready_for_tuning" in payload["summary"]
        assert "runtime_feedback_ready_for_operational_tuning" in payload["summary"]
        assert "runtime_feedback_result_quality_feedback_record_count" in payload["summary"]
        assert "runtime_feedback_result_quality_needs_review_record_count" in payload["summary"]
        assert "runtime_feedback_result_quality_review_action_record_count" in payload["summary"]
        assert "runtime_feedback_result_quality_review_clear" in payload["summary"]
        assert (
            "runtime_feedback_preference_skipped_result_quality_needs_review_count"
            in payload["summary"]
        )
        assert (
            "runtime_feedback_revision_skipped_result_quality_needs_review_count"
            in payload["summary"]
        )
        assert "runtime_feedback_skipped_result_quality_needs_review_count" in payload["summary"]
        assert "runtime_feedback_model_backed_record_count" in payload["summary"]
        assert "runtime_feedback_target_model_backed_record_count" in payload["summary"]
        assert "runtime_feedback_remaining_model_backed_record_count" in payload["summary"]
        assert "runtime_feedback_coverage_rate" in payload["summary"]
        assert "runtime_feedback_provider_mix_ready" in payload["summary"]
        assert "insight_evidence_calibration_case_count" in payload["summary"]
        assert "model_route_calibration_case_count" in payload["summary"]
        assert "llm_policy_block_event_count" in payload["summary"]
        if payload["summary"]["real_holdout_current_review_pool_available"]:
            assert (
                payload["summary"]["real_holdout_pending_count"]
                == payload["summary"]["real_holdout_current_review_pool_pending_count"]
            )
        assert "guidance" in payload
        assert "recommended_commands" in payload["guidance"]
        assert "readiness_score" in payload["guidance"]
        assert "severity" in payload["guidance"]


def test_training_ops_briefing_api_returns_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "current_stage" in payload
        assert "stage_summary" in payload
        assert "blockers" in payload
        assert "next_actions" in payload
        assert "recommended_commands" in payload
        assert "report_targets" in payload
        report_target_labels = {
            item["key"]: item["label"] for item in payload["report_targets"]
        }
        expected_report_target_labels = {
            "training_readiness_report": "训练就绪报告",
            "project_readiness_report": "项目就绪报告",
            "runtime_feedback_dashboard": "运行反馈看板",
            "runtime_feedback_collection_workbook_manifest": "运行反馈采集工作簿",
            "holdout_review_dashboard": "留出集审核看板",
            "holdout_gap_report": "留出集缺口报告",
            "release_scorecard_report": "发布评分卡",
        }
        assert expected_report_target_labels.items() <= report_target_labels.items()
        for label in expected_report_target_labels.values():
            assert not any(
                raw_word in label
                for raw_word in ("readiness", "dashboard", "workbook", "holdout", "scorecard")
            )
        assert "insight_evidence_calibration_case_count" in payload["metrics"]
        assert "release_scorecard_trace_event_coverage_status" in payload["metrics"]
        assert "release_scorecard_safety_decision_coverage_status" in payload["metrics"]
        assert "release_scorecard_trusted_observability_review_count" in payload["metrics"]
        assert "release_scorecard_runtime_feedback_result_quality_status" in payload["metrics"]
        assert (
            "release_scorecard_runtime_feedback_result_quality_feedback_count" in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_needs_review_count"
            in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_action_count"
            in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_clear" in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_quarantined_needs_review_count"
            in payload["metrics"]
        )
        assert "release_scorecard_runtime_feedback_warning_code_distribution" in payload["metrics"]
        assert (
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
            in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
            in payload["metrics"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_count" in payload["metrics"]
        )
        assert "llm_policy_hit_event_count" in payload["metrics"]
        assert "model_route_calibration_case_count" in payload["metrics"]
        assert "runtime_feedback_model_backed_uncovered_session_count" in payload["metrics"]
        assert "runtime_feedback_provider_mix_ready" in payload["metrics"]
        assert "runtime_feedback_consumed_record_count" in payload["metrics"]
        assert "runtime_feedback_consumed_rate" in payload["metrics"]
        assert "runtime_feedback_understanding_consumed_record_count" in payload["metrics"]
        assert "runtime_feedback_training_pack_ready_for_tuning" in payload["metrics"]
        assert "runtime_feedback_ready_for_tuning" in payload["metrics"]
        assert "runtime_feedback_ready_for_operational_tuning" in payload["metrics"]
        assert "runtime_feedback_result_quality_feedback_record_count" in payload["metrics"]
        assert "runtime_feedback_result_quality_needs_review_record_count" in payload["metrics"]
        assert "runtime_feedback_result_quality_review_action_record_count" in payload["metrics"]
        assert "runtime_feedback_result_quality_review_clear" in payload["metrics"]
        assert (
            "runtime_feedback_preference_skipped_result_quality_needs_review_count"
            in payload["metrics"]
        )
        assert (
            "runtime_feedback_revision_skipped_result_quality_needs_review_count"
            in payload["metrics"]
        )
        assert "runtime_feedback_skipped_result_quality_needs_review_count" in payload["metrics"]
        assert "real_holdout_duplicate_question_count" in payload["metrics"]
        assert "real_holdout_context_bound_unique_question_count" in payload["metrics"]
        assert "real_holdout_standalone_ready_unique_question_count" in payload["metrics"]
        assert "real_holdout_historical_pending_count" in payload["metrics"]
        assert "real_holdout_current_review_pool_pending_count" in payload["metrics"]
        assert "real_holdout_cleanup_queue_count" in payload["metrics"]
        assert "real_holdout_cleanup_queue_pending_count" in payload["metrics"]
        assert "real_holdout_cleanup_suggested_resolved_count" in payload["metrics"]
        assert "real_holdout_cleanup_suggested_excluded_count" in payload["metrics"]
        assert "real_holdout_sync_conflict_overlap_count" in payload["metrics"]
        assert "real_holdout_sync_orphaned_review_count" in payload["metrics"]
        assert "real_holdout_unarchived_orphaned_review_count" in payload["metrics"]
        assert "real_holdout_orphaned_review_archive_clear" in payload["metrics"]


def test_training_ops_handoff_api_returns_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/handoff", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "briefing" in payload
        assert "operational_highlights" in payload
        assert "report_targets" in payload
        assert "export_targets" in payload
        report_target_labels = {
            item["key"]: item["label"] for item in payload["report_targets"]
        }
        assert report_target_labels["training_readiness_report"] == "训练就绪报告"
        assert report_target_labels["project_readiness_report"] == "项目就绪报告"
        assert report_target_labels["release_scorecard_report"] == "发布评分卡"
        assert "evidence_summary" in payload
        assert "llm_policy_block_event_count" in payload["evidence_summary"]
        assert (
            "release_scorecard_runtime_feedback_result_quality_status"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_feedback_count"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_needs_review_count"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_action_count"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_clear"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_quarantined_needs_review_count"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_warning_code_distribution"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
            in payload["evidence_summary"]
        )
        assert (
            "release_scorecard_runtime_feedback_result_quality_review_count"
            in payload["evidence_summary"]
        )
        assert any(item["key"] == "share_md" for item in payload["export_targets"])
        assert any(item["key"] == "archive_manifest" for item in payload["export_targets"])


def test_training_ops_summary_counts_llm_policy_hits() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/training-ops/summary", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_count = before_response.json()["summary"].get("llm_policy_block_event_count", 0)
        entity_id = f"policy-hit-{uuid4().hex}"

        with SessionLocal() as db:
            db.add(
                AuditLogModel(
                    actor_user_id="admin-user",
                    actor_role="admin",
                    action="query_session.llm_understanding",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=entity_id,
                    detail_json={
                        "data_policy_audit": {
                            "stage": "understanding",
                            "allowed": False,
                            "policy_action": "block",
                            "blocked": True,
                            "prohibited_paths": ["schema_summary.rows"],
                        }
                    },
                )
            )
            db.commit()

        try:
            response = client.get("/api/training-ops/summary", headers=ADMIN_HEADERS)
            assert response.status_code == 200
            payload = response.json()
            assert payload["summary"]["llm_policy_block_event_count"] >= before_count + 1
            assert (
                payload["summary"]["llm_policy_hit_event_count"]
                >= payload["summary"]["llm_policy_block_event_count"]
            )
        finally:
            with SessionLocal() as db:
                (
                    db.query(AuditLogModel)
                    .filter(AuditLogModel.entity_id == entity_id)
                    .delete(synchronize_session=False)
                )
                db.commit()


def test_training_ops_exports_include_live_llm_policy_hits() -> None:
    with TestClient(app) as client:
        before_response = client.get("/api/training-ops/summary", headers=ADMIN_HEADERS)
        assert before_response.status_code == 200
        before_count = before_response.json()["summary"].get("llm_policy_block_event_count", 0)
        entity_id = f"policy-export-hit-{uuid4().hex}"

        with SessionLocal() as db:
            db.add(
                AuditLogModel(
                    actor_user_id="admin-user",
                    actor_role="admin",
                    action="query_session.llm_insight",
                    entity_type=AuditEntityType.QUERY_SESSION.value,
                    entity_id=entity_id,
                    detail_json={
                        "data_policy_audit": {
                            "stage": "insight",
                            "allowed": False,
                            "policy_action": "block",
                            "blocked": True,
                            "prohibited_paths": ["datasets.rows"],
                        }
                    },
                )
            )
            db.commit()

        try:
            handoff_response = client.get("/api/training-ops/export/handoff", headers=ADMIN_HEADERS)
            assert handoff_response.status_code == 200
            handoff_payload = handoff_response.json()
            assert (
                handoff_payload["evidence_summary"]["llm_policy_block_event_count"]
                >= before_count + 1
            )

            archive_response = client.get(
                "/api/training-ops/export/archive.zip", headers=ADMIN_HEADERS
            )
            assert archive_response.status_code == 200
            archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
            summary_payload = json.loads(archive.read("training-ops-summary.json").decode("utf-8"))
            assert summary_payload["summary"]["llm_policy_block_event_count"] >= before_count + 1
        finally:
            with SessionLocal() as db:
                (
                    db.query(AuditLogModel)
                    .filter(AuditLogModel.entity_id == entity_id)
                    .delete(synchronize_session=False)
                )
                db.commit()


def test_training_ops_refresh_api_returns_refreshed_payload(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    with TestClient(app) as client:
        response = client.post("/api/training-ops/refresh-runs", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "summary" in payload
        assert "reports" in payload
        assert "training_data_report" in payload["reports"]
        assert "runtime_feedback_dashboard" in payload["reports"]
        assert "holdout_gap_report" in payload["reports"]
        assert "runtime_feedback_gap_report" in payload["reports"]
        assert "runtime_feedback_result_quality_gap_csv" in payload["reports"]
        assert "runtime_feedback_collection_workbook_manifest" in payload["reports"]
        assert "training_execution_report" in payload["reports"]
        assert "release_scorecard_report" in payload["reports"]
        assert "insight_evidence_calibration_report" in payload["reports"]
        assert "model_route_calibration_report" in payload["reports"]
        assert "guidance" in payload
        assert "readiness_score" in payload["guidance"]

    with SessionLocal() as db:
        audit_log = (
            db.query(AuditLogModel)
            .filter(
                AuditLogModel.action == "training_ops_refreshed",
                AuditLogModel.entity_type == AuditEntityType.SYSTEM_RUNTIME.value,
                AuditLogModel.entity_id == "training_ops",
            )
            .order_by(AuditLogModel.created_at.desc())
            .first()
        )
        assert audit_log is not None
        assert audit_log.detail_json["runtime_feedback_result_quality_gap_csv"].endswith(
            "runtime-feedback-gap-report-latest.result-quality.csv"
        )
        assert audit_log.detail_json["runtime_feedback_trusted_observability_gap_csv"].endswith(
            "runtime-feedback-gap-report-latest.trusted-observability.csv"
        )
        audit_detail = json.dumps(audit_log.detail_json, ensure_ascii=False)
        assert str(isolated_training_ops_service.root) in audit_detail.replace("\\\\", "\\")
        assert str(TRAINING_OPS_PATHS.training_data_report) not in audit_detail
        assert str(TRAINING_OPS_PATHS.runtime_feedback_result_quality_gap_csv) not in audit_detail


def test_training_ops_refresh_offline_api_returns_refreshed_payload() -> None:
    with TestClient(app) as client:
        response = client.post("/api/training-ops/offline-refresh-runs", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert "summary" in payload
        assert "reports" in payload
        assert "training_data_report" in payload["reports"]
        assert "data_governance_report" in payload["reports"]
        assert "holdout_gap_report" in payload["reports"]
        assert "runtime_feedback_gap_report" in payload["reports"]
        assert "runtime_feedback_collection_workbook_manifest" in payload["reports"]
        assert "training_execution_report" in payload["reports"]
        assert "release_scorecard_report" in payload["reports"]
        assert "insight_evidence_calibration_report" in payload["reports"]
        assert "model_route_calibration_report" in payload["reports"]


def test_training_ops_can_download_json_report(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/training-ops/export/training_data_report", headers=ADMIN_HEADERS
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert "attachment; filename=" in response.headers["content-disposition"]
        assert response.json()["_test_artifact_root"] == str(isolated_training_ops_service.root)


def test_training_ops_can_download_trusted_observability_gap_csv(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    _write_runtime_feedback_gap_csv_fixtures(isolated_training_ops_service)
    with TestClient(app) as client:
        response = client.get(
            "/api/training-ops/export/runtime_feedback_trusted_observability_gap_csv",
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert (
            'attachment; filename="runtime-feedback-gap-report-latest.trusted-observability.csv"'
            in response.headers["content-disposition"]
        )


def test_training_ops_can_download_result_quality_gap_csv(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    _write_runtime_feedback_gap_csv_fixtures(isolated_training_ops_service)
    with TestClient(app) as client:
        response = client.get(
            "/api/training-ops/export/runtime_feedback_result_quality_gap_csv",
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert (
            'attachment; filename="runtime-feedback-gap-report-latest.result-quality.csv"'
            in response.headers["content-disposition"]
        )


def test_training_ops_can_download_release_scorecard_report() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/training-ops/export/release_scorecard_report", headers=ADMIN_HEADERS
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        payload = response.json()
        assert "summary" in payload
        assert "evaluation_layers" in payload


def test_training_ops_can_download_insight_evidence_calibration_report() -> None:
    with TestClient(app) as client:
        refresh_response = client.post(
            "/api/training-ops/offline-refresh-runs", headers=ADMIN_HEADERS
        )
        assert refresh_response.status_code == 200

        response = client.get(
            "/api/training-ops/export/insight_evidence_calibration_report",
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        payload = response.json()
        assert "summary" in payload
        assert payload["summary"]["case_count"] >= 1


def test_training_ops_can_download_markdown_report(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/training-ops/export/runtime_feedback_dashboard.md", headers=ADMIN_HEADERS
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert "attachment; filename=" in response.headers["content-disposition"]
        assert str(isolated_training_ops_service.root) in response.text


def test_training_ops_can_download_briefing_markdown() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/briefing.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert (
            'attachment; filename="training-ops-briefing-latest.md"'
            in response.headers["content-disposition"]
        )
        assert "InsightSQL 训练运营简报" in response.text


def test_training_ops_can_download_handoff_markdown() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/handoff.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert (
            'attachment; filename="training-ops-handoff-latest.md"'
            in response.headers["content-disposition"]
        )
        assert "InsightSQL 训练运营交接单" in response.text


def test_training_ops_can_download_handoff_json() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/handoff", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert (
            'attachment; filename="training-ops-handoff-latest.json"'
            in response.headers["content-disposition"]
        )
        payload = response.json()
        assert "briefing" in payload


def test_training_ops_can_download_share_markdown() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/share.md", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/markdown")
        assert (
            'attachment; filename="training-ops-share-latest.md"'
            in response.headers["content-disposition"]
        )
        assert "InsightSQL 训练运营分享摘要" in response.text
        assert "## 分享落点" in response.text


def test_training_ops_can_download_archive_manifest() -> None:
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/archive-manifest", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert (
            'attachment; filename="training-ops-archive-manifest-latest.json"'
            in response.headers["content-disposition"]
        )
        payload = response.json()
        assert payload["title"] == "InsightSQL 训练运营归档包"
        assert payload["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "exec_sync" for item in payload["landing_paths"])
        assert any(item["key"] == "training_ops_summary" for item in payload["artifacts"])


def test_training_ops_can_download_reports_archive(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    _write_runtime_feedback_gap_csv_fixtures(isolated_training_ops_service)
    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/archive.zip", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/zip")
        assert (
            'attachment; filename="training-ops-reports-latest.zip"'
            in response.headers["content-disposition"]
        )
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "training-ops-share-latest.md" in names
        assert "training-ops-archive-manifest-latest.json" in names
        assert "training-data-report-latest.json" in names
        assert "combined-training-execution-report-latest.json" in names
        assert "runtime-feedback-dashboard-latest.json" in names
        assert "runtime-feedback-gap-report-latest.json" in names
        assert "runtime-feedback-gap-report-latest.result-quality.csv" in names
        assert "runtime-feedback-gap-report-latest.trusted-observability.csv" in names
        assert "release-scorecard-latest.json" in names
        assert "insight-evidence-calibration-latest.json" in names
        assert "training_data_report.meta.json" in names
        assert "training_execution_report.meta.json" in names
        assert "release_scorecard_report.meta.json" in names
        assert "runtime_feedback_result_quality_gap_csv.meta.json" in names
        assert "runtime_feedback_trusted_observability_gap_csv.meta.json" in names
        assert "insight_evidence_calibration_report.meta.json" in names
        assert "training-ops-summary.json" in names
        assert "training-ops-briefing.md" in names
        assert "training-ops-handoff.json" in names
        assert "training-ops-handoff.md" in names
        readme_payload = archive.read("README.md").decode("utf-8")
        share_payload = archive.read("training-ops-share-latest.md").decode("utf-8")
        training_data_payload = json.loads(
            archive.read("training-data-report-latest.json").decode("utf-8")
        )
        assert "推荐打开顺序" in readme_payload
        assert "## 分享落点" in share_payload
        assert training_data_payload["_test_artifact_root"] == str(
            isolated_training_ops_service.root
        )


def test_training_ops_reports_archive_redacts_raw_report_secrets(
    isolated_training_ops_service: TrainingOpsPaths,
) -> None:
    _write_runtime_feedback_gap_csv_fixtures(isolated_training_ops_service)
    raw_secret = "sk-trainingopsarchive123456"
    isolated_training_ops_service.release_scorecard_report.write_text(
        json.dumps(
            {
                "summary": {"scorecard_status": "attention"},
                "provider_token": raw_secret,
                "message": f"Authorization=Bearer {raw_secret}",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    isolated_training_ops_service.release_scorecard_report.with_suffix(".md").write_text(
        f"# Release Scorecard\n\nprovider_token: {raw_secret}\n",
        encoding="utf-8",
    )

    with TestClient(app) as client:
        response = client.get("/api/training-ops/export/archive.zip", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        serialized_archive = "\n".join(
            archive.read(name).decode("utf-8", errors="ignore")
            for name in archive.namelist()
        )

    assert raw_secret not in serialized_archive
    assert f"Bearer {raw_secret}" not in serialized_archive
    assert "[redacted:training_ops_archive_secret]" in serialized_archive
