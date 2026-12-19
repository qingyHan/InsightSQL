"""full_verify 验证计划测试。

覆盖完整验证入口必须生成 evaluation suite 报告，避免 scorecard 退化为空评测层。
职责边界：只验证 full_verify 计划编排、命令生成、状态读取和 Markdown 汇总的治理契约。
不覆盖：不执行真实后端、前端、Docker、LLM 或评测数据集的端到端运行。
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest
from evaluation.reporting.full_verify_status import full_verify_system_ok
from tools.dev import full_verify


def _write_minimal_openapi_contract(root_dir: Path) -> Path:
    openapi_path = root_dir / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True, exist_ok=True)
    openapi_path.write_text(
        json.dumps(
            {
                "openapi": "3.1.0",
                "info": {"title": "test contract", "version": "0.0.0"},
                "paths": {
                    "/api/health": {
                        "get": {
                            "operationId": "health_check",
                            "responses": {
                                "200": {
                                    "description": "OK",
                                    "content": {
                                        "application/json": {
                                            "schema": {"type": "object"}
                                        }
                                    },
                                }
                            },
                        }
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return openapi_path


def test_full_verify_plan_includes_evaluation_smoke_suite() -> None:
    steps = full_verify.build_planned_steps(skip_docker=True, docker_build=False)
    step_by_name = {name: command for name, command, _cwd in steps}

    assert "evaluation_smoke_suite" in step_by_name
    command = step_by_name["evaluation_smoke_suite"]
    assert command[:3] == ["python", "-m", "evaluation.runners.run"]
    assert "configs/evaluation/sme_test.json" in command
    assert "evaluation/reports/suite-latest.json" in command
    assert "--case-timeout-seconds" in command
    assert "--abort-after-consecutive-timeouts" in command


def test_full_verify_plan_includes_demo_enterprise_suite_for_scorecard_layer() -> None:
    steps = full_verify.build_planned_steps(skip_docker=True, docker_build=False)
    step_by_name = {name: command for name, command, _cwd in steps}

    assert "demo_enterprise_evaluation_suite" in step_by_name
    command = step_by_name["demo_enterprise_evaluation_suite"]
    assert command[:3] == ["python", "-m", "evaluation.runners.run"]
    assert "configs/evaluation/demo_enterprise_suite.json" in command
    assert "evaluation/reports/demo-enterprise-eval-latest.json" in command
    assert "--case-timeout-seconds" in command
    assert "--abort-after-consecutive-timeouts" in command


def test_full_verify_plan_checks_frontend_api_generated_types_before_build() -> None:
    steps = full_verify.build_planned_steps(skip_docker=True, docker_build=False)
    step_by_name = {name: (command, cwd) for name, command, cwd in steps}
    step_names = [name for name, _command, _cwd in steps]

    assert "frontend_api_type_contract_check" in step_by_name
    command, cwd = step_by_name["frontend_api_type_contract_check"]
    assert command == ["npm", "run", "check:types"]
    assert cwd == full_verify.WEB_DIR
    assert step_names.index("frontend_api_type_contract_check") < step_names.index(
        "frontend_build"
    )


def test_full_verify_plan_runs_frontend_lint_and_unit_tests_before_build() -> None:
    steps = full_verify.build_planned_steps(skip_docker=True, docker_build=False)
    step_by_name = {name: (command, cwd) for name, command, cwd in steps}
    step_names = [name for name, _command, _cwd in steps]

    assert step_by_name["frontend_lint"] == (["npm", "run", "lint"], full_verify.WEB_DIR)
    assert step_by_name["frontend_unit_tests"] == (
        ["npm", "run", "test"],
        full_verify.WEB_DIR,
    )
    assert step_names.index("frontend_lint") < step_names.index("frontend_build")
    assert step_names.index("frontend_unit_tests") < step_names.index("frontend_build")


def test_full_verify_plan_runs_python_syntax_check_before_backend_tests() -> None:
    steps = full_verify.build_planned_steps(skip_docker=True, docker_build=False)
    step_by_name = {name: command for name, command, _cwd in steps}
    step_names = [name for name, _command, _cwd in steps]

    assert "python_syntax_check" in step_by_name
    assert step_by_name["python_syntax_check"] == [
        "python",
        "tools/ci/check_python_syntax.py",
        "apps/api/app",
        "apps/api/scripts",
        "apps/api/tests",
        "evaluation",
        "modeling",
        "tools",
    ]
    assert step_names.index("python_syntax_check") < step_names.index(
        "backend_unit_tests"
    )


def test_full_verify_plan_includes_container_validation_when_podman_is_available(
    monkeypatch,
) -> None:
    monkeypatch.setattr(full_verify, "container_runtime_available", lambda: (True, None))

    steps = full_verify.build_planned_steps(skip_docker=False, docker_build=False)
    step_by_name = {name: command for name, command, _cwd in steps}

    assert step_by_name["docker_validate"] == [
        "python",
        "tools/dev/validate_docker_stack.py",
        "--reset-data",
        "--no-build",
    ]


def test_full_verify_markdown_labels_governance_steps_without_raw_step_keys() -> None:
    markdown = full_verify.render_markdown(
        {
            "generated_at": "2026-07-01T00:00:00+00:00",
            "ok": False,
            "status": "attention",
            "steps": [
                {
                    "name": "runtime_feedback_export_refresh",
                    "ok": True,
                    "duration_seconds": 1.25,
                },
                {
                    "name": "governance_human_report_key_hygiene",
                    "ok": True,
                    "duration_seconds": 0.03,
                },
                {
                    "name": "python_bytecode_artifact_hygiene",
                    "ok": True,
                    "duration_seconds": 0.04,
                },
                {
                    "name": "post_release_report_artifact_hygiene",
                    "ok": False,
                    "duration_seconds": 0.1,
                    "stdout": "",
                    "stderr": "",
                },
                {
                    "name": "post_release_python_bytecode_artifact_hygiene",
                    "ok": False,
                    "duration_seconds": 0.11,
                    "stdout": json.dumps(
                        {
                            "forbidden_bytecode_artifact_count": 2,
                            "forbidden_bytecode_artifacts": [
                                "evaluation/metrics/__pycache__/result_validation.cpython-312.pyc",
                                "evaluation/metrics/__pycache__/sql_generation_provenance.cpython-312.pyc",
                            ],
                        }
                    ),
                    "stderr": "Python bytecode artifacts found.",
                },
                {
                    "name": "post_release_governance_human_report_key_hygiene",
                    "ok": False,
                    "duration_seconds": 0.2,
                    "stdout": json.dumps(
                        {
                            "raw_key_hit_count": 3,
                            "raw_key_hits": [
                                {
                                    "path": "evaluation/reports/full-verify-latest.md",
                                    "line": 42,
                                    "pattern": "runtime_feedback_type",
                                },
                                {
                                    "path": "evaluation/reports/full-verify-latest.md",
                                    "line": 43,
                                    "pattern": "failure_attribution_stage",
                                },
                                {
                                    "path": "evaluation/reports/full-verify-latest.md",
                                    "line": 45,
                                    "pattern": "trusted_observability_evidence",
                                },
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    "stderr": (
                        "Raw internal keys found in human-readable governance reports. "
                        "Render known warning, stage and observability keys through display labels before release."
                    ),
                },
            ],
            "release_scorecard": {
                "ok": True,
                "ready": False,
                "status": "attention",
            },
        }
    )

    assert "- Overall status: `需关注`" in markdown
    assert "| 运行反馈资产刷新 | passed | 1.25 |" in markdown
    assert "| 治理人读报告 raw key 检查 | passed | 0.03 |" in markdown
    assert "| Python 字节码产物检查 | passed | 0.04 |" in markdown
    assert "| 发布后报告产物卫生检查 | failed | 0.10 |" in markdown
    assert "| 发布后 Python 字节码产物检查 | failed | 0.11 |" in markdown
    assert "| 发布后治理人读报告 raw key 检查 | failed | 0.20 |" in markdown
    assert "### 发布后报告产物卫生检查" in markdown
    assert "### 发布后 Python 字节码产物检查" in markdown
    assert "### 发布后治理人读报告 raw key 检查" in markdown
    assert "- 状态: `需关注`" in markdown
    assert "Overall status: `attention`" not in markdown
    assert "- 状态: `attention`" not in markdown
    assert "runtime_feedback_export_refresh" not in markdown
    assert "governance_human_report_key_hygiene" not in markdown
    assert "python_bytecode_artifact_hygiene" not in markdown
    assert "post_release_report_artifact_hygiene" not in markdown
    assert "post_release_python_bytecode_artifact_hygiene" not in markdown
    assert "post_release_governance_human_report_key_hygiene" not in markdown
    assert "runtime_feedback_type" not in markdown
    assert "failure_attribution_stage" not in markdown
    assert "trusted_observability_evidence" not in markdown
    assert "result_validation" not in markdown
    assert "sql_generation_provenance" not in markdown
    assert "发现 2 个禁止的 Python 字节码产物。" in markdown
    assert "运行反馈类型" in markdown
    assert "失败归因阶段" in markdown
    assert "可信观测证据" in markdown


def test_run_command_disables_python_bytecode_artifacts(monkeypatch) -> None:
    captured_env: dict[str, str] = {}
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setattr(full_verify, "VERIFY_SOURCE_REVISION", "verified-revision")

    class Completed:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(*_args, **kwargs):
        captured_env.update(kwargs.get("env", {}))
        return Completed()

    monkeypatch.setattr(full_verify.subprocess, "run", fake_run)

    result = full_verify.run_command(["python", "-m", "example"])

    assert result["ok"] is True
    assert captured_env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert captured_env[full_verify.REPORT_SOURCE_REVISION_ENV] == "verified-revision"


def test_run_command_sanitizes_local_runtime_paths(monkeypatch, tmp_path: Path) -> None:
    api_dir = tmp_path / "apps" / "api"
    api_dir.mkdir(parents=True)
    local_python = api_dir / ".venv" / "bin" / "python3"
    captured_cwd: list[str] = []

    class Completed:
        returncode = 0
        stdout = f'{{"output_path": "{tmp_path / "modeling" / "reports" / "x.json"}"}}'
        stderr = f"using interpreter {local_python}"

    def fake_run(*_args, **kwargs):
        captured_cwd.append(str(kwargs.get("cwd")))
        return Completed()

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "API_DIR", api_dir)
    monkeypatch.setattr(full_verify, "resolve_command", lambda _command: [str(local_python)])
    monkeypatch.setattr(full_verify.subprocess, "run", fake_run)

    result = full_verify.run_command(["python", "-m", "example"], cwd=api_dir)
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert result["cwd"] == "apps/api"
    assert result["resolved_command"] == ["python"]
    assert result["stdout"] == '{"output_path": "modeling/reports/x.json"}'
    assert result["stderr"] == "using interpreter python"
    assert captured_cwd == [str(api_dir)]
    assert tmp_path.as_posix() not in serialized_result
    assert ".venv" not in serialized_result


def test_run_command_humanizes_remote_provider_diagnostics(monkeypatch) -> None:
    class Completed:
        returncode = 1
        stdout = (
            "模型驱动运行预检失败：远程 API chat completions 预检失败："
            "HTTP 403，provider code=30001，provider message=balance low。"
        )
        stderr = (
            "runtime feedback requires model-backed feedback; "
            "provider code=30001，provider message=balance low。"
        )

    def fake_run(*_args, **_kwargs):
        return Completed()

    monkeypatch.setattr(full_verify.subprocess, "run", fake_run)

    result = full_verify.run_command(["python", "-m", "example"])
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert "远程 API 对话补全预检失败：HTTP 403。" in result["stdout"]
    assert "运行反馈 requires 模型驱动反馈" in result["stderr"]
    assert "chat completions" not in serialized_result
    assert "provider code" not in serialized_result
    assert "provider message" not in serialized_result
    assert "30001" not in serialized_result
    assert "balance low" not in serialized_result


def test_runtime_feedback_model_backed_preflight_redacts_exception_text(
    monkeypatch,
) -> None:
    from evaluation.workflows import refresh_training_ops_assets

    raw_secret = "sk-fullverifysecret123456"

    def fake_build_model_backed_runtime_preflight():
        raise RuntimeError(
            "remote API preflight failed with Authorization="
            f"Bearer {raw_secret}; retry token {raw_secret}"
        )

    monkeypatch.setattr(
        refresh_training_ops_assets,
        "build_model_backed_runtime_preflight",
        fake_build_model_backed_runtime_preflight,
    )
    monkeypatch.setenv("INSIGHTSQL_LLM_BACKEND", "api")

    payload = full_verify.build_runtime_feedback_model_backed_preflight()
    serialized_payload = json.dumps(payload, ensure_ascii=False)

    assert payload["ready"] is False
    assert payload["backend_mode"] == "api"
    assert raw_secret not in serialized_payload
    assert "Bearer sk-fullverifysecret" not in serialized_payload
    assert "[redacted:bearer_token]" in serialized_payload
    assert "[redacted:openai_style_secret]" in serialized_payload


def test_release_scorecard_preflights_can_be_deferred_without_calling_model_probes(
    monkeypatch,
) -> None:
    monkeypatch.setenv("INSIGHTSQL_LLM_BACKEND", "api")
    monkeypatch.setattr(
        full_verify,
        "build_runtime_feedback_model_backed_preflight",
        lambda: pytest.fail("远程或本地模型探针不应执行"),
    )
    monkeypatch.setattr(
        full_verify,
        "build_training_runtime_preflight_for_release_scorecard",
        lambda: pytest.fail("本地训练运行时探针不应执行"),
    )

    model_preflight, training_preflight = full_verify.build_release_scorecard_preflights(
        defer_model_preflights=True
    )

    assert model_preflight == {
        "ready": None,
        "backend_mode": "api",
        "message": "本次验收按策略未执行远程 API 或本地模型连通性测试。",
    }
    assert training_preflight["ok"] is None
    assert training_preflight["reason"] == "deferred_by_verification_policy"
    assert training_preflight["message"] == "本次验收按策略未执行本地训练运行时探测。"


def test_run_command_preserves_stdout_json_keys(monkeypatch) -> None:
    payload = {
        "runtime_feedback_preference_count": 55,
        "runtime_feedback_revision_count": 14,
        "runtime_feedback_model_backed_preflight_message": (
            "远程 API chat completions 预检失败：HTTP 403，"
            "provider code=30001，provider message=balance low。"
        ),
    }

    class Completed:
        returncode = 1
        stdout = json.dumps(payload, ensure_ascii=False)
        stderr = ""

    def fake_run(*_args, **_kwargs):
        return Completed()

    monkeypatch.setattr(full_verify.subprocess, "run", fake_run)

    result = full_verify.run_command(["python", "-m", "example"])
    stdout_payload = json.loads(result["stdout"])
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert "runtime_feedback_preference_count" in stdout_payload
    assert "runtime_feedback_revision_count" in stdout_payload
    assert not any("偏好反馈" in key or "修订反馈" in key for key in stdout_payload)
    assert (
        stdout_payload["runtime_feedback_model_backed_preflight_message"]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert "chat completions" not in serialized_result
    assert "provider code" not in serialized_result
    assert "provider message" not in serialized_result
    assert "30001" not in serialized_result
    assert "balance low" not in serialized_result


def test_run_command_removes_provider_diagnostics_at_text_start(monkeypatch) -> None:
    class Completed:
        returncode = 1
        stdout = "provider code=30001，provider message=balance low。"
        stderr = "provider message=balance low。"

    def fake_run(*_args, **_kwargs):
        return Completed()

    monkeypatch.setattr(full_verify.subprocess, "run", fake_run)

    result = full_verify.run_command(["python", "-m", "example"])
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert "provider code" not in serialized_result
    assert "provider message" not in serialized_result
    assert "供应商错误码" not in serialized_result
    assert "供应商错误信息" not in serialized_result
    assert "30001" not in serialized_result
    assert "balance low" not in serialized_result


def test_write_full_verify_report_humanizes_existing_step_diagnostics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    output_path = tmp_path / "full-verify-latest.json"
    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)

    report = {
        "generated_at": "2026-07-03T00:00:00+00:00",
        "ok": False,
        "steps": [
            {
                "name": "training_ops_refresh",
                "ok": False,
                "duration_seconds": 0.1,
                "stdout": (
                    "远程 API chat completions 预检失败：HTTP 403，"
                    "provider code=30001，provider message=balance low。\n"
                    "System database unavailable; refreshed governance reports "
                    "from existing runtime feedback artifacts."
                ),
                "stderr": (
                    "runtime feedback provider mix missing model-backed feedback; "
                    "provider code=30001。"
                ),
            }
        ],
    }

    full_verify.write_full_verify_report(output_path, report, incomplete=True)

    rendered_report = output_path.read_text(encoding="utf-8")
    persisted = json.loads(rendered_report)
    serialized_report = json.dumps(persisted, ensure_ascii=False)

    assert "远程 API 对话补全预检失败：HTTP 403。" in serialized_report
    assert "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。" in serialized_report
    assert "运行反馈 provider mix missing 模型驱动反馈" in serialized_report
    assert "System database unavailable" not in serialized_report
    assert "existing runtime feedback artifacts" not in serialized_report
    assert "chat completions" not in serialized_report
    assert "provider code" not in serialized_report
    assert "provider message" not in serialized_report
    assert "30001" not in serialized_report
    assert "balance low" not in serialized_report


def test_write_full_verify_report_preserves_step_stdout_json_keys(
    tmp_path: Path,
    monkeypatch,
) -> None:
    output_path = tmp_path / "full-verify-latest.json"
    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    step_stdout = {
        "runtime_feedback_preference_count": 55,
        "runtime_feedback_revision_count": 14,
        "runtime_feedback_model_backed_preflight_message": (
            "远程 API chat completions 预检失败：HTTP 403，"
            "provider code=30001，provider message=balance low。"
        ),
        "runtime_feedback_export_db_refresh_message": (
            "System database unavailable; refreshed governance reports "
            "from existing runtime feedback artifacts."
        ),
        "release_scorecard_runtime_feedback_trusted_observability_threshold": (
            ">=0.95 for 运行反馈 records"
        ),
    }
    report = {
        "generated_at": "2026-07-03T00:00:00+00:00",
        "ok": False,
        "steps": [
            {
                "name": "training_ops_refresh",
                "ok": False,
                "duration_seconds": 0.1,
                "stdout": json.dumps(step_stdout, ensure_ascii=False),
                "stderr": "",
            }
        ],
    }

    full_verify.write_full_verify_report(output_path, report, incomplete=True)

    persisted = json.loads(output_path.read_text(encoding="utf-8"))
    stdout_payload = json.loads(persisted["steps"][0]["stdout"])
    serialized_report = json.dumps(persisted, ensure_ascii=False)

    assert "runtime_feedback_preference_count" in stdout_payload
    assert "runtime_feedback_revision_count" in stdout_payload
    assert not any("偏好反馈" in key or "修订反馈" in key for key in stdout_payload)
    assert (
        stdout_payload["runtime_feedback_model_backed_preflight_message"]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        stdout_payload["runtime_feedback_export_db_refresh_message"]
        == "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert (
        stdout_payload["release_scorecard_runtime_feedback_trusted_observability_threshold"]
        == "运行反馈样本可信观测覆盖率 >= 0.95"
    )
    assert ">=0.95 for 运行反馈 records" not in serialized_report
    assert "System database unavailable" not in serialized_report
    assert "existing runtime feedback artifacts" not in serialized_report
    assert "chat completions" not in serialized_report
    assert "provider code" not in serialized_report
    assert "provider message" not in serialized_report
    assert "30001" not in serialized_report
    assert "balance low" not in serialized_report


def test_write_full_verify_report_preserves_release_scorecard_stdout_json_keys(
    tmp_path: Path,
    monkeypatch,
) -> None:
    output_path = tmp_path / "full-verify-latest.json"
    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    release_stdout = {
        "runtime_feedback_preference_skipped_result_quality_needs_review_count": 0,
        "runtime_feedback_revision_skipped_result_quality_needs_review_count": 0,
        "runtime_feedback_model_backed_preflight_message": (
            "远程 API chat completions 预检失败：HTTP 403，"
            "provider code=30001，provider message=balance low。"
        ),
        "runtime_feedback_model_backed_preflight_remediation_hint": (
            "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
        ),
        "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
        "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
        "runtime_feedback_model_backed_preflight_remote_api_error_message": "balance low",
    }
    report = {
        "generated_at": "2026-07-03T00:00:00+00:00",
        "ok": False,
        "steps": [],
        "release_scorecard": {
            "ok": True,
            "ready": False,
            "status": "attention",
            "stdout": json.dumps(release_stdout, ensure_ascii=False),
            "stderr": "",
        },
    }

    full_verify.write_full_verify_report(output_path, report, incomplete=False)

    persisted = json.loads(output_path.read_text(encoding="utf-8"))
    stdout_payload = json.loads(persisted["release_scorecard"]["stdout"])
    serialized_report = json.dumps(persisted, ensure_ascii=False)

    assert (
        "runtime_feedback_preference_skipped_result_quality_needs_review_count"
        in stdout_payload
    )
    assert (
        "runtime_feedback_revision_skipped_result_quality_needs_review_count"
        in stdout_payload
    )
    assert not any("偏好反馈" in key or "修订反馈" in key for key in stdout_payload)
    assert (
        stdout_payload["runtime_feedback_model_backed_preflight_message"]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        stdout_payload["runtime_feedback_model_backed_preflight_remediation_hint"]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        stdout_payload[
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ]
        == 403
    )
    assert (
        stdout_payload[
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    assert "runtime_feedback_model_backed_preflight_remote_api_error_message" not in stdout_payload
    assert "chat completions" not in serialized_report
    assert "provider code" not in serialized_report
    assert "provider message" not in serialized_report
    assert "balance low" not in serialized_report


def test_update_report_status_rejects_release_scorecard_without_explicit_status() -> None:
    report = {
        "generated_at": "2026-07-13T00:00:00+00:00",
        "ok": False,
        "steps": [],
        "release_scorecard": {},
    }

    full_verify.update_report_status(report, incomplete=False)

    assert report["failed_gates"] == ["release_scorecard_ready"]
    assert report["status"] == "failed"


def test_makefile_full_verify_entrypoint_uses_api_uv_project() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")

    assert "full-verify:" in makefile
    assert "uv run --project apps/api python tools/dev/full_verify.py" in makefile
    assert "FULL_VERIFY_ARGS" in makefile


def test_makefile_api_dev_entrypoint_disables_python_bytecode() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")

    assert "\napi-dev:\n" in makefile
    assert (
        "\n\tPYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) "
        "$(PYTHON) -m uvicorn app.main:app --app-dir apps/api --reload --port 8000"
        in makefile
    )


def test_makefile_exposes_release_scorecard_training_execution_action() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")

    assert "DLCV_PYTHON ?= uv run --project apps/api python" in makefile
    assert "\ncheck-dlcv-training-runtime:" in makefile
    assert "tools/dev/check_training_runtime.py" in makefile
    assert "--python-command \"$(DLCV_PYTHON)\"" in makefile
    assert "--import-module modeling.training.run_nl_ir_pipeline" in makefile
    assert "--import-module torch" in makefile
    assert "--import-module datasets" in makefile
    assert "--import-module transformers" in makefile
    assert "--import-module peft" in makefile
    assert "--import-module accelerate" in makefile
    assert (
        "DLCV_SMOKE_BASE_MODEL ?= onnx-internal-testing/tiny-random-Qwen2ForCausalLM"
        in makefile
    )
    assert "DLCV_SMOKE_BACKEND ?= adapter_artifact" in makefile
    assert "DLCV_SMOKE_MAX_STEPS ?= 1" in makefile
    assert "DLCV_SMOKE_EVAL_LIMIT ?= 3" in makefile
    assert "\ntrain-combined-nl-ir-pipeline-smoke-dlcv:" in makefile
    assert "modeling.training.run_nl_ir_pipeline" in makefile
    assert "--bundle-manifest modeling/configs/generated/combined/bundle_manifest.json" in makefile
    assert (
        "--pipeline-output-dir modeling/training/runs/nl_ir_pipeline_combined_smoke_dlcv"
        in makefile
    )
    assert "--base-model $(DLCV_SMOKE_BASE_MODEL)" in makefile
    assert "--served-model-id $(DLCV_SMOKE_SERVED_MODEL_ID)" in makefile
    assert "--backend $(DLCV_SMOKE_BACKEND)" in makefile
    assert "--max-steps $(DLCV_SMOKE_MAX_STEPS)" in makefile
    assert "--max-seq-length $(DLCV_SMOKE_MAX_SEQ_LENGTH)" in makefile
    assert "--micro-batch-size $(DLCV_SMOKE_MICRO_BATCH_SIZE)" in makefile
    assert (
        "--gradient-accumulation-steps $(DLCV_SMOKE_GRADIENT_ACCUMULATION_STEPS)"
        in makefile
    )
    assert "--eval-limit $(DLCV_SMOKE_EVAL_LIMIT)" in makefile
    assert "\nbuild-combined-training-execution-report:" in makefile
    assert "modeling.training.build_training_execution_report" in makefile
    assert (
        "--pipeline-manifest modeling/training/runs/nl_ir_pipeline_combined_smoke_dlcv/pipeline_manifest.json"
        in makefile
    )
    assert "--output modeling/reports/combined-training-execution-report-latest.json" in makefile
    assert "--run-label combined_smoke_dlcv" in makefile


def test_release_recommended_action_command_hygiene_accepts_resolvable_commands(
    tmp_path: Path,
) -> None:
    makefile_path = tmp_path / "Makefile"
    makefile_path.write_text(
        ".PHONY: train-combined-nl-ir-pipeline-smoke-dlcv\n"
        "train-combined-nl-ir-pipeline-smoke-dlcv:\n"
        "\t@echo ok\n",
        encoding="utf-8",
    )
    (tmp_path / "evaluation" / "workflows").mkdir(parents=True)
    (tmp_path / "evaluation" / "workflows" / "refresh_training_ops_assets.py").write_text(
        "",
        encoding="utf-8",
    )
    (tmp_path / "tools" / "dev").mkdir(parents=True)
    (tmp_path / "tools" / "dev" / "run_runtime_feedback_smoke.py").write_text(
        "",
        encoding="utf-8",
    )
    (tmp_path / "configs" / "evaluation").mkdir(parents=True)
    (
        tmp_path / "configs" / "evaluation" / "real_holdout_derived_candidates.json"
    ).write_text('{"candidates": []}', encoding="utf-8")
    openapi_path = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True)
    openapi_path.write_text(
        json.dumps({"paths": {"/api/runtime-feedback/export/{artifact_key}": {"get": {}}}}),
        encoding="utf-8",
    )
    scorecard_path = tmp_path / "modeling" / "reports" / "release-scorecard-latest.json"
    scorecard_path.parent.mkdir(parents=True)
    scorecard_path.write_text(
        json.dumps(
            {
                "recommended_actions": [
                    {
                        "label": "dlcv 训练 smoke",
                        "command": "make train-combined-nl-ir-pipeline-smoke-dlcv",
                    },
                    {
                        "label": "刷新训练运营",
                        "command": (
                            "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
                            "uv run --project apps/api python -m "
                            "evaluation.workflows.refresh_training_ops_assets"
                        ),
                    },
                    {
                        "label": "采集运行反馈",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                            "PYTHONPATH=apps/api:. uv run --project apps/api python "
                            "tools/dev/run_runtime_feedback_smoke.py --target-records 10"
                        ),
                    },
                    {
                        "label": "查看缺口报告",
                        "command": "GET /api/runtime-feedback/export/runtime_feedback_gap_report",
                    },
                    {
                        "label": "补录真实派生候选问题",
                        "command": "EDIT configs/evaluation/real_holdout_derived_candidates.json",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_release_recommended_action_command_hygiene(
        release_scorecard_path=scorecard_path,
        makefile_path=makefile_path,
        openapi_path=openapi_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["recommended_action_command_issue_count"] == 0
    assert result["checked_recommended_action_command_count"] == 5


def test_release_recommended_action_command_hygiene_rejects_drifted_commands(
    tmp_path: Path,
) -> None:
    makefile_path = tmp_path / "Makefile"
    makefile_path.write_text("existing-target:\n\t@echo ok\n", encoding="utf-8")
    openapi_path = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True)
    openapi_path.write_text(json.dumps({"paths": {}}), encoding="utf-8")
    scorecard_path = tmp_path / "modeling" / "reports" / "release-scorecard-latest.json"
    scorecard_path.parent.mkdir(parents=True)
    scorecard_path.write_text(
        json.dumps(
            {
                "recommended_actions": [
                    {"label": "缺失 Make target", "command": "make missing-target"},
                    {
                        "label": "缺失 Python module",
                        "command": (
                            "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
                            "uv run --project apps/api python -m evaluation.missing.module"
                        ),
                    },
                    {
                        "label": "缺失 Python script",
                        "command": "uv run --project apps/api python tools/dev/missing_script.py",
                    },
                    {
                        "label": "缺失 API route",
                        "command": "GET /api/runtime-feedback/export/runtime_feedback_gap_report",
                    },
                    {
                        "label": "缺失 EDIT target",
                        "command": "EDIT configs/evaluation/missing.json",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_release_recommended_action_command_hygiene(
        release_scorecard_path=scorecard_path,
        makefile_path=makefile_path,
        openapi_path=openapi_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["recommended_action_command_issue_count"] == 5
    assert [issue["label"] for issue in result["recommended_action_command_issues"]] == [
        "缺失 Make target",
        "缺失 Python module",
        "缺失 Python script",
        "缺失 API route",
        "缺失 EDIT target",
    ]
    assert {issue["reason"] for issue in result["recommended_action_command_issues"]} == {
        "missing_make_target",
        "missing_python_module",
        "missing_python_script",
        "missing_openapi_route",
        "missing_edit_target",
    }


def test_openapi_response_content_hygiene_rejects_200_responses_without_content(
    tmp_path: Path,
) -> None:
    openapi_path = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True)
    openapi_path.write_text(
        json.dumps(
            {
                "paths": {
                    "/api/example/export": {
                        "get": {
                            "operationId": "download_example_export",
                            "responses": {
                                "200": {"description": "Successful Response"},
                            },
                        }
                    },
                    "/api/example/accepted": {
                        "post": {
                            "operationId": "create_example",
                            "responses": {
                                "200": {
                                    "content": {
                                        "application/json": {
                                            "schema": {"type": "object"}
                                        }
                                    }
                                }
                            },
                        }
                    },
                    "/api/example/no-content": {
                        "delete": {
                            "operationId": "delete_example",
                            "responses": {
                                "204": {"description": "No Content"},
                            },
                        }
                    },
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_openapi_response_content_hygiene(
        openapi_path=openapi_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["missing_openapi_response_content_count"] == 1
    assert result["missing_openapi_response_content"] == [
        {
            "path": "/api/example/export",
            "method": "get",
            "operation_id": "download_example_export",
            "status_code": "200",
        }
    ]
    assert "OpenAPI 200 responses without content schemas" in result["stderr"]


def test_openapi_response_content_hygiene_accepts_complete_contract(
    tmp_path: Path,
) -> None:
    openapi_path = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True)
    openapi_path.write_text(
        json.dumps(
            {
                "paths": {
                    "/api/example/export": {
                        "get": {
                            "operationId": "download_example_export",
                            "responses": {
                                "200": {
                                    "content": {
                                        "text/markdown": {"schema": {"type": "string"}}
                                    }
                                }
                            },
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_openapi_response_content_hygiene(
        openapi_path=openapi_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["missing_openapi_response_content_count"] == 0
    assert result["missing_openapi_response_content"] == []


def test_openapi_response_content_hygiene_rejects_media_type_without_schema(
    tmp_path: Path,
) -> None:
    openapi_path = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_path.parent.mkdir(parents=True)
    openapi_path.write_text(
        json.dumps(
            {
                "paths": {
                    "/api/example/report": {
                        "get": {
                            "operationId": "download_example_report",
                            "responses": {
                                "200": {
                                    "content": {
                                        "application/json": {
                                            "example": {"status": "ok"}
                                        }
                                    }
                                }
                            },
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_openapi_response_content_hygiene(
        openapi_path=openapi_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["missing_openapi_response_content_count"] == 1
    assert result["missing_openapi_response_content"] == [
        {
            "path": "/api/example/report",
            "method": "get",
            "operation_id": "download_example_report",
            "status_code": "200",
            "media_type": "application/json",
        }
    ]


def test_makefile_exposes_training_ops_asset_refresh_action() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")

    assert "\nrefresh-training-ops-assets:" in makefile
    assert "evaluation.workflows.refresh_training_ops_assets" in makefile
    assert "--output modeling/reports/training-ops-refresh-latest.json" in makefile


def test_makefile_api_compile_uses_no_artifact_syntax_check() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")
    api_compile_block = makefile.split("api-compile:", 1)[1].split("\n\n", 1)[0]

    assert (
        "tools/ci/check_python_syntax.py "
        "apps/api/app apps/api/scripts apps/api/tests evaluation modeling tools"
        in api_compile_block
    )
    assert "tools/ci/check_python_syntax.py apps/api/app evaluation tools/data" not in (
        api_compile_block
    )
    assert "compileall" not in api_compile_block


def test_batch0_verify_runs_api_compile_before_api_tests() -> None:
    makefile = (full_verify.ROOT_DIR / "Makefile").read_text(encoding="utf-8")
    batch0_line = next(
        line for line in makefile.splitlines() if line.startswith("batch0-verify:")
    )
    targets = batch0_line.split(":", 1)[1].split()

    assert "api-compile" in targets
    assert targets.index("api-compile") < targets.index("api-test")


def test_delivery_ready_refresh_uses_api_uv_project_for_default_python() -> None:
    script = (
        full_verify.ROOT_DIR / "tools" / "dev" / "run_delivery_ready_refresh.ps1"
    ).read_text(encoding="utf-8")

    assert '$apiUvPythonCommand = @("uv", "run", "--project", "apps/api", "python")' in script
    assert '} else { $apiUvPythonCommand }' in script
    assert '$fullVerifyArgs = @("tools/dev/full_verify.py")' in script
    assert 'evaluation.feedback.refresh_runtime_feedback_assets' in script


def test_full_verify_bootstrap_marks_report_incomplete_before_steps(
    tmp_path: Path,
    monkeypatch,
) -> None:
    output_path = tmp_path / "evaluation" / "reports" / "full-verify-latest.json"
    output_path.parent.mkdir(parents=True)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(
        full_verify,
        "build_planned_steps",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("interrupted")),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    with pytest.raises(RuntimeError, match="interrupted"):
        full_verify.main()

    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["status"] == "running"
    assert report["incomplete"] is True
    assert report["failed_steps"] == []
    assert "running" in output_path.with_suffix(".md").read_text(encoding="utf-8")


def test_report_artifact_hygiene_rejects_partial_report_snapshots(tmp_path: Path) -> None:
    evaluation_reports = tmp_path / "evaluation" / "reports"
    modeling_reports = tmp_path / "modeling" / "reports"
    evaluation_reports.mkdir(parents=True)
    modeling_reports.mkdir(parents=True)
    (evaluation_reports / "suite-latest.partial.json").write_text("{}", encoding="utf-8")
    (modeling_reports / "release-scorecard-latest.json").write_text("{}", encoding="utf-8")

    result = full_verify.validate_report_artifact_hygiene(
        report_dirs=[evaluation_reports, modeling_reports],
        root_dir=tmp_path,
    )

    assert result["name"] == "report_artifact_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_artifact_count"] == 1
    assert result["forbidden_artifacts"] == ["evaluation/reports/suite-latest.partial.json"]


def test_report_artifact_hygiene_rejects_tmp_and_bak_artifacts(tmp_path: Path) -> None:
    evaluation_reports = tmp_path / "evaluation" / "reports"
    modeling_reports = tmp_path / "modeling" / "reports"
    evaluation_reports.mkdir(parents=True)
    modeling_reports.mkdir(parents=True)
    (evaluation_reports / "suite-latest.tmp").write_text("{}", encoding="utf-8")
    (modeling_reports / "release-scorecard-latest.bak").write_text(
        "{}",
        encoding="utf-8",
    )

    result = full_verify.validate_report_artifact_hygiene(
        report_dirs=[evaluation_reports, modeling_reports],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_artifact_count"] == 2
    assert result["forbidden_artifacts"] == [
        "evaluation/reports/suite-latest.tmp",
        "modeling/reports/release-scorecard-latest.bak",
    ]
    assert "*.tmp" in result["stderr"]
    assert "*.bak" in result["stderr"]


def test_report_artifact_hygiene_rejects_forbidden_archive_members(
    tmp_path: Path,
) -> None:
    modeling_reports = tmp_path / "modeling" / "reports"
    modeling_reports.mkdir(parents=True)
    archive_path = modeling_reports / "delivery-center-archive-latest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("README.tmp", "temporary readme")
        archive.writestr("reports/release-scorecard-latest.partial.json", "{}")
        archive.writestr("notes.bak", "stale notes")
        archive.writestr("manifest.json", "{}")

    result = full_verify.validate_report_artifact_hygiene(
        report_dirs=[modeling_reports],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_artifact_count"] == 3
    assert result["forbidden_artifacts"] == [
        "modeling/reports/delivery-center-archive-latest.zip!/README.tmp",
        "modeling/reports/delivery-center-archive-latest.zip!/notes.bak",
        (
            "modeling/reports/delivery-center-archive-latest.zip!/"
            "reports/release-scorecard-latest.partial.json"
        ),
    ]


def test_report_artifact_hygiene_allows_clean_report_directories(tmp_path: Path) -> None:
    evaluation_reports = tmp_path / "evaluation" / "reports"
    modeling_reports = tmp_path / "modeling" / "reports"
    evaluation_reports.mkdir(parents=True)
    modeling_reports.mkdir(parents=True)
    (evaluation_reports / "suite-latest.json").write_text("{}", encoding="utf-8")
    (modeling_reports / "release-scorecard-latest.json").write_text("{}", encoding="utf-8")

    result = full_verify.validate_report_artifact_hygiene(
        report_dirs=[evaluation_reports, modeling_reports],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["forbidden_artifact_count"] == 0
    assert result["forbidden_artifacts"] == []


def test_python_bytecode_artifact_hygiene_rejects_governance_bytecode(
    tmp_path: Path,
) -> None:
    api_cache = tmp_path / "apps" / "api" / "app" / "__pycache__"
    api_test_cache = tmp_path / "apps" / "api" / "tests" / "__pycache__"
    modeling_cache = tmp_path / "modeling" / "training" / "__pycache__"
    tools_root_cache = tmp_path / "tools" / "__pycache__"
    tools_cache = tmp_path / "tools" / "dev" / "__pycache__"
    api_cache.mkdir(parents=True)
    api_test_cache.mkdir(parents=True)
    modeling_cache.mkdir(parents=True)
    tools_root_cache.mkdir(parents=True)
    tools_cache.mkdir(parents=True)
    (api_cache / "main.cpython-312.pyc").write_bytes(b"pyc")
    (api_test_cache / "test_query_api.cpython-312.pyc").write_bytes(b"pyc")
    (modeling_cache / "package_runtime_feedback_training_pack.cpython-312.pyc").write_bytes(
        b"pyc"
    )
    (tools_root_cache / "__init__.cpython-312.pyc").write_bytes(b"pyc")
    (tools_cache / "full_verify.cpython-312.pyc").write_bytes(b"pyc")

    result = full_verify.validate_python_bytecode_artifact_hygiene(root_dir=tmp_path)

    assert result["name"] == "python_bytecode_artifact_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_bytecode_artifact_count"] == 10
    assert result["forbidden_bytecode_artifacts"] == [
        "apps/api/app/__pycache__",
        "apps/api/app/__pycache__/main.cpython-312.pyc",
        "apps/api/tests/__pycache__",
        "apps/api/tests/__pycache__/test_query_api.cpython-312.pyc",
        "modeling/training/__pycache__",
        (
            "modeling/training/__pycache__/"
            "package_runtime_feedback_training_pack.cpython-312.pyc"
        ),
        "tools/__pycache__",
        "tools/__pycache__/__init__.cpython-312.pyc",
        "tools/dev/__pycache__",
        "tools/dev/__pycache__/full_verify.cpython-312.pyc",
    ]
    assert "__pycache__" in result["stderr"]


def test_python_bytecode_artifact_hygiene_allows_dependency_caches(
    tmp_path: Path,
) -> None:
    dependency_cache = tmp_path / "apps" / "api" / ".venv" / "lib" / "__pycache__"
    dependency_cache.mkdir(parents=True)
    (dependency_cache / "typing_extensions.cpython-312.pyc").write_bytes(b"pyc")

    result = full_verify.validate_python_bytecode_artifact_hygiene(root_dir=tmp_path)

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["forbidden_bytecode_artifact_count"] == 0
    assert result["forbidden_bytecode_artifacts"] == []


def test_artifact_location_hygiene_rejects_nested_api_modeling_reports(
    tmp_path: Path,
) -> None:
    nested_reports = tmp_path / "apps" / "api" / "modeling" / "reports"
    nested_reports.mkdir(parents=True)
    (nested_reports / "release-scorecard-latest.json").write_text(
        "{}",
        encoding="utf-8",
    )

    result = full_verify.validate_artifact_location_hygiene(root_dir=tmp_path)

    assert result["name"] == "artifact_location_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["unexpected_artifact_location_count"] == 1
    assert result["unexpected_artifact_locations"] == ["apps/api/modeling"]


def test_artifact_location_hygiene_allows_root_modeling_reports(
    tmp_path: Path,
) -> None:
    root_reports = tmp_path / "modeling" / "reports"
    root_reports.mkdir(parents=True)
    (root_reports / "release-scorecard-latest.json").write_text(
        "{}",
        encoding="utf-8",
    )

    result = full_verify.validate_artifact_location_hygiene(root_dir=tmp_path)

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["unexpected_artifact_location_count"] == 0
    assert result["unexpected_artifact_locations"] == []


def test_governance_secret_hygiene_reports_locations_without_raw_values(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    raw_secret = "sk-testrawsecret123456"
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"provider_token": raw_secret}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["name"] == "governance_secret_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_secret_hit_count"] == 1
    assert result["raw_secret_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.json",
            "line": 1,
            "pattern": "openai_style_secret",
        }
    ]
    assert raw_secret not in json.dumps(result, ensure_ascii=False)


def test_governance_secret_hygiene_rejects_database_url_passwords(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    raw_database_url = (
        "postgresql+psycopg://insightsql:raw-password@127.0.0.1:5432/insightsql"
    )
    (reports_dir / "training-ops-refresh-latest.json").write_text(
        json.dumps({"system_database_url": raw_database_url}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_secret_hit_count"] == 1
    assert result["raw_secret_hits"] == [
        {
            "path": "modeling/reports/training-ops-refresh-latest.json",
            "line": 1,
            "pattern": "database_url_password",
        }
    ]
    assert "raw-password" not in json.dumps(result, ensure_ascii=False)


def test_governance_secret_hygiene_allows_redacted_database_urls(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "training-ops-refresh-latest.json").write_text(
        json.dumps(
            {
                "system_database_url_redacted": (
                    "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                )
            }
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["raw_secret_hit_count"] == 0
    assert result["raw_secret_hits"] == []


def test_governance_secret_hygiene_allows_redacted_placeholders(tmp_path: Path) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"api_key": "redacted", "secret": "placeholder"}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["raw_secret_hit_count"] == 0
    assert result["raw_secret_hits"] == []


def test_governance_secret_hygiene_scans_archive_readme(tmp_path: Path) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    archive_path = reports_dir / "delivery-center-archive-latest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "README.md",
            "交付中心归档\nprovider_token: sk-archiveleaksecret123456\n",
        )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_secret_hit_count"] == 1
    assert result["raw_secret_hits"] == [
        {
            "path": "modeling/reports/delivery-center-archive-latest.zip!/README.md",
            "line": 2,
            "pattern": "openai_style_secret",
        }
    ]
    assert "sk-archiveleaksecret123456" not in json.dumps(result, ensure_ascii=False)


def test_governance_secret_scan_paths_include_contract_api_and_frontend_types() -> None:
    scan_paths = {
        path.relative_to(full_verify.ROOT_DIR).as_posix()
        for path in full_verify.GOVERNANCE_SECRET_SCAN_DIRECTORIES
    }

    assert "packages/contracts" in scan_paths
    assert "apps/api/API.md" in scan_paths
    assert "apps/web/src/types/api.gen.ts" in scan_paths
    assert ".ts" in full_verify.GOVERNANCE_SECRET_TEXT_SUFFIXES


def test_governance_secret_hygiene_scans_single_file_paths(tmp_path: Path) -> None:
    api_standard = tmp_path / "apps" / "api" / "API.md"
    api_standard.parent.mkdir(parents=True)
    raw_secret = "sk-contractsecret123456"
    api_standard.write_text(
        f"# API\n\nprovider_token: {raw_secret}\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[api_standard],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_secret_hit_count"] == 1
    assert result["raw_secret_hits"] == [
        {
            "path": "apps/api/API.md",
            "line": 3,
            "pattern": "openai_style_secret",
        }
    ]
    assert raw_secret not in json.dumps(result, ensure_ascii=False)


def test_governance_secret_hygiene_scans_frontend_generated_types(
    tmp_path: Path,
) -> None:
    generated_types = tmp_path / "apps" / "web" / "src" / "types" / "api.gen.ts"
    generated_types.parent.mkdir(parents=True)
    raw_secret = "sk-frontcontract123456"
    generated_types.write_text(
        "\n".join(
            [
                "/* generated from OpenAPI */",
                "export type Leaky = {",
                f'  provider_token: "{raw_secret}";',
                "};",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_secret_hygiene(
        scan_dirs=[generated_types],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["raw_secret_hit_count"] == 1
    assert result["raw_secret_hits"] == [
        {
            "path": "apps/web/src/types/api.gen.ts",
            "line": 3,
            "pattern": "openai_style_secret",
        }
    ]
    assert raw_secret not in json.dumps(result, ensure_ascii=False)


def test_governance_artifact_reference_hygiene_rejects_test_artifact_paths(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    forbidden_reference = "runtime/test-artifacts/api/system-test.db"
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"command": f"--system-database-url sqlite:///{forbidden_reference}"}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["name"] == "governance_artifact_reference_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_reference_hit_count"] == 1
    assert result["forbidden_reference_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.json",
            "line": 1,
            "pattern": "runtime_test_artifacts",
        }
    ]
    assert forbidden_reference not in json.dumps(result, ensure_ascii=False)


def test_governance_artifact_reference_hygiene_rejects_local_workspace_paths(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    local_report = tmp_path / "modeling" / "reports" / "release-scorecard-latest.json"
    local_python = tmp_path / "apps" / "api" / ".venv" / "bin" / "python3"
    local_report.write_text(
        json.dumps(
            {
                "output_path": str(local_report),
                "resolved_command": [str(local_python)],
            }
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_reference_hit_count"] == 1
    assert result["forbidden_reference_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.json",
            "line": 1,
            "pattern": "local_workspace_absolute_path",
        }
    ]
    assert tmp_path.as_posix() not in serialized_result
    assert ".venv" not in serialized_result


def test_normalize_governance_local_artifact_references_rewrites_text_reports(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    local_report = tmp_path / "modeling" / "reports" / "release-scorecard-latest.json"
    local_python = tmp_path / "apps" / "api" / ".venv" / "bin" / "python3"
    local_report.write_text(
        json.dumps(
            {
                "cwd": str(tmp_path),
                "output_path": str(local_report),
                "resolved_command": [str(local_python)],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = full_verify.normalize_governance_local_artifact_references(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    normalized_payload = json.loads(local_report.read_text(encoding="utf-8"))
    assert result == {
        "normalized_local_reference_file_count": 1,
        "normalized_local_reference_files": [
            "modeling/reports/release-scorecard-latest.json"
        ],
    }
    assert normalized_payload == {
        "cwd": ".",
        "output_path": "modeling/reports/release-scorecard-latest.json",
        "resolved_command": ["python"],
    }
    assert full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )["ok"] is True


def test_governance_artifact_reference_hygiene_scans_single_file_paths(
    tmp_path: Path,
) -> None:
    openapi_contract = tmp_path / "packages" / "contracts" / "openapi" / "openapi.json"
    openapi_contract.parent.mkdir(parents=True)
    openapi_contract.write_text(
        json.dumps({"output": str(tmp_path / "packages" / "contracts" / "openapi")}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[openapi_contract],
        root_dir=tmp_path,
    )
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_reference_hit_count"] == 1
    assert result["forbidden_reference_hits"] == [
        {
            "path": "packages/contracts/openapi/openapi.json",
            "line": 1,
            "pattern": "local_workspace_absolute_path",
        }
    ]
    assert tmp_path.as_posix() not in serialized_result


def test_governance_artifact_reference_hygiene_scans_frontend_generated_types(
    tmp_path: Path,
) -> None:
    generated_types = tmp_path / "apps" / "web" / "src" / "types" / "api.gen.ts"
    generated_types.parent.mkdir(parents=True)
    generated_types.write_text(
        f'export const output = "{tmp_path / "packages" / "contracts" / "openapi"}";\n',
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[generated_types],
        root_dir=tmp_path,
    )
    serialized_result = json.dumps(result, ensure_ascii=False)

    assert result["ok"] is False
    assert result["forbidden_reference_hit_count"] == 1
    assert result["forbidden_reference_hits"] == [
        {
            "path": "apps/web/src/types/api.gen.ts",
            "line": 1,
            "pattern": "local_workspace_absolute_path",
        }
    ]
    assert tmp_path.as_posix() not in serialized_result


def test_governance_artifact_reference_hygiene_allows_release_paths(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"command": "python tools/dev/full_verify.py"}),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["forbidden_reference_hit_count"] == 0
    assert result["forbidden_reference_hits"] == []


def test_governance_artifact_reference_hygiene_scans_archive_manifest(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    archive_path = reports_dir / "delivery-center-archive-latest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "system_database_url": (
                        "sqlite:///runtime/test-artifacts/api/system-test.db"
                    )
                }
            ),
        )

    result = full_verify.validate_governance_artifact_reference_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["forbidden_reference_hit_count"] == 1
    assert result["forbidden_reference_hits"] == [
        {
            "path": "modeling/reports/delivery-center-archive-latest.zip!/manifest.json",
            "line": 1,
            "pattern": "runtime_test_artifacts",
        }
    ]


def test_governance_human_report_key_hygiene_rejects_labeled_raw_keys(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "warnings: dataset_without_chart",
                "action: mark_for_revision",
                "evidence: semantic_context",
                "stage: sql_execution",
                "runtime backend: local_api",
                "provider: heuristic_fast_path",
                "feedback type: visualization_preference",
                "threshold: local_llm_route_score_max",
                "threshold: hybrid_strong_model_threshold",
                "threshold: local_hybrid_strong_model_threshold",
                "case: understanding_low_complexity",
                "case: insight_retry",
                "insight evidence: supported_row_reason",
                "insight evidence: unsupported_row_reason",
                "insight evidence: contextual_suggestion",
                "insight evidence: report_reference_suggestion",
                "mismatch: supported_item_count",
                "mismatch: contextual_support_item_count",
                "mismatch: downgraded_item_count",
                "mismatch: dropped_reference_count",
                "training classification: smoke_or_artifact_check",
                "training classification: real_training_experiment",
                "source count: runtime_feedback",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["name"] == "governance_human_report_key_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_key_hit_count"] == 23
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "result_quality_warning",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "result_quality_review_action",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 3,
            "pattern": "trusted_observability_evidence",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 4,
            "pattern": "failure_attribution_stage",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 5,
            "pattern": "runtime_feedback_provider",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 6,
            "pattern": "runtime_feedback_provider",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 7,
            "pattern": "runtime_feedback_type",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 8,
            "pattern": "model_route_threshold",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 9,
            "pattern": "model_route_threshold",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 10,
            "pattern": "model_route_threshold",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 11,
            "pattern": "model_route_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 12,
            "pattern": "model_route_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 13,
            "pattern": "insight_evidence_calibration_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 14,
            "pattern": "insight_evidence_calibration_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 15,
            "pattern": "insight_evidence_calibration_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 16,
            "pattern": "insight_evidence_calibration_case",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 17,
            "pattern": "insight_evidence_validation_field",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 18,
            "pattern": "insight_evidence_validation_field",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 19,
            "pattern": "insight_evidence_validation_field",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 20,
            "pattern": "insight_evidence_validation_field",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 21,
            "pattern": "training_experiment_classification",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 22,
            "pattern": "training_experiment_classification",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 23,
            "pattern": "training_data_source",
        },
    ]


def test_governance_human_report_key_hygiene_allows_machine_contract_files(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "warnings: 数据集未覆盖",
        encoding="utf-8",
    )
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"warning_code_distribution": {"dataset_without_chart": 1}}),
        encoding="utf-8",
    )
    (reports_dir / "runtime-feedback-gap-report-latest.result-quality.csv").write_text(
        "warning_codes\ndataset_without_chart\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["raw_key_hit_count"] == 0
    assert result["raw_key_hits"] == []


def test_governance_human_report_key_hygiene_rejects_model_backed_question_source_keys(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "合并来源 `approved_holdout_dataset`",
                "合并来源 `candidate_pool`",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["raw_key_hit_count"] == 2
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "model_backed_question_source",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "model_backed_question_source",
        },
    ]


def test_governance_human_report_key_hygiene_rejects_raw_evaluation_layer_keys(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "| `synthetic_suite` | `internal_regression` |",
                "| `demo_enterprise_suite` | `enterprise_demo_regression` |",
                "| `real_holdout_eval` | `external_holdout` |",
                "| `demo_holdout_eval` | `demo_holdout` |",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["raw_key_hit_count"] == 4
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "evaluation_layer",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "evaluation_layer",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 3,
            "pattern": "evaluation_layer",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 4,
            "pattern": "evaluation_layer",
        },
    ]


def test_governance_human_report_key_hygiene_rejects_raw_holdout_review_status(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "real-holdout-review-sync-latest.md").write_text(
        "\n".join(
            [
                "- `real_holdout_001`: 问题 / status `approved`",
                "- `real_holdout_001`: 问题 / approved `True`",
                "- `real_holdout_005`: 问题 / status `rejected`",
                "- `real_holdout_005`: 问题 / approved `False`",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_key_hit_count"] == 4
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/real-holdout-review-sync-latest.md",
            "line": 1,
            "pattern": "holdout_review_status",
        },
        {
            "path": "modeling/reports/real-holdout-review-sync-latest.md",
            "line": 2,
            "pattern": "holdout_review_approval_flag",
        },
        {
            "path": "modeling/reports/real-holdout-review-sync-latest.md",
            "line": 3,
            "pattern": "holdout_review_status",
        },
        {
            "path": "modeling/reports/real-holdout-review-sync-latest.md",
            "line": 4,
            "pattern": "holdout_review_approval_flag",
        },
    ]


def test_governance_human_report_key_hygiene_rejects_raw_governance_stage_and_status(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "delivery-center-handoff-latest.md").write_text(
        "\n".join(
            [
                "- 当前阶段：release_quality_review_required",
                "- 发布门禁运行反馈结果质量状态: review",
                "- 训练包可信准入：review (2 条)",
                "- 主系统链：attention",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_key_hit_count"] == 4
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/delivery-center-handoff-latest.md",
            "line": 1,
            "pattern": "governance_stage",
        },
        {
            "path": "modeling/reports/delivery-center-handoff-latest.md",
            "line": 2,
            "pattern": "governance_status",
        },
        {
            "path": "modeling/reports/delivery-center-handoff-latest.md",
            "line": 3,
            "pattern": "governance_status",
        },
        {
            "path": "modeling/reports/delivery-center-handoff-latest.md",
            "line": 4,
            "pattern": "governance_status",
        },
    ]


def test_governance_human_report_key_hygiene_scans_archive_readme(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    archive_path = reports_dir / "delivery-center-archive-latest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "README.md",
            "交付中心归档\n反馈质量门禁：review\n训练包可信准入：review (2 条)\n",
        )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_key_hit_count"] == 2
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/delivery-center-archive-latest.zip!/README.md",
            "line": 2,
            "pattern": "governance_status",
        },
        {
            "path": "modeling/reports/delivery-center-archive-latest.zip!/README.md",
            "line": 3,
            "pattern": "governance_status",
        },
    ]


def test_governance_human_report_key_hygiene_rejects_python_boolean_literals(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "- Full verify OK: `True`",
                "- Runtime feedback provider mix ready: `False`",
            ]
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_human_report_key_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["raw_key_hit_count"] == 2
    assert result["raw_key_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "python_boolean_literal",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "python_boolean_literal",
        },
    ]


def test_governance_artifact_noise_hygiene_rejects_human_noise_phrases(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "- 阈值: `>=0.95 for runtime feedback records`",
                "- 说明: 先通过真实 query-session route 验证模型驱动 provider 可达。",
            ]
        ),
        encoding="utf-8",
    )
    (reports_dir / "runtime-feedback-export-refresh-latest.json").write_text(
        json.dumps(
            {
                "db_refresh_message": (
                    "System database unavailable; refreshed governance reports from existing runtime feedback artifacts."
                ),
                "observability": {
                    "safety_block_explanation_coverage": {
                        "threshold": ">=0.95 for blocked safety decisions"
                    },
                    "repair_attempt_contract_coverage": {
                        "threshold": ">=0.95 for repair attempts"
                    },
                    "repair_taxonomy_coverage": {
                        "threshold": "1.0 for repaired cases"
                    },
                },
                "recommended_actions": [
                    {
                        "label": "采集模型驱动查询会话并刷新导出",
                        "command": (
                            "python tools/dev/run_runtime_feedback_smoke.py "
                            "--require-model-backed --session-only"
                        ),
                        "reason": "该 session-only smoke 不写入运行反馈标签。",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    archive_path = reports_dir / "delivery-center-archive-latest.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "README.md",
            "交付归档\n仅把 trace provider=local 的查询会话导出。\n",
        )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["name"] == "governance_artifact_noise_hygiene"
    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["noise_hit_count"] == 8
    assert result["noise_hits"] == [
        {
            "path": "modeling/reports/delivery-center-archive-latest.zip!/README.md",
            "line": 2,
            "pattern": "trace_provider_local_phrase",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "runtime_feedback_records_threshold",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "query_session_route_phrase",
        },
        {
            "path": "modeling/reports/runtime-feedback-export-refresh-latest.json",
            "line": 0,
            "json_path": "db_refresh_message",
            "pattern": "english_db_refresh_fallback",
        },
        {
            "path": "modeling/reports/runtime-feedback-export-refresh-latest.json",
            "line": 0,
            "json_path": "observability.repair_attempt_contract_coverage.threshold",
            "pattern": "english_observability_threshold_scope",
        },
        {
            "path": "modeling/reports/runtime-feedback-export-refresh-latest.json",
            "line": 0,
            "json_path": "observability.repair_taxonomy_coverage.threshold",
            "pattern": "english_observability_threshold_scope",
        },
        {
            "path": "modeling/reports/runtime-feedback-export-refresh-latest.json",
            "line": 0,
            "json_path": "observability.safety_block_explanation_coverage.threshold",
            "pattern": "english_observability_threshold_scope",
        },
        {
            "path": "modeling/reports/runtime-feedback-export-refresh-latest.json",
            "line": 0,
            "json_path": "recommended_actions[0].reason",
            "pattern": "session_only_smoke_phrase",
        },
    ]
    serialized_result = json.dumps(result, ensure_ascii=False)
    assert "--session-only" not in serialized_result
    assert "--require-model-backed" not in serialized_result


def test_governance_artifact_noise_hygiene_rejects_english_evaluation_layer_phrases(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "\n".join(
            [
                "比 synthetic 更接近企业 schema，但样本量仍小。",
                "demo holdout 用于补足 synthetic 和 demo regression 之间的口径差。",
                "补齐真实 holdout 的独立性能证据，避免只依赖 synthetic。",
            ]
        ),
        encoding="utf-8",
    )
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps(
            {
                "recommended_actions": [
                    {
                        "label": "补齐真实留出集性能评测",
                        "command": "make evaluate-real-holdout",
                        "reason": "避免只依赖 synthetic 或 demo regression。",
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["noise_hit_count"] == 4
    assert result["noise_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.json",
            "line": 0,
            "json_path": "recommended_actions[0].reason",
            "pattern": "english_evaluation_layer_reference",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "english_evaluation_layer_reference",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 2,
            "pattern": "english_evaluation_layer_reference",
        },
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 3,
            "pattern": "english_evaluation_layer_reference",
        },
    ]


def test_governance_artifact_noise_hygiene_rejects_unknown_training_preflight_label(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "full-verify-latest.md").write_text(
        "- 训练环境预检: `是` (`unknown`)\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["noise_hit_count"] == 1
    assert result["noise_hits"] == [
        {
            "path": "evaluation/reports/full-verify-latest.md",
            "line": 1,
            "pattern": "unknown_training_preflight_executable",
        }
    ]


def test_governance_artifact_noise_hygiene_rejects_unknown_training_readiness_bundle_fields(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "training-readiness-bundle-latest.md").write_text(
        "\n".join(
            [
                "- 包类型: `unknown`",
                "- 变体: `unknown`",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["noise_hit_count"] == 2
    assert result["noise_hits"] == [
        {
            "path": "modeling/reports/training-readiness-bundle-latest.md",
            "line": 1,
            "pattern": "unknown_training_readiness_bundle_field",
        },
        {
            "path": "modeling/reports/training-readiness-bundle-latest.md",
            "line": 2,
            "pattern": "unknown_training_readiness_bundle_field",
        },
    ]


def test_governance_artifact_noise_hygiene_rejects_noisy_step_output_fields(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "full-verify-latest.json").write_text(
        json.dumps(
            {
                "steps": [
                    {
                        "name": "runtime_feedback_export_refresh",
                        "stdout": (
                            "System database unavailable; refreshed governance "
                            "reports from existing runtime feedback artifacts."
                        ),
                        "stderr": "请先用 query-session route 验证模型驱动链路。",
                    },
                        {
                            "name": "final_training_ops_refresh",
                            "stdout": json.dumps(
                                {
                                    "release_scorecard_runtime_feedback_trusted_observability_threshold": (
                                        ">=0.95 for 运行反馈 records"
                                    )
                                },
                                ensure_ascii=False,
                            ),
                            "stderr": "",
                        },
                        {
                            "name": "runtime_feedback_export_refresh",
                            "stdout": json.dumps(
                                {
                                    "release_scorecard_runtime_feedback_collection_gap_message": (
                                        "运行反馈采集规模、偏好反馈 与 修订反馈 缺口均已清除。"
                                    ),
                                },
                                ensure_ascii=False,
                        ),
                        "stderr": "",
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["noise_hit_count"] == 4
    assert result["noise_hits"] == [
        {
            "path": "evaluation/reports/full-verify-latest.json",
            "line": 0,
            "json_path": "steps[0].stderr",
            "pattern": "query_session_route_phrase",
        },
        {
            "path": "evaluation/reports/full-verify-latest.json",
            "line": 0,
            "json_path": "steps[0].stdout",
            "pattern": "english_db_refresh_fallback",
        },
        {
            "path": "evaluation/reports/full-verify-latest.json",
            "line": 0,
            "json_path": "steps[1].stdout",
            "pattern": "runtime_feedback_records_threshold",
        },
        {
            "path": "evaluation/reports/full-verify-latest.json",
            "line": 0,
            "json_path": "steps[2].stdout",
            "pattern": "collection_gap_spacing_phrase",
        },
    ]


def test_governance_artifact_noise_hygiene_rejects_concrete_model_route_details(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "model-route-calibration-latest.json").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "decision": {
                            "provider": "api",
                            "model": "provider/model-secret",
                            "input_cost_per_million_tokens": 0.5,
                            "output_cost_per_million_tokens": 1.5,
                        }
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (reports_dir / "model-route-calibration-latest.md").write_text(
        "- 高复杂度洞察生成: -> 统一远程 API/provider/model-secret / 回退: 否\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert {
        item["pattern"] for item in result["noise_hits"]
    } == {
        "concrete_model_route_model_id",
        "model_route_cost_field",
    }
    assert result["noise_hit_count"] == 4


def test_governance_artifact_noise_hygiene_allows_commands_and_clean_reports(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "- 阈值: `运行反馈样本可信观测覆盖率 >= 0.95`\n",
        encoding="utf-8",
    )
    (reports_dir / "runtime-feedback-export-refresh-latest.json").write_text(
        json.dumps(
            {
                "db_refresh_message": "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
                "recommended_actions": [
                    {
                        "label": "采集模型驱动查询会话并刷新导出",
                        "command": (
                            "python tools/dev/run_runtime_feedback_smoke.py "
                            "--require-model-backed --session-only"
                        ),
                        "reason": "该仅采集会话的探测不写入运行反馈标签。",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["noise_hit_count"] == 0
    assert result["noise_hits"] == []


def test_governance_artifact_noise_hygiene_rejects_backend_placeholder_commands(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        (
            "- 修复模型驱动运行预检: "
            "`INSIGHTSQL_LLM_BACKEND=<统一远程 API> "
            "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
            "uv run --project apps/api python "
            "-m evaluation.workflows.refresh_training_ops_assets`\n"
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["noise_hit_count"] == 1
    assert result["noise_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "llm_backend_placeholder_command",
        }
    ]


def test_governance_artifact_noise_hygiene_rejects_raw_local_transport_errors(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.md").write_text(
        "- 模型驱动运行预检未通过：本地模型服务不可达：[Errno 61] Connection refused。\n",
        encoding="utf-8",
    )

    result = full_verify.validate_governance_artifact_noise_hygiene(
        scan_dirs=[reports_dir],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["noise_hits"] == [
        {
            "path": "modeling/reports/release-scorecard-latest.md",
            "line": 1,
            "pattern": "local_transport_error_phrase",
        }
    ]


def test_runtime_feedback_gap_trace_freshness_rejects_stale_provider_coverage(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    exports_dir = tmp_path / "modeling" / "exports"
    sessions_dir = exports_dir / "sessions"
    feedback_dir = exports_dir / "runtime_feedback"
    sessions_dir.mkdir(parents=True)
    feedback_dir.mkdir(parents=True)
    session_nl_ir_path = sessions_dir / "session_nl_ir.jsonl"
    session_nl_ir_path.write_text(
        json.dumps(
            {
                "id": "s1",
                "question": "最近30天各门店销售额走势如何",
                "trace": None,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = feedback_dir / "runtime_feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "session_id": "s1",
                "trace": {
                    "understanding_trace": {
                        "provider": "heuristic",
                        "model": "heuristic-simulator",
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    gap_report_path = reports_dir / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "provider_coverage": {
                    "unknown": {
                        "session_count": 1,
                        "feedback_session_count": 1,
                        "uncovered_session_count": 0,
                        "unique_question_count": 1,
                        "model_backed": False,
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_runtime_feedback_gap_trace_freshness(
        session_nl_ir_path=session_nl_ir_path,
        feedback_path=feedback_path,
        gap_report_path=gap_report_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["expected_provider_session_counts"] == {"heuristic": 1}
    assert result["actual_provider_session_counts"] == {"unknown": 1}
    assert result["provider_count_mismatches"] == [
        {
            "provider": "heuristic",
            "expected_session_count": 1,
            "actual_session_count": 0,
        },
        {
            "provider": "unknown",
            "expected_session_count": 0,
            "actual_session_count": 1,
        },
    ]


def test_runtime_feedback_gap_trace_freshness_accepts_feedback_trace_fallback(
    tmp_path: Path,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    exports_dir = tmp_path / "modeling" / "exports"
    sessions_dir = exports_dir / "sessions"
    feedback_dir = exports_dir / "runtime_feedback"
    sessions_dir.mkdir(parents=True)
    feedback_dir.mkdir(parents=True)
    session_nl_ir_path = sessions_dir / "session_nl_ir.jsonl"
    session_nl_ir_path.write_text(
        json.dumps({"id": "s1", "question": "最近30天营收怎么样", "trace": None}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    feedback_path = feedback_dir / "runtime_feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "session_id": "s1",
                "trace": {"understanding_trace": {"provider": "fallback"}},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    gap_report_path = reports_dir / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "provider_coverage": {
                    "fallback": {
                        "session_count": 1,
                        "feedback_session_count": 1,
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_runtime_feedback_gap_trace_freshness(
        session_nl_ir_path=session_nl_ir_path,
        feedback_path=feedback_path,
        gap_report_path=gap_report_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["returncode"] == 0
    assert result["expected_provider_session_counts"] == {"fallback": 1}
    assert result["actual_provider_session_counts"] == {"fallback": 1}


def test_holdout_gap_blocked_flag_consistency_rejects_flags_that_ignore_blockers(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "modeling" / "reports" / "holdout-gap-report-latest.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "real_target_count": 40,
                    "real_approved_count": 40,
                    "real_source_gap": 40,
                    "real_standalone_ready_source_gap": 40,
                    "real_placeholder_count": 0,
                    "real_pending_resolution_count": 0,
                    "real_approved_duplicate_question_count": 0,
                    "real_context_bound_unique_question_count": 0,
                    "real_invalid_derived_candidate_count": 0,
                    "missing_session_export_dir_count": 0,
                    "real_blocked": False,
                    "demo_target_count": 20,
                    "demo_approved_count": 20,
                    "demo_approved_duplicate_question_count": 19,
                    "demo_blocked": False,
                },
                "blockers": [
                    "当前真实留出集可用源池中仅有 0 条非规则引擎或明确标注真实派生的唯一问题。",
                    "当前 Demo 留出集已批准集存在 19 条重复问题。",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_holdout_gap_blocked_flag_consistency(
        holdout_gap_report_path=report_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["returncode"] == 1
    assert result["blocked_flag_mismatches"] == [
        {
            "flag": "real_blocked",
            "expected": True,
            "actual": False,
            "reason": "真实留出集存在阻断条件但 blocked flag 未置位",
        },
        {
            "flag": "demo_blocked",
            "expected": True,
            "actual": False,
            "reason": "Demo 留出集存在阻断条件但 blocked flag 未置位",
        },
    ]


def test_holdout_gap_blocked_flag_consistency_accepts_aligned_flags(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "modeling" / "reports" / "holdout-gap-report-latest.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "real_target_count": 40,
                    "real_approved_count": 40,
                    "real_source_gap": 0,
                    "real_standalone_ready_source_gap": 0,
                    "real_placeholder_count": 0,
                    "real_pending_resolution_count": 0,
                    "real_approved_duplicate_question_count": 0,
                    "real_context_bound_unique_question_count": 0,
                    "real_invalid_derived_candidate_count": 0,
                    "missing_session_export_dir_count": 0,
                    "real_blocked": False,
                    "demo_target_count": 20,
                    "demo_approved_count": 20,
                    "demo_approved_duplicate_question_count": 0,
                    "demo_blocked": False,
                },
                "blockers": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = full_verify.validate_holdout_gap_blocked_flag_consistency(
        holdout_gap_report_path=report_path,
        root_dir=tmp_path,
    )

    assert result["ok"] is True
    assert result["blocked_flag_mismatches"] == []


def test_full_verify_preserves_runtime_feedback_gap_artifacts_after_backend_tests() -> None:
    preserved_paths = {
        path.relative_to(full_verify.ROOT_DIR).as_posix()
        for path in full_verify.PRESERVED_ARTIFACTS_AFTER_TESTS
    }

    assert {
        "modeling/reports/runtime-feedback-export-refresh-latest.json",
        "modeling/reports/runtime-feedback-gap-report-latest.json",
        "modeling/reports/runtime-feedback-gap-report-latest.md",
        "modeling/reports/runtime-feedback-gap-report-latest.queue.csv",
        "modeling/reports/runtime-feedback-gap-report-latest.result-quality.csv",
        "modeling/reports/runtime-feedback-gap-report-latest.trusted-observability.csv",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_chat_mix.jsonl",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_instruction_mix.jsonl",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_preference_pack.jsonl",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_revision_pack.jsonl",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_supervised_mix.jsonl",
        "modeling/exports/runtime_feedback/training_pack/runtime_feedback_training_pack_manifest.json",
    } <= preserved_paths


def test_full_verify_preserves_runtime_feedback_collection_inputs_after_final_refresh() -> None:
    preserved_paths = {
        path.as_posix() for path in full_verify.PRESERVED_FINAL_REFRESH_INPUTS
    }

    assert preserved_paths == {
        "datasets/labels/runtime_feedback/runtime_feedback_collection_workbook.csv",
        "datasets/labels/runtime_feedback/runtime_feedback_collection_workbook_manifest.json",
    }


def test_full_verify_main_fails_when_partial_report_snapshot_exists(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "suite-latest.partial.json").write_text("{}", encoding="utf-8")
    output_path = tmp_path / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])
    monkeypatch.setattr(
        full_verify,
        "run_command",
        lambda *_args, **_kwargs: {
            "ok": True,
            "stdout": "",
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": [],
            "resolved_command": [],
            "cwd": str(tmp_path),
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["steps"][0]["name"] == "report_artifact_hygiene"
    assert report["steps"][0]["forbidden_artifact_count"] == 1


def test_full_verify_main_fails_when_governance_artifact_leaks_raw_secret(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / "release-scorecard-latest.json").write_text(
        json.dumps({"provider_token": "sk-testrawsecret123456"}),
        encoding="utf-8",
    )
    output_path = tmp_path / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])
    monkeypatch.setattr(
        full_verify,
        "run_command",
        lambda *_args, **_kwargs: {
            "ok": True,
            "stdout": "",
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": [],
            "resolved_command": [],
            "cwd": str(tmp_path),
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["steps"][1]["name"] == "governance_secret_hygiene"
    assert report["steps"][1]["raw_secret_hit_count"] == 1
    assert "sk-testrawsecret123456" not in json.dumps(report, ensure_ascii=False)


def test_full_verify_main_fails_when_release_scorecard_generation_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            return {
                "ok": False,
                "stdout": "",
                "stderr": "release scorecard failed",
                "returncode": 2,
                "duration_seconds": 0.1,
                "command": command,
                "resolved_command": command,
                "cwd": str(tmp_path),
            }
        return {
            "ok": True,
            "stdout": "",
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["release_scorecard"]["ok"] is False
    assert report["release_scorecard"]["stderr"] == "发布评分卡失败"
    assert "Overall status: `failed`" in output_path.with_suffix(".md").read_text(
        encoding="utf-8"
    )


def test_release_scorecard_gate_preserves_runtime_feedback_gap_blocker_details(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    runtime_feedback_gap_blockers = [
        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
        "revision 目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    scorecard_output.write_text(
        json.dumps(
            {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 3,
                    "review_note_count": 4,
                    "runtime_feedback_gap_blocker_count": 3,
                    "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": "",
            "stderr": "",
        },
        scorecard_output,
    )

    assert gate["runtime_feedback_gap_blocker_count"] == 3
    assert gate["runtime_feedback_gap_blockers"] == [
        "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
        "修订反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]


def test_release_scorecard_gate_preserves_recommended_actions_for_handoff(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_output.write_text(
        json.dumps(
            {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 1,
                    "review_note_count": 0,
                },
                "recommended_actions": [
                    {
                        "label": "修复 model-backed runtime 预检",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                            "PYTHONPATH=apps/api:. uv run --project apps/api python "
                            "tools/dev/run_runtime_feedback_smoke.py "
                            "--target-records 10 --require-model-backed"
                        ),
                        "reason": (
                            "先修复 model-backed provider 可达性并刷新 training ops / "
                            "release scorecard；metadata.derived_from_session_id "
                            "必须保持原样。"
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
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": "",
            "stderr": "",
        },
        scorecard_output,
    )

    actions = gate["recommended_actions"]
    assert [item["label"] for item in actions] == [
        "修复模型驱动运行预检",
        "补录真实派生候选问题",
    ]
    assert "--require-model-backed" in actions[0]["command"]
    assert "--require-模型驱动" not in actions[0]["command"]
    action_text = json.dumps(actions, ensure_ascii=False)
    assert "模型驱动供应商" in action_text
    assert "训练运营" in action_text
    assert "发布评分卡" in action_text
    assert "metadata.derived_from_session_id" in action_text
    assert "metadata.derived_from_candidate_id" in action_text
    assert "metadata.derived_from_question" in action_text
    assert "metadata.derived_from_会话_id" not in action_text
    human_action_text = json.dumps(
        [
            {"label": item["label"], "reason": item["reason"]}
            for item in actions
        ],
        ensure_ascii=False,
    )
    assert "model-backed" not in human_action_text
    assert "training ops" not in human_action_text
    assert "release scorecard" not in human_action_text


def test_release_scorecard_gate_preserves_runtime_feedback_export_refresh_failure(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_payload = {
        "summary": {
            "scorecard_status": "attention",
            "blocker_count": 1,
            "review_note_count": 0,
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
        },
        "blockers": [
            "运行反馈导出未从系统库刷新：System database unavailable; "
            "refreshed governance reports from existing runtime feedback artifacts."
        ],
        "operational_gates": {
            "runtime_feedback_export_refresh": {
                "status": "review",
                "db_refresh_ok": False,
                "error_type": "OperationalError",
                "system_database_url": (
                    "postgresql+psycopg://insightsql:secret@127.0.0.1:5432/insightsql"
                ),
                "system_database_url_redacted": (
                    "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                ),
            }
        },
    }
    scorecard_output.write_text(
        json.dumps(scorecard_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": json.dumps(scorecard_payload["summary"], ensure_ascii=False),
            "stderr": "",
        },
        scorecard_output,
    )

    assert gate["runtime_feedback_export_db_refresh_ok"] is False
    assert gate["runtime_feedback_export_db_refresh_error_type"] == "OperationalError"
    assert gate["runtime_feedback_export_db_refresh_message"] == (
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert gate["runtime_feedback_export_system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert gate["runtime_feedback_export_record_count"] == 55
    assert gate["runtime_feedback_export_preference_record_count"] == 55
    assert gate["runtime_feedback_export_revision_record_count"] == 14
    assert "system_database_url" not in gate

    markdown = full_verify.render_markdown(
        {
            "generated_at": "2026-07-05T00:00:00Z",
            "ok": False,
            "status": "failed",
            "incomplete": False,
            "steps": [],
            "release_scorecard": gate,
        }
    )
    assert "运行反馈导出系统库刷新: `否`" in markdown
    assert "运行反馈导出刷新类型: `OperationalError`" in markdown
    assert (
        "运行反馈导出刷新消息: 系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
        in markdown
    )
    assert (
        "运行反馈导出数据源: `postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql`"
        in markdown
    )
    assert "运行反馈导出记录: `55` / `偏好 55` / `修订 14`" in markdown
    serialized = json.dumps(gate, ensure_ascii=False) + markdown
    assert "System database unavailable" not in serialized
    assert "existing runtime feedback artifacts" not in serialized
    assert "insightsql:secret" not in serialized


def test_release_scorecard_gate_preserves_model_backed_feedback_collection_plan(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_output.write_text(
        json.dumps(
            {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 1,
                    "review_note_count": 1,
                    "runtime_feedback_record_count": 55,
                    "runtime_feedback_provider_mix_ready": False,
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
                    "runtime_feedback_collection_plan_remaining_record_count": 0,
                    "runtime_feedback_collection_plan_remaining_preference_count": 0,
                    "runtime_feedback_collection_plan_remaining_revision_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": "",
            "stderr": "",
        },
        scorecard_output,
    )

    assert gate["runtime_feedback_record_count"] == 55
    assert gate["runtime_feedback_provider_mix_ready"] is False
    assert gate["runtime_feedback_model_backed_record_count"] == 0
    assert gate["runtime_feedback_target_model_backed_record_count"] == 10
    assert gate["runtime_feedback_remaining_model_backed_record_count"] == 10
    assert gate["runtime_feedback_collection_plan_requires_new_sessions"] is True
    assert gate["runtime_feedback_collection_plan_minimum_new_session_count"] == 10
    assert gate["runtime_feedback_collection_plan_queued_session_candidate_count"] == 2
    assert (
        gate[
            "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ]
        == 0
    )
    assert (
        gate[
            "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        ]
        == 2
    )
    assert gate["runtime_feedback_collection_plan_requires_model_backed_sessions"] is True
    assert (
        gate[
            "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
        ]
        == 10
    )
    assert gate["runtime_feedback_collection_plan_remaining_record_count"] == 0
    assert gate["runtime_feedback_collection_plan_remaining_preference_count"] == 0
    assert gate["runtime_feedback_collection_plan_remaining_revision_count"] == 0


def test_release_scorecard_gate_preserves_release_blocker_and_review_note_details(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_payload = {
        "summary": {
            "scorecard_status": "attention",
            "blocker_count": 2,
            "review_note_count": 1,
            "runtime_feedback_gap_blocker_count": 1,
            "runtime_feedback_gap_blockers": [
                "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。"
            ],
            "runtime_feedback_model_backed_preflight_ready": False,
            "runtime_feedback_model_backed_preflight_backend_mode": "api",
            "runtime_feedback_model_backed_preflight_message": (
                "远程 API chat completions 预检失败：HTTP 403，provider code=30001。"
            ),
            "training_runtime_preflight_ok": False,
            "training_runtime_preflight_reason": "missing_executable",
            "training_runtime_preflight_executable": "conda",
            "training_runtime_preflight_message": (
                "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
            ),
        },
        "blockers": [
            "运行反馈采集缺口：runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
            "model-backed runtime 预检未通过：远程 API chat completions 预检失败：HTTP 403，provider code=30001。",
        ],
        "review_notes": [
            "runtime feedback provider mix 尚未 ready，缺少足够 model-backed feedback。"
        ],
    }
    scorecard_output.write_text(
        json.dumps(scorecard_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": json.dumps(scorecard_payload["summary"], ensure_ascii=False),
            "stderr": "",
        },
        scorecard_output,
    )

    assert gate["blocker_count"] == 2
    assert gate["blockers"] == [
        "运行反馈采集缺口：运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "模型驱动运行预检未通过：远程 API 对话补全预检失败：HTTP 403。",
    ]
    assert gate["review_note_count"] == 1
    assert gate["review_notes"] == [
        "运行反馈 provider mix 尚未 ready，缺少足够模型驱动反馈。"
    ]
    assert gate["training_runtime_preflight_ok"] is False
    assert gate["training_runtime_preflight_reason"] == "missing_executable"
    assert gate["training_runtime_preflight_executable"] == "conda"
    assert (
        gate["training_runtime_preflight_message"]
        == "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
    )
    serialized_gate = json.dumps(gate, ensure_ascii=False)
    assert "provider code" not in serialized_gate
    assert "30001" not in serialized_gate
    assert "model-backed" not in serialized_gate
    assert "runtime feedback" not in serialized_gate

    markdown = full_verify.render_markdown(
        {
            "generated_at": "2026-07-01T00:00:00Z",
            "ok": False,
            "status": "attention",
            "incomplete": False,
            "steps": [],
            "release_scorecard": gate,
        }
    )
    assert "发布阻塞项明细:" in markdown
    assert "模型驱动运行预检未通过：远程 API 对话补全预检失败：HTTP 403。" in markdown
    assert "训练环境预检: `否` (`conda`)" in markdown
    assert "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。" in markdown
    assert "复核说明明细:" in markdown
    assert "缺少足够模型驱动反馈" in markdown
    assert "provider code" not in markdown
    assert "30001" not in markdown


def test_full_verify_markdown_omits_unknown_training_preflight_executable() -> None:
    markdown = full_verify.render_markdown(
        {
            "generated_at": "2026-07-05T00:00:00Z",
            "ok": False,
            "status": "attention",
            "incomplete": False,
            "steps": [],
            "release_scorecard": {
                "ok": True,
                "ready": False,
                "status": "attention",
                "blocker_count": 1,
                "review_note_count": 0,
                "training_runtime_preflight_ok": True,
                "training_runtime_preflight_message": (
                    "训练 Python 命令和训练入口 import 预检通过。"
                ),
            },
        }
    )

    assert "训练环境预检: `是`" in markdown
    assert "训练环境预检: `是` (`unknown`)" not in markdown
    assert "`unknown`" not in markdown


def test_release_scorecard_gate_strips_remote_provider_diagnostics_from_public_report(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_output.write_text(
        json.dumps(
            {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 1,
                    "review_note_count": 0,
                    "runtime_feedback_model_backed_preflight_ready": False,
                    "runtime_feedback_model_backed_preflight_backend_mode": "local_api",
                    "runtime_feedback_model_backed_preflight_message": (
                        "远程 API chat completions 预检失败：HTTP 403，provider code=30001。"
                    ),
                    "runtime_feedback_model_backed_preflight_remediation_hint": (
                        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                    ),
                    "runtime_feedback_model_backed_preflight_local_model": (
                        "xiyan_sql_qwencoder_7b"
                    ),
                    "runtime_feedback_model_backed_preflight_local_selected_model_available": False,
                    "runtime_feedback_model_backed_preflight_local_project_ready": False,
                    "runtime_feedback_model_backed_preflight_local_supports_chat_completions": False,
                    "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
                    "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
                    "runtime_feedback_model_backed_preflight_remote_api_error_message": (
                        "Sorry, your account balance is insufficient"
                    ),
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": "",
            "stderr": "",
        },
        scorecard_output,
    )

    assert gate["runtime_feedback_model_backed_preflight_ready"] is False
    assert gate["runtime_feedback_model_backed_preflight_backend_mode"] == "local_api"
    assert gate["runtime_feedback_model_backed_preflight_message"] == (
        "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remediation_hint"]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_local_model"]
        == "xiyan_sql_qwencoder_7b"
    )
    assert (
        gate[
            "runtime_feedback_model_backed_preflight_local_selected_model_available"
        ]
        is False
    )
    assert gate["runtime_feedback_model_backed_preflight_local_project_ready"] is False
    assert (
        gate[
            "runtime_feedback_model_backed_preflight_local_supports_chat_completions"
        ]
        is False
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remote_api_http_status_code"]
        == 403
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remote_api_error_code"]
        == 30001
    )
    serialized_gate = json.dumps(gate, ensure_ascii=False)
    assert "runtime_feedback_model_backed_preflight_remote_api_error_message" not in gate
    assert "Sorry, your account balance is insufficient" not in serialized_gate
    assert "供应商错误码" not in serialized_gate
    assert "供应商错误信息" not in serialized_gate

    markdown = full_verify.render_markdown(
        {
            "generated_at": "2026-07-01T00:00:00Z",
            "ok": False,
            "status": "failed",
            "incomplete": False,
            "steps": [],
            "release_scorecard": gate,
        }
    )
    assert "模型驱动运行预检: `否` (`本地/API 路由`)" in markdown
    assert "`local_api`" not in markdown
    assert "模型驱动运行预检说明: 远程 API 对话补全预检失败：HTTP 403。" in markdown
    assert "模型驱动运行预检 HTTP 状态码: `403`" in markdown
    assert "模型驱动运行预检错误码: `30001`" in markdown
    assert (
        "模型驱动运行预检修复建议: 远程 API 账户余额或额度不足；"
        "请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    ) in markdown
    assert "模型驱动运行预检供应商错误码" not in markdown
    assert "供应商错误信息" not in markdown
    assert "provider code" not in markdown
    assert "provider message" not in markdown
    assert "chat completions" not in markdown
    assert "Model-backed runtime preflight" not in markdown
    assert "Sorry, your account balance is insufficient" not in markdown


def test_release_scorecard_gate_humanizes_model_backed_diagnostics_in_json(
    tmp_path: Path,
) -> None:
    scorecard_output = tmp_path / "release-scorecard-latest.json"
    scorecard_payload = {
        "summary": {
            "scorecard_status": "attention",
            "blocker_count": 1,
            "review_note_count": 0,
            "runtime_feedback_model_backed_preflight_ready": False,
            "runtime_feedback_model_backed_preflight_backend_mode": "api",
            "runtime_feedback_model_backed_preflight_message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=balance low。"
            ),
            "runtime_feedback_model_backed_preflight_remediation_hint": (
                "远程 API 鉴权或模型访问权限不可用；请检查统一远程 API 凭据、账户权限和模型授权后重新刷新训练运营资产。"
            ),
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code": 403,
            "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
            "runtime_feedback_model_backed_preflight_remote_api_error_message": "balance low",
            "runtime_feedback_gap_blocker_count": 2,
            "runtime_feedback_gap_blockers": [
                "preference 目标为 10 条，当前仅 1 条。",
                "revision 目标为 10 条，当前仅 1 条。",
            ],
        }
    }
    scorecard_output.write_text(
        json.dumps(scorecard_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    gate = full_verify.build_release_scorecard_gate(
        {
            "ok": True,
            "stdout": json.dumps(scorecard_payload["summary"], ensure_ascii=False),
            "stderr": "",
        },
        scorecard_output,
    )

    serialized_gate = json.dumps(gate, ensure_ascii=False)
    assert (
        gate["runtime_feedback_model_backed_preflight_message"]
        == "远程 API 对话补全预检失败：HTTP 403。"
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remediation_hint"]
        == "远程 API 鉴权或模型访问权限不可用；请检查统一远程 API 凭据、账户权限和模型授权后重新刷新训练运营资产。"
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remote_api_http_status_code"]
        == 403
    )
    assert (
        gate["runtime_feedback_model_backed_preflight_remote_api_error_code"]
        == 30001
    )
    assert gate["runtime_feedback_gap_blockers"] == [
        "偏好反馈目标为 10 条，当前仅 1 条。",
        "修订反馈目标为 10 条，当前仅 1 条。",
    ]
    assert "chat completions" not in serialized_gate
    assert "provider code" not in serialized_gate
    assert "provider message" not in serialized_gate
    assert "供应商错误码" not in serialized_gate
    assert "供应商错误信息" not in serialized_gate
    assert "balance low" not in serialized_gate
    assert "remote_api_error_message" not in serialized_gate
    assert "preference 目标" not in serialized_gate
    assert "revision 目标" not in serialized_gate


def test_full_verify_main_fails_when_release_scorecard_is_not_ready(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            runtime_feedback_gap_blockers = [
                "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
                "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
            ]
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "review",
                    "blocker_count": 0,
                    "review_note_count": 2,
                    "real_holdout_source_sufficient": False,
                    "real_holdout_source_gap": 40,
                    "real_approved_model_backed_unique_question_count": 2,
                    "real_standalone_ready_unique_question_count": 3,
                    "real_standalone_ready_source_gap": 40,
                    "model_backed_unique_question_count": 0,
                    "runtime_feedback_record_count": 55,
                    "runtime_feedback_provider_mix_ready": False,
                    "runtime_feedback_model_backed_record_count": 0,
                    "runtime_feedback_target_model_backed_record_count": 10,
                    "runtime_feedback_remaining_model_backed_record_count": 10,
                    "runtime_feedback_gap_blocker_count": len(
                        runtime_feedback_gap_blockers
                    ),
                    "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
                    "runtime_feedback_collection_plan_queued_session_candidate_count": 2,
                    "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 0,
                    "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 2,
                    "runtime_feedback_collection_plan_requires_model_backed_sessions": True,
                    "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": 10,
                    "runtime_feedback_model_backed_preflight_ready": False,
                    "runtime_feedback_model_backed_preflight_backend_mode": "heuristic",
                    "runtime_feedback_model_backed_preflight_remote_api_configured": True,
                    "runtime_feedback_model_backed_preflight_remote_api_reachable": False,
                    "runtime_feedback_model_backed_preflight_message": (
                        "当前 INSIGHTSQL_LLM_BACKEND 为 heuristic，不能采集 model-backed feedback。"
                    ),
                    "training_runtime_preflight_ok": False,
                    "training_runtime_preflight_reason": "missing_executable",
                    "training_runtime_preflight_executable": "conda",
                    "training_runtime_preflight_message": (
                        "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
                    ),
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            return {
                "ok": True,
                "stdout": json.dumps(scorecard_payload["summary"]),
                "stderr": "",
                "returncode": 0,
                "duration_seconds": 0.1,
                "command": command,
                "resolved_command": command,
                "cwd": str(tmp_path),
            }
        return {
            "ok": True,
            "stdout": "",
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["status"] == "review"
    assert report["failed_steps"] == []
    assert report["failed_gates"] == ["release_scorecard_ready"]
    assert report["release_scorecard"]["ok"] is True
    assert report["release_scorecard"]["ready"] is False
    assert report["release_scorecard"]["status"] == "review"
    assert report["release_scorecard"]["blocker_count"] == 0
    assert report["release_scorecard"]["review_note_count"] == 2
    assert report["release_scorecard"]["real_holdout_source_gap"] == 40
    assert (
        report["release_scorecard"]["real_approved_model_backed_unique_question_count"]
        == 2
    )
    assert (
        report["release_scorecard"]["real_standalone_ready_unique_question_count"]
        == 3
    )
    assert report["release_scorecard"]["real_standalone_ready_source_gap"] == 40
    assert report["release_scorecard"]["model_backed_unique_question_count"] == 0
    assert report["release_scorecard"]["runtime_feedback_gap_blocker_count"] == 2
    assert report["release_scorecard"]["runtime_feedback_gap_blockers"] == [
        "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    assert report["release_scorecard"]["runtime_feedback_record_count"] == 55
    assert report["release_scorecard"]["runtime_feedback_provider_mix_ready"] is False
    assert report["release_scorecard"]["runtime_feedback_model_backed_record_count"] == 0
    assert (
        report["release_scorecard"]["runtime_feedback_target_model_backed_record_count"]
        == 10
    )
    assert (
        report[
            "release_scorecard"
        ]["runtime_feedback_remaining_model_backed_record_count"]
        == 10
    )
    assert (
        report["release_scorecard"][
            "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ]
        == 0
    )
    assert (
        report["release_scorecard"][
            "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
        ]
        == 10
    )
    assert (
        report["release_scorecard"]["runtime_feedback_model_backed_preflight_backend_mode"]
        == "heuristic"
    )
    assert (
        report["release_scorecard"][
            "runtime_feedback_model_backed_preflight_remote_api_configured"
        ]
        is True
    )
    assert (
        report["release_scorecard"][
            "runtime_feedback_model_backed_preflight_remote_api_reachable"
        ]
        is False
    )
    assert (
        report["release_scorecard"]["runtime_feedback_model_backed_preflight_message"]
        == "当前模型后端为规则引擎，不能采集模型驱动反馈。"
    )
    assert report["release_scorecard"]["training_runtime_preflight_ok"] is False
    assert (
        report["release_scorecard"]["training_runtime_preflight_reason"]
        == "missing_executable"
    )
    assert (
        report["release_scorecard"]["training_runtime_preflight_executable"]
        == "conda"
    )
    assert (
        report["release_scorecard"]["training_runtime_preflight_message"]
        == "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
    )
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "Overall status: `需复核`" in markdown
    assert "发布评分卡门禁" in markdown
    assert "模型驱动运行预检: `否` (`规则引擎`)" in markdown
    assert "训练环境预检: `否` (`conda`)" in markdown
    assert "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。" in markdown
    assert "不能采集模型驱动反馈" in markdown
    assert "独立可用源缺口: `40`" in markdown
    assert "已批准模型驱动真实问题: `2`" in markdown
    assert "模型驱动唯一问题: `0`" in markdown
    assert "独立可用唯一问题: `3`" in markdown
    assert "运行反馈总量: `55`" in markdown
    assert "模型驱动反馈: `0 / 10`，仍缺 `10`" in markdown
    assert "模型驱动反馈来源组合: `未就绪`" in markdown
    assert "采集队列候选: `2`，模型驱动 `0`，非模型驱动 `2`" in markdown
    assert "需新增模型驱动会话: `是`，至少 `10` 个" in markdown
    assert "Release Scorecard Gate" not in markdown
    assert "Model-backed unique questions" not in markdown
    assert "model-backed feedback" not in markdown
    assert "Standalone-ready" not in markdown
    assert "运行反馈阻塞项明细:" in markdown
    assert "Runtime feedback blocker details:" not in markdown
    assert "运行反馈目标为 50 条" in markdown
    assert "偏好反馈目标为 10 条" in markdown


def test_full_verify_main_passes_when_release_scorecard_is_ready(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                    "real_holdout_source_sufficient": True,
                    "real_holdout_source_gap": 0,
                    "runtime_feedback_model_backed_preflight_ready": True,
                    "runtime_feedback_model_backed_preflight_backend_mode": "local",
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            return {
                "ok": True,
                "stdout": json.dumps(scorecard_payload["summary"]),
                "stderr": "",
                "returncode": 0,
                "duration_seconds": 0.1,
                "command": command,
                "resolved_command": command,
                "cwd": str(tmp_path),
            }
        return {
            "ok": True,
            "stdout": "",
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["release_scorecard"]["ok"] is True
    assert report["release_scorecard"]["ready"] is True
    assert report["release_scorecard"]["status"] == "ready"


def test_full_verify_main_fails_when_release_recommended_action_command_drifts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    (tmp_path / "Makefile").write_text("existing-target:\n\t@echo ok\n", encoding="utf-8")
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                },
                "recommended_actions": [
                    {
                        "label": "过期动作",
                        "command": "make removed-scorecard-target",
                    }
                ],
            }
            scorecard_output = Path(command[command.index("--output") + 1])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["failed_steps"] == ["release_recommended_action_command_hygiene"]
    command_step = next(
        step
        for step in report["steps"]
        if step["name"] == "release_recommended_action_command_hygiene"
    )
    assert command_step["recommended_action_command_issue_count"] == 1
    assert command_step["recommended_action_command_issues"][0]["label"] == "过期动作"
    assert (
        command_step["recommended_action_command_issues"][0]["reason"]
        == "missing_make_target"
    )


def test_full_verify_main_refreshes_runtime_feedback_assets_before_release_scorecard(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    commands: list[list[str]] = []
    _write_minimal_openapi_contract(tmp_path)
    workbook_path = (
        tmp_path
        / "datasets"
        / "labels"
        / "runtime_feedback"
        / "runtime_feedback_collection_workbook.csv"
    )
    workbook_manifest_path = workbook_path.with_name(
        "runtime_feedback_collection_workbook_manifest.json"
    )
    workbook_path.parent.mkdir(parents=True)
    workbook_path.write_bytes(b"original-workbook\n")
    workbook_manifest_path.write_bytes(b'{"source":"original"}\n')

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        commands.append(command)
        if "evaluation.feedback.refresh_runtime_feedback_assets" in command:
            workbook_path.write_bytes(b"refreshed-workbook\n")
            workbook_manifest_path.write_bytes(b'{"source":"refreshed"}\n')
            stdout = ""
        elif "evaluation.reporting.release_scorecard" in command:
            full_verify_report_path = Path(
                command[command.index("--full-verify-report") + 1]
            )
            full_verify_payload = json.loads(
                full_verify_report_path.read_text(encoding="utf-8")
            )
            assert full_verify_payload["incomplete"] is True
            assert full_verify_payload["system_steps_complete"] is True
            assert full_verify_system_ok(full_verify_payload) is True
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 0
    assert workbook_path.read_bytes() == b"original-workbook\n"
    assert workbook_manifest_path.read_bytes() == b'{"source":"original"}\n'
    refresh_index = next(
        index
        for index, command in enumerate(commands)
        if "evaluation.feedback.refresh_runtime_feedback_assets" in command
    )
    refresh_command = commands[refresh_index]
    assert "--full-verify-report" in refresh_command
    assert str(output_path) in refresh_command
    assert "--output" in refresh_command
    assert any(
        "runtime-feedback-export-refresh-latest.json" in item
        for item in refresh_command
    )
    release_scorecard_index = next(
        index
        for index, command in enumerate(commands)
        if "evaluation.reporting.release_scorecard" in command
    )
    assert refresh_index < release_scorecard_index
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert [step["name"] for step in report["steps"]] == [
        "report_artifact_hygiene",
        "governance_secret_hygiene",
        "governance_human_report_key_hygiene",
        "governance_artifact_noise_hygiene",
        "openapi_response_content_hygiene",
        "governance_artifact_reference_hygiene",
        "artifact_location_hygiene",
        "python_bytecode_artifact_hygiene",
        "runtime_feedback_export_refresh",
        "runtime_feedback_gap_trace_freshness",
        "holdout_gap_blocked_flag_consistency",
        "release_recommended_action_command_hygiene",
        "final_training_ops_refresh",
        "post_release_runtime_feedback_gap_trace_freshness",
        "post_release_holdout_gap_blocked_flag_consistency",
        "post_release_report_artifact_hygiene",
        "post_release_artifact_location_hygiene",
        "post_release_python_bytecode_artifact_hygiene",
        "post_release_governance_secret_hygiene",
        "post_release_governance_human_report_key_hygiene",
        "post_release_governance_artifact_noise_hygiene",
        "post_release_openapi_response_content_hygiene",
        "post_release_governance_artifact_reference_hygiene",
    ]


def test_full_verify_main_refreshes_training_ops_after_release_scorecard_gate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    commands: list[list[str]] = []
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        commands.append(command)
        stdout = ""
        if "evaluation.feedback.refresh_runtime_feedback_assets" in command:
            refresh_payload = {
                "db_refresh_ok": False,
                "db_refresh_error_type": "OperationalError",
                "db_refresh_message": "System database unavailable.",
                "system_database_url_redacted": (
                    "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
                ),
                "system_database_driver": "postgresql+psycopg",
                "system_database_database": "insightsql",
                "runtime_feedback_manifest": {"record_count": 1},
                "preference_manifest": {"record_count": 1},
                "revision_manifest": {"record_count": 1},
            }
            refresh_output = Path(command[command.index("--output") + 1])
            refresh_output.parent.mkdir(parents=True, exist_ok=True)
            refresh_output.write_text(json.dumps(refresh_payload), encoding="utf-8")
            stdout = json.dumps({"runtime_feedback_record_count": 1})
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 4,
                    "review_note_count": 4,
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
                }
            }
            scorecard_output = Path(command[command.index("--output") + 1])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        if "evaluation.workflows.refresh_training_ops_assets" in command:
            full_verify_report_path = Path(
                command[command.index("--full-verify-report") + 1]
            )
            full_verify_payload = json.loads(
                full_verify_report_path.read_text(encoding="utf-8")
            )
            assert full_verify_payload["system_steps_complete"] is True
            assert full_verify_payload["release_scorecard"]["ok"] is True
            assert full_verify_payload["release_scorecard"]["ready"] is False
            training_ops_output = Path(command[command.index("--output") + 1])
            training_ops_output.parent.mkdir(parents=True, exist_ok=True)
            training_ops_output.write_text(
                json.dumps(
                    {
                        "summary": {
                            "system_verify_ok": True,
                            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": 10,
                            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": 2,
                            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": 3,
                        }
                    }
                ),
                encoding="utf-8",
            )
            stdout = json.dumps(
                {
                    "system_verify_ok": True,
                    "release_scorecard_blocker_count": 4,
                }
            )
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    release_scorecard_index = next(
        index
        for index, command in enumerate(commands)
        if "evaluation.reporting.release_scorecard" in command
    )
    final_training_ops_index = next(
        index
        for index, command in enumerate(commands)
        if "evaluation.workflows.refresh_training_ops_assets" in command
    )
    assert release_scorecard_index < final_training_ops_index
    training_ops_payload = json.loads(
        (tmp_path / "modeling" / "reports" / "training-ops-refresh-latest.json").read_text(
            encoding="utf-8"
        )
    )
    training_ops_summary = training_ops_payload["summary"]
    assert training_ops_summary["runtime_feedback_export_db_refresh_ok"] is False
    assert (
        training_ops_summary["runtime_feedback_export_db_refresh_error_type"]
        == "OperationalError"
    )
    assert (
        training_ops_summary["runtime_feedback_export_system_database_url_redacted"]
        == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert training_ops_summary["runtime_feedback_export_record_count"] == 1
    full_verify_payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert (
        full_verify_payload["release_scorecard"][
            "runtime_feedback_collection_workbook_planned_feedback_record_count"
        ]
        == 10
    )
    assert (
        full_verify_payload["release_scorecard"][
            "runtime_feedback_collection_workbook_planned_preference_label_count"
        ]
        == 2
    )
    assert (
        full_verify_payload["release_scorecard"][
            "runtime_feedback_collection_workbook_planned_revision_label_count"
        ]
        == 3
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_target_model_backed_unique_question_count"
        ]
        == 40
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_current_model_backed_unique_question_count"
        ]
        == 5
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
        ]
        == 35
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_current_session_unique_question_count"
        ]
        == 55
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_session_only_smoke_target_record_count"
        ]
        == 10
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
        ]
        == 10
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
        ]
        == 25
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ]
        is True
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        ]
        is True
    )
    assert (
        full_verify_payload["release_scorecard"][
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        ]
        is False
    )
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "真实源池采集计划: `目标 40 / 当前 5 / 剩余 35`" in markdown
    assert (
        "真实源池会话探测: `当前唯一问题 55 / 探测目标 10 / 最多新增 10 / 最好仍缺 25`"
        in markdown
    )
    assert (
        "真实源池采集判断: `需模型驱动会话导出 是 / 需继续补题 是 / 刷新候选可清除 否`"
        in markdown
    )


def test_full_verify_post_release_reference_hygiene_scans_final_training_ops_refresh_result(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = reports_dir / "full-verify-latest.json"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        stdout = ""
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                }
            }
            scorecard_output = Path(command[command.index("--output") + 1])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        if "evaluation.workflows.refresh_training_ops_assets" in command:
            stdout = json.dumps(
                {
                    "training_ops_refresh_report": (
                        "runtime/test-artifacts/api/final-training-ops.db"
                    )
                }
            )
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    report = json.loads(output_path.read_text(encoding="utf-8"))
    post_release_reference_step = next(
        step
        for step in report["steps"]
        if step["name"] == "post_release_governance_artifact_reference_hygiene"
    )
    assert post_release_reference_step["ok"] is False
    assert post_release_reference_step["forbidden_reference_hit_count"] == 1
    assert post_release_reference_step["forbidden_reference_hits"][0]["path"] == (
        "evaluation/reports/full-verify-latest.json"
    )
    assert (
        post_release_reference_step["forbidden_reference_hits"][0]["pattern"]
        == "runtime_test_artifacts"
    )


def test_full_verify_main_overwrites_stale_output_before_reference_hygiene(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    modeling_reports_dir = tmp_path / "modeling" / "reports"
    reports_dir.mkdir(parents=True)
    modeling_reports_dir.mkdir(parents=True)
    output_path = reports_dir / "full-verify-latest.json"
    output_path.write_text(
        json.dumps({"stdout": "runtime/test-artifacts/api/system-test.db"}),
        encoding="utf-8",
    )
    output_path.with_suffix(".md").write_text(
        "runtime/test-artifacts/api/system-test.db",
        encoding="utf-8",
    )
    project_readiness = modeling_reports_dir / "project-readiness-report-latest.json"
    project_readiness.write_text(
        json.dumps({"stdout": "runtime/test-artifacts/api/system-test.db"}),
        encoding="utf-8",
    )
    project_readiness.with_suffix(".md").write_text(
        "runtime/test-artifacts/api/system-test.db",
        encoding="utf-8",
    )
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(
        full_verify,
        "REPORT_ARTIFACT_DIRECTORIES",
        [reports_dir, modeling_reports_dir],
    )
    monkeypatch.setattr(
        full_verify,
        "GOVERNANCE_SECRET_SCAN_DIRECTORIES",
        [reports_dir, modeling_reports_dir],
    )
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                }
            }
            scorecard_output = Path(command[command.index("--output") + 1])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(json.dumps(scorecard_payload), encoding="utf-8")
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    reference_step = next(
        step
        for step in report["steps"]
        if step["name"] == "governance_artifact_reference_hygiene"
    )
    assert reference_step["ok"] is True
    assert "system-test.db" not in output_path.read_text(encoding="utf-8")
    assert "system-test.db" not in output_path.with_suffix(".md").read_text(
        encoding="utf-8"
    )
    assert "system-test.db" not in project_readiness.read_text(encoding="utf-8")
    assert "system-test.db" not in project_readiness.with_suffix(".md").read_text(
        encoding="utf-8"
    )


def test_full_verify_main_resolves_relative_output_against_repo_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    nested_cwd = tmp_path / "apps" / "api"
    nested_cwd.mkdir(parents=True)
    relative_output = Path("evaluation/reports/full-verify-latest.json")
    commands: list[list[str]] = []
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.chdir(nested_cwd)
    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        commands.append(command)
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            relative_output.as_posix(),
        ],
    )

    exit_code = full_verify.main()

    root_output = tmp_path / relative_output
    nested_output = nested_cwd / relative_output
    assert exit_code == 0
    assert root_output.exists()
    assert not nested_output.exists()
    refresh_command = next(
        command
        for command in commands
        if "evaluation.feedback.refresh_runtime_feedback_assets" in command
    )
    assert str(root_output) in refresh_command


def test_full_verify_main_redacts_release_scorecard_stdout_raw_secret(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    raw_secret = "sk-releasecardsecret123456"
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])

    def fake_run_command(command, **_kwargs):
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "ready",
                    "blocker_count": 0,
                    "review_note_count": 0,
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(
                {
                    **scorecard_payload["summary"],
                    "provider_token": raw_secret,
                }
            )
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 0
    rendered_report = output_path.read_text(encoding="utf-8")
    report = json.loads(rendered_report)
    assert raw_secret not in rendered_report
    assert "[redacted:openai_style_secret]" in rendered_report
    post_release_secret_step = next(
        step
        for step in report["steps"]
        if step["name"] == "post_release_governance_secret_hygiene"
    )
    assert post_release_secret_step["ok"] is True
    assert post_release_secret_step["raw_secret_hit_count"] == 0


def test_full_verify_main_passes_model_backed_preflight_to_release_scorecard(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    commands: list[list[str]] = []
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])
    monkeypatch.setenv("INSIGHTSQL_LLM_BACKEND", "heuristic")

    def fake_run_command(command, **_kwargs):
        commands.append(command)
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "review",
                    "blocker_count": 0,
                    "review_note_count": 1,
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    release_scorecard_command = next(
        command for command in commands if "evaluation.reporting.release_scorecard" in command
    )
    preflight_arg_index = (
        release_scorecard_command.index("--runtime-feedback-model-backed-preflight-json")
        + 1
    )
    preflight = json.loads(release_scorecard_command[preflight_arg_index])
    assert preflight["ready"] is False
    assert preflight["backend_mode"] == "heuristic"
    assert preflight["message"] == "当前模型后端为规则引擎，不能采集模型驱动反馈。"
    assert "INSIGHTSQL_LLM_BACKEND" not in preflight["message"]
    assert "model-backed feedback" not in preflight["message"]


def test_full_verify_main_passes_training_runtime_preflight_to_release_scorecard(
    tmp_path: Path,
    monkeypatch,
) -> None:
    reports_dir = tmp_path / "evaluation" / "reports"
    reports_dir.mkdir(parents=True)
    output_path = tmp_path / "full-verify-latest.json"
    commands: list[list[str]] = []
    training_preflight_calls: list[dict[str, object]] = []
    _write_minimal_openapi_contract(tmp_path)

    monkeypatch.setattr(full_verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(full_verify, "REPORT_ARTIFACT_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "GOVERNANCE_SECRET_SCAN_DIRECTORIES", [reports_dir])
    monkeypatch.setattr(full_verify, "build_planned_steps", lambda **_kwargs: [])
    monkeypatch.setattr(
        full_verify,
        "build_runtime_feedback_model_backed_preflight",
        lambda: {
            "ready": True,
            "backend_mode": "api",
            "message": "模型驱动运行预检通过。",
        },
    )
    monkeypatch.setenv("DLCV_PYTHON", "python3")

    def fake_build_training_runtime_preflight(
        *,
        python_command: str,
        import_modules: list[str],
    ) -> dict[str, object]:
        training_preflight_calls.append(
            {
                "python_command": python_command,
                "import_modules": import_modules,
            }
        )
        return {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "missing_executable",
            "python_command": python_command,
            "executable": "python3",
            "message": "训练 Python 命令的可执行文件 `python3` 不存在或不可执行。",
        }

    monkeypatch.setattr(
        full_verify,
        "build_training_runtime_preflight",
        fake_build_training_runtime_preflight,
        raising=False,
    )

    def fake_run_command(command, **_kwargs):
        commands.append(command)
        if "evaluation.reporting.release_scorecard" in command:
            scorecard_payload = {
                "summary": {
                    "scorecard_status": "review",
                    "blocker_count": 1,
                    "review_note_count": 1,
                }
            }
            output_arg_index = command.index("--output") + 1
            scorecard_output = Path(command[output_arg_index])
            scorecard_output.parent.mkdir(parents=True, exist_ok=True)
            scorecard_output.write_text(
                json.dumps(scorecard_payload),
                encoding="utf-8",
            )
            stdout = json.dumps(scorecard_payload["summary"])
        else:
            stdout = ""
        return {
            "ok": True,
            "stdout": stdout,
            "stderr": "",
            "returncode": 0,
            "duration_seconds": 0.0,
            "command": command,
            "resolved_command": command,
            "cwd": str(tmp_path),
        }

    monkeypatch.setattr(full_verify, "run_command", fake_run_command)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "full_verify.py",
            "--skip-docker",
            "--output",
            str(output_path),
        ],
    )

    exit_code = full_verify.main()

    assert exit_code == 1
    assert training_preflight_calls == [
        {
            "python_command": "python3",
            "import_modules": full_verify.DEFAULT_IMPORT_MODULES,
        }
    ]
    release_scorecard_command = next(
        command for command in commands if "evaluation.reporting.release_scorecard" in command
    )
    preflight_arg_index = (
        release_scorecard_command.index("--training-runtime-preflight-json") + 1
    )
    preflight = json.loads(release_scorecard_command[preflight_arg_index])
    assert preflight["ok"] is False
    assert preflight["reason"] == "missing_executable"
    assert preflight["python_command"] == "python3"
    assert preflight["executable"] == "python3"
