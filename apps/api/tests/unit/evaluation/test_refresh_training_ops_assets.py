"""训练运营刷新工作流测试。

职责边界：覆盖训练运营刷新编排中的治理摘要、远程 API 预检脱敏、
运行反馈派生资产路径索引与报告刷新契约。
不覆盖：真实数据库读写、真实远程模型调用、端到端训练执行与前端展示。
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from evaluation.workflows import refresh_training_ops_assets as refresh_module


@dataclass(frozen=True)
class FakeLocalStatus:
    configured: bool
    reachable: bool
    configured_model: str | None = None
    message: str = "fake local status"
    selected_model_available: bool | None = None
    project_ready: bool | None = None
    supports_chat_completions: bool | None = None


class FakeSettings:
    def __init__(self, backend: str, remote_profile: object | None = None) -> None:
        self.backend = backend
        self.remote_profile = remote_profile

    def normalized_llm_backend(self) -> str:
        return self.backend

    def resolve_remote_api_profile(self) -> object | None:
        return self.remote_profile


@dataclass(frozen=True)
class FakeRemoteStatus:
    reachable: bool
    message: str


@dataclass(frozen=True)
class FakeRemoteProfile:
    base_url: str
    model: str
    chat_path: str = "/chat/completions"
    api_key: str | None = "secret-key"


def test_model_backed_runtime_preflight_reports_unavailable_provider() -> None:
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("local_api"),
        local_status_provider=lambda: FakeLocalStatus(
            configured=True,
            reachable=False,
            configured_model="xiyan",
            message="connection refused",
        ),
    )

    assert payload["ready"] is False
    assert payload["backend_mode"] == "local_api"
    assert payload["local_configured"] is True
    assert payload["local_reachable"] is False
    assert payload["local_model"] == "xiyan"
    assert payload["remote_api_configured"] is False
    assert "本地模型服务不可达" in payload["message"]
    assert "connection refused" not in payload["message"].lower()
    assert "api_key" not in json.dumps(payload)


def test_model_backed_runtime_preflight_requires_remote_api_reachability() -> None:
    remote_profile = FakeRemoteProfile(
        base_url="https://api.example.test/v1",
        model="provider/model-a",
    )
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("api", remote_profile=remote_profile),
        remote_status_provider=lambda: {
            "reachable": False,
            "http_status_code": 403,
            "error_code": 30001,
            "message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=balance low。"
            ),
        },
    )

    assert payload["ready"] is False
    assert payload["backend_mode"] == "api"
    assert payload["remote_api_configured"] is True
    assert payload["remote_api_reachable"] is False
    assert payload["remote_api_host"] == "api.example.test"
    assert payload["remote_api_base_path"] == "/v1"
    assert payload["remote_api_model"] == "provider/model-a"
    assert payload["remote_api_http_status_code"] == 403
    assert payload["remote_api_error_code"] == 30001
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert payload["message"] == (
        "远程 API 对话补全预检失败：HTTP 403；远程 API 错误码 30001。"
    )
    assert "chat completions" not in serialized_payload
    assert "provider code" not in serialized_payload
    assert "provider message" not in serialized_payload
    assert "供应商错误码" not in payload["message"]
    assert "供应商错误信息" not in payload["message"]
    assert "api_key" not in serialized_payload


def test_model_backed_runtime_preflight_adds_remote_quota_remediation_hint() -> None:
    remote_profile = FakeRemoteProfile(
        base_url="https://api.example.test/v1",
        model="provider/model-a",
    )
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("api", remote_profile=remote_profile),
        remote_status_provider=lambda: {
            "reachable": False,
            "http_status_code": 403,
            "error_code": 30001,
            "error_message": "Sorry, your account balance is insufficient",
            "message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=Sorry, your account balance is insufficient。"
            ),
        },
    )

    assert payload["ready"] is False
    assert payload["remediation_hint"] == (
        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert "provider code" not in serialized_payload
    assert "provider message" not in serialized_payload


def test_model_backed_runtime_preflight_redacts_secret_like_remote_error_code() -> None:
    api_key = "sk-live-secret-value-1234567890"
    remote_profile = FakeRemoteProfile(
        base_url="https://api.example.test/v1",
        model="provider/model-a",
        api_key=api_key,
    )
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("api", remote_profile=remote_profile),
        remote_status_provider=lambda: {
            "reachable": False,
            "http_status_code": 403,
            "error_code": api_key,
            "message": f"远程 API preflight failed for token {api_key}",
        },
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)

    assert payload["ready"] is False
    assert payload["remote_api_http_status_code"] == 403
    assert payload["remote_api_error_code"] is None
    assert api_key not in serialized_payload
    assert "sk-live-secret" not in serialized_payload


def test_model_backed_runtime_preflight_redacts_local_probe_exception_text() -> None:
    raw_api_key = "sk-local-probe-secret-1234567890"
    bearer_token = "Bearer local-probe-token-1234567890"

    def failing_local_status_provider() -> object:
        raise RuntimeError(
            f"local probe failed with {raw_api_key} and {bearer_token}"
        )

    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("local_api"),
        local_status_provider=failing_local_status_provider,
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert payload["ready"] is False
    assert payload["backend_mode"] == "local_api"
    assert payload["local_reachable"] is False
    assert "本地模型状态探针失败" in payload["message"]
    assert raw_api_key not in serialized_payload
    assert bearer_token not in serialized_payload
    assert "sk-local-probe-secret" not in serialized_payload
    assert "Bearer local-probe-token" not in serialized_payload
    assert "本地模型服务不可达" in payload["remediation_hint"]


def test_model_backed_runtime_preflight_local_api_reports_both_provider_failures() -> None:
    remote_profile = FakeRemoteProfile(
        base_url="https://api.example.test/v1",
        model="provider/model-a",
    )
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("local_api", remote_profile=remote_profile),
        local_status_provider=lambda: FakeLocalStatus(
            configured=True,
            reachable=False,
            configured_model="xiyan",
            message="本地模型服务不可达：Connection refused",
        ),
        remote_status_provider=lambda: {
            "reachable": False,
            "http_status_code": 403,
            "error_code": 30001,
            "message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=balance low。"
            ),
        },
    )

    assert payload["ready"] is False
    assert payload["backend_mode"] == "local_api"
    assert payload["local_reachable"] is False
    assert payload["remote_api_reachable"] is False
    assert "本地模型服务不可达" in payload["message"]
    assert "远程 API 对话补全预检失败：HTTP 403" in payload["message"]
    assert "远程 API 错误码 30001" in payload["message"]
    assert "本地模型服务不可达" in payload["remediation_hint"]
    assert "远程 API 账户余额或额度不足" in payload["remediation_hint"]
    assert payload["remediation_hint"].index("本地模型服务不可达") < payload[
        "remediation_hint"
    ].index("远程 API 账户余额或额度不足")
    local_hint_part = payload["remediation_hint"].split("；同时", 1)[0]
    assert "切换到可用的统一远程 API 配置" not in local_hint_part
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert "Connection refused" not in serialized_payload
    assert "Errno" not in serialized_payload
    assert "chat completions" not in serialized_payload
    assert "provider code" not in serialized_payload
    assert "provider message" not in serialized_payload


def test_model_backed_runtime_preflight_humanizes_heuristic_message() -> None:
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("heuristic"),
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert payload["ready"] is False
    assert payload["message"] == "当前模型后端为规则引擎，不能采集模型驱动反馈。"
    assert "INSIGHTSQL_LLM_BACKEND" not in serialized_payload
    assert "model-backed feedback" not in serialized_payload


def test_model_backed_runtime_preflight_heuristic_ignores_remote_profile() -> None:
    remote_profile = FakeRemoteProfile(
        base_url="https://api.example.test/v1",
        model="provider/model-a",
    )
    remote_probe_called = False

    def fake_remote_status_provider() -> dict[str, object]:
        nonlocal remote_probe_called
        remote_probe_called = True
        return {
            "reachable": False,
            "http_status_code": 403,
            "error_code": 30001,
            "message": "远程 API 对话补全预检失败：HTTP 403。",
        }

    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("heuristic", remote_profile=remote_profile),
        remote_status_provider=fake_remote_status_provider,
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert remote_probe_called is False
    assert payload["ready"] is False
    assert payload["backend_mode"] == "heuristic"
    assert payload["remote_api_configured"] is True
    assert payload["remote_api_reachable"] is None
    assert payload["remote_api_http_status_code"] is None
    assert payload["remote_api_error_code"] is None
    assert payload["message"] == "当前模型后端为规则引擎，不能采集模型驱动反馈。"
    assert "远程 API 状态码" not in serialized_payload
    assert "远程 API 错误码" not in serialized_payload


def test_model_backed_runtime_preflight_accepts_reachable_remote_api() -> None:
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("api", remote_profile=object()),
        remote_status_provider=lambda: FakeRemoteStatus(
            reachable=True,
            message="remote ok",
        ),
    )

    assert payload["ready"] is True
    assert payload["backend_mode"] == "api"
    assert payload["remote_api_configured"] is True
    assert payload["remote_api_reachable"] is True
    assert "remote ok" in payload["message"]


def test_model_backed_runtime_preflight_for_refresh_can_reuse_existing_payload(
    monkeypatch,
) -> None:
    existing_payload = {
        "ready": False,
        "backend_mode": "api",
        "remote_api_configured": True,
        "remote_api_reachable": False,
        "remote_api_http_status_code": 403,
        "remote_api_error_code": 30001,
        "message": "远程 API 对话补全预检失败：HTTP 403；远程 API 错误码 30001。",
    }

    def fail_if_probe_runs() -> dict[str, object]:
        raise AssertionError("model-backed preflight probe should not run")

    monkeypatch.setattr(
        refresh_module,
        "build_model_backed_runtime_preflight",
        fail_if_probe_runs,
    )

    payload = refresh_module._resolve_model_backed_runtime_preflight_for_refresh(
        existing_payload
    )

    assert payload == existing_payload


def test_model_backed_runtime_preflight_rejects_local_provider_when_configured_model_missing() -> None:
    payload = refresh_module.build_model_backed_runtime_preflight(
        settings=FakeSettings("local_api"),
        local_status_provider=lambda: FakeLocalStatus(
            configured=True,
            reachable=True,
            configured_model="xiyan_sql_qwencoder_7b",
            selected_model_available=False,
            project_ready=True,
            supports_chat_completions=True,
            message=(
                "本地模型服务可用，但未在 /models 中发现当前配置模型；"
                "建议改用 Qwen/Qwen2.5-Coder-7B-Instruct"
            ),
        ),
    )

    assert payload["ready"] is False
    assert payload["backend_mode"] == "local_api"
    assert payload["local_reachable"] is True
    assert payload["local_selected_model_available"] is False
    assert payload["local_supports_chat_completions"] is True
    assert payload["local_project_ready"] is True
    assert "未在 /models 中发现当前配置模型" in payload["message"]
    assert "配置模型" in payload["remediation_hint"]


def test_remote_api_preflight_reports_sanitized_provider_error(monkeypatch) -> None:
    class FakeResponse:
        status_code = 403
        text = (
            '{"code":30001,"message":"Sorry, your account balance is insufficient",'
            '"debug":"sk-testsecret123456789"}'
        )

        def json(self):
            return {
                "code": 30001,
                "message": "Sorry, your account balance is insufficient",
                "debug": "sk-testsecret123456789",
            }

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setitem(sys.modules, "httpx", SimpleNamespace(Client=FakeClient))
    payload = refresh_module._probe_remote_api_status(
        FakeSettings(
            "api",
            remote_profile=FakeRemoteProfile(
                base_url="https://api.example.test/v1",
                model="provider/model-a",
                api_key="sk-testsecret123456789",
            ),
        )
    )

    assert payload["reachable"] is False
    assert payload["http_status_code"] == 403
    assert payload["error_code"] == 30001
    assert payload["error_message"] == "Sorry, your account balance is insufficient"
    assert "HTTP 403" in payload["message"]
    assert "30001" in payload["message"]
    assert "account balance" in payload["message"]
    assert "sk-testsecret" not in json.dumps(payload)


def test_remote_api_preflight_allows_configured_cold_start_latency(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class FakeResponse:
        status_code = 200

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return FakeResponse()

    settings = FakeSettings(
        "api",
        remote_profile=FakeRemoteProfile(
            base_url="https://api.example.test/v1",
            model="provider/model-a",
        ),
    )
    settings.llm_timeout_seconds = 120
    monkeypatch.setitem(sys.modules, "httpx", SimpleNamespace(Client=FakeClient))

    payload = refresh_module._probe_remote_api_status(settings)

    assert payload["reachable"] is True
    assert captured["timeout"] == 30.0
    assert captured["trust_env"] is False


def test_remote_api_preflight_sanitizes_exception_text(monkeypatch) -> None:
    raw_api_key = "sk-testsecret123456789"

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            raise RuntimeError(
                "network failure while sending Authorization="
                f"Bearer {raw_api_key}; retry token {raw_api_key}"
            )

    monkeypatch.setitem(sys.modules, "httpx", SimpleNamespace(Client=FakeClient))
    payload = refresh_module._probe_remote_api_status(
        FakeSettings(
            "api",
            remote_profile=FakeRemoteProfile(
                base_url="https://api.example.test/v1",
                model="provider/model-a",
                api_key=raw_api_key,
            ),
        )
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert payload["reachable"] is False
    assert "远程 API 对话补全预检失败" in payload["message"]
    assert raw_api_key not in serialized_payload
    assert "Bearer sk-testsecret" not in serialized_payload
    assert "[redacted:remote_api_key]" in serialized_payload


def test_training_runtime_preflight_for_refresh_uses_dlcv_python_env(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_build_training_runtime_preflight(**kwargs):
        captured.update(kwargs)
        return {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "missing_executable",
            "executable": "python3",
            "message": "fake training runtime failure",
        }

    monkeypatch.setenv("DLCV_PYTHON", "python3")
    monkeypatch.setattr(
        refresh_module,
        "build_training_runtime_preflight",
        fake_build_training_runtime_preflight,
    )

    payload = refresh_module._build_training_runtime_preflight_for_refresh()

    assert payload["reason"] == "missing_executable"
    assert captured["python_command"] == "python3"
    assert captured["import_modules"] == refresh_module.DEFAULT_IMPORT_MODULES


def test_combined_training_preflight_for_refresh_writes_readiness_input(
    tmp_path: Path,
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_build_preflight_report(bundle_manifest, variant, output_dir):
        captured["bundle_manifest"] = bundle_manifest
        captured["variant"] = variant
        captured["output_dir"] = output_dir
        return {
            "ready_for_training": False,
            "bundle_kind": "combined",
            "variant": "chat",
            "record_counts": {"train": 134, "valid": 16, "test": 18},
            "required_modules": {"torch": True},
            "gpu_probe": {"ok": False},
        }

    monkeypatch.setattr(refresh_module, "build_preflight_report", fake_build_preflight_report)
    output = tmp_path / "nl-ir-training-preflight-combined.json"

    payload = refresh_module._build_combined_training_preflight_for_refresh(output)

    assert captured["bundle_manifest"] == (
        refresh_module.ROOT
        / "modeling"
        / "configs"
        / "generated"
        / "combined"
        / "bundle_manifest.json"
    )
    assert captured["variant"] == "chat"
    assert captured["output_dir"] == (
        refresh_module.ROOT / "modeling" / "training" / "runs" / "nl_ir_pipeline_real"
    )
    assert payload["record_counts"] == {"train": 134, "valid": 16, "test": 18}
    assert json.loads(output.read_text(encoding="utf-8"))["record_counts"]["train"] == 134


def test_trusted_observability_gap_csv_path_is_derived_from_gap_report() -> None:
    gap_report_path = Path("modeling/reports/runtime-feedback-gap-report-latest.json")

    assert refresh_module.trusted_observability_gap_csv_path(gap_report_path) == Path(
        "modeling/reports/runtime-feedback-gap-report-latest.trusted-observability.csv"
    )


def test_result_quality_gap_csv_path_is_derived_from_gap_report() -> None:
    gap_report_path = Path("modeling/reports/runtime-feedback-gap-report-latest.json")

    assert refresh_module.result_quality_gap_csv_path(gap_report_path) == Path(
        "modeling/reports/runtime-feedback-gap-report-latest.result-quality.csv"
    )


def test_runtime_feedback_gap_artifact_paths_index_gap_csvs() -> None:
    gap_report_path = Path("modeling/reports/runtime-feedback-gap-report-latest.json")

    assert refresh_module.runtime_feedback_gap_artifact_paths(gap_report_path) == {
        "runtime_feedback_gap_report": "modeling/reports/runtime-feedback-gap-report-latest.json",
        "runtime_feedback_result_quality_gap_csv": (
            "modeling/reports/runtime-feedback-gap-report-latest.result-quality.csv"
        ),
        "runtime_feedback_trusted_observability_gap_csv": (
            "modeling/reports/runtime-feedback-gap-report-latest.trusted-observability.csv"
        ),
    }


def test_runtime_feedback_gap_artifact_paths_normalize_project_absolute_paths() -> None:
    gap_report_path = (
        refresh_module.ROOT
        / "modeling"
        / "reports"
        / "runtime-feedback-gap-report-latest.json"
    )

    assert refresh_module.runtime_feedback_gap_artifact_paths(gap_report_path) == {
        "runtime_feedback_gap_report": "modeling/reports/runtime-feedback-gap-report-latest.json",
        "runtime_feedback_result_quality_gap_csv": (
            "modeling/reports/runtime-feedback-gap-report-latest.result-quality.csv"
        ),
        "runtime_feedback_trusted_observability_gap_csv": (
            "modeling/reports/runtime-feedback-gap-report-latest.trusted-observability.csv"
        ),
    }


def test_runtime_feedback_collection_workbook_manifest_path_uses_datasets_layout() -> None:
    assert refresh_module.runtime_feedback_collection_workbook_manifest_path() == (
        refresh_module.ROOT
        / "datasets"
        / "labels"
        / "runtime_feedback"
        / "runtime_feedback_collection_workbook_manifest.json"
    )


def test_evaluation_report_path_uses_current_repository_layout() -> None:
    assert refresh_module.evaluation_report_path("full-verify-latest.json") == (
        refresh_module.ROOT / "evaluation" / "reports" / "full-verify-latest.json"
    )


def test_training_ops_refresh_summary_exposes_release_collection_gap() -> None:
    summary = refresh_module.build_training_ops_refresh_summary(
        project_payload={
            "summary": {
                "system_verify_ok": True,
                "runtime_feedback_gap_blocker_count": 2,
                "runtime_feedback_gap_blockers": [
                    "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                ],
            }
        },
        release_scorecard_payload={
            "summary": {
                "scorecard_status": "attention",
                "blocker_count": 2,
                "review_note_count": 1,
                "latest_training_execution_state_observed": True,
                "latest_training_execution_evidence_observed": False,
                "latest_training_execution_confirmed": False,
                "runtime_feedback_model_backed_preflight_ready": False,
                "runtime_feedback_model_backed_preflight_backend_mode": "heuristic",
                "runtime_feedback_model_backed_preflight_message": (
                    "当前 INSIGHTSQL_LLM_BACKEND 为 heuristic，不能采集 model-backed feedback。"
                ),
                "real_holdout_source_sufficient": False,
                "real_holdout_target_unique_question_count": 40,
                "real_holdout_source_gap": 40,
                "demo_holdout_source_sufficient": True,
                "demo_holdout_source_gap": 0,
                "real_approved_model_backed_unique_question_count": 2,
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
                "real_standalone_ready_unique_question_count": 0,
                "real_standalone_ready_source_gap": 40,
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
                "missing_session_export_dir_count": 0,
                "missing_session_export_dirs": [],
            },
            "operational_gates": {
                "training_runtime_preflight": {
                    "status": "review",
                    "ok": False,
                    "reason": "missing_executable",
                    "executable": "conda",
                    "message": "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。",
                    "remediation_hint": (
                        "训练 Python 命令缺少可执行文件 `conda`；请安装 conda、"
                        "或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。"
                    ),
                },
                "runtime_feedback_result_quality": {
                    "status": "pass",
                    "result_quality_feedback_count": 5,
                    "result_quality_needs_review_count": 0,
                    "result_quality_review_action_count": 1,
                    "result_quality_review_clear": True,
                    "quarantined_needs_review_count": 0,
                    "warning_code_distribution": {"dataset_without_chart": 2},
                    "warning_label_distribution": {"数据集未覆盖": 2},
                    "failed_trace_stage_distribution": {"visualization": 2},
                    "skipped_result_quality_trace_failure_record_count": 1,
                    "skipped_result_quality_trace_failure_samples": [
                        "trace-1 / visualization / failed / 图表生成失败 / CHART_SPEC_ERROR",
                    ],
                    "result_quality_quarantine_clear": True,
                    "message": "运行反馈结果质量复核与训练隔离均已清除。",
                },
                "runtime_feedback_trusted_observability": {
                    "status": "review",
                    "observed": 0.8,
                    "threshold": ">=0.95 for runtime feedback records",
                    "observed_count": 4,
                    "missing_count": 1,
                    "record_count": 5,
                    "coverage_clear": False,
                    "evidence_type_distribution": {"trace_events": 4},
                    "missing_evidence_distribution": {"safety_decisions": 1},
                    "semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 3,
                    },
                    "trace_failure_record_count": 1,
                    "trace_failure_samples": [
                        "trace-2 / execution / failed / SQL 执行失败 / SQLITE_ERROR",
                    ],
                    "message": "运行反馈样本仍有可信观测缺口。",
                },
                "runtime_feedback_training_pack_trusted_observability": {
                    "status": "review",
                    "coverage_clear": False,
                    "evidence_type_distribution": {"semantic_context": 3},
                    "missing_evidence_distribution": {"repair_attempts": 2},
                    "review_action_distribution": {"fill_repair_attempts": 2},
                    "semantic_evidence_count_distribution": {
                        "semantic_matched_dimension_count": 2,
                    },
                    "trace_failure_record_count": 1,
                    "trace_failure_samples": [
                        "trace-3 / repair / failed / 修复失败 / REPAIR_FAILED",
                    ],
                    "message": "训练包可信观测证据仍需补齐。",
                },
                "runtime_feedback_collection_gap": {
                    "status": "review",
                    "blocker_count": 2,
                    "blockers": [
                        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                    ],
                    "message": "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。",
                },
                "runtime_feedback_model_backed_preflight": {
                    "status": "review",
                    "ready": False,
                    "backend_mode": "api",
                    "remote_api_configured": True,
                    "remote_api_host": "api.example.test",
                    "remote_api_base_path": "/v1",
                    "remote_api_model": "provider/model-a",
                    "remote_api_chat_path": "/chat/completions",
                    "remote_api_http_status_code": 403,
                    "remote_api_error_code": 30001,
                    "remote_api_error_message": "Sorry, your account balance is insufficient",
                    "message": "远程 API chat completions 预检失败：HTTP 403。",
                    "remediation_hint": (
                        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                    ),
                }
            },
        },
        runtime_feedback_collection_workbook_summary={
            "planned_feedback_record_count": 8,
            "planned_preference_label_count": 3,
            "planned_revision_label_count": 2,
            "collection_plan": {
                "remaining_record_count": 49,
                "remaining_preference_count": 9,
                "remaining_revision_count": 9,
                "queued_session_candidate_count": 7,
                "model_backed_queued_session_candidate_count": 2,
                "non_model_backed_queued_session_candidate_count": 5,
                "minimum_new_session_count": 42,
                "requires_new_sessions": True,
                "minimum_new_model_backed_session_count": 8,
                "requires_model_backed_sessions": True,
                "needs_preference_labels": True,
                "needs_revision_labels": True,
            }
        },
    )

    assert summary["system_verify_ok"] is True
    assert summary["runtime_feedback_gap_blocker_count"] == 2
    assert summary["release_scorecard_status"] == "attention"
    assert summary["release_scorecard_blocker_count"] == 2
    assert summary["release_scorecard_review_note_count"] == 1
    assert summary["latest_training_execution_state_observed"] is True
    assert summary["latest_training_execution_evidence_observed"] is False
    assert summary["latest_training_execution_confirmed"] is False
    assert summary["release_scorecard_training_runtime_preflight_status"] == "review"
    assert summary["release_scorecard_training_runtime_preflight_ok"] is False
    assert (
        summary["release_scorecard_training_runtime_preflight_reason"]
        == "missing_executable"
    )
    assert summary["release_scorecard_training_runtime_preflight_executable"] == "conda"
    assert (
        summary["release_scorecard_training_runtime_preflight_message"]
        == "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
    )
    assert "DLCV_PYTHON" in str(
        summary["release_scorecard_training_runtime_preflight_remediation_hint"]
    )
    assert summary["release_scorecard_runtime_feedback_model_backed_preflight_ready"] is False
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"]
        == "api"
    )
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_message"]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
        ]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
        ]
        is True
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
        ]
        is None
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ]
        == 403
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    assert "chat completions" not in str(
        summary["release_scorecard_runtime_feedback_model_backed_preflight_message"]
    )
    assert "provider code" not in str(
        summary["release_scorecard_runtime_feedback_model_backed_preflight_message"]
    )
    assert "provider message" not in str(
        summary["release_scorecard_runtime_feedback_model_backed_preflight_message"]
    )
    allowed_remote_status_keys = {
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
    }
    assert {
        key
        for key in summary
        if key.startswith(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_"
        )
    } <= allowed_remote_status_keys
    assert summary["real_holdout_source_sufficient"] is False
    assert summary["real_holdout_target_unique_question_count"] == 40
    assert summary["real_holdout_source_gap"] == 40
    assert summary["demo_holdout_source_sufficient"] is True
    assert summary["demo_holdout_source_gap"] == 0
    assert summary["real_approved_model_backed_unique_question_count"] == 2
    assert summary["real_candidate_model_backed_unique_question_count"] == 0
    assert summary["model_backed_unique_question_count"] == 0
    assert summary["model_backed_unique_question_source"] == "approved_holdout_dataset"
    assert summary["real_candidate_included_count"] == 0
    assert summary["real_candidate_included_unique_question_count"] == 0
    assert summary["real_candidate_skipped_non_model_backed_count"] == 50
    assert summary["real_candidate_skipped_duplicate_count"] == 38
    assert summary["real_invalid_derived_candidate_count"] == 2
    assert summary["real_invalid_derived_candidate_reason_distribution"] == {
        "缺少来源分类字段": 1,
        "target_ir 不是对象": 1,
    }
    assert summary["real_holdout_standalone_ready_unique_question_count"] == 0
    assert summary["real_holdout_standalone_ready_source_gap"] == 40
    assert (
        summary[
            "real_holdout_collection_plan_target_model_backed_unique_question_count"
        ]
        == 40
    )
    assert (
        summary[
            "real_holdout_collection_plan_current_model_backed_unique_question_count"
        ]
        == 0
    )
    assert (
        summary[
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
        ]
        == 40
    )
    assert summary["real_holdout_collection_plan_current_session_unique_question_count"] == 2
    assert summary["real_holdout_collection_plan_session_only_smoke_target_record_count"] == 10
    assert (
        summary[
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
        ]
        == 10
    )
    assert (
        summary[
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
        ]
        == 30
    )
    assert (
        summary[
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ]
        is True
    )
    assert (
        summary["real_holdout_collection_plan_requires_model_backed_session_exports"]
        is True
    )
    assert summary["real_holdout_collection_plan_candidate_refresh_can_clear_gap"] is False
    assert summary["missing_session_export_dir_count"] == 0
    assert summary["missing_session_export_dirs"] == []
    assert summary["release_scorecard_runtime_feedback_result_quality_status"] == "pass"
    assert summary["release_scorecard_runtime_feedback_result_quality_feedback_count"] == 5
    assert summary["release_scorecard_runtime_feedback_result_quality_needs_review_count"] == 0
    assert summary["release_scorecard_runtime_feedback_result_quality_review_action_count"] == 1
    assert summary["release_scorecard_runtime_feedback_result_quality_review_clear"] is True
    assert summary["release_scorecard_runtime_feedback_quarantined_needs_review_count"] == 0
    assert summary["release_scorecard_runtime_feedback_warning_code_distribution"] == {
        "dataset_without_chart": 2,
    }
    assert summary["release_scorecard_runtime_feedback_warning_label_distribution"] == {
        "数据集未覆盖": 2,
    }
    assert summary["release_scorecard_runtime_feedback_failed_trace_stage_distribution"] == {
        "visualization": 2,
    }
    assert (
        summary[
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count"
        ]
        == 1
    )
    assert summary[
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples"
    ] == [
        "trace-1 / visualization / failed / 图表生成失败 / CHART_SPEC_ERROR",
    ]
    assert summary["release_scorecard_runtime_feedback_result_quality_quarantine_clear"] is True
    assert (
        summary["release_scorecard_runtime_feedback_trusted_observability_status"]
        == "review"
    )
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
    ] == 1
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
    ] is False
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {"trace_events": 4}
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] == {"safety_decisions": 1}
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {"semantic_matched_metric_count": 3}
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count"
    ] == 1
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples"
    ] == [
        "trace-2 / execution / failed / SQL 执行失败 / SQLITE_ERROR",
    ]
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] is False
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] == {"semantic_context": 3}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {"repair_attempts": 2}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count"
    ] == 2
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {"fill_repair_attempts": 2}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] == {"semantic_matched_dimension_count": 2}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] == 1
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-3 / repair / failed / 修复失败 / REPAIR_FAILED",
    ]
    assert summary["release_scorecard_runtime_feedback_collection_gap_status"] == "review"
    assert summary["release_scorecard_runtime_feedback_collection_gap_blocker_count"] == 2
    assert summary["release_scorecard_runtime_feedback_collection_gap_blockers"] == [
        "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    assert not any(
        "runtime feedback" in item or "preference 目标" in item
        for item in summary["release_scorecard_runtime_feedback_collection_gap_blockers"]
    )
    assert (
        summary["release_scorecard_runtime_feedback_collection_gap_message"]
        == "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。"
    )
    assert summary["release_scorecard_runtime_feedback_collection_gap_clear"] is False
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions"
        ]
        is True
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count"
        ]
        == 42
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count"
        ]
        == 7
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ]
        == 2
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        ]
        == 5
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions"
        ]
        is True
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
        ]
        == 8
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_remaining_record_count"
        ]
        == 49
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count"
        ]
        == 9
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count"
        ]
        == 9
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels"
        ]
        is True
    )
    assert (
        summary["release_scorecard_runtime_feedback_collection_plan_needs_revision_labels"]
        is True
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
        ]
        == 8
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
        ]
        == 3
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
        ]
        == 2
    )


def test_syncs_release_scorecard_target_into_project_readiness_summary(
    tmp_path: Path,
) -> None:
    project_readiness_report = tmp_path / "project-readiness-report-latest.json"
    project_payload: dict[str, object] = {
        "summary": {
            "system_verify_ok": True,
        },
        "full_verify": {
            "release_scorecard": {
                "status": "attention",
                "real_holdout_source_gap": 35,
            }
        },
    }
    project_readiness_report.write_text(
        json.dumps(project_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    synced_payload = refresh_module.sync_project_readiness_summary_from_release_scorecard(
        project_payload=project_payload,
        release_scorecard_payload={
            "summary": {
                "real_holdout_target_unique_question_count": 40,
                "real_holdout_source_gap": 35,
            }
        },
        project_readiness_report=project_readiness_report,
    )

    assert synced_payload["summary"]["real_holdout_target_unique_question_count"] == 40
    persisted_payload = json.loads(project_readiness_report.read_text(encoding="utf-8"))
    assert persisted_payload["summary"]["real_holdout_target_unique_question_count"] == 40


def test_training_ops_refresh_summary_humanizes_passed_collection_gap_message() -> None:
    summary = refresh_module.build_training_ops_refresh_summary(
        project_payload={"summary": {}},
        release_scorecard_payload={
            "summary": {
                "scorecard_status": "attention",
                "blocker_count": 0,
                "review_note_count": 0,
            },
            "operational_gates": {
                "runtime_feedback_collection_gap": {
                    "status": "pass",
                    "blocker_count": 0,
                    "blockers": [],
                    "message": "运行反馈采集规模、preference 与 revision 缺口均已清除。",
                }
            },
        },
    )

    assert summary["release_scorecard_runtime_feedback_collection_gap_message"] == (
        "运行反馈采集规模、偏好反馈与修订反馈缺口均已清除。"
    )
    assert "偏好反馈 与 修订反馈" not in summary[
        "release_scorecard_runtime_feedback_collection_gap_message"
    ]


def test_training_ops_refresh_summary_reads_safe_remote_status_from_release_summary_without_gate() -> None:
    summary = refresh_module.build_training_ops_refresh_summary(
        project_payload={"summary": {}},
        release_scorecard_payload={
            "summary": {
                "runtime_feedback_model_backed_preflight_ready": False,
                "runtime_feedback_model_backed_preflight_backend_mode": "api",
                "runtime_feedback_model_backed_preflight_message": (
                    "远程 API 对话补全预检失败：HTTP 403。"
                ),
                "runtime_feedback_model_backed_preflight_remediation_hint": (
                    "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                ),
                "runtime_feedback_model_backed_preflight_remote_api_configured": True,
                "runtime_feedback_model_backed_preflight_remote_api_reachable": False,
                "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
            },
            "operational_gates": {},
        },
    )

    assert summary["release_scorecard_runtime_feedback_model_backed_preflight_ready"] is False
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"]
        == "api"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
        ]
        is True
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
        ]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
        ]
        is False
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ]
        == 403
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    assert not any(
        key.endswith("_remote_api_error_message")
        for key in summary
        if key.startswith(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_"
        )
    )


def test_training_ops_refresh_artifact_strips_remote_provider_details_from_public_rollups() -> None:
    payload = {
        "model_backed_runtime_preflight": {
            "ready": False,
            "backend_mode": "api",
            "remote_api_configured": True,
            "remote_api_reachable": False,
            "remote_api_host": "api.example.test",
            "remote_api_base_path": "/v1",
            "remote_api_model": "provider/model-a",
            "remote_api_chat_path": "/chat/completions",
            "remote_api_http_status_code": 403,
            "remote_api_error_code": 30001,
            "remote_api_error_message": "Sorry, your account balance is insufficient",
            "message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=Sorry, your account balance is insufficient。"
            ),
        },
        "summary": {
            "release_scorecard_runtime_feedback_model_backed_preflight_ready": False,
            "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": "api",
            "release_scorecard_runtime_feedback_model_backed_preflight_message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=Sorry, your account balance is insufficient。"
            ),
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message": (
                "Sorry, your account balance is insufficient"
            ),
        },
        "release_scorecard_summary": {
            "runtime_feedback_model_backed_preflight_ready": False,
            "runtime_feedback_model_backed_preflight_backend_mode": "api",
            "runtime_feedback_model_backed_preflight_message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=Sorry, your account balance is insufficient。"
            ),
            "runtime_feedback_model_backed_preflight_remote_api_configured": True,
            "runtime_feedback_model_backed_preflight_remote_api_reachable": False,
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
            "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
            "runtime_feedback_model_backed_preflight_remote_api_error_message": (
                "Sorry, your account balance is insufficient"
            ),
        },
    }

    sanitized = refresh_module._sanitize_training_ops_refresh_artifact_payload(payload)
    serialized_payload = json.dumps(sanitized, ensure_ascii=False)

    assert sanitized["model_backed_runtime_preflight"] == {
        "ready": False,
        "backend_mode": "api",
        "remote_api_configured": True,
        "remote_api_reachable": False,
        "remote_api_http_status_code": 403,
        "remote_api_error_code": 30001,
        "message": "远程 API 对话补全预检失败：HTTP 403。",
    }
    assert (
        sanitized["summary"][
            "release_scorecard_runtime_feedback_model_backed_preflight_message"
        ]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        sanitized["release_scorecard_summary"][
            "runtime_feedback_model_backed_preflight_message"
        ]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        sanitized["release_scorecard_summary"][
            "runtime_feedback_model_backed_preflight_remote_api_configured"
        ]
        is True
    )
    assert (
        sanitized["release_scorecard_summary"][
            "runtime_feedback_model_backed_preflight_remote_api_reachable"
        ]
        is False
    )
    assert "remote_api_error_message" not in serialized_payload
    assert "remote_api_host" not in serialized_payload
    assert "remote_api_model" not in serialized_payload
    assert "Sorry, your account balance is insufficient" not in serialized_payload
    assert "provider code" not in serialized_payload
    assert "provider message" not in serialized_payload
    assert "供应商错误码" not in serialized_payload
    assert "供应商错误信息" not in serialized_payload


def test_training_ops_refresh_artifact_normalizes_project_local_paths() -> None:
    payload = {
        "runtime_feedback_dashboard": str(
            refresh_module.ROOT
            / "modeling"
            / "reports"
            / "runtime-feedback-dashboard-latest.json"
        ),
        "nested": {
            "command": (
                "python -m evaluation.adapters.nl_ir_eval --dataset "
                f"{refresh_module.ROOT / 'modeling' / 'exports' / 'combined' / 'nl_ir.jsonl'}"
            ),
            "paths": [
                str(
                    refresh_module.ROOT
                    / "configs"
                    / "evaluation"
                    / "real_shadow_holdout.json"
                )
            ],
        },
    }

    sanitized = refresh_module._sanitize_training_ops_refresh_artifact_payload(payload)
    serialized_payload = json.dumps(sanitized, ensure_ascii=False)

    assert (
        sanitized["runtime_feedback_dashboard"]
        == "modeling/reports/runtime-feedback-dashboard-latest.json"
    )
    assert (
        sanitized["nested"]["command"]
        == "python -m evaluation.adapters.nl_ir_eval --dataset "
        "modeling/exports/combined/nl_ir.jsonl"
    )
    assert sanitized["nested"]["paths"] == [
        "configs/evaluation/real_shadow_holdout.json"
    ]
    assert str(refresh_module.ROOT) not in serialized_payload


def test_normalize_generated_artifacts_rewrites_json_and_markdown(tmp_path: Path) -> None:
    json_path = tmp_path / "sample-report.json"
    json_path.write_text(
        json.dumps(
            {
                "path": str(refresh_module.ROOT / "modeling" / "reports" / "x.json"),
                "items": [
                    str(
                        refresh_module.ROOT
                        / "modeling"
                        / "exports"
                        / "combined"
                        / "nl_ir.jsonl"
                    )
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    markdown_path = json_path.with_suffix(".md")
    markdown_path.write_text(
        f"`{refresh_module.ROOT / 'modeling' / 'reports' / 'x.json'}`",
        encoding="utf-8",
    )

    refresh_module._normalize_generated_artifacts(json_path)

    normalized_json = json.loads(json_path.read_text(encoding="utf-8"))
    normalized_markdown = markdown_path.read_text(encoding="utf-8")
    assert normalized_json["path"] == "modeling/reports/x.json"
    assert normalized_json["items"] == ["modeling/exports/combined/nl_ir.jsonl"]
    assert normalized_markdown == "`modeling/reports/x.json`"
    assert str(refresh_module.ROOT) not in json.dumps(
        normalized_json, ensure_ascii=False
    )
    assert str(refresh_module.ROOT) not in normalized_markdown


def test_project_readiness_export_refresh_kwargs_prefer_in_memory_payload() -> None:
    payload = {"db_refresh_ok": False}

    kwargs = refresh_module.project_readiness_runtime_feedback_export_refresh_kwargs(
        payload
    )

    assert kwargs == {"runtime_feedback_export_refresh_payload": payload}


def test_project_readiness_export_refresh_kwargs_fall_back_to_latest_report() -> None:
    kwargs = refresh_module.project_readiness_runtime_feedback_export_refresh_kwargs(None)

    assert kwargs == {
        "runtime_feedback_export_refresh_report_path": (
            refresh_module.ROOT
            / "modeling"
            / "reports"
            / "runtime-feedback-export-refresh-latest.json"
        )
    }


def test_main_stamps_training_ops_refresh_summary(monkeypatch, tmp_path: Path) -> None:
    output_path = tmp_path / "training-ops-refresh-latest.json"
    calls: list[tuple[Path, str | None]] = []
    refresh_calls: list[tuple[Path | None, str | None]] = []

    def fake_refresh_training_ops_assets(
        *,
        full_verify_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
    ) -> dict[str, object]:
        refresh_calls.append(
            (full_verify_report_path, runtime_feedback_smoke_database_url)
        )
        return {"summary": {"system_verify_ok": True}}

    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        fake_refresh_training_ops_assets,
    )

    def fake_stamp_report_metadata(
        path: Path,
        *,
        report_kind: str | None = None,
    ) -> dict[str, object]:
        calls.append((path, report_kind))
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["generated_at"] = "2026-06-29T00:00:00+00:00"
        payload["report_metadata"] = {
            "generated_at": "2026-06-29T00:00:00+00:00",
            "report_kind": report_kind,
            "schema_version": "insightsql-report-current",
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload

    monkeypatch.setattr(refresh_module, "stamp_report_metadata", fake_stamp_report_metadata)
    monkeypatch.setattr(
        sys,
        "argv",
        ["refresh_training_ops_assets", "--output", str(output_path)],
    )

    refresh_module.main()

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["generated_at"] == "2026-06-29T00:00:00+00:00"
    assert payload["report_metadata"]["report_kind"] == "training_ops_refresh_report"
    assert calls == [(output_path, "training_ops_refresh_report")]
    assert refresh_calls == [
        (refresh_module.evaluation_report_path("full-verify-latest.json"), None)
    ]
