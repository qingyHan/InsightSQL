"""项目就绪报告测试。

覆盖 readiness summary、full verify 结果解析和项目升级准入信号。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.reporting.project_readiness_report import ProjectReadinessReportBuilder


def test_project_readiness_report_builds_summary(tmp_path: Path) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}, "report_path": "full.md"}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "ready_for_training": False,
                    "missing_required_modules": ["torch", "peft"],
                    "train_count": 14,
                    "adapter_exact_match_rate": 0.2,
                    "adapter_fallback_case_count": 5,
                    "latest_training_execution_evidence_observed": True,
                    "latest_training_execution_confirmed": True,
                    "latest_training_run_label": "combined_smoke_dlcv",
                    "latest_training_global_step": 1,
                    "latest_training_adapter_artifacts_ready": True,
                    "runtime_feedback_preference_count": 8,
                    "runtime_feedback_revision_count": 3,
                    "runtime_feedback_supervised_mix_count": 11,
                    "runtime_feedback_instruction_mix_count": 11,
                    "runtime_feedback_chat_mix_count": 11,
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": False,
                    "runtime_feedback_export_db_refresh_ok": False,
                    "runtime_feedback_export_db_refresh_error_type": "OperationalError",
                    "runtime_feedback_export_db_refresh_message": (
                        "System database unavailable; refreshed governance reports "
                        "from existing runtime feedback artifacts."
                    ),
                    "runtime_feedback_export_system_database_url_redacted": (
                        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                    ),
                    "runtime_feedback_export_system_database_driver": "postgresql+psycopg",
                    "runtime_feedback_export_system_database_database": "insightsql",
                    "runtime_feedback_export_record_count": 55,
                    "runtime_feedback_export_preference_record_count": 55,
                    "runtime_feedback_export_revision_record_count": 14,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "contract_count": 5,
                    "combined_record_count": 17,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 1,
                    "mapping_raw_coverage_rate": 1.0,
                    "mapping_analytics_coverage_rate": 1.0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "real_pending_count": 5,
                    "real_current_review_pool_candidate_count": 9,
                    "real_current_review_pool_pending_count": 9,
                    "real_current_review_pool_invalid_approved_count": 0,
                    "real_current_review_pool_evaluation_ready": False,
                    "real_cleanup_queue_count": 9,
                    "real_cleanup_queue_unique_question_count": 9,
                    "real_cleanup_queue_pending_count": 9,
                    "real_cleanup_queue_resolved_count": 0,
                    "real_cleanup_queue_excluded_count": 0,
                    "real_cleanup_suggested_resolved_count": 4,
                    "real_cleanup_suggested_excluded_count": 5,
                    "real_cleanup_manual_review_count": 0,
                    "real_sync_conflict_overlap_count": 4,
                    "real_sync_orphaned_review_count": 5,
                    "real_rebased_orphaned_review_count": 5,
                    "real_unarchived_orphaned_review_count": 0,
                    "real_orphaned_review_archive_clear": True,
                    "demo_pending_count": 9,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "record_count": 3,
                    "helpful_rate": 1.0,
                    "accepted_rate": 1.0,
                    "trusted_observability_observed_record_count": 2,
                    "trusted_observability_observed_rate": 0.6667,
                    "trusted_observability_trace_failure_record_count": 1,
                    "trusted_observability_trace_failure_samples": [
                        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR"
                    ],
                    "model_backed_feedback_record_count": 2,
                    "target_model_backed_record_count": 10,
                    "remaining_model_backed_record_count": 8,
                    "provider_mix_ready": False,
                    "ready_for_operational_tuning": False,
                },
                "distributions": {
                    "trusted_observability_evidence_type_distribution": {
                        "semantic_context": 1,
                        "trace_events": 2,
                    },
                    "trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 3,
                        "semantic_schema_warning_count": 1,
                    },
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        output_path=output,
    )

    assert payload["summary"]["system_verify_ok"] is True
    assert payload["summary"]["combined_train_count"] == 14
    assert payload["summary"]["demo_holdout_invalid_approved_count"] == 1
    assert payload["summary"]["runtime_feedback_record_count"] == 3
    assert (
        payload["summary"]["runtime_feedback_trusted_observability_observed_record_count"]
        == 2
    )
    assert payload["summary"]["runtime_feedback_trusted_observability_observed_rate"] == 0.6667
    assert (
        payload["summary"][
            "runtime_feedback_trusted_observability_trace_failure_record_count"
        ]
        == 1
    )
    assert payload["summary"][
        "runtime_feedback_trusted_observability_trace_failure_samples"
    ] == [
        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR"
    ]
    assert payload["summary"][
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 1,
        "trace_events": 2,
    }
    assert payload["summary"][
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 3,
        "semantic_schema_warning_count": 1,
    }
    assert payload["summary"]["latest_training_execution_confirmed"] is True
    assert payload["summary"]["latest_training_execution_evidence_observed"] is True
    assert payload["summary"]["latest_training_run_label"] == "combined_smoke_dlcv"
    assert payload["summary"]["latest_training_global_step"] == 1
    assert payload["summary"]["real_holdout_pending_count"] == 9
    assert payload["summary"]["real_holdout_historical_pending_count"] == 5
    assert payload["summary"]["real_holdout_current_review_pool_available"] is True
    assert payload["summary"]["real_holdout_current_review_pool_candidate_count"] == 9
    assert payload["summary"]["real_holdout_cleanup_queue_count"] == 9
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert (
        "运行反馈可信观测语义证据: "
        "`命中指标: 3 · Schema 告警: 1`"
        in markdown
    )
    assert "运行反馈可信观测失败轨迹记录: `1`" in markdown
    assert "Runtime feedback trusted observability semantic evidence counts" not in markdown
    assert payload["summary"]["real_holdout_cleanup_queue_pending_count"] == 9
    assert payload["summary"]["real_holdout_cleanup_suggested_resolved_count"] == 4
    assert payload["summary"]["real_holdout_cleanup_suggested_excluded_count"] == 5
    assert payload["summary"]["real_holdout_sync_conflict_overlap_count"] == 4
    assert payload["summary"]["real_holdout_sync_orphaned_review_count"] == 5
    assert payload["summary"]["real_holdout_unarchived_orphaned_review_count"] == 0
    assert payload["summary"]["real_holdout_orphaned_review_archive_clear"] is True
    assert payload["summary"]["runtime_feedback_preference_count"] == 8
    assert payload["summary"]["runtime_feedback_revision_count"] == 3
    assert payload["summary"]["runtime_feedback_supervised_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_instruction_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_chat_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_export_db_refresh_ok"] is False
    assert payload["summary"]["runtime_feedback_export_db_refresh_error_type"] == "OperationalError"
    assert payload["summary"]["runtime_feedback_export_db_refresh_message"] == (
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert payload["summary"]["runtime_feedback_export_system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert payload["summary"]["runtime_feedback_export_system_database_driver"] == (
        "postgresql+psycopg"
    )
    assert payload["summary"]["runtime_feedback_export_system_database_database"] == "insightsql"
    assert payload["summary"]["runtime_feedback_export_record_count"] == 55
    assert payload["summary"]["runtime_feedback_export_preference_record_count"] == 55
    assert payload["summary"]["runtime_feedback_export_revision_record_count"] == 14
    assert payload["summary"]["runtime_feedback_training_pack_ready_for_tuning"] is True
    assert payload["summary"]["runtime_feedback_provider_mix_ready"] is False
    assert payload["summary"]["runtime_feedback_model_backed_record_count"] == 2
    assert payload["summary"]["runtime_feedback_target_model_backed_record_count"] == 10
    assert payload["summary"]["runtime_feedback_remaining_model_backed_record_count"] == 8
    assert payload["summary"]["runtime_feedback_ready_for_operational_tuning"] is False
    assert payload["summary"]["runtime_feedback_ready_for_tuning"] is False
    assert output.exists()
    assert output.with_suffix(".md").exists()
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 项目就绪报告" in markdown
    assert "## 总览" in markdown
    assert "系统全链验证: `是`" in markdown
    assert "真实留出集当前审核池待审核: `9`" in markdown
    assert "真实留出集清理队列: `总计 9` / `待确认 9`" in markdown
    assert "真实 holdout" not in markdown
    assert "System verify OK" not in markdown
    assert "Full verify OK" not in markdown
    assert "Real holdout" not in markdown
    assert "原始映射覆盖率: `1.0`" in markdown
    assert "分析层映射覆盖率: `1.0`" in markdown
    assert "运行反馈模型驱动反馈: `2` / `目标 10` / `剩余 8`" in markdown
    assert "运行反馈导出系统库刷新: `否`" in markdown
    assert "运行反馈导出刷新消息: `系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。`" in markdown
    assert (
        "运行反馈导出数据源: `postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql`"
        in markdown
    )
    assert "运行反馈导出记录: `55` / `偏好 55` / `修订 14`" in markdown
    assert "System database unavailable" not in markdown
    assert "runtime feedback artifacts" not in markdown
    assert "insightsql:***" in markdown
    assert "insightsql:" in markdown
    assert "insightsql:secret" not in markdown
    assert "Raw 映射覆盖率" not in markdown
    assert "Analytics 映射覆盖率" not in markdown
    assert "运行反馈可信观测覆盖率: `0.6667`" in markdown
    assert "Runtime feedback trusted observability observed rate" not in markdown


def test_project_readiness_report_reads_runtime_feedback_export_refresh_report(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_export_refresh = tmp_path / "runtime-feedback-export-refresh-latest.json"
    runtime_feedback_export_refresh.write_text(
        json.dumps(
            {
                "db_refresh_ok": False,
                "db_refresh_error_type": "OperationalError",
                "db_refresh_message": (
                    "System database unavailable; refreshed governance reports "
                    "from existing runtime feedback artifacts."
                ),
                "system_database_url": None,
                "system_database_url_redacted": (
                    "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                ),
                "system_database_driver": "postgresql+psycopg",
                "system_database_database": "insightsql",
                "runtime_feedback_manifest": {"record_count": 55},
                "preference_manifest": {"record_count": 55},
                "revision_manifest": {"record_count": 14},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        runtime_feedback_export_refresh_report_path=runtime_feedback_export_refresh,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_export_db_refresh_ok"] is False
    assert summary["runtime_feedback_export_db_refresh_error_type"] == "OperationalError"
    assert summary["runtime_feedback_export_db_refresh_message"] == (
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert summary["runtime_feedback_export_system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert summary["runtime_feedback_export_system_database_driver"] == "postgresql+psycopg"
    assert summary["runtime_feedback_export_system_database_database"] == "insightsql"
    assert summary["runtime_feedback_export_record_count"] == 55
    assert summary["runtime_feedback_export_preference_record_count"] == 55
    assert summary["runtime_feedback_export_revision_record_count"] == 14
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈导出系统库刷新: `否`" in markdown
    assert "运行反馈导出记录: `55` / `偏好 55` / `修订 14`" in markdown
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "System database unavailable" not in serialized
    assert "existing runtime feedback artifacts" not in serialized
    assert "system_database_url" not in summary


def test_project_readiness_report_accepts_top_level_full_verify_ok(tmp_path: Path) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"ok": True}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
    )

    assert payload["summary"]["system_verify_ok"] is True
    assert payload["summary"]["real_holdout_pending_count"] == 0
    assert payload["summary"]["real_holdout_current_review_pool_available"] is False
    assert payload["summary"]["runtime_feedback_training_pack_ready_for_tuning"] is False
    assert payload["summary"]["runtime_feedback_provider_mix_ready"] is False
    assert payload["summary"]["runtime_feedback_ready_for_operational_tuning"] is False


def test_project_readiness_report_summarizes_full_verify_without_step_output(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(
        json.dumps(
            {
                "ok": False,
                "status": "attention",
                "incomplete": False,
                "failed_steps": [],
                "failed_gates": ["release_scorecard_ready"],
                "system_steps_complete": True,
                "generated_at": "2026-07-02T00:00:00Z",
                "source_revision": "abc123",
                "steps": [
                    {
                        "name": "backend_unit_tests",
                        "ok": True,
                        "command": ["python", "-m", "pytest"],
                        "resolved_command": [
                            "/tmp/project/apps/api/.venv/bin/python3",
                            "-m",
                            "pytest",
                        ],
                        "stdout": "1522 passed",
                        "stderr": "",
                    }
                ],
                "release_scorecard": {
                    "ok": True,
                    "ready": False,
                    "status": "attention",
                    "blocker_count": 3,
                    "review_note_count": 1,
                    "runtime_feedback_gap_blocker_count": 3,
                    "runtime_feedback_model_backed_preflight_message": (
                        "远程 API chat completions 预检失败：HTTP 403，"
                        "provider code=30001，provider message=balance low。"
                    ),
                    "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                    "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
                    "runtime_feedback_model_backed_preflight_remote_api_error_message": (
                        "balance low"
                    ),
                    "stdout": "large scorecard summary",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
    )

    assert payload["summary"]["system_verify_ok"] is True
    full_verify_evidence = payload["full_verify"]
    assert full_verify_evidence["system_ok"] is True
    assert full_verify_evidence["reported_ok"] is False
    assert full_verify_evidence["step_count"] == 1
    assert full_verify_evidence["failed_step_count"] == 0
    assert full_verify_evidence["failed_gate_count"] == 1
    assert full_verify_evidence["failed_gates"] == ["release_scorecard_ready"]
    assert "steps" not in full_verify_evidence
    assert "stdout" not in json.dumps(full_verify_evidence)
    assert ".venv/bin/python" not in json.dumps(full_verify_evidence)
    assert full_verify_evidence["release_scorecard"] == {
        "ok": True,
        "ready": False,
        "status": "attention",
        "blocker_count": 3,
        "review_note_count": 1,
        "runtime_feedback_gap_blocker_count": 3,
        "runtime_feedback_model_backed_preflight_message": (
            "远程 API 对话补全预检失败：HTTP 403。"
        ),
    }
    serialized_evidence = json.dumps(full_verify_evidence, ensure_ascii=False)
    assert "chat completions" not in json.dumps(full_verify_evidence, ensure_ascii=False)
    assert "provider code" not in json.dumps(full_verify_evidence, ensure_ascii=False)
    assert "provider message" not in json.dumps(full_verify_evidence, ensure_ascii=False)
    assert "供应商错误码" not in serialized_evidence
    assert "供应商错误信息" not in serialized_evidence
    assert "runtime_feedback_model_backed_preflight_remote_api_http_status_code" not in serialized_evidence
    assert "runtime_feedback_model_backed_preflight_remote_api_error_code" not in serialized_evidence
    assert "runtime_feedback_model_backed_preflight_remote_api_error_message" not in serialized_evidence
    assert "30001" not in serialized_evidence
    assert "balance low" not in serialized_evidence


def test_project_readiness_report_does_not_treat_release_gate_failure_as_system_failure(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(
        json.dumps(
            {
                "ok": False,
                "status": "failed",
                "incomplete": False,
                "failed_steps": [],
                "steps": [
                    {"name": "backend_unit_tests", "ok": True},
                    {"name": "frontend_build", "ok": True},
                    {"name": "runtime_feedback_export_refresh", "ok": True},
                ],
                "release_scorecard": {
                    "ok": True,
                    "ready": False,
                    "status": "attention",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
    )

    assert payload["summary"]["system_verify_ok"] is True


def test_project_readiness_report_blocks_tuning_when_result_quality_needs_review(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 2,
                    "result_quality_review_action_record_count": 1,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_training_pack_ready_for_tuning"] is True
    assert summary["runtime_feedback_provider_mix_ready"] is True
    assert summary["runtime_feedback_result_quality_feedback_record_count"] == 5
    assert summary["runtime_feedback_result_quality_needs_review_record_count"] == 2
    assert summary["runtime_feedback_result_quality_review_action_record_count"] == 1
    assert summary["runtime_feedback_result_quality_review_clear"] is False
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈结果质量待复核: `2`" in markdown
    assert "Runtime feedback result quality needs-review" not in markdown


def test_project_readiness_report_blocks_tuning_when_result_quality_feedback_quarantined(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_preference_skipped_result_quality_needs_review_count": 1,
                    "runtime_feedback_revision_skipped_result_quality_needs_review_count": 2,
                    "runtime_feedback_skipped_result_quality_needs_review_count": 3,
                    "runtime_feedback_skipped_result_quality_warning_code_distribution": {
                        "dataset_without_chart": 2,
                        "insight_evidence_ref_drift": 1,
                    },
                    "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": {
                        "execution": 1,
                        "insight": 1,
                        "visualization": 1,
                    },
                    "runtime_feedback_skipped_result_quality_trace_failure_record_count": 2,
                    "runtime_feedback_skipped_result_quality_trace_failure_samples": [
                        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
                        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
                    ],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                },
                "result_quality_warning_labels": {
                    "dataset_without_chart": "数据集未覆盖",
                    "insight_evidence_ref_drift": "洞察引用漂移",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_result_quality_review_clear"] is True
    assert summary["runtime_feedback_result_quality_quarantine_clear"] is False
    assert summary["runtime_feedback_preference_skipped_result_quality_needs_review_count"] == 1
    assert summary["runtime_feedback_revision_skipped_result_quality_needs_review_count"] == 2
    assert summary["runtime_feedback_skipped_result_quality_needs_review_count"] == 3
    assert summary["runtime_feedback_skipped_result_quality_warning_code_distribution"] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert summary["runtime_feedback_skipped_result_quality_warning_label_distribution"] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert summary["runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert summary["runtime_feedback_skipped_result_quality_trace_failure_record_count"] == 2
    assert summary["runtime_feedback_skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈隔离样本待复核: `3`" in markdown
    assert (
        "运行反馈隔离复核信号: `数据集未覆盖: 2 · 洞察引用漂移: 1`"
    ) in markdown
    assert "dataset_without_chart" not in markdown
    assert "insight_evidence_ref_drift" not in markdown
    assert (
        "运行反馈隔离失败轨迹阶段: `SQL 执行: 1 · 可视化: 1 · 洞察生成: 1`"
        in markdown
    )
    assert "运行反馈隔离失败轨迹记录: `2`" in markdown
    assert "Runtime feedback skipped result quality needs-review" not in markdown


def test_project_readiness_report_blocks_tuning_when_gap_report_has_trusted_observability_gaps(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "record_count": 50,
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_observed_rate": 1.0,
                },
                "distributions": {
                    "trusted_observability_evidence_type_distribution": {
                        "semantic_context": 50,
                        "trace_events": 50,
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_feedback_gap = tmp_path / "runtime_feedback_gap.json"
    runtime_feedback_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "trusted_observability_observed_record_count": 48,
                    "trusted_observability_missing_record_count": 2,
                    "trusted_observability_observed_rate": 0.96,
                    "trusted_observability_coverage_clear": False,
                    "trusted_observability_evidence_type_distribution": {
                        "semantic_context": 48,
                        "trace_events": 48,
                    },
                    "trusted_observability_missing_evidence_distribution": {
                        "repair_attempts": 2,
                        "sql_generation_provenance": 2,
                    },
                    "trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 48,
                        "semantic_schema_warning_count": 2,
                    },
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        runtime_feedback_gap_report_path=runtime_feedback_gap,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_trusted_observability_observed_record_count"] == 48
    assert summary["runtime_feedback_trusted_observability_missing_record_count"] == 2
    assert summary["runtime_feedback_trusted_observability_observed_rate"] == 0.96
    assert summary["runtime_feedback_trusted_observability_coverage_clear"] is False
    assert summary["runtime_feedback_trusted_observability_evidence_type_distribution"] == {
        "semantic_context": 48,
        "trace_events": 48,
    }
    assert summary[
        "runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "sql_generation_provenance": 2,
    }
    assert summary[
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 48,
        "semantic_schema_warning_count": 2,
    }
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈可信观测缺失记录: `2`" in markdown
    assert "运行反馈可信观测准入: `否`" in markdown
    assert "运行反馈可信观测缺失证据: `SQL 生成证据: 2 · 修复尝试: 2`" in markdown
    assert "Runtime feedback trusted observability missing records" not in markdown


def test_project_readiness_report_blocks_tuning_when_training_pack_trusted_observability_missing(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_trusted_observability_coverage_clear": False,
                    "runtime_feedback_trusted_observability_evidence_type_distribution": {
                        "semantic_context": 20,
                        "trace_events": 20,
                    },
                    "runtime_feedback_trusted_observability_missing_evidence_distribution": {
                        "sql_generation_provenance": 2,
                    },
                    "runtime_feedback_trusted_observability_review_action_distribution": {
                        "fill_sql_generation_provenance": 2,
                    },
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 20,
                    },
                    "runtime_feedback_trusted_observability_trace_failure_record_count": 2,
                    "runtime_feedback_trusted_observability_trace_failure_samples": [
                        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
                    ],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "record_count": 50,
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_feedback_gap = tmp_path / "runtime_feedback_gap.json"
    runtime_feedback_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_missing_record_count": 0,
                    "trusted_observability_observed_rate": 1.0,
                    "trusted_observability_coverage_clear": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        runtime_feedback_gap_report_path=runtime_feedback_gap,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_trusted_observability_coverage_clear"] is True
    assert summary["runtime_feedback_training_pack_trusted_observability_coverage_clear"] is False
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "sql_generation_provenance": 2,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {
        "fill_sql_generation_provenance": 2,
    }
    assert (
        summary[
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
        ]
        == 2
    )
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert summary["runtime_feedback_ready_for_operational_tuning"] is True
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert summary["runtime_feedback_ready_for_revision_tuning"] is False
    assert summary["runtime_feedback_ready_for_supervised_mix_tuning"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈训练包可信观测准入: `否`" in markdown
    assert "运行反馈训练包缺失证据: `SQL 生成证据: 2`" in markdown
    assert "运行反馈训练包复核行动: `补齐 SQL 生成证据: 2`" in markdown
    assert "运行反馈训练包失败轨迹记录: `2`" in markdown
    assert "Runtime feedback training-pack trusted observability coverage clear" not in markdown


def test_project_readiness_report_promotes_runtime_feedback_gap_blockers(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps({"summary": {"record_count": 1}}, ensure_ascii=False),
        encoding="utf-8",
    )
    runtime_feedback_gap = tmp_path / "runtime_feedback_gap.json"
    runtime_feedback_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "target_record_count": 50,
                    "remaining_record_count": 49,
                },
                "collection_plan": {
                    "target_record_count": 50,
                    "current_record_count": 1,
                    "remaining_record_count": 49,
                    "target_preference_count": 10,
                    "current_preference_count": 1,
                    "remaining_preference_count": 9,
                    "target_revision_count": 10,
                    "current_revision_count": 1,
                    "remaining_revision_count": 9,
                    "target_model_backed_record_count": 10,
                    "current_model_backed_record_count": 0,
                    "remaining_model_backed_record_count": 10,
                    "queued_session_candidate_count": 2,
                    "model_backed_queued_session_candidate_count": 0,
                    "non_model_backed_queued_session_candidate_count": 2,
                    "minimum_new_session_count": 47,
                    "requires_new_sessions": True,
                    "minimum_new_model_backed_session_count": 10,
                    "requires_model_backed_sessions": True,
                    "needs_preference_labels": True,
                    "needs_revision_labels": True,
                },
                "blockers": [
                    "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                    "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        runtime_feedback_gap_report_path=runtime_feedback_gap,
        output_path=output,
    )

    summary = payload["summary"]
    assert summary["runtime_feedback_gap_blocker_count"] == 2
    expected_gap_blockers = [
        "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    assert summary["runtime_feedback_gap_blockers"] == expected_gap_blockers
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    persisted_payload = output.read_text(encoding="utf-8")
    for serialized in (serialized_payload, persisted_payload):
        assert "运行反馈目标为 50 条" in serialized
        assert "偏好反馈目标为 10 条" in serialized
        assert "runtime feedback 目标" not in serialized
        assert "preference 目标" not in serialized
    assert summary["runtime_feedback_collection_plan_queued_session_candidate_count"] == 2
    assert (
        summary[
            "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ]
        == 0
    )
    assert (
        summary[
            "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        ]
        == 2
    )
    assert summary["runtime_feedback_collection_plan_requires_new_sessions"] is True
    assert (
        summary["runtime_feedback_collection_plan_minimum_new_model_backed_session_count"]
        == 10
    )
    assert summary["runtime_feedback_collection_plan_requires_model_backed_sessions"] is True
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈采集阻塞项: `2`" in markdown
    assert "Runtime feedback gap blockers" not in markdown
    assert "runtime feedback 目标" not in markdown
    assert "preference 目标" not in markdown


def test_project_readiness_report_preserves_runtime_feedback_observability_evidence_types(
    tmp_path: Path,
) -> None:
    full_verify = tmp_path / "full_verify.json"
    full_verify.write_text(json.dumps({"summary": {"ok": True}}, ensure_ascii=False), encoding="utf-8")
    training_readiness = tmp_path / "training_readiness.json"
    training_readiness.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    data_governance = tmp_path / "data_governance.json"
    data_governance.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_dashboard = tmp_path / "holdout_dashboard.json"
    holdout_dashboard.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    runtime_feedback_dashboard = tmp_path / "runtime_feedback_dashboard.json"
    runtime_feedback_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "record_count": 4,
                    "trusted_observability_observed_record_count": 3,
                    "trusted_observability_observed_rate": 0.75,
                },
                "distributions": {
                    "trusted_observability_evidence_type_distribution": {
                        "repair_attempts": 1,
                        "safety_decisions": 2,
                        "semantic_context": 3,
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "project_readiness.json"

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=full_verify,
        training_readiness_bundle_path=training_readiness,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        output_path=output,
    )

    assert payload["summary"][
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "repair_attempts": 1,
        "safety_decisions": 2,
        "semantic_context": 3,
    }
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert (
        "运行反馈可信观测证据类型: "
        "`语义上下文: 3 · 安全决策: 2 · 修复尝试: 1`"
    ) in markdown
    evidence_line = next(
        line
        for line in markdown.splitlines()
        if line.startswith("- 运行反馈可信观测证据类型:")
    )
    assert "semantic_context" not in evidence_line
    assert "safety_decisions" not in evidence_line
