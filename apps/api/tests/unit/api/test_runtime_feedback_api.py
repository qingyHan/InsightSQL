"""runtime-feedback API 测试。

覆盖运行反馈 dashboard、训练包、刷新运行、交接和导出端点的闭环行为。
不覆盖反馈数据集构建器的全部离线统计规则。
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from evaluation.feedback.export_runtime_feedback import RuntimeFeedbackExporter
from evaluation.feedback.export_runtime_feedback_preferences import (
    RuntimeFeedbackPreferenceExporter,
)
from evaluation.feedback.export_runtime_feedback_revisions import RuntimeFeedbackRevisionExporter
from evaluation.feedback.runtime_feedback_dashboard import RuntimeFeedbackDashboardBuilder
from modeling.training.package_runtime_feedback_training_pack import (
    RuntimeFeedbackTrainingPackBuilder,
)

from app.api.routes import runtime_feedback as runtime_feedback_route
from app.api.routes import training_ops as training_ops_route
from app.application.runtime_feedback import RuntimeFeedbackService
from app.application.runtime_feedback.paths import RUNTIME_FEEDBACK_PATHS, RuntimeFeedbackPaths
from app.core.database import SessionLocal
from app.main import app
from app.models.db import AuditLogModel
from app.models.enums import AuditEntityType
from app.models.operation_schemas import TrainingOpsSummaryRead
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, ANALYST_HEADERS, build_query_fixture


def _build_runtime_feedback_paths(root: Path) -> RuntimeFeedbackPaths:
    runtime_feedback_dir = root / "modeling" / "exports" / "runtime_feedback"
    reports_dir = root / "modeling" / "reports"
    workbook_dir = root / "datasets" / "labels" / "runtime_feedback"
    return RuntimeFeedbackPaths(
        feedback_output=runtime_feedback_dir / "runtime_feedback.jsonl",
        preference_output=runtime_feedback_dir / "runtime_feedback_preference.jsonl",
        revision_output=runtime_feedback_dir / "runtime_feedback_revision.jsonl",
        dashboard_output=reports_dir / "runtime-feedback-dashboard-latest.json",
        training_pack_output=reports_dir / "runtime-feedback-training-pack-latest.json",
        gap_report=reports_dir / "runtime-feedback-gap-report-latest.json",
        gap_queue_csv=reports_dir / "runtime-feedback-gap-report-latest.queue.csv",
        result_quality_gap_csv=reports_dir
        / "runtime-feedback-gap-report-latest.result-quality.csv",
        trusted_observability_gap_csv=reports_dir
        / "runtime-feedback-gap-report-latest.trusted-observability.csv",
        collection_workbook_csv=workbook_dir / "runtime_feedback_collection_workbook.csv",
        collection_workbook_manifest=workbook_dir
        / "runtime_feedback_collection_workbook_manifest.json",
    )


def _write_runtime_feedback_gap_csv_fixtures(paths: RuntimeFeedbackPaths) -> None:
    paths.result_quality_gap_csv.parent.mkdir(parents=True, exist_ok=True)
    paths.gap_report.write_text(
        '{"summary": {"feedback_record_count": 1}}',
        encoding="utf-8",
    )
    paths.gap_queue_csv.write_text(
        "session_id,priority_label,provider,model,question\ns1,high,openai,gpt-4o,测试问题\n",
        encoding="utf-8",
    )
    paths.result_quality_gap_csv.write_text(
        "session_id,feedback_id,warning_codes,warning_labels\n"
        "s1,f1,chart_dataset_ref_drift,图表数据集引用漂移\n",
        encoding="utf-8",
    )
    paths.trusted_observability_gap_csv.write_text(
        "session_id,feedback_id,missing_evidence\ns1,f1,semantic_context\n",
        encoding="utf-8",
    )
    paths.collection_workbook_csv.parent.mkdir(parents=True, exist_ok=True)
    paths.collection_workbook_csv.write_text(
        "session_id,collection_status\ns1,pending\n",
        encoding="utf-8",
    )
    paths.collection_workbook_manifest.write_text(
        '{"candidate_count": 1, "pending_count": 1, "completed_count": 0}',
        encoding="utf-8",
    )


def _build_runtime_feedback_refresh_runner(paths: RuntimeFeedbackPaths):
    def refresh_runner(db):
        runtime_feedback_manifest = RuntimeFeedbackExporter().export(
            db=db,
            output_path=paths.feedback_output,
        )
        preference_manifest = RuntimeFeedbackPreferenceExporter().export(
            feedback_path=paths.feedback_output,
            output_path=paths.preference_output,
        )
        revision_manifest = RuntimeFeedbackRevisionExporter().export(
            feedback_path=paths.feedback_output,
            output_path=paths.revision_output,
        )
        dashboard_payload = RuntimeFeedbackDashboardBuilder().build(
            feedback_path=paths.feedback_output,
            feedback_manifest_path=paths.feedback_output.with_name(
                "runtime_feedback_manifest.json"
            ),
            preference_path=paths.preference_output,
            preference_manifest_path=paths.preference_output.with_name(
                "runtime_feedback_preference_manifest.json"
            ),
            revision_manifest_path=paths.revision_output.with_name(
                "runtime_feedback_revision_manifest.json"
            ),
            collection_workbook_manifest_path=paths.collection_workbook_manifest,
            output_path=paths.dashboard_output,
        )
        training_pack_payload = RuntimeFeedbackTrainingPackBuilder().build(
            feedback_manifest_path=paths.feedback_output.with_name(
                "runtime_feedback_manifest.json"
            ),
            preference_dataset_path=paths.preference_output,
            preference_manifest_path=paths.preference_output.with_name(
                "runtime_feedback_preference_manifest.json"
            ),
            revision_dataset_path=paths.revision_output,
            revision_manifest_path=paths.revision_output.with_name(
                "runtime_feedback_revision_manifest.json"
            ),
            runtime_dashboard_path=paths.dashboard_output,
            output_path=paths.training_pack_output,
        )
        return {
            "db_refresh_ok": True,
            "runtime_feedback_output": str(paths.feedback_output),
            "preference_output": str(paths.preference_output),
            "revision_output": str(paths.revision_output),
            "runtime_feedback_manifest": runtime_feedback_manifest,
            "preference_manifest": preference_manifest,
            "revision_manifest": revision_manifest,
            "runtime_feedback_dashboard": dashboard_payload,
            "runtime_feedback_training_pack": training_pack_payload,
        }

    return refresh_runner


def test_runtime_feedback_dashboard_and_refresh(tmp_path: Path) -> None:
    runtime_feedback_paths = _build_runtime_feedback_paths(tmp_path)
    _write_runtime_feedback_gap_csv_fixtures(runtime_feedback_paths)
    runtime_feedback_service = RuntimeFeedbackService(
        refresh_runner=_build_runtime_feedback_refresh_runner(runtime_feedback_paths),
        artifact_registry=runtime_feedback_paths.artifact_registry(),
    )

    class FakeTrainingOpsService:
        def get_summary(self, db=None):
            dashboard_payload = json.loads(
                runtime_feedback_paths.dashboard_output.read_text(encoding="utf-8")
            )
            record_count = dashboard_payload["summary"]["record_count"]
            return TrainingOpsSummaryRead.model_validate(
                {
                    "summary": {
                        "runtime_feedback_record_count": record_count,
                        "runtime_feedback_consumed_record_count": dashboard_payload[
                            "summary"
                        ].get("feedback_consumed_record_count", 0),
                        "runtime_feedback_consumed_rate": dashboard_payload[
                            "summary"
                        ].get("feedback_consumed_rate", 0),
                    },
                    "runtime_feedback_summary": {"record_count": record_count},
                    "project_readiness_summary": {
                        "runtime_feedback_record_count": record_count
                    },
                    "result_quality_warning_labels": dashboard_payload[
                        "result_quality_warning_labels"
                    ],
                    "failure_attribution_stage_catalog": [
                        {"key": "sql_execution", "label": "SQL 执行"}
                    ],
                }
            )

    app.dependency_overrides[
        runtime_feedback_route.get_runtime_feedback_service
    ] = lambda: runtime_feedback_service
    app.dependency_overrides[
        training_ops_route.get_training_ops_service
    ] = lambda: FakeTrainingOpsService()
    try:
        _run_runtime_feedback_dashboard_and_refresh_assertions(
            tmp_path,
            runtime_feedback_paths,
        )
    finally:
        app.dependency_overrides.pop(
            runtime_feedback_route.get_runtime_feedback_service,
            None,
        )
        app.dependency_overrides.pop(training_ops_route.get_training_ops_service, None)


def _run_runtime_feedback_dashboard_and_refresh_assertions(
    tmp_path: Path,
    runtime_feedback_paths: RuntimeFeedbackPaths,
) -> None:
    with TestClient(app) as client:
        openapi_response = client.get("/openapi.json")
        assert openapi_response.status_code == 200
        openapi = openapi_response.json()
        paths = set(openapi.get("paths", {}))
        assert "/api/runtime-feedback/refresh-runs" in paths
        assert "/api/runtime-feedback/export/{artifact_key}" in paths
        assert "/api/runtime-feedback/refresh" not in paths
        runtime_feedback_dashboard_schema = openapi["components"]["schemas"][
            "RuntimeFeedbackDashboardRead"
        ]
        runtime_feedback_dashboard_summary_schema = openapi["components"][
            "schemas"
        ].get("RuntimeFeedbackDashboardSummaryRead", {})
        runtime_feedback_collection_workbook_schema = openapi["components"][
            "schemas"
        ].get("RuntimeFeedbackCollectionWorkbookSummaryRead", {})
        runtime_feedback_collection_plan_schema = openapi["components"]["schemas"].get(
            "RuntimeFeedbackCollectionPlanRead", {}
        )
        runtime_feedback_distributions_schema = openapi["components"]["schemas"].get(
            "RuntimeFeedbackDashboardDistributionsRead", {}
        )
        runtime_feedback_training_pack_schema = openapi["components"]["schemas"][
            "RuntimeFeedbackTrainingPackRead"
        ]
        runtime_feedback_training_pack_summary_schema = openapi["components"][
            "schemas"
        ].get("RuntimeFeedbackTrainingPackSummaryRead", {})
        runtime_feedback_handoff_schema = openapi["components"]["schemas"][
            "RuntimeFeedbackHandoffRead"
        ]
        runtime_feedback_handoff_evidence_schema = openapi["components"]["schemas"].get(
            "RuntimeFeedbackHandoffEvidenceSummaryRead", {}
        )
        assert (
            "trusted_observability_trace_failure_samples"
            in runtime_feedback_dashboard_schema["properties"]
        )
        assert (
            "failure_attribution_stage_catalog"
            in runtime_feedback_dashboard_schema["properties"]
        )
        trusted_label_fields = {
            "trusted_observability_evidence_type_labels",
            "trusted_observability_review_action_labels",
            "trusted_observability_semantic_evidence_labels",
        }
        assert trusted_label_fields <= set(
            runtime_feedback_dashboard_schema["properties"]
        )
        assert (
            "collection_workbook_summary"
            in runtime_feedback_dashboard_schema["properties"]
        )
        assert runtime_feedback_dashboard_schema["properties"]["distributions"][
            "$ref"
        ] == "#/components/schemas/RuntimeFeedbackDashboardDistributionsRead"
        assert runtime_feedback_dashboard_schema["properties"]["summary"][
            "$ref"
        ] == "#/components/schemas/RuntimeFeedbackDashboardSummaryRead"
        assert runtime_feedback_dashboard_schema["properties"][
            "collection_workbook_summary"
        ]["$ref"] == "#/components/schemas/RuntimeFeedbackCollectionWorkbookSummaryRead"
        dashboard_summary_contract_fields = {
            "record_count",
            "helpful_rate",
            "accepted_rate",
            "preference_record_count",
            "revision_record_count",
            "visualization_override_record_count",
            "result_quality_feedback_record_count",
            "result_quality_needs_review_record_count",
            "result_quality_review_action_record_count",
            "result_quality_review_clear",
            "trusted_observability_observed_record_count",
            "trusted_observability_observed_rate",
            "trusted_observability_missing_record_count",
            "trusted_observability_coverage_clear",
            "trusted_observability_trace_failure_record_count",
            "model_backed_feedback_record_count",
            "feedback_consumed_record_count",
            "remaining_record_count",
            "remaining_preference_count",
            "remaining_revision_count",
            "provider_mix_ready",
            "ready_for_operational_tuning",
        }
        assert dashboard_summary_contract_fields <= set(
            runtime_feedback_dashboard_summary_schema.get("properties", {})
        )
        collection_workbook_contract_fields = {
            "candidate_count",
            "high_priority_count",
            "model_backed_candidate_count",
            "pending_count",
            "completed_count",
            "planned_feedback_record_count",
            "planned_preference_label_count",
            "planned_revision_label_count",
            "new_session_task_count",
            "model_backed_new_session_task_count",
            "output_csv_path",
            "source_queue_path",
            "collection_plan",
        }
        assert collection_workbook_contract_fields <= set(
            runtime_feedback_collection_workbook_schema.get("properties", {})
        )
        assert runtime_feedback_collection_workbook_schema["properties"][
            "collection_plan"
        ]["$ref"] == "#/components/schemas/RuntimeFeedbackCollectionPlanRead"
        collection_plan_contract_fields = {
            "target_record_count",
            "current_record_count",
            "remaining_record_count",
            "target_preference_count",
            "current_preference_count",
            "remaining_preference_count",
            "target_revision_count",
            "current_revision_count",
            "remaining_revision_count",
            "target_model_backed_record_count",
            "current_model_backed_record_count",
            "remaining_model_backed_record_count",
            "requires_new_sessions",
            "minimum_new_session_count",
            "requires_model_backed_sessions",
            "minimum_new_model_backed_session_count",
            "queued_session_candidate_count",
            "model_backed_queued_session_candidate_count",
            "non_model_backed_queued_session_candidate_count",
            "needs_preference_labels",
            "needs_revision_labels",
        }
        assert collection_plan_contract_fields <= set(
            runtime_feedback_collection_plan_schema.get("properties", {})
        )
        assert (
            "failed_trace_stage_distribution"
            in runtime_feedback_distributions_schema.get("properties", {})
        )
        assert runtime_feedback_training_pack_schema["properties"]["summary"][
            "$ref"
        ] == "#/components/schemas/RuntimeFeedbackTrainingPackSummaryRead"
        training_pack_summary_contract_fields = {
            "feedback_record_count",
            "preference_record_count",
            "revision_record_count",
            "supervised_mix_record_count",
            "instruction_mix_record_count",
            "chat_mix_record_count",
            "visualization_override_record_count",
            "accepted_count",
            "needs_revision_count",
            "helpful_rate",
            "ready_for_preference_tuning",
            "ready_for_revision_tuning",
            "ready_for_supervised_mix_tuning",
            "unmet_conditions",
        }
        assert training_pack_summary_contract_fields <= set(
            runtime_feedback_training_pack_summary_schema.get("properties", {})
        )
        assert runtime_feedback_handoff_schema["properties"]["evidence_summary"][
            "$ref"
        ] == "#/components/schemas/RuntimeFeedbackHandoffEvidenceSummaryRead"
        handoff_evidence_contract_fields = {
            "record_count",
            "helpful_rate",
            "accepted_rate",
            "preference_record_count",
            "revision_record_count",
            "supervised_mix_record_count",
            "trusted_observability_observed_record_count",
            "trusted_observability_observed_rate",
            "trusted_observability_missing_record_count",
            "trusted_observability_coverage_clear",
            "trusted_observability_semantic_evidence_record_count",
            "trusted_observability_evidence_type_distribution",
            "trusted_observability_missing_evidence_distribution",
            "trusted_observability_review_action_distribution",
            "trusted_observability_semantic_evidence_count_distribution",
            "trusted_observability_trace_failure_record_count",
            "trusted_observability_trace_failure_samples",
            "result_quality_feedback_record_count",
            "result_quality_needs_review_record_count",
            "result_quality_review_action_record_count",
            "result_quality_review_clear",
            "result_quality_warning_code_distribution",
            "result_quality_warning_label_distribution",
            "result_quality_review_action_distribution",
            "failed_trace_stage_distribution",
        }
        assert handoff_evidence_contract_fields <= set(
            runtime_feedback_handoff_evidence_schema.get("properties", {})
        )

        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 200

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "visualization_preference",
                "helpful": False,
                "rating": 2,
                "comment": "需要继续优化等待体验",
                "tags": ["runtime", "workflow", "visual_override"],
                "ui_context": {
                    "page": "query_workbench",
                    "source": "api_test",
                    "visualization_overrides": [
                        {"chart_key": "main-门店经营指标对比", "chart_type": "treemap"}
                    ],
                },
            },
            headers=ANALYST_HEADERS,
        )
        assert feedback_response.status_code == 200

        refresh_response = client.post("/api/runtime-feedback/refresh-runs", headers=ADMIN_HEADERS)
        assert refresh_response.status_code == 200
        refreshed = refresh_response.json()
        assert refreshed["summary"]["record_count"] >= 1
        refreshed_record_count = refreshed["summary"]["record_count"]
        with SessionLocal() as db:
            audit_log = (
                db.query(AuditLogModel)
                .filter(
                    AuditLogModel.action == "runtime_feedback_assets_refreshed",
                    AuditLogModel.entity_type == AuditEntityType.SYSTEM_RUNTIME.value,
                    AuditLogModel.entity_id == "runtime_feedback",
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
            assert audit_log.detail_json["runtime_feedback_gap_report"].endswith(
                "runtime-feedback-gap-report-latest.json"
            )
            assert audit_log.detail_json["runtime_feedback_gap_queue_csv"].endswith(
                "runtime-feedback-gap-report-latest.queue.csv"
            )
            assert audit_log.detail_json["runtime_feedback_collection_workbook_csv"].endswith(
                "runtime_feedback_collection_workbook.csv"
            )
            assert audit_log.detail_json[
                "runtime_feedback_collection_workbook_manifest"
            ].endswith("runtime_feedback_collection_workbook_manifest.json")
            assert str(tmp_path) in audit_log.detail_json["runtime_feedback_refresh"][
                "runtime_feedback_output"
            ]
            assert str(RUNTIME_FEEDBACK_PATHS.feedback_output) not in json.dumps(
                audit_log.detail_json["runtime_feedback_refresh"],
                ensure_ascii=False,
            )

        dashboard_response = client.get("/api/runtime-feedback/dashboard", headers=ADMIN_HEADERS)
        assert dashboard_response.status_code == 200
        dashboard = dashboard_response.json()
        assert "summary" in dashboard
        assert "distributions" in dashboard
        assert dashboard["summary"]["visualization_override_record_count"] >= 1
        assert dashboard["summary"]["record_count"] == refreshed_record_count
        assert "candidate_count" in dashboard["collection_workbook_summary"]
        assert "feedback_consumed_record_count" in dashboard["summary"]
        assert "feedback_impact_consumer_distribution" in dashboard["distributions"]
        assert "feedback_signal_type_distribution" in dashboard["distributions"]
        assert dashboard["result_quality_warning_labels"]["chart_dataset_ref_drift"] == (
            "图表数据集引用漂移"
        )
        assert dashboard["result_quality_warning_labels"]["insight_suggestion_without_action"] == (
            "建议不可行动"
        )
        assert {
            "key": "sql_execution",
            "label": "SQL 执行",
        } in dashboard["failure_attribution_stage_catalog"]
        assert dashboard["trusted_observability_evidence_type_labels"][
            "semantic_context"
        ] == "语义上下文"
        assert dashboard["trusted_observability_review_action_labels"][
            "fill_safety_decisions"
        ] == "补齐安全决策"
        assert dashboard["trusted_observability_semantic_evidence_labels"][
            "semantic_schema_warning_count"
        ] == "Schema 告警"

        training_ops_response = client.get("/api/training-ops/summary", headers=ADMIN_HEADERS)
        assert training_ops_response.status_code == 200
        training_ops_payload = training_ops_response.json()
        assert (
            training_ops_payload["summary"]["runtime_feedback_record_count"]
            == refreshed_record_count
        )
        assert "runtime_feedback_consumed_record_count" in training_ops_payload["summary"]
        assert "runtime_feedback_consumed_rate" in training_ops_payload["summary"]
        assert (
            training_ops_payload["runtime_feedback_summary"]["record_count"]
            == refreshed_record_count
        )
        assert (
            training_ops_payload["project_readiness_summary"]["runtime_feedback_record_count"]
            == refreshed_record_count
        )
        assert training_ops_payload["result_quality_warning_labels"]["chart_dataset_ref_drift"] == (
            "图表数据集引用漂移"
        )
        assert {
            "key": "sql_execution",
            "label": "SQL 执行",
        } in training_ops_payload["failure_attribution_stage_catalog"]
        assert training_ops_payload["trusted_observability_evidence_type_labels"][
            "semantic_context"
        ] == "语义上下文"
        assert training_ops_payload["trusted_observability_review_action_labels"][
            "fill_safety_decisions"
        ] == "补齐安全决策"
        assert training_ops_payload["trusted_observability_semantic_evidence_labels"][
            "semantic_schema_warning_count"
        ] == "Schema 告警"

        training_pack_response = client.get(
            "/api/runtime-feedback/training-pack", headers=ADMIN_HEADERS
        )
        assert training_pack_response.status_code == 200
        training_pack = training_pack_response.json()
        assert "summary" in training_pack
        assert "ready_for_preference_tuning" in training_pack["summary"]
        assert "provider_distribution" in training_pack["summary"]
        assert "fallback_record_count" in training_pack["summary"]
        assert "repair_record_count" in training_pack["summary"]
        assert "visual_override" in training_pack["summary"]["tag_distribution"]

        briefing_response = client.get("/api/runtime-feedback/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert "current_stage" in briefing
        assert "recommended_commands" in briefing
        assert "result_quality_feedback_record_count" in briefing["metrics"]
        assert "result_quality_needs_review_record_count" in briefing["metrics"]
        assert "result_quality_review_action_record_count" in briefing["metrics"]
        assert "result_quality_review_clear" in briefing["metrics"]
        assert "result_quality_review_action_distribution" in briefing["metrics"]
        assert "trusted_observability_observed_record_count" in briefing["metrics"]
        assert "trusted_observability_missing_record_count" in briefing["metrics"]
        assert "trusted_observability_coverage_clear" in briefing["metrics"]
        assert "trusted_observability_review_action_distribution" in briefing["metrics"]

        handoff_response = client.get("/api/runtime-feedback/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff = handoff_response.json()
        assert "briefing" in handoff
        assert "operational_highlights" in handoff
        assert "export_targets" in handoff
        assert any(item["key"] == "share_md" for item in handoff["export_targets"])
        assert any(item["key"] == "archive_manifest" for item in handoff["export_targets"])
        assert any(item["key"] == "runtime_feedback_gap_report" for item in handoff["export_targets"])
        assert any(
            item["key"] == "runtime_feedback_gap_queue_csv"
            for item in handoff["export_targets"]
        )
        assert any(
            item["key"] == "runtime_feedback_collection_workbook_csv"
            for item in handoff["export_targets"]
        )
        assert any(
            item["key"] == "runtime_feedback_collection_workbook_manifest"
            for item in handoff["export_targets"]
        )
        evidence_summary = handoff["evidence_summary"]
        assert "result_quality_feedback_record_count" in evidence_summary
        assert "result_quality_needs_review_record_count" in evidence_summary
        assert "result_quality_review_action_record_count" in evidence_summary
        assert "result_quality_review_clear" in evidence_summary
        assert "result_quality_warning_label_distribution" in evidence_summary
        assert "result_quality_review_action_distribution" in evidence_summary
        assert "trusted_observability_observed_record_count" in evidence_summary
        assert "trusted_observability_observed_rate" in evidence_summary
        assert "trusted_observability_missing_record_count" in evidence_summary
        assert "trusted_observability_coverage_clear" in evidence_summary
        assert "trusted_observability_semantic_evidence_record_count" in evidence_summary
        assert "trusted_observability_evidence_type_distribution" in evidence_summary
        assert "trusted_observability_missing_evidence_distribution" in evidence_summary
        assert "trusted_observability_review_action_distribution" in evidence_summary
        assert "trusted_observability_semantic_evidence_count_distribution" in evidence_summary
        assert (
            evidence_summary["trusted_observability_missing_record_count"]
            == dashboard["summary"]["trusted_observability_missing_record_count"]
        )
        assert (
            evidence_summary["trusted_observability_coverage_clear"]
            == dashboard["summary"]["trusted_observability_coverage_clear"]
        )
        trusted_observability_status = (
            "已清除"
            if evidence_summary["trusted_observability_coverage_clear"]
            else f"需复核 ({evidence_summary['trusted_observability_missing_record_count']} 条)"
        )
        result_quality_status = (
            "已清除"
            if evidence_summary["result_quality_review_clear"]
            else f"需复核 ({evidence_summary['result_quality_needs_review_record_count']} 条)"
        )

        briefing_md_response = client.get(
            "/api/runtime-feedback/export/briefing.md", headers=ADMIN_HEADERS
        )
        assert briefing_md_response.status_code == 200
        assert briefing_md_response.headers["content-type"].startswith("text/markdown")

        handoff_md_response = client.get(
            "/api/runtime-feedback/export/handoff.md", headers=ADMIN_HEADERS
        )
        assert handoff_md_response.status_code == 200
        assert handoff_md_response.headers["content-type"].startswith("text/markdown")
        assert "可信观测已覆盖记录" in handoff_md_response.text
        assert "trusted_observability_observed_record_count" not in handoff_md_response.text

        handoff_json_response = client.get(
            "/api/runtime-feedback/export/handoff", headers=ADMIN_HEADERS
        )
        assert handoff_json_response.status_code == 200
        assert handoff_json_response.headers["content-type"].startswith("application/json")

        share_response = client.get("/api/runtime-feedback/export/share.md", headers=ADMIN_HEADERS)
        assert share_response.status_code == 200
        assert share_response.headers["content-type"].startswith("text/markdown")
        assert "运行反馈分享摘要" in share_response.text
        assert f"结果质量复核：{result_quality_status}" in share_response.text
        assert "结果质量复核行动：" in share_response.text
        assert f"可信观测准入：{trusted_observability_status}" in share_response.text
        assert "可信观测审查动作：" in share_response.text

        manifest_response = client.get(
            "/api/runtime-feedback/export/archive-manifest", headers=ADMIN_HEADERS
        )
        assert manifest_response.status_code == 200
        assert manifest_response.headers["content-type"].startswith("application/json")
        manifest = manifest_response.json()
        assert manifest["title"] == "InsightSQL 运行反馈归档包"
        assert manifest["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "feedback_sync" for item in manifest["landing_paths"])
        manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
        assert manifest_summary_items["结果质量复核"] == result_quality_status
        assert manifest_summary_items["可信观测准入"] == trusted_observability_status
        trusted_observability_artifact = next(
            (
                item
                for item in manifest["artifacts"]
                if item["key"] == "runtime_feedback_trusted_observability_gap_csv"
            ),
            None,
        )
        assert trusted_observability_artifact is not None
        assert (
            trusted_observability_artifact["filename"]
            == "runtime-feedback-gap-report-latest.trusted-observability.csv"
        )
        result_quality_artifact = next(
            (
                item
                for item in manifest["artifacts"]
                if item["key"] == "runtime_feedback_result_quality_gap_csv"
            ),
            None,
        )
        assert result_quality_artifact is not None
        assert (
            result_quality_artifact["filename"]
            == "runtime-feedback-gap-report-latest.result-quality.csv"
        )
        assert any(item["key"] == "runtime_feedback_gap_report" for item in manifest["artifacts"])
        assert any(item["key"] == "runtime_feedback_gap_queue_csv" for item in manifest["artifacts"])
        assert any(
            item["key"] == "runtime_feedback_collection_workbook_csv"
            for item in manifest["artifacts"]
        )
        assert any(
            item["key"] == "runtime_feedback_collection_workbook_manifest"
            for item in manifest["artifacts"]
        )

        gap_report_response = client.get(
            "/api/runtime-feedback/export/runtime_feedback_gap_report",
            headers=ADMIN_HEADERS,
        )
        assert gap_report_response.status_code == 200
        assert gap_report_response.headers["content-type"].startswith("application/json")
        assert runtime_feedback_paths.feedback_output.exists()
        assert str(runtime_feedback_paths.feedback_output) != str(
            RUNTIME_FEEDBACK_PATHS.feedback_output
        )

        archive_response = client.get(
            "/api/runtime-feedback/export/archive.zip", headers=ADMIN_HEADERS
        )
        assert archive_response.status_code == 200
        assert archive_response.headers["content-type"].startswith("application/zip")
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "runtime-feedback-share-latest.md" in names
        assert "runtime-feedback-archive-manifest-latest.json" in names
        assert "runtime-feedback-dashboard-latest.json" in names
        assert "runtime-feedback-training-pack-latest.json" in names
        assert "runtime-feedback-gap-report-latest.json" in names
        assert "runtime-feedback-gap-report-latest.queue.csv" in names
        assert "runtime-feedback-gap-report-latest.result-quality.csv" in names
        assert "runtime-feedback-gap-report-latest.trusted-observability.csv" in names
        assert "runtime_feedback_collection_workbook.csv" in names
        assert "runtime_feedback_collection_workbook_manifest.json" in names
        assert "runtime-feedback-briefing-latest.md" in names
        assert "runtime-feedback-handoff-latest.json" in names
        assert "runtime-feedback-handoff-latest.md" in names
        readme_payload = archive.read("README.md").decode("utf-8")
        share_payload = archive.read("runtime-feedback-share-latest.md").decode("utf-8")
        assert "推荐打开顺序" in readme_payload
        assert "运行反馈缺口报告" in readme_payload
        assert "运行反馈采集队列 CSV" in readme_payload
        assert "运行反馈结果质量复核 CSV" in readme_payload
        assert "运行反馈可信观测缺口 CSV" in readme_payload
        assert "运行反馈采集 workbook CSV" in readme_payload
        assert "运行反馈采集 workbook manifest" in readme_payload
        assert f"结果质量复核：{result_quality_status}" in readme_payload
        assert f"结果质量复核：{result_quality_status}" in share_payload
        assert "结果质量复核行动：" in share_payload
        assert f"可信观测准入：{trusted_observability_status}" in readme_payload
        assert f"可信观测准入：{trusted_observability_status}" in share_payload
        assert "可信观测审查动作：" in share_payload
        assert "## 分享落点" in share_payload
