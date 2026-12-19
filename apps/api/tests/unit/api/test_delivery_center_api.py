"""delivery-center API 测试。

覆盖交付中心摘要、简报、交接、刷新运行、权限和导出归档端点。
不覆盖交付中心 builder 的全部快照字段组合规则。
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.api.routes import delivery_center as delivery_center_route
from app.application.delivery_center import DeliveryCenterService
from app.application.delivery_center.paths import DeliveryCenterPaths
from app.core.database import SessionLocal
from app.main import app
from app.models.db import AuditLogModel
from app.models.enums import AuditEntityType
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS

BUSINESS_USER_HEADERS = {"X-User-Id": "biz-chaoyang", "X-User-Role": "business_user"}


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _archive_text_payload(archive: zipfile.ZipFile) -> str:
    chunks: list[str] = []
    for name in archive.namelist():
        if name.endswith((".json", ".md", ".txt", ".csv")):
            chunks.append(archive.read(name).decode("utf-8"))
    return "\n".join(chunks)


def _write_delivery_assets(tmp_path: Path) -> tuple[DeliveryCenterPaths, dict[str, Path]]:
    generated_at = datetime.now(UTC).isoformat()
    source_revision = "test-revision"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    training_ops_refresh = tmp_path / "training-ops-refresh-latest.json"
    release_scorecard = tmp_path / "release-scorecard-latest.json"
    result_quality_gap_csv = (
        tmp_path / "runtime-feedback-gap-report-latest.result-quality.csv"
    )
    trusted_observability_gap_csv = (
        tmp_path / "runtime-feedback-gap-report-latest.trusted-observability.csv"
    )
    full_verify = tmp_path / "full-verify-latest.json"
    readme = tmp_path / "README.md"
    startup_guide = tmp_path / "startup-guide.md"

    _write_json(
        project_readiness,
        {
            "generated_at": generated_at,
            "source_revision": source_revision,
            "summary": {
                "system_verify_ok": True,
                "runtime_feedback_record_count": 7,
                "runtime_feedback_preference_count": 7,
                "runtime_feedback_revision_count": 1,
                "runtime_feedback_supervised_mix_count": 8,
                "adapter_fallback_case_count": 0,
                "combined_train_count": 134,
            },
        },
    )
    _write_json(
        training_ops_refresh,
        {
            "generated_at": generated_at,
            "source_revision": source_revision,
            "summary": {
                "system_verify_ok": True,
                "runtime_feedback_record_count": 90,
                "runtime_feedback_preference_count": 90,
                "runtime_feedback_revision_count": 39,
                "runtime_feedback_supervised_mix_count": 129,
                "adapter_fallback_case_count": 1,
                "combined_train_count": 134,
            },
        },
    )
    _write_json(
        full_verify,
        {
            "generated_at": generated_at,
            "source_revision": source_revision,
            "ok": True,
            "steps": [
                {
                    "name": "backend_unit_tests",
                    "ok": True,
                    "duration_seconds": 12.3,
                    "returncode": 0,
                    "command": ["python", "-m", "pytest", "apps/api/tests/unit", "-q"],
                    "stdout": "233 passed in 12.3s",
                },
                {
                    "name": "frontend_build",
                    "ok": True,
                    "duration_seconds": 8.4,
                    "returncode": 0,
                    "command": ["npm", "run", "build"],
                    "stdout": "vite build passed",
                },
                {
                    "name": "docker_validate",
                    "ok": True,
                    "duration_seconds": 18.5,
                    "returncode": 0,
                    "command": [
                        "python",
                        "tools/dev/validate_docker_stack.py",
                        "--reset-data",
                        "--no-build",
                    ],
                    "stdout": "Docker 栈联调验证通过",
                },
            ],
        },
    )
    _write_json(
        release_scorecard,
        {
            "generated_at": generated_at,
            "source_revision": source_revision,
            "ready": True,
            "status": "pass",
            "recommended_actions": [],
        },
    )
    readme.write_text("# InsightSQL\n\n交付测试 README。\n", encoding="utf-8")
    startup_guide.write_text("# 启动指南\n\n交付测试启动文档。\n", encoding="utf-8")
    result_quality_gap_csv.write_text(
        "session_id,feedback_id,warning_codes,warning_labels\ns1,f1,chart_dataset_ref_drift,图表数据集引用漂移\n",
        encoding="utf-8",
    )
    trusted_observability_gap_csv.write_text(
        "session_id,feedback_id,missing_evidence\ns1,f1,semantic_context\n",
        encoding="utf-8",
    )

    paths = DeliveryCenterPaths(
        root=tmp_path,
        project_readiness_report=project_readiness,
        training_ops_refresh_report=training_ops_refresh,
        full_verify_report=full_verify,
        readme_doc=readme,
        startup_guide_doc=startup_guide,
    )
    assets = {
        "project_readiness": project_readiness,
        "training_ops_refresh": training_ops_refresh,
        "release_scorecard": release_scorecard,
        "result_quality_gap_csv": result_quality_gap_csv,
        "trusted_observability_gap_csv": trusted_observability_gap_csv,
        "full_verify": full_verify,
        "readme": readme,
        "startup_guide": startup_guide,
    }
    return paths, assets


def _install_delivery_center_service(
    paths: DeliveryCenterPaths,
    monkeypatch: pytest.MonkeyPatch,
    *,
    refresh_runner: Callable[[object], dict[str, object]] | None = None,
) -> None:
    service = DeliveryCenterService(
        paths=paths,
        refresh_runner=refresh_runner,
        resolve_git_revision_fn=lambda: "test-revision",
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        delivery_center_route.get_delivery_center_service,
        lambda: service,
    )


def test_delivery_center_requires_explicit_release_scorecard_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    project_payload = json.loads(assets["project_readiness"].read_text(encoding="utf-8"))
    refresh_payload = json.loads(assets["training_ops_refresh"].read_text(encoding="utf-8"))
    refresh_payload["summary"] = dict(project_payload["summary"])
    _write_json(assets["training_ops_refresh"], refresh_payload)

    class ReadySecurityBaseline:
        def build(self, **_: object) -> dict[str, object]:
            return {
                "summary": {
                    "ready": True,
                    "check_count": 1,
                    "ready_check_count": 1,
                    "attention_check_count": 0,
                },
                "checks": [],
            }

    service = DeliveryCenterService(
        paths=paths,
        security_baseline_service=ReadySecurityBaseline(),
        resolve_git_revision_fn=lambda: "test-revision",
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        delivery_center_route.get_delivery_center_service,
        lambda: service,
    )

    try:
        with TestClient(app) as client:
            response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        overview = response.json()["overview"]
        assert overview["full_verify_ok"] is True
        assert overview["security_baseline_ready"] is True
        assert overview["full_verify_release_scorecard_ready"] is None
        assert overview["delivery_ready"] is False
    finally:
        app.dependency_overrides.pop(delivery_center_route.get_delivery_center_service, None)


def test_delivery_center_summary_highlights_snapshot_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _assets = _write_delivery_assets(tmp_path)
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["current_actor"]["user_role"] == "admin"
        assert payload["overview"]["acceptance_check_count"] == 3
        assert payload["overview"]["acceptance_passed_count"] == 3
        assert payload["overview"]["snapshot_drift_count"] >= 1
        assert "security_baseline" in payload
        assert payload["overview"]["security_baseline_check_count"] >= 1
        assert any(
            item["key"] == "runtime_feedback_record_count" for item in payload["snapshot_drift"]
        )
        assert any(item["key"] == "snapshot_drift" for item in payload["blockers"])
        assert any(item["key"] == "resync_reports" for item in payload["next_actions"])


def test_delivery_center_acceptance_summary_hides_structured_stdout_noise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    _write_json(
        assets["full_verify"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "ok": True,
            "steps": [
                {
                    "name": "project_readiness",
                    "ok": True,
                    "duration_seconds": 2.7,
                    "returncode": 0,
                    "command": [
                        "uv",
                        "run",
                        "--project",
                        "apps/api",
                        "python",
                        "-m",
                        "evaluation.reporting.project_readiness_report",
                    ],
                    "stdout": json.dumps(
                        {
                            "system_verify_ok": True,
                            "runtime_feedback_model_backed_preflight_ready": False,
                            "model_backed_unique_question_count": 5,
                            "runtime_feedback_export_db_refresh_message": (
                                "System database unavailable; refreshed governance reports "
                                "from existing runtime feedback artifacts."
                            ),
                        },
                        ensure_ascii=False,
                    ),
                },
                {
                    "name": "demo_enterprise_evaluation_suite",
                    "ok": True,
                    "duration_seconds": 4.2,
                    "returncode": 0,
                    "command": [
                        "uv",
                        "run",
                        "--project",
                        "apps/api",
                        "python",
                        "-m",
                        "evaluation.runners.run",
                    ],
                    "stdout": json.dumps(
                        {
                            "strict_end_to_end_matched": False,
                            "runtime_feedback_model_backed_preflight_ready": False,
                            "model_backed_unique_question_count": 5,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                },
                {
                    "name": "evaluation_smoke_suite",
                    "ok": True,
                    "duration_seconds": 4.5,
                    "returncode": 0,
                    "command": [
                        "uv",
                        "run",
                        "--project",
                        "apps/api",
                        "python",
                        "-m",
                        "evaluation.runners.run",
                    ],
                    "stdout": "\n".join(
                        [
                            "\x1b[32m10:08:04 [INFO]\x1b[0m planning feedback collected",
                            json.dumps(
                                {
                                    "case_count": 22,
                                    "strict_end_to_end_matched": False,
                                    "model_backed_unique_question_count": 5,
                                },
                                ensure_ascii=False,
                                indent=2,
                            ),
                        ]
                    ),
                }
            ],
        },
    )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        project_readiness_check = next(
            item
            for item in payload["acceptance_checks"]
            if item["key"] == "project_readiness"
        )
        assert project_readiness_check["summary"] == "结构化输出已记录，详见全链验收报告。"
        assert "runtime_feedback_model_backed_preflight_ready" not in project_readiness_check[
            "summary"
        ]
        assert "model_backed_unique_question_count" not in project_readiness_check["summary"]
        assert "runtime feedback artifacts" not in project_readiness_check["summary"]
        demo_suite_check = next(
            item
            for item in payload["acceptance_checks"]
            if item["key"] == "demo_enterprise_evaluation_suite"
        )
        assert demo_suite_check["summary"] == "结构化输出已记录，详见全链验收报告。"
        assert demo_suite_check["summary"] != "}"
        assert "runtime_feedback_model_backed_preflight_ready" not in demo_suite_check[
            "summary"
        ]
        assert "model_backed_unique_question_count" not in demo_suite_check["summary"]
        smoke_suite_check = next(
            item
            for item in payload["acceptance_checks"]
            if item["key"] == "evaluation_smoke_suite"
        )
        assert smoke_suite_check["summary"] == "结构化输出已记录，详见全链验收报告。"
        assert smoke_suite_check["summary"] != "}"
        assert "model_backed_unique_question_count" not in smoke_suite_check["summary"]


def test_delivery_center_blocks_open_release_feedback_quality_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    release_quality_summary = {
        "system_verify_ok": True,
        "runtime_feedback_record_count": 90,
        "runtime_feedback_preference_count": 90,
        "runtime_feedback_revision_count": 39,
        "runtime_feedback_supervised_mix_count": 129,
        "adapter_fallback_case_count": 1,
        "combined_train_count": 134,
        "latest_training_execution_state_observed": True,
        "latest_training_execution_evidence_observed": False,
        "latest_training_execution_confirmed": False,
        "release_scorecard_runtime_feedback_model_backed_preflight_ready": False,
        "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": "heuristic",
        "release_scorecard_runtime_feedback_model_backed_preflight_message": (
            "当前 INSIGHTSQL_LLM_BACKEND 为 heuristic，不能采集 model-backed feedback。"
        ),
        "release_scorecard_runtime_feedback_model_backed_preflight_local_model": (
            "xiyan_sql_qwencoder_7b"
        ),
        "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": False,
        "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": True,
        "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": False,
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": False,
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": None,
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host": (
            "api.example.test"
        ),
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path": "/v1",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model": (
            "provider/model-a"
        ),
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path": (
            "/chat/completions"
        ),
        "real_holdout_source_sufficient": False,
        "real_holdout_source_gap": 40,
        "demo_holdout_source_sufficient": True,
        "demo_holdout_source_gap": 0,
        "real_approved_model_backed_unique_question_count": 5,
        "model_backed_unique_question_count": 0,
        "real_holdout_standalone_ready_unique_question_count": 0,
        "real_holdout_standalone_ready_source_gap": 40,
        "real_holdout_collection_plan_target_model_backed_unique_question_count": 40,
        "real_holdout_collection_plan_current_model_backed_unique_question_count": 0,
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count": 40,
        "real_holdout_collection_plan_current_session_unique_question_count": 2,
        "real_holdout_collection_plan_session_only_smoke_target_record_count": 10,
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": 10,
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": 30,
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": True,
        "real_holdout_collection_plan_requires_model_backed_session_exports": True,
        "real_holdout_collection_plan_candidate_refresh_can_clear_gap": False,
        "missing_session_export_dir_count": 1,
        "missing_session_export_dirs": ["modeling/exports/sessions-local"],
        "real_holdout_sync_orphaned_review_count": 9,
        "real_holdout_unarchived_orphaned_review_count": 0,
        "real_holdout_orphaned_review_archive_clear": True,
        "release_scorecard_runtime_feedback_result_quality_status": "review",
        "release_scorecard_runtime_feedback_result_quality_feedback_count": 5,
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": 0,
        "release_scorecard_runtime_feedback_result_quality_review_action_count": 3,
        "release_scorecard_runtime_feedback_result_quality_review_clear": True,
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": {
            "semantic_context": 4,
            "trace_events": 6,
        },
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        },
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": 2,
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": False,
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        },
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": 3,
        "release_scorecard_runtime_feedback_warning_code_distribution": {
            "dataset_without_chart": 2,
            "insight_evidence_ref_drift": 1,
        },
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": {
            "execution": 1,
            "insight": 1,
            "visualization": 1,
        },
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": False,
        "release_scorecard_runtime_feedback_result_quality_review_count": 1,
    }
    for path in (assets["project_readiness"], assets["training_ops_refresh"]):
        _write_json(
            path,
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": release_quality_summary,
            },
        )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()

        assert summary_payload["overview"]["delivery_ready"] is False
        assert summary_payload["overview"]["snapshot_drift_count"] == 0
        assert (
            summary_payload["overview"]["latest_training_execution_state_observed"]
            is True
        )
        assert (
            summary_payload["overview"]["latest_training_execution_evidence_observed"]
            is False
        )
        assert summary_payload["overview"]["latest_training_execution_confirmed"] is False
        assert (
            summary_payload["overview"]["release_scorecard_runtime_feedback_result_quality_status"]
            == "review"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_ready"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
            ]
            == "heuristic"
        )
        assert (
            "不能采集 model-backed feedback"
            in summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_message"
            ]
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_model"
            ]
            == "xiyan_sql_qwencoder_7b"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
            ]
            is None
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
            ]
            is None
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
            ]
            is None
        )
        forbidden_remote_diagnostic_keys = {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
        }
        assert forbidden_remote_diagnostic_keys.isdisjoint(
            summary_payload["overview"]
        )
        assert summary_payload["overview"]["real_holdout_source_sufficient"] is False
        assert summary_payload["overview"]["real_holdout_source_gap"] == 40
        assert summary_payload["overview"]["demo_holdout_source_sufficient"] is True
        assert summary_payload["overview"]["demo_holdout_source_gap"] == 0
        assert (
            summary_payload["overview"]["real_approved_model_backed_unique_question_count"]
            == 5
        )
        assert summary_payload["overview"]["model_backed_unique_question_count"] == 0
        assert (
            summary_payload["overview"][
                "real_holdout_standalone_ready_unique_question_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"]["real_holdout_standalone_ready_source_gap"]
            == 40
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            ]
            == 40
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            ]
            == 40
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_current_session_unique_question_count"
            ]
            == 2
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_session_only_smoke_target_record_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            ]
            == 30
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_requires_model_backed_session_exports"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
            ]
            is False
        )
        assert summary_payload["overview"]["missing_session_export_dir_count"] == 1
        assert summary_payload["overview"]["missing_session_export_dirs"] == [
            "modeling/exports/sessions-local"
        ]
        assert summary_payload["overview"]["real_holdout_sync_orphaned_review_count"] == 9
        assert (
            summary_payload["overview"]["real_holdout_unarchived_orphaned_review_count"]
            == 0
        )
        assert summary_payload["overview"]["real_holdout_orphaned_review_archive_clear"] is True
        assert summary_payload["result_quality_warning_labels"]["dataset_without_chart"] == (
            "数据集未覆盖"
        )
        assert {"key": "sql_execution", "label": "SQL 执行"} in summary_payload[
            "failure_attribution_stage_catalog"
        ]
        assert summary_payload["trusted_observability_evidence_type_labels"][
            "semantic_context"
        ] == "语义上下文"
        assert summary_payload["trusted_observability_review_action_labels"][
            "fill_safety_decisions"
        ] == "补齐安全决策"
        assert summary_payload["trusted_observability_semantic_evidence_labels"][
            "semantic_schema_warning_count"
        ] == "Schema 告警"
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_warning_label_distribution"
        ] == {
            "数据集未覆盖": 2,
            "洞察引用漂移": 1,
        }
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ] == {
            "semantic_context": 4,
            "trace_events": 6,
        }
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ] == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
            ]
            == 2
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
            ]
            is False
        )
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ] == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_quarantined_needs_review_count"
            ]
            == 3
        )
        assert any(
            item["key"] == "release_scorecard_runtime_feedback_quality_gate"
            for item in summary_payload["blockers"]
        )
        release_feedback_blocker = next(
            item
            for item in summary_payload["blockers"]
            if item["key"] == "release_scorecard_runtime_feedback_quality_gate"
        )
        assert "发布评分卡" in release_feedback_blocker["description"]
        assert "release scorecard" not in release_feedback_blocker["description"]
        assert "状态 需复核" in release_feedback_blocker["description"]
        assert "状态 review" not in release_feedback_blocker["description"]
        assert "可信观测缺失 2 条" in release_feedback_blocker["description"]
        assert "模型后端预检未通过(规则引擎)" in release_feedback_blocker["description"]
        assert "模型后端预检未通过(heuristic)" not in release_feedback_blocker["description"]
        assert "真实留出集源池缺口 40 条" in release_feedback_blocker["description"]
        assert "real holdout 源池缺口 40 条" not in release_feedback_blocker["description"]
        assert any(
            item["key"] == "review_release_feedback_quality_gate"
            for item in summary_payload["next_actions"]
        )
        release_feedback_next_action = next(
            item
            for item in summary_payload["next_actions"]
            if item["key"] == "review_release_feedback_quality_gate"
        )
        assert "可信观测缺失 2 条" in release_feedback_next_action["reason"]
        assert "模型后端预检未通过(规则引擎)" in release_feedback_next_action["reason"]
        assert "模型后端预检未通过(heuristic)" not in release_feedback_next_action["reason"]
        assert "独立可用源池缺口 40 条" in release_feedback_next_action["reason"]
        assert "standalone-ready 源池缺口 40 条" not in release_feedback_next_action["reason"]

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing_payload = briefing_response.json()
        assert briefing_payload["current_stage"] == "release_quality_review_required"
        release_feedback_stage = next(
            item
            for item in briefing_payload["stage_summary"]
            if item["key"] == "release_feedback_quality_gate"
        )
        assert "可信观测缺失 2 条" in release_feedback_stage["detail"]
        assert "会话导出缺失 1 个" in release_feedback_stage["detail"]
        assert "session exports 缺失 1 个" not in release_feedback_stage["detail"]
        assert (
            briefing_payload["metrics"]["release_scorecard_runtime_feedback_result_quality_status"]
            == "review"
        )
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_model_backed_preflight_ready"
            ]
            is False
        )
        assert forbidden_remote_diagnostic_keys.isdisjoint(briefing_payload["metrics"])
        assert briefing_payload["metrics"]["real_holdout_source_sufficient"] is False
        assert briefing_payload["metrics"]["real_holdout_source_gap"] == 40
        assert (
            briefing_payload["metrics"]["real_holdout_standalone_ready_source_gap"]
            == 40
        )
        assert briefing_payload["metrics"]["missing_session_export_dir_count"] == 1
        assert briefing_payload["metrics"]["real_holdout_sync_orphaned_review_count"] == 9
        assert (
            briefing_payload["metrics"]["real_holdout_unarchived_orphaned_review_count"]
            == 0
        )
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
            ]
            is False
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_warning_label_distribution"
        ] == {
            "数据集未覆盖": 2,
            "洞察引用漂移": 1,
        }
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ] == {
            "semantic_context": 4,
            "trace_events": 6,
        }
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ] == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
            ]
            == 2
        )
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
            ]
            is False
        )
        assert (
            briefing_payload["metrics"]["latest_training_execution_state_observed"]
            is True
        )
        assert (
            briefing_payload["metrics"]["latest_training_execution_evidence_observed"]
            is False
        )
        assert briefing_payload["metrics"]["latest_training_execution_confirmed"] is False
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ] == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }

        handoff_response = client.get("/api/delivery-center/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff_payload = handoff_response.json()
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_result_quality_status"
            ]
            == "review"
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_model_backed_preflight_ready"
            ]
            is False
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
            ]
            is False
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
            ]
            is None
        )
        assert forbidden_remote_diagnostic_keys.isdisjoint(
            handoff_payload["evidence_summary"]
        )
        assert handoff_payload["evidence_summary"]["real_holdout_source_sufficient"] is False
        assert handoff_payload["evidence_summary"]["real_holdout_source_gap"] == 40
        assert (
            handoff_payload["evidence_summary"][
                "real_holdout_standalone_ready_source_gap"
            ]
            == 40
        )
        assert handoff_payload["evidence_summary"]["missing_session_export_dir_count"] == 1
        assert (
            handoff_payload["evidence_summary"]["real_holdout_sync_orphaned_review_count"]
            == 9
        )
        assert (
            handoff_payload["evidence_summary"][
                "real_holdout_unarchived_orphaned_review_count"
            ]
            == 0
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_quarantined_needs_review_count"
            ]
            == 3
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_warning_label_distribution"
        ] == {
            "数据集未覆盖": 2,
            "洞察引用漂移": 1,
        }
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ] == {
            "semantic_context": 4,
            "trace_events": 6,
        }
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ] == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
            ]
            == 2
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
            ]
            is False
        )
        assert (
            handoff_payload["evidence_summary"][
                "latest_training_execution_state_observed"
            ]
            is True
        )
        assert (
            handoff_payload["evidence_summary"][
                "latest_training_execution_evidence_observed"
            ]
            is False
        )
        assert (
            handoff_payload["evidence_summary"]["latest_training_execution_confirmed"]
            is False
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ] == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }
        assert any(
            item["key"] == "release_scorecard_runtime_feedback_quality_gate"
            for item in handoff_payload["operational_highlights"]
        )
        release_feedback_highlight = next(
            item
            for item in handoff_payload["operational_highlights"]
            if item["key"] == "release_scorecard_runtime_feedback_quality_gate"
        )
        assert "可信观测缺失 2 条" in release_feedback_highlight["detail"]
        assert "真实留出集源池缺口 40 条" in release_feedback_highlight["detail"]
        assert "real holdout 源池缺口 40 条" not in release_feedback_highlight["detail"]

        handoff_md_response = client.get(
            "/api/delivery-center/export/handoff.md", headers=ADMIN_HEADERS
        )
        assert handoff_md_response.status_code == 200
        assert "dataset_without_chart" not in handoff_md_response.text
        assert "数据集未覆盖" in handoff_md_response.text
        assert "sql_execution: 1" not in handoff_md_response.text
        assert "visualization: 1" not in handoff_md_response.text
        assert "SQL 执行: 1，可视化: 1，洞察生成: 1" in handoff_md_response.text
        assert "发布门禁运行反馈语义证据" in handoff_md_response.text
        assert "发布门禁运行反馈可信观测缺失记录" in handoff_md_response.text
        assert "发布门禁运行反馈可信观测缺失证据" in handoff_md_response.text
        assert "最近训练执行状态已记录" in handoff_md_response.text
        assert "最近训练执行证据已确认" in handoff_md_response.text
        assert "最近训练执行已确认" in handoff_md_response.text
        assert "latest_training_execution_evidence_observed" not in handoff_md_response.text
        assert "latest_training_execution_confirmed" not in handoff_md_response.text
        assert (
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
            not in handoff_md_response.text
        )
        assert (
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
            not in handoff_md_response.text
        )
        assert (
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
            not in handoff_md_response.text
        )

        archive_response = client.get(
            "/api/delivery-center/export/archive.zip", headers=ADMIN_HEADERS
        )
        assert archive_response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        archive_text = _archive_text_payload(archive)
        assert "remote_api_host" not in archive_text
        assert "remote_api_base_path" not in archive_text
        assert "remote_api_model" not in archive_text
        assert "remote_api_chat_path" not in archive_text
        assert "api.example.test" not in archive_text
        assert "provider/model-a" not in archive_text
        assert "model-backed feedback" not in archive_text


def test_delivery_center_surfaces_full_verify_release_scorecard_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    aligned_summary = {
        "system_verify_ok": True,
        "runtime_feedback_record_count": 90,
        "runtime_feedback_preference_count": 90,
        "runtime_feedback_revision_count": 39,
        "runtime_feedback_supervised_mix_count": 129,
        "adapter_fallback_case_count": 1,
        "combined_train_count": 134,
        "release_scorecard_runtime_feedback_result_quality_status": "pass",
        "release_scorecard_runtime_feedback_result_quality_review_clear": True,
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": True,
        "release_scorecard_runtime_feedback_result_quality_review_count": 0,
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": True,
    }
    for path in (assets["project_readiness"], assets["training_ops_refresh"]):
        _write_json(
            path,
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": aligned_summary,
            },
        )
    _write_json(
        assets["full_verify"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "ok": False,
            "failed_gates": ["release_scorecard_ready"],
            "steps": [
                {
                    "name": "backend_unit_tests",
                    "ok": True,
                    "duration_seconds": 12.3,
                    "returncode": 0,
                    "command": ["python", "-m", "pytest", "tests/unit", "-q"],
                    "stdout": "245 passed",
                },
                {
                    "name": "frontend_build",
                    "ok": True,
                    "duration_seconds": 8.4,
                    "returncode": 0,
                    "command": ["npm", "run", "build"],
                    "stdout": "vite build passed",
                },
            ],
            "release_scorecard": {
                "ok": True,
                "ready": False,
                "status": "review",
                "blocker_count": 0,
                "review_note_count": 3,
                "real_holdout_source_gap": 40,
                "real_approved_model_backed_unique_question_count": 5,
                "real_standalone_ready_unique_question_count": 5,
                "model_backed_unique_question_count": 0,
                "real_holdout_collection_plan_target_model_backed_unique_question_count": 40,
                "real_holdout_collection_plan_current_model_backed_unique_question_count": 5,
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count": 35,
                "real_holdout_collection_plan_current_session_unique_question_count": 55,
                "real_holdout_collection_plan_session_only_smoke_target_record_count": 10,
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": 10,
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": 25,
                "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": True,
                "real_holdout_collection_plan_requires_model_backed_session_exports": True,
                "real_holdout_collection_plan_candidate_refresh_can_clear_gap": False,
                "runtime_feedback_model_backed_preflight_ready": False,
                "runtime_feedback_model_backed_preflight_backend_mode": "heuristic",
                "runtime_feedback_model_backed_preflight_message": (
                    "当前模型后端为规则引擎，不能采集模型驱动反馈。"
                ),
                "runtime_feedback_record_count": 55,
                "runtime_feedback_provider_mix_ready": False,
                "runtime_feedback_export_db_refresh_ok": False,
                "runtime_feedback_export_db_refresh_error_type": "OperationalError",
                "runtime_feedback_export_db_refresh_message": (
                    "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
                ),
                "runtime_feedback_export_system_database_url_redacted": (
                    "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                ),
                "runtime_feedback_export_system_database_driver": "postgresql+psycopg",
                "runtime_feedback_export_system_database_database": "insightsql",
                "runtime_feedback_export_record_count": 55,
                "runtime_feedback_export_preference_record_count": 55,
                "runtime_feedback_export_revision_record_count": 14,
                "system_database_url": (
                    "postgresql+psycopg://insightsql:secret@127.0.0.1:5432/insightsql"
                ),
                "runtime_feedback_model_backed_record_count": 0,
                "runtime_feedback_target_model_backed_record_count": 10,
                "runtime_feedback_remaining_model_backed_record_count": 10,
                "runtime_feedback_collection_plan_requires_new_sessions": True,
                "runtime_feedback_collection_plan_minimum_new_session_count": 10,
                "runtime_feedback_collection_plan_queued_session_candidate_count": 2,
                "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 0,
                "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 2,
                "runtime_feedback_collection_plan_requires_model_backed_sessions": True,
                "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": 10,
                "runtime_feedback_collection_workbook_planned_feedback_record_count": 10,
                "runtime_feedback_collection_workbook_planned_preference_label_count": 2,
                "runtime_feedback_collection_workbook_planned_revision_label_count": 3,
                "runtime_feedback_model_backed_preflight_remediation_hint": (
                    "当前为规则引擎模式；请切换到统一远程 API、本地模型或本地/API 路由后重新刷新训练运营资产。"
                ),
                "runtime_feedback_model_backed_preflight_local_model": (
                    "xiyan_sql_qwencoder_7b"
                ),
                "runtime_feedback_model_backed_preflight_local_selected_model_available": False,
                "runtime_feedback_model_backed_preflight_local_project_ready": True,
                "runtime_feedback_model_backed_preflight_local_supports_chat_completions": False,
                "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
                "recommended_actions": [
                    {
                        "label": "修复模型驱动运行预检",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                            "PYTHONPATH=apps/api:. uv run --project apps/api python "
                            "tools/dev/run_runtime_feedback_smoke.py "
                            "--target-records 10 --require-model-backed"
                        ),
                        "reason": (
                            "先修复模型驱动供应商可达性并刷新训练运营 / 发布评分卡；"
                            "metadata.derived_from_session_id 必须保持原样。"
                        ),
                    },
                    {
                        "label": "补录真实派生候选问题",
                        "command": (
                            "EDIT configs/evaluation/"
                            "real_holdout_derived_candidates.json"
                        ),
                        "reason": (
                            "metadata.derived_from_candidate_id 或 "
                            "metadata.derived_from_question 必须证明真实派生来源。"
                        ),
                    },
                ],
            },
        },
    )
    latest_release_actions = [
        {
            "label": "启动本地模型服务",
            "command": "make start-local-llm-vllm",
            "reason": (
                "当前本地/API 路由预检显示本地模型服务不可达；"
                "该 Make 目标调用 tools/dev/run_local_llm_vllm.sh。"
            ),
        },
        {
            "label": "验证本地模型服务",
            "command": "make verify-local-llm",
            "reason": (
                "本地服务启动后运行 tools/dev/verify_local_llm.sh，"
                "确认本地模型查询探测链路可用。"
            ),
        },
        {
            "label": "修复模型驱动运行预检",
            "command": (
                "INSIGHTSQL_LLM_BACKEND=local_api PYTHONDONTWRITEBYTECODE=1 "
                "PYTHONPATH=apps/api:. uv run --project apps/api python "
                "-m evaluation.workflows.refresh_training_ops_assets"
            ),
            "reason": "修复模型驱动供应商可达性并刷新训练运营 / 发布评分卡预检证据。",
        },
    ]
    _write_json(
        assets["release_scorecard"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "ready": False,
            "status": "review",
            "recommended_actions": latest_release_actions,
        },
    )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()

        assert summary_payload["overview"]["full_verify_ok"] is False
        assert summary_payload["overview"]["full_verify_failed_gates"] == [
            "release_scorecard_ready"
        ]
        assert summary_payload["overview"]["full_verify_release_scorecard_ready"] is False
        assert summary_payload["overview"]["full_verify_release_scorecard_status"] == "review"
        assert summary_payload["overview"]["full_verify_release_scorecard_blocker_count"] == 0
        assert summary_payload["overview"]["full_verify_release_scorecard_review_note_count"] == 3
        assert summary_payload["overview"]["full_verify_release_scorecard_real_holdout_source_gap"] == 40
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_approved_model_backed_unique_question_count"
            ]
            == 5
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_standalone_ready_unique_question_count"
            ]
            == 5
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_model_backed_unique_question_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count"
            ]
            == 40
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count"
            ]
            == 5
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            ]
            == 35
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count"
            ]
            == 55
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            ]
            == 25
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
            ]
            == "heuristic"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message"
            ]
            == "当前模型后端为规则引擎，不能采集模型驱动反馈。"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
            ]
            == "当前为规则引擎模式；请切换到统一远程 API、本地模型或本地/API 路由后重新刷新训练运营资产。"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model"
            ]
            == "xiyan_sql_qwencoder_7b"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
            ]
            == 403
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
            ]
            == 30001
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_record_count"
            ]
            == 55
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type"
            ]
            == "OperationalError"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_db_refresh_message"
            ]
            == "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted"
            ]
            == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_record_count"
            ]
            == 55
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_preference_record_count"
            ]
            == 55
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_export_revision_record_count"
            ]
            == 14
        )
        serialized_summary = json.dumps(summary_payload, ensure_ascii=False)
        assert "insightsql:secret" not in serialized_summary
        assert '"system_database_url"' not in serialized_summary
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_provider_mix_ready"
            ]
            is False
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_record_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
            ]
            == 10
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
            ]
            == 2
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
            ]
            == 3
        )
        assert summary_payload["overview"][
            "full_verify_release_scorecard_recommended_actions"
        ] == [
            {
                "label": "修复模型驱动运行预检",
                "command": (
                    "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                    "PYTHONPATH=apps/api:. uv run --project apps/api python "
                    "tools/dev/run_runtime_feedback_smoke.py "
                    "--target-records 10 --require-model-backed"
                ),
                "reason": (
                    "先修复模型驱动供应商可达性并刷新训练运营 / 发布评分卡；"
                    "metadata.derived_from_session_id 必须保持原样。"
                ),
            },
            {
                "label": "补录真实派生候选问题",
                "command": "EDIT configs/evaluation/real_holdout_derived_candidates.json",
                "reason": (
                    "metadata.derived_from_candidate_id 或 "
                    "metadata.derived_from_question 必须证明真实派生来源。"
                ),
            },
        ]
        assert summary_payload["overview"]["release_scorecard_recommended_actions"] == (
            latest_release_actions
        )
        release_gate_blocker = next(
            item
            for item in summary_payload["blockers"]
            if item["key"] == "release_scorecard_gate_open"
        )
        assert release_gate_blocker["title"] == "发布门禁尚未清除"
        assert "发布门禁状态 需复核" in release_gate_blocker["description"]
        assert "release scorecard 状态 review" not in release_gate_blocker["description"]
        assert "真实留出集源池缺口 40 条" in release_gate_blocker["description"]
        assert "real holdout source gap 40 条" not in release_gate_blocker["description"]
        assert "模型驱动样本" not in release_gate_blocker["description"]
        assert "model-backed 0 条" not in release_gate_blocker["description"]
        assert "模型预检：规则引擎" in release_gate_blocker["description"]
        assert "当前模型后端为规则引擎，不能采集模型驱动反馈" in release_gate_blocker[
            "description"
        ]
        assert "HTTP 状态码" not in release_gate_blocker["description"]
        assert "错误码" not in release_gate_blocker["description"]
        assert "修复建议" not in release_gate_blocker["description"]
        assert "模型驱动反馈 0/10 条，仍缺 10 条" in release_gate_blocker["description"]
        assert "采集队列" not in release_gate_blocker["description"]
        assert "至少新增模型驱动会话" not in release_gate_blocker["description"]
        assert "全链验收的系统检查已通过" in release_gate_blocker["description"]
        assert "发布门禁尚未进入就绪" in release_gate_blocker["description"]
        assert "full verify" not in release_gate_blocker["description"]
        assert "release scorecard" not in release_gate_blocker["description"]
        assert "ready" not in release_gate_blocker["description"]
        assert "模型预检 heuristic" not in release_gate_blocker["description"]
        assert not any(item["key"] == "full_verify_failed" for item in summary_payload["blockers"])
        assert not any(item["key"] == "rerun_acceptance" for item in summary_payload["next_actions"])
        release_gate_action = next(
            item
            for item in summary_payload["next_actions"]
            if item["key"] == "review_release_scorecard_gate"
        )
        assert release_gate_action["target"] == "training-ops"
        assert release_gate_action["label"] == "处理发布评分卡门禁"
        assert "全链验收的系统检查已通过" in release_gate_action["reason"]
        assert "release scorecard" not in release_gate_action["label"]
        assert "release scorecard" not in release_gate_action["reason"]
        assert "full verify" not in release_gate_action["reason"]
        assert "ready" not in release_gate_action["reason"]

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing_payload = briefing_response.json()
        assert briefing_payload["current_stage"] == "release_quality_review_required"
        acceptance_stage = next(
            item
            for item in briefing_payload["stage_summary"]
            if item["key"] == "acceptance"
        )
        assert acceptance_stage["status"] == "ready"
        assert "系统检查已通过" in acceptance_stage["detail"]
        assert "release scorecard" not in acceptance_stage["detail"]
        release_scorecard_stage = next(
            item
            for item in briefing_payload["stage_summary"]
            if item["key"] == "full_verify_release_scorecard_gate"
        )
        assert release_scorecard_stage["label"] == "全链验收发布门禁"
        assert release_scorecard_stage["status"] == "attention"
        assert "发布门禁状态 需复核" in release_scorecard_stage["detail"]
        assert "review" not in release_scorecard_stage["detail"]
        assert "真实留出集源池缺口 40" in release_scorecard_stage["detail"]
        assert "source gap 40" not in release_scorecard_stage["detail"]
        runtime_stage = next(
            item
            for item in briefing_payload["stage_summary"]
            if item["key"] == "runtime"
        )
        assert runtime_stage["label"] == "主系统链就绪状态"
        assert "项目就绪报告" in runtime_stage["detail"]
        assert "project readiness" not in runtime_stage["detail"]
        recommended_command_text = "\n".join(
            f"{item['label']}\n{item['reason']}"
            for item in briefing_payload["recommended_commands"]
        )
        assert [
            item["label"] for item in briefing_payload["recommended_commands"][:3]
        ] == [
            "启动本地模型服务",
            "验证本地模型服务",
            "修复模型驱动运行预检",
        ]
        assert "make start-local-llm-vllm" in {
            item["command"] for item in briefing_payload["recommended_commands"]
        }
        assert "make verify-local-llm" in {
            item["command"] for item in briefing_payload["recommended_commands"]
        }
        assert "重跑全链验收" in recommended_command_text
        assert "修复模型驱动运行预检" in recommended_command_text
        assert "补录真实派生候选问题" in recommended_command_text
        assert "metadata.derived_from_session_id" in recommended_command_text
        assert "metadata.derived_from_candidate_id" in recommended_command_text
        assert "刷新运行反馈与项目就绪快照" in recommended_command_text
        assert "full_verify" not in recommended_command_text
        assert "full verify" not in recommended_command_text
        assert "readiness" not in recommended_command_text
        assert briefing_payload["metrics"]["full_verify_release_scorecard_ready"] is False
        assert briefing_payload["metrics"]["full_verify_failed_gates"] == [
            "release_scorecard_ready"
        ]
        assert briefing_payload["metrics"]["full_verify_release_scorecard_status"] == "review"
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
            ]
            == 403
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
            ]
            == 30001
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_record_count"
            ]
            == 0
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok"
            ]
            is False
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_export_record_count"
            ]
            == 55
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count"
            ]
            == 10
        )
        assert briefing_payload["metrics"][
            "full_verify_release_scorecard_recommended_actions"
        ] == summary_payload["overview"]["full_verify_release_scorecard_recommended_actions"]
        assert briefing_payload["metrics"]["release_scorecard_recommended_actions"] == (
            latest_release_actions
        )

        handoff_response = client.get("/api/delivery-center/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff_payload = handoff_response.json()
        assert (
            handoff_payload["evidence_summary"]["full_verify_release_scorecard_ready"]
            is False
        )
        assert handoff_payload["evidence_summary"]["full_verify_failed_gates"] == [
            "release_scorecard_ready"
        ]
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_real_holdout_source_gap"
            ]
            == 40
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
            ]
            == "当前为规则引擎模式；请切换到统一远程 API、本地模型或本地/API 路由后重新刷新训练运营资产。"
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_runtime_feedback_model_backed_record_count"
            ]
            == 0
        )
        assert handoff_payload["evidence_summary"][
            "full_verify_release_scorecard_recommended_actions"
        ] == summary_payload["overview"]["full_verify_release_scorecard_recommended_actions"]
        assert handoff_payload["evidence_summary"][
            "release_scorecard_recommended_actions"
        ] == latest_release_actions
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok"
            ]
            is False
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_runtime_feedback_export_record_count"
            ]
            == 55
        )
        handoff_text = "\n".join(
            f"{item['title']}\n{item['detail']}"
            for item in handoff_payload["operational_highlights"]
        )
        assert "全链验收发布门禁未清除" in handoff_text
        assert "release scorecard" not in handoff_text
        assert "full verify" not in handoff_text


def test_delivery_center_surfaces_full_verify_release_scorecard_blocker_details(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    _write_json(
        assets["project_readiness"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "summary": {
                "system_verify_ok": True,
            },
        },
    )
    _write_json(
        assets["training_ops_refresh"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "summary": {
                "system_verify_ok": True,
            },
        },
    )
    runtime_feedback_blockers = [
        "运行反馈采集缺口：runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "运行反馈采集缺口：preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    release_blockers = [
        "项目就绪报告已记录真实训练执行证据，但真实训练执行证据尚未通过确认，发布评分卡不能作为发布依据。",
        *runtime_feedback_blockers,
        "模型驱动运行预检未通过：远程 API 对话补全预检失败：HTTP 403。",
    ]
    humanized_runtime_feedback_blockers = [
        "运行反馈采集缺口：运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "运行反馈采集缺口：偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    humanized_release_blockers = [
        release_blockers[0],
        *humanized_runtime_feedback_blockers,
        release_blockers[-1],
    ]
    release_review_notes = [
        "当前真实留出集源池中可用的非规则引擎 / 真实派生唯一问题仅 0 条，距离目标仍差 40 条。",
        "运行反馈来源组合尚未就绪，缺少足够模型驱动反馈，不能支撑真实模型调优结论。",
    ]
    _write_json(
        assets["full_verify"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "ok": False,
            "steps": [],
            "release_scorecard": {
                "ok": True,
                "ready": False,
                "status": "attention",
                "blocker_count": len(release_blockers),
                "blockers": release_blockers,
                "review_note_count": len(release_review_notes),
                "review_notes": release_review_notes,
                "real_holdout_target_unique_question_count": 40,
                "real_holdout_source_gap": 40,
                "real_holdout_current_review_pool_available": True,
                "real_holdout_current_review_pool_candidate_count": 0,
                "real_holdout_current_review_pool_pending_count": 0,
                "real_holdout_current_review_pool_invalid_approved_count": 0,
                "real_holdout_current_review_pool_evaluation_ready": False,
                "model_backed_unique_question_count": 0,
                "runtime_feedback_gap_blocker_count": len(runtime_feedback_blockers),
                "runtime_feedback_gap_blockers": runtime_feedback_blockers,
                "runtime_feedback_model_backed_preflight_ready": False,
                "runtime_feedback_model_backed_preflight_backend_mode": "api",
            },
        },
    )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()

        assert summary_payload["overview"]["full_verify_release_scorecard_status"] == "attention"
        assert (
            summary_payload["overview"]["full_verify_release_scorecard_blockers"]
            == humanized_release_blockers
        )
        assert "runtime feedback 目标为 50 条" not in "；".join(
            summary_payload["overview"]["full_verify_release_scorecard_blockers"]
        )
        assert (
            summary_payload["overview"]["full_verify_release_scorecard_review_notes"]
            == release_review_notes
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_gap_blocker_count"
            ]
            == 2
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_gap_blockers"
            ]
            == humanized_runtime_feedback_blockers
        )
        assert "preference 目标为 10 条" not in "；".join(
            summary_payload["overview"][
                "full_verify_release_scorecard_runtime_feedback_gap_blockers"
            ]
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_target_unique_question_count"
            ]
            == 40
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_available"
            ]
            is True
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count"
            ]
            == 0
        )
        assert (
            summary_payload["overview"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready"
            ]
            is False
        )
        full_verify_blocker = next(
            item for item in summary_payload["blockers"] if item["key"] == "full_verify_failed"
        )
        assert "当前审核池" not in full_verify_blocker["description"]
        assert "审核池未就绪" not in full_verify_blocker["description"]
        assert "真实留出集源池缺口 40/40 条" in full_verify_blocker["description"]
        assert "真实训练执行证据尚未通过确认" not in full_verify_blocker["description"]
        assert "运行反馈目标为 50 条" not in full_verify_blocker["description"]
        assert "偏好反馈目标为 10 条" not in full_verify_blocker["description"]
        assert "runtime feedback 目标为 50 条" not in full_verify_blocker[
            "description"
        ]
        assert "preference 目标为 10 条" not in full_verify_blocker["description"]
        assert "模型驱动运行预检未通过" not in full_verify_blocker["description"]

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing_payload = briefing_response.json()
        assert (
            briefing_payload["metrics"]["full_verify_release_scorecard_blockers"]
            == humanized_release_blockers
        )
        assert (
            briefing_payload["metrics"]["full_verify_release_scorecard_review_notes"]
            == release_review_notes
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_gap_blocker_count"
            ]
            == 2
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_runtime_feedback_gap_blockers"
            ]
            == humanized_runtime_feedback_blockers
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count"
            ]
            == 0
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_real_holdout_target_unique_question_count"
            ]
            == 40
        )
        assert (
            briefing_payload["metrics"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready"
            ]
            is False
        )

        handoff_response = client.get("/api/delivery-center/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff_payload = handoff_response.json()
        assert (
            handoff_payload["evidence_summary"]["full_verify_release_scorecard_blockers"]
            == humanized_release_blockers
        )
        assert (
            handoff_payload["evidence_summary"]["full_verify_release_scorecard_review_notes"]
            == release_review_notes
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_runtime_feedback_gap_blockers"
            ]
            == humanized_runtime_feedback_blockers
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count"
            ]
            == 0
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_real_holdout_target_unique_question_count"
            ]
            == 40
        )
        assert (
            handoff_payload["evidence_summary"][
                "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready"
            ]
            is False
        )


def test_delivery_center_labels_final_full_verify_governance_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    _write_json(
        assets["full_verify"],
        {
            "generated_at": generated_at,
            "source_revision": "test-revision",
            "ok": False,
            "system_steps_complete": True,
            "steps": [
                {
                    "name": "evaluation_smoke_suite",
                    "ok": True,
                    "duration_seconds": 1.0,
                    "returncode": 0,
                    "command": ["python", "-m", "evaluation.runners.run"],
                    "stdout": "smoke ok",
                },
                {
                    "name": "runtime_feedback_export_refresh",
                    "ok": True,
                    "duration_seconds": 1.0,
                    "returncode": 0,
                    "command": [
                        "python",
                        "-m",
                        "evaluation.feedback.refresh_runtime_feedback_assets",
                    ],
                    "stdout": "runtime feedback refreshed",
                },
                {
                    "name": "final_training_ops_refresh",
                    "ok": True,
                    "duration_seconds": 1.0,
                    "returncode": 0,
                    "command": [
                        "python",
                        "-m",
                        "evaluation.workflows.refresh_training_ops_assets",
                    ],
                    "stdout": "training ops refreshed",
                },
                {
                    "name": "post_release_governance_artifact_reference_hygiene",
                    "ok": True,
                    "duration_seconds": 1.0,
                    "returncode": 0,
                    "command": [
                        "internal",
                        "post_release_governance_artifact_reference_hygiene",
                    ],
                    "stdout": "{}",
                },
            ],
            "release_scorecard": {
                "ok": True,
                "ready": False,
                "status": "attention",
                "blocker_count": 4,
                "review_note_count": 4,
            },
        },
    )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

    label_by_key = {
        item["key"]: item["label"] for item in payload["acceptance_checks"]
    }
    assert label_by_key["evaluation_smoke_suite"] == "SME 冒烟评测"
    assert label_by_key["runtime_feedback_export_refresh"] == "运行反馈资产刷新"
    assert label_by_key["final_training_ops_refresh"] == "最终训练运营刷新"
    assert (
        label_by_key["post_release_governance_artifact_reference_hygiene"]
        == "发布后治理引用检查"
    )


def test_delivery_center_blocks_release_when_trusted_observability_coverage_is_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    release_quality_summary = {
        "system_verify_ok": True,
        "runtime_feedback_record_count": 90,
        "runtime_feedback_preference_count": 90,
        "runtime_feedback_revision_count": 39,
        "runtime_feedback_supervised_mix_count": 129,
        "adapter_fallback_case_count": 1,
        "combined_train_count": 134,
        "release_scorecard_runtime_feedback_result_quality_status": "ready",
        "release_scorecard_runtime_feedback_result_quality_message": "发布反馈质量仍需人工复核。",
        "release_scorecard_runtime_feedback_result_quality_feedback_count": 5,
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": 0,
        "release_scorecard_runtime_feedback_result_quality_review_action_count": 0,
        "release_scorecard_runtime_feedback_result_quality_review_clear": True,
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": 0,
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": True,
        "release_scorecard_runtime_feedback_result_quality_review_count": 0,
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": 2,
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": False,
    }
    for path in (assets["project_readiness"], assets["training_ops_refresh"]):
        _write_json(
            path,
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": release_quality_summary,
            },
        )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()

        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
            ]
            == 2
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
            ]
            is False
        )
        assert (
            summary_payload["overview"]["release_scorecard_runtime_feedback_quality_gate_clear"]
            is False
        )
        assert summary_payload["overview"]["delivery_ready"] is False
        assert any(
            item["key"] == "release_scorecard_runtime_feedback_quality_gate"
            for item in summary_payload["blockers"]
        )

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        assert briefing_response.json()["current_stage"] == "release_quality_review_required"


def test_delivery_center_blocks_release_when_training_pack_trusted_observability_is_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    generated_at = datetime.now(UTC).isoformat()
    runtime_trusted_trace_failure_samples = [
        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR"
    ]
    training_pack_trace_failure_samples = [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    skipped_result_quality_trace_failure_samples = [
        "trace-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
    ]
    release_quality_summary = {
        "system_verify_ok": True,
        "runtime_feedback_record_count": 90,
        "runtime_feedback_preference_count": 90,
        "runtime_feedback_revision_count": 39,
        "runtime_feedback_supervised_mix_count": 129,
        "adapter_fallback_case_count": 1,
        "combined_train_count": 134,
        "release_scorecard_runtime_feedback_result_quality_status": "ready",
        "release_scorecard_runtime_feedback_result_quality_message": "发布反馈质量仍需人工复核。",
        "release_scorecard_runtime_feedback_result_quality_feedback_count": 5,
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": 0,
        "release_scorecard_runtime_feedback_result_quality_review_action_count": 0,
        "release_scorecard_runtime_feedback_result_quality_review_clear": True,
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": 0,
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": True,
        "release_scorecard_runtime_feedback_result_quality_review_count": 0,
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": 0,
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": True,
        "release_scorecard_runtime_feedback_trusted_observability_status": "ready",
        "release_scorecard_runtime_feedback_trusted_observability_message": "发布反馈可信观测证据完整。",
        "runtime_feedback_trusted_observability_trace_failure_record_count": 1,
        "runtime_feedback_trusted_observability_trace_failure_samples": runtime_trusted_trace_failure_samples,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear": False,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status": "review",
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message": "发布训练包可信观测缺失 SQL 生成证据。",
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": {
            "semantic_context": 20,
            "trace_events": 20,
        },
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": {
            "sql_generation_provenance": 2,
        },
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": {
            "semantic_matched_metric_count": 20,
        },
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution": {
            "fill_sql_generation_provenance": 2,
        },
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": 2,
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": training_pack_trace_failure_samples,
        "runtime_feedback_skipped_result_quality_trace_failure_record_count": 1,
        "runtime_feedback_skipped_result_quality_trace_failure_samples": skipped_result_quality_trace_failure_samples,
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": {
            "execution": 1,
            "insight": 1,
            "visualization": 1,
        },
    }
    for path in (assets["project_readiness"], assets["training_ops_refresh"]):
        _write_json(
            path,
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": release_quality_summary,
            },
        )
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=ADMIN_HEADERS)
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()

        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
        ] is False
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_result_quality_message"
            ]
            == "发布反馈质量仍需人工复核。"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_status"
            ]
            == "ready"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_message"
            ]
            == "发布反馈可信观测证据完整。"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
            ]
            == "review"
        )
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
            ]
            == "发布训练包可信观测缺失 SQL 生成证据。"
        )
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
        ] == {
            "semantic_context": 20,
            "trace_events": 20,
        }
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
        ] == {
            "sql_generation_provenance": 2,
        }
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
        ] == {
            "semantic_matched_metric_count": 20,
        }
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
        ] == {
            "fill_sql_generation_provenance": 2,
        }
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count"
            ]
            == 1
        )
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples"
        ] == runtime_trusted_trace_failure_samples
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
            ]
            == 2
        )
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
        ] == training_pack_trace_failure_samples
        assert (
            summary_payload["overview"][
                "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count"
            ]
            == 1
        )
        assert summary_payload["overview"][
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples"
        ] == skipped_result_quality_trace_failure_samples
        assert (
            summary_payload["overview"]["release_scorecard_runtime_feedback_quality_gate_clear"]
            is False
        )
        assert summary_payload["overview"]["delivery_ready"] is False
        release_feedback_blocker = next(
            item
            for item in summary_payload["blockers"]
            if item["key"] == "release_scorecard_runtime_feedback_quality_gate"
        )
        assert "训练包可信观测缺失 2 条" in release_feedback_blocker["description"]

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing_payload = briefing_response.json()
        assert briefing_payload["current_stage"] == "release_quality_review_required"
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_result_quality_message"
            ]
            == "发布反馈质量仍需人工复核。"
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
        ] == {
            "sql_generation_provenance": 2,
        }
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_trusted_observability_status"
            ]
            == "ready"
        )
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
            ]
            == "review"
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
        ] == {
            "fill_sql_generation_provenance": 2,
        }
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count"
            ]
            == 1
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples"
        ] == runtime_trusted_trace_failure_samples
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
            ]
            == 2
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
        ] == training_pack_trace_failure_samples
        assert (
            briefing_payload["metrics"][
                "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count"
            ]
            == 1
        )
        assert briefing_payload["metrics"][
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples"
        ] == skipped_result_quality_trace_failure_samples

        handoff_response = client.get("/api/delivery-center/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff_payload = handoff_response.json()
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
        ] is False
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_result_quality_message"
            ]
            == "发布反馈质量仍需人工复核。"
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_trusted_observability_message"
            ]
            == "发布反馈可信观测证据完整。"
        )
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
            ]
            == "发布训练包可信观测缺失 SQL 生成证据。"
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
        ] == {
            "sql_generation_provenance": 2,
        }
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
        ] == {
            "fill_sql_generation_provenance": 2,
        }
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count"
            ]
            == 1
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples"
        ] == runtime_trusted_trace_failure_samples
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
            ]
            == 2
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
        ] == training_pack_trace_failure_samples
        assert (
            handoff_payload["evidence_summary"][
                "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count"
            ]
            == 1
        )
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples"
        ] == skipped_result_quality_trace_failure_samples
        assert handoff_payload["evidence_summary"][
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
        ] == {
            "insight": 1,
            "sql_execution": 1,
            "visualization": 1,
        }

        handoff_markdown_response = client.get(
            "/api/delivery-center/export/handoff.md", headers=ADMIN_HEADERS
        )
        assert handoff_markdown_response.status_code == 200
        assert "fill_sql_generation_provenance: 2" not in handoff_markdown_response.text
        assert "sql_generation_provenance: 2" not in handoff_markdown_response.text
        assert "补齐 SQL 生成证据: 2" in handoff_markdown_response.text
        assert "SQL 生成证据: 2" in handoff_markdown_response.text
        assert "发布反馈质量仍需人工复核。" in handoff_markdown_response.text
        assert "发布训练包可信观测缺失 SQL 生成证据。" in handoff_markdown_response.text
        assert "sql_execution: 1" not in handoff_markdown_response.text
        assert "visualization: 1" not in handoff_markdown_response.text
        assert (
            "SQL 执行: 1，可视化: 1，洞察生成: 1"
            in handoff_markdown_response.text
        )

        share_response = client.get("/api/delivery-center/export/share.md", headers=ADMIN_HEADERS)
        assert share_response.status_code == 200
        copy_snippet = share_response.text.split("```text\n", 1)[1].split("\n```", 1)[0]
        assert "反馈质量门禁：需复核" in share_response.text
        assert "反馈质量门禁：review" not in share_response.text
        assert "训练包可信准入：需复核 (2 条)" in share_response.text
        assert "训练包可信准入：review (2 条)" not in share_response.text
        assert "训练包可信审查动作：补齐 SQL 生成证据: 2" in share_response.text
        assert "fill_sql_generation_provenance: 2" not in share_response.text
        assert "可信观测失败轨迹样本：1 条" in share_response.text
        assert "训练包失败轨迹样本：2 条" in share_response.text
        assert "隔离失败轨迹样本：1 条" in share_response.text
        assert "反馈失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in share_response.text
        assert "sql_execution: 1" not in share_response.text
        assert "visualization: 1" not in share_response.text
        assert "反馈失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in copy_snippet

        manifest_response = client.get(
            "/api/delivery-center/export/archive-manifest", headers=ADMIN_HEADERS
        )
        assert manifest_response.status_code == 200
        manifest_summary_items = {
            item["label"]: item["value"]
            for item in manifest_response.json()["summary_items"]
        }
        assert manifest_summary_items["主系统链"] == "就绪"
        assert manifest_summary_items["反馈质量门禁"] == "需复核"
        assert manifest_summary_items["训练包可信准入"] == "需复核 (2 条)"
        assert (
            manifest_summary_items["训练包可信审查动作"]
            == "补齐 SQL 生成证据: 2"
        )
        assert manifest_summary_items["可信观测失败轨迹样本"] == "1 条"
        assert manifest_summary_items["训练包失败轨迹样本"] == "2 条"
        assert manifest_summary_items["隔离失败轨迹样本"] == "1 条"
        assert manifest_summary_items["反馈失败阶段分布"] == (
            "SQL 执行: 1，可视化: 1，洞察生成: 1"
        )

        archive_response = client.get(
            "/api/delivery-center/export/archive.zip", headers=ADMIN_HEADERS
        )
        assert archive_response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        readme_payload = archive.read("README.md").decode("utf-8")
        assert "反馈质量门禁：需复核" in readme_payload
        assert "反馈质量门禁：review" not in readme_payload
        assert "训练包可信准入：需复核 (2 条)" in readme_payload
        assert "训练包可信准入：review (2 条)" not in readme_payload
        assert "训练包可信审查动作：补齐 SQL 生成证据: 2" in readme_payload
        assert "fill_sql_generation_provenance: 2" not in readme_payload
        assert "可信观测失败轨迹样本：1 条" in readme_payload
        assert "训练包失败轨迹样本：2 条" in readme_payload
        assert "隔离失败轨迹样本：1 条" in readme_payload
        assert "反馈失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in readme_payload
        assert "sql_execution: 1" not in readme_payload
        assert "visualization: 1" not in readme_payload


def test_delivery_center_exports_are_available_for_all_roles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _assets = _write_delivery_assets(tmp_path)
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        summary_response = client.get("/api/delivery-center/summary", headers=BUSINESS_USER_HEADERS)
        assert summary_response.status_code == 200

        briefing_response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert briefing_response.status_code == 200
        briefing = briefing_response.json()
        assert briefing["current_stage"] == "snapshot_resync_required"
        assert len(briefing["documentation_targets"]) == 2
        report_target_labels = {
            item["key"]: item["label"] for item in briefing["report_targets"]
        }
        assert report_target_labels["project_readiness_report"] == "项目就绪报告"
        assert "readiness" not in report_target_labels["project_readiness_report"]
        assert report_target_labels["release_scorecard_report"] == "发布评分卡报告"
        assert any(
            item["command"]
            == "powershell -ExecutionPolicy Bypass -File tools/dev/run_delivery_ready_refresh.ps1 -UseDlcv"
            for item in briefing["recommended_commands"]
        )
        commands = [item["command"] for item in briefing["recommended_commands"]]
        assert not [command for command in commands if "conda run" in command]
        assert any(
            command
            == (
                "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
                "uv run --project apps/api python tools/dev/full_verify.py"
            )
            for command in commands
        )

        handoff_response = client.get("/api/delivery-center/handoff", headers=ADMIN_HEADERS)
        assert handoff_response.status_code == 200
        handoff = handoff_response.json()
        assert any(item["key"] == "share_md" for item in handoff["export_targets"])

        briefing_md_response = client.get(
            "/api/delivery-center/export/briefing.md", headers=ADMIN_HEADERS
        )
        assert briefing_md_response.status_code == 200
        assert briefing_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 交付中心简报" in briefing_md_response.text

        handoff_json_response = client.get(
            "/api/delivery-center/export/handoff", headers=ADMIN_HEADERS
        )
        assert handoff_json_response.status_code == 200
        assert handoff_json_response.headers["content-type"].startswith("application/json")

        handoff_md_response = client.get(
            "/api/delivery-center/export/handoff.md", headers=ADMIN_HEADERS
        )
        assert handoff_md_response.status_code == 200
        assert handoff_md_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 交付中心交接单" in handoff_md_response.text

        share_response = client.get("/api/delivery-center/export/share.md", headers=ADMIN_HEADERS)
        assert share_response.status_code == 200
        assert share_response.headers["content-type"].startswith("text/markdown")
        assert "InsightSQL 交付中心分享摘要" in share_response.text
        assert "## 分享落点" in share_response.text

        manifest_response = client.get(
            "/api/delivery-center/export/archive-manifest", headers=ADMIN_HEADERS
        )
        assert manifest_response.status_code == 200
        manifest = manifest_response.json()
        assert manifest["title"] == "InsightSQL 交付中心归档包"
        assert manifest["recommended_open_order"][0] == "README.md"
        assert any(item["key"] == "acceptance_sync" for item in manifest["landing_paths"])
        project_readiness_artifact = next(
            (
                item
                for item in manifest["artifacts"]
                if item["key"] == "project_readiness_report"
            ),
            None,
        )
        assert project_readiness_artifact is not None
        assert project_readiness_artifact["label"] == "项目就绪报告"
        assert "readiness" not in project_readiness_artifact["label"]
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

        archive_response = client.get(
            "/api/delivery-center/export/archive.zip", headers=ADMIN_HEADERS
        )
        assert archive_response.status_code == 200
        archive = zipfile.ZipFile(io.BytesIO(archive_response.content))
        names = set(archive.namelist())
        assert "README.md" in names
        assert "delivery-center-share-latest.md" in names
        assert "delivery-center-summary-latest.json" in names
        assert "delivery-center-handoff-latest.json" in names
        assert "project-README.md" in names
        assert "startup-guide.md" in names
        assert "project-readiness-report-latest.json" in names
        assert "training-ops-refresh-latest.json" in names
        assert "runtime-feedback-gap-report-latest.result-quality.csv" in names
        assert "runtime-feedback-gap-report-latest.trusted-observability.csv" in names
        assert "full-verify-latest.json" in names
        readme_payload = archive.read("README.md").decode("utf-8")
        assert "运行反馈结果质量复核 CSV" in readme_payload
        assert "运行反馈可信观测缺口 CSV" in readme_payload


def test_delivery_center_refresh_updates_summary_for_admin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)

    def fake_refresh(_db: object) -> dict[str, object]:
        generated_at = datetime.now(UTC).isoformat()
        _write_json(
            assets["project_readiness"],
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": {
                    "system_verify_ok": True,
                    "runtime_feedback_record_count": 90,
                    "runtime_feedback_model_backed_record_count": 2,
                    "runtime_feedback_target_model_backed_record_count": 10,
                    "runtime_feedback_remaining_model_backed_record_count": 8,
                    "runtime_feedback_preference_count": 90,
                    "runtime_feedback_revision_count": 39,
                    "runtime_feedback_supervised_mix_count": 129,
                    "adapter_fallback_case_count": 1,
                    "combined_train_count": 134,
                    "latest_training_execution_evidence_observed": True,
                    "runtime_feedback_gap_blocker_count": 2,
                    "runtime_feedback_gap_blockers": [
                        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                    ],
                    "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": True,
                    "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": 49,
                    "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": 0,
                    "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 12,
                    "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 35,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_record_count": 49,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count": 9,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count": 9,
                    "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels": True,
                    "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels": True,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": 44,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": 4,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": 9,
                    "runtime_feedback_export_db_refresh_ok": False,
                    "runtime_feedback_export_db_refresh_error_type": "OperationalError",
                    "runtime_feedback_export_db_refresh_message": (
                        "System database unavailable; refreshed governance reports from existing runtime feedback artifacts."
                    ),
                    "runtime_feedback_export_system_database_url_redacted": (
                        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                    ),
                    "runtime_feedback_export_system_database_driver": "postgresql+psycopg",
                    "runtime_feedback_export_system_database_database": "insightsql",
                    "runtime_feedback_export_record_count": 1,
                    "runtime_feedback_export_preference_record_count": 1,
                    "runtime_feedback_export_revision_record_count": 1,
                    "release_scorecard_runtime_feedback_model_backed_preflight_ready": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": "api",
                    "release_scorecard_runtime_feedback_model_backed_preflight_message": (
                        "远程 API chat completions 预检失败：HTTP 403，provider code=30001。"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": (
                        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_model": (
                        "xiyan_sql_qwencoder_7b"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": True,
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message": (
                        "Sorry, your account balance is insufficient"
                    ),
                    "real_holdout_source_sufficient": False,
                    "real_holdout_source_gap": 40,
                    "demo_holdout_source_sufficient": True,
                    "demo_holdout_source_gap": 0,
                    "real_candidate_model_backed_unique_question_count": 0,
                    "model_backed_unique_question_count": 0,
                    "model_backed_unique_question_source": "approved_holdout_dataset",
                    "real_candidate_included_count": 0,
                    "real_candidate_included_unique_question_count": 0,
                    "real_candidate_skipped_non_model_backed_count": 50,
                    "real_candidate_skipped_duplicate_count": 38,
                    "real_invalid_derived_candidate_count": 2,
                    "real_invalid_derived_candidate_reason_distribution": {
                        "缺少来源分类字段": 1,
                        "target_ir 不是对象": 1,
                    },
                    "real_holdout_standalone_ready_unique_question_count": 0,
                    "real_holdout_standalone_ready_source_gap": 40,
                    "real_holdout_sync_orphaned_review_count": 9,
                    "real_holdout_unarchived_orphaned_review_count": 0,
                    "real_holdout_orphaned_review_archive_clear": True,
                    "missing_session_export_dir_count": 1,
                    "missing_session_export_dirs": ["modeling/exports/sessions-local"],
                },
            },
        )
        _write_json(
            assets["training_ops_refresh"],
            {
                "generated_at": generated_at,
                "source_revision": "test-revision",
                "summary": {
                    "system_verify_ok": True,
                    "runtime_feedback_record_count": 90,
                    "runtime_feedback_model_backed_record_count": 2,
                    "runtime_feedback_target_model_backed_record_count": 10,
                    "runtime_feedback_remaining_model_backed_record_count": 8,
                    "runtime_feedback_preference_count": 90,
                    "runtime_feedback_revision_count": 39,
                    "runtime_feedback_supervised_mix_count": 129,
                    "adapter_fallback_case_count": 1,
                    "combined_train_count": 134,
                    "latest_training_execution_evidence_observed": True,
                    "runtime_feedback_gap_blocker_count": 2,
                    "runtime_feedback_gap_blockers": [
                        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                    ],
                    "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": True,
                    "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": 49,
                    "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": 0,
                    "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 12,
                    "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 35,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_record_count": 49,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count": 9,
                    "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count": 9,
                    "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels": True,
                    "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels": True,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": 44,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": 4,
                    "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": 9,
                    "runtime_feedback_export_db_refresh_ok": False,
                    "runtime_feedback_export_db_refresh_error_type": "OperationalError",
                    "runtime_feedback_export_db_refresh_message": (
                        "System database unavailable; refreshed governance reports from existing runtime feedback artifacts."
                    ),
                    "runtime_feedback_export_system_database_url_redacted": (
                        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                    ),
                    "runtime_feedback_export_system_database_driver": "postgresql+psycopg",
                    "runtime_feedback_export_system_database_database": "insightsql",
                    "runtime_feedback_export_record_count": 1,
                    "runtime_feedback_export_preference_record_count": 1,
                    "runtime_feedback_export_revision_record_count": 1,
                    "release_scorecard_runtime_feedback_model_backed_preflight_ready": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": "api",
                    "release_scorecard_runtime_feedback_model_backed_preflight_message": (
                        "远程 API chat completions 预检失败：HTTP 403，provider code=30001。"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": (
                        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_model": (
                        "xiyan_sql_qwencoder_7b"
                    ),
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": True,
                    "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": False,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
                    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message": (
                        "Sorry, your account balance is insufficient"
                    ),
                    "real_holdout_source_sufficient": False,
                    "real_holdout_source_gap": 40,
                    "demo_holdout_source_sufficient": True,
                    "demo_holdout_source_gap": 0,
                    "real_candidate_model_backed_unique_question_count": 0,
                    "model_backed_unique_question_count": 0,
                    "model_backed_unique_question_source": "approved_holdout_dataset",
                    "real_candidate_included_count": 0,
                    "real_candidate_included_unique_question_count": 0,
                    "real_candidate_skipped_non_model_backed_count": 50,
                    "real_candidate_skipped_duplicate_count": 38,
                    "real_invalid_derived_candidate_count": 2,
                    "real_invalid_derived_candidate_reason_distribution": {
                        "缺少来源分类字段": 1,
                        "target_ir 不是对象": 1,
                    },
                    "real_holdout_standalone_ready_unique_question_count": 0,
                    "real_holdout_standalone_ready_source_gap": 40,
                    "real_holdout_sync_orphaned_review_count": 9,
                    "real_holdout_unarchived_orphaned_review_count": 0,
                    "real_holdout_orphaned_review_archive_clear": True,
                    "missing_session_export_dir_count": 1,
                    "missing_session_export_dirs": ["modeling/exports/sessions-local"],
                },
            },
        )
        return {"summary": {"runtime_feedback_record_count": 90}}

    _install_delivery_center_service(paths, monkeypatch, refresh_runner=fake_refresh)

    with TestClient(app) as client:
        openapi_response = client.get("/openapi.json")
        assert openapi_response.status_code == 200
        openapi = openapi_response.json()
        paths = set(openapi.get("paths", {}))
        assert "/api/delivery-center/refresh-runs" in paths
        assert "/api/delivery-center/refresh" not in paths
        summary_schema = openapi["components"]["schemas"]["DeliveryCenterSummaryRead"]
        overview_schema = openapi["components"]["schemas"].get(
            "DeliveryCenterOverviewRead", {}
        )
        assert summary_schema["properties"]["overview"]["$ref"] == (
            "#/components/schemas/DeliveryCenterOverviewRead"
        )
        handoff_schema = openapi["components"]["schemas"]["DeliveryCenterHandoffRead"]
        evidence_schema = openapi["components"]["schemas"].get(
            "DeliveryCenterHandoffEvidenceSummaryRead", {}
        )
        assert handoff_schema["properties"]["evidence_summary"]["$ref"] == (
            "#/components/schemas/DeliveryCenterHandoffEvidenceSummaryRead"
        )
        delivery_handoff_evidence_fields = {
            "delivery_ready",
            "full_verify_ok",
            "system_verify_ok",
            "security_baseline_ready",
            "latest_training_execution_evidence_observed",
            "latest_training_execution_confirmed",
            "full_verify_release_scorecard_ready",
            "full_verify_release_scorecard_blockers",
            "full_verify_release_scorecard_review_notes",
            "release_scorecard_recommended_actions",
            "full_verify_release_scorecard_real_holdout_target_unique_question_count",
            "full_verify_release_scorecard_real_approved_model_backed_unique_question_count",
            "full_verify_release_scorecard_real_standalone_ready_unique_question_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_available",
            "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready",
            "full_verify_release_scorecard_runtime_feedback_gap_blockers",
            "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
            "release_scorecard_runtime_feedback_collection_gap_blockers",
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
            "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
            "real_holdout_source_sufficient",
            "real_holdout_source_gap",
            "real_approved_model_backed_unique_question_count",
            "missing_session_export_dirs",
        }
        assert delivery_handoff_evidence_fields <= set(
            evidence_schema.get("properties", {})
        )
        assert (
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
            in overview_schema.get("properties", {})
        )
        assert (
            "release_scorecard_runtime_feedback_collection_gap_blocker_count"
            in overview_schema.get("properties", {})
        )
        trusted_label_fields = {
            "trusted_observability_evidence_type_labels",
            "trusted_observability_review_action_labels",
            "trusted_observability_semantic_evidence_labels",
        }
        assert trusted_label_fields <= set(summary_schema["properties"])
        delivery_overview_contract_fields = {
            "delivery_ready",
            "acceptance_check_count",
            "acceptance_passed_count",
            "report_snapshot_count",
            "documentation_asset_count",
            "snapshot_drift_count",
            "stale_report_count",
            "report_missing_generated_at_count",
            "report_missing_revision_count",
            "report_revision_mismatch_count",
            "current_source_revision",
            "security_baseline_ready",
            "security_baseline_check_count",
            "security_baseline_ready_check_count",
            "latest_full_verify_generated_at",
            "latest_project_readiness_updated_at",
            "latest_training_ops_refresh_updated_at",
            "latest_training_execution_evidence_observed",
            "latest_training_execution_confirmed",
            "release_scorecard_recommended_actions",
            "full_verify_release_scorecard_blockers",
            "full_verify_release_scorecard_review_notes",
            "full_verify_release_scorecard_real_holdout_target_unique_question_count",
            "full_verify_release_scorecard_real_approved_model_backed_unique_question_count",
            "full_verify_release_scorecard_real_standalone_ready_unique_question_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_available",
            "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count",
            "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready",
            "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready",
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions",
        }
        assert delivery_overview_contract_fields <= set(
            overview_schema.get("properties", {})
        )
        release_feedback_contract_fields = {
            "system_verify_ok",
            "full_verify_ok",
            "release_scorecard_status",
            "release_scorecard_blocker_count",
            "release_scorecard_review_note_count",
            "release_scorecard_runtime_feedback_result_quality_status",
            "release_scorecard_runtime_feedback_result_quality_message",
            "runtime_feedback_model_backed_record_count",
            "runtime_feedback_target_model_backed_record_count",
            "runtime_feedback_remaining_model_backed_record_count",
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            "release_scorecard_runtime_feedback_warning_code_distribution",
            "release_scorecard_runtime_feedback_warning_label_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            "release_scorecard_runtime_feedback_trusted_observability_status",
            "release_scorecard_runtime_feedback_trusted_observability_message",
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count",
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_message",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            "release_scorecard_runtime_feedback_collection_gap_status",
            "release_scorecard_runtime_feedback_collection_gap_message",
            "release_scorecard_runtime_feedback_collection_gap_clear",
            "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
            "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count",
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
            "release_scorecard_runtime_feedback_collection_plan_remaining_record_count",
            "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count",
            "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count",
            "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels",
            "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels",
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            "runtime_feedback_export_db_refresh_ok",
            "runtime_feedback_export_db_refresh_error_type",
            "runtime_feedback_export_db_refresh_message",
            "runtime_feedback_export_system_database_url_redacted",
            "runtime_feedback_export_system_database_driver",
            "runtime_feedback_export_system_database_database",
            "runtime_feedback_export_record_count",
            "runtime_feedback_export_preference_record_count",
            "runtime_feedback_export_revision_record_count",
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
            "real_holdout_source_sufficient",
            "real_holdout_source_gap",
            "demo_holdout_source_sufficient",
            "demo_holdout_source_gap",
            "real_approved_model_backed_unique_question_count",
            "real_candidate_model_backed_unique_question_count",
            "model_backed_unique_question_count",
            "model_backed_unique_question_source",
            "real_candidate_included_count",
            "real_candidate_included_unique_question_count",
            "real_candidate_skipped_non_model_backed_count",
            "real_candidate_skipped_duplicate_count",
            "real_invalid_derived_candidate_count",
            "real_invalid_derived_candidate_reason_distribution",
            "real_holdout_standalone_ready_unique_question_count",
            "real_holdout_standalone_ready_source_gap",
            "real_holdout_sync_orphaned_review_count",
            "real_holdout_unarchived_orphaned_review_count",
            "real_holdout_orphaned_review_archive_clear",
            "missing_session_export_dir_count",
            "missing_session_export_dirs",
            "release_scorecard_runtime_feedback_quality_gate_clear",
        }
        assert release_feedback_contract_fields <= set(
            overview_schema.get("properties", {})
        )
        forbidden_remote_diagnostic_fields = {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
        }
        assert forbidden_remote_diagnostic_fields.isdisjoint(
            overview_schema.get("properties", {})
        )
        assert forbidden_remote_diagnostic_fields.isdisjoint(
            evidence_schema.get("properties", {})
        )

        response = client.post("/api/delivery-center/refresh-runs", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()
        assert payload["overview"]["snapshot_drift_count"] == 0
        assert payload["overview"]["delivery_ready"] is False
        assert payload["overview"]["latest_training_execution_evidence_observed"] is True
        assert payload["overview"]["runtime_feedback_model_backed_record_count"] == 2
        assert payload["overview"]["runtime_feedback_target_model_backed_record_count"] == 10
        assert payload["overview"]["runtime_feedback_remaining_model_backed_record_count"] == 8
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_gap_blocker_count"
            ]
            == 2
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count"
            ]
            == 49
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count"
            ]
            == 9
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
            ]
            == 12
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
            ]
            == 35
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels"
            ]
            is True
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
            ]
            == 44
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
            ]
            == 4
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
            ]
            == 9
        )
        assert payload["overview"]["runtime_feedback_export_db_refresh_ok"] is False
        assert (
            payload["overview"]["runtime_feedback_export_db_refresh_error_type"]
            == "OperationalError"
        )
        assert (
            payload["overview"]["runtime_feedback_export_system_database_url_redacted"]
            == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
        )
        assert payload["overview"]["runtime_feedback_export_record_count"] == 1
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_ready"
            ]
            is False
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
            ]
            == 403
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
            ]
            == 30001
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
            ]
            == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_model"
            ]
            == "xiyan_sql_qwencoder_7b"
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"
            ]
            is False
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"
            ]
            is True
        )
        assert (
            payload["overview"][
                "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            ]
            is False
        )
        forbidden_remote_diagnostic_keys = {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
        }
        assert forbidden_remote_diagnostic_keys.isdisjoint(payload["overview"])
        assert payload["overview"]["real_holdout_source_sufficient"] is False
        assert payload["overview"]["real_holdout_source_gap"] == 40
        assert (
            payload["overview"]["real_candidate_model_backed_unique_question_count"]
            == 0
        )
        assert (
            payload["overview"]["model_backed_unique_question_source"]
            == "approved_holdout_dataset"
        )
        assert payload["overview"]["real_invalid_derived_candidate_count"] == 2
        assert payload["overview"]["real_invalid_derived_candidate_reason_distribution"] == {
            "缺少来源分类字段": 1,
            "target_ir 不是对象": 1,
        }
        assert payload["overview"]["real_candidate_included_count"] == 0
        assert payload["overview"]["real_candidate_included_unique_question_count"] == 0
        assert payload["overview"]["real_candidate_skipped_non_model_backed_count"] == 50
        assert payload["overview"]["real_candidate_skipped_duplicate_count"] == 38
        assert payload["overview"]["real_holdout_sync_orphaned_review_count"] == 9
        assert (
            payload["overview"]["real_holdout_unarchived_orphaned_review_count"]
            == 0
        )
        assert payload["overview"]["real_holdout_orphaned_review_archive_clear"] is True
        assert payload["overview"]["missing_session_export_dirs"] == [
            "modeling/exports/sessions-local"
        ]
        collection_gap_blocker = next(
            item
            for item in payload["blockers"]
            if item["key"] == "release_scorecard_runtime_feedback_collection_gap"
        )
        assert not any(
            item["key"] == "release_scorecard_runtime_feedback_quality_gate"
            for item in payload["blockers"]
        )
        assert not any(
            item["key"] == "review_release_feedback_quality_gate"
            for item in payload["next_actions"]
        )
        assert "发布评分卡" in collection_gap_blocker["description"]
        assert "偏好反馈" in collection_gap_blocker["description"]
        assert "修订反馈" in collection_gap_blocker["description"]
        assert "release scorecard" not in collection_gap_blocker["description"]
        assert "preference" not in collection_gap_blocker["description"]
        assert "revision" not in collection_gap_blocker["description"]
        db_refresh_blocker = next(
            item
            for item in payload["blockers"]
            if item["key"] == "runtime_feedback_export_db_refresh_failed"
        )
        assert db_refresh_blocker["title"] == "运行反馈导出未从系统库刷新"
        assert "系统数据库不可用" in db_refresh_blocker["description"]
        assert "现有运行反馈导出物" in db_refresh_blocker["description"]
        assert "System database unavailable" not in db_refresh_blocker["description"]
        db_refresh_action = next(
            item
            for item in payload["next_actions"]
            if item["key"] == "refresh_runtime_feedback_export_from_system_db"
        )
        assert db_refresh_action["label"] == "恢复系统库并重刷运行反馈导出"
        assert db_refresh_action["target"] == "training-ops"
        assert "系统数据库" in db_refresh_action["reason"]
        assert "security_baseline" in payload

    with SessionLocal() as db:
        audit_log = (
            db.query(AuditLogModel)
            .filter(
                AuditLogModel.action == "delivery_center_refreshed",
                AuditLogModel.entity_type == AuditEntityType.SYSTEM_RUNTIME.value,
                AuditLogModel.entity_id == "delivery_center",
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


def test_delivery_center_detects_stale_or_revision_mismatched_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, assets = _write_delivery_assets(tmp_path)
    _install_delivery_center_service(paths, monkeypatch)
    _write_json(
        assets["project_readiness"],
        {
            "generated_at": "2026-03-01T00:00:00+00:00",
            "source_revision": "old-revision",
            "summary": {
                "system_verify_ok": True,
                "runtime_feedback_record_count": 90,
                "runtime_feedback_preference_count": 90,
                "runtime_feedback_revision_count": 39,
                "runtime_feedback_supervised_mix_count": 129,
                "adapter_fallback_case_count": 1,
                "combined_train_count": 134,
            },
        },
    )

    with TestClient(app) as client:
        response = client.get("/api/delivery-center/briefing", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["current_stage"] == "report_freshness_review_required"
        assert any(item["key"] == "stale_reports" for item in payload["blockers"])
        assert any(item["key"] == "report_revision_mismatch" for item in payload["blockers"])


def test_delivery_center_refresh_is_admin_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _assets = _write_delivery_assets(tmp_path)
    _install_delivery_center_service(paths, monkeypatch)

    with TestClient(app) as client:
        response = client.post("/api/delivery-center/refresh-runs", headers=BUSINESS_USER_HEADERS)
        assert response.status_code == 403
