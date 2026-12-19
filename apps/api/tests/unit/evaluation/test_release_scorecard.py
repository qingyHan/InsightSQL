"""Release scorecard 构建测试。

覆盖证据分层、L1/L2/L3 gate、SQL IR preview 覆盖率、slot observability 和 Markdown 报告。

职责边界：验证 release scorecard 对既有评测报告、project readiness、holdout 资产和
运行反馈治理信号的汇总、门禁与导出契约。
不覆盖：不执行真实 Text-to-SQL 查询、不重跑评测 runner、不验证前端展示，也不校准
LLM/provider 的真实输出质量。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.metrics.case_classification import is_complex_gate_case
from evaluation.reporting.release_scorecard import (
    ReleaseScorecardBuilder,
    _build_observability_gates,
    _build_stratified_evaluation_layers,
    _holdout_result_validation_review_note,
    _human_report_command_hint,
    _model_backed_preflight_remediation_hint,
    _parse_runtime_feedback_model_backed_preflight_json,
    _resolve_release_scorecard_preflight_inputs,
    _runtime_feedback_smoke_database_option,
    _training_runtime_preflight_remediation_hint,
)

# Round9 baseline 来自未纳入版本库的生产级评测报告；CI 或全新检出
# 环境没有该文件，因此用固定基线隔离 scorecard 逻辑测试。
_ROUND9_BASELINE_FIXTURE = {
    "intent_accuracy": 0.94,
    "metric_accuracy": 0.92,
    "over_clarification_rate": 0.04,
    "mis_clarification_rate": 0.04,
}


def test_holdout_result_validation_note_respects_release_failure_rate_threshold() -> None:
    assert (
        _holdout_result_validation_review_note(
            {
                "execution_performance_available": True,
                "case_count": 45,
                "result_validation_failed_case_count": 4,
                "result_validation_failed_case_rate": 0.0889,
                "result_validation_not_evaluated_case_count": 0,
            },
            holdout_label="real",
        )
        is None
    )

    note = _holdout_result_validation_review_note(
        {
            "execution_performance_available": True,
            "case_count": 45,
            "result_validation_failed_case_count": 5,
            "result_validation_failed_case_rate": 0.1111,
            "result_validation_not_evaluated_case_count": 0,
            "result_validation_reason_counts": {"row_value_mismatch": 5},
        },
        holdout_label="real",
    )
    assert note is not None
    assert "failed 5 条" in note


def test_runtime_feedback_smoke_database_option_only_allows_sqlite_urls() -> None:
    assert _runtime_feedback_smoke_database_option(
        "sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
    ) == "--system-database-url sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
    assert (
        _runtime_feedback_smoke_database_option(
            "postgresql://insightsql:secret@localhost:5432/insightsql"
        )
        == ""
    )


def test_training_runtime_preflight_probe_failure_hint_points_to_train_core_install() -> None:
    hint = _training_runtime_preflight_remediation_hint(
        {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "probe_failed",
            "missing_module": "peft",
        }
    )

    assert "缺少训练依赖模块 `peft`" in hint
    assert "uv sync --project apps/api --extra dev --extra train-core" in hint
    assert 'python -m pip install -e "apps/api[train-core]"' in hint


def test_parse_runtime_feedback_model_backed_preflight_json() -> None:
    payload = _parse_runtime_feedback_model_backed_preflight_json(
        json.dumps(
            {
                "ready": False,
                "backend_mode": "heuristic",
                "message": "当前 INSIGHTSQL_LLM_BACKEND 为 heuristic，不能采集 model-backed feedback。",
            },
            ensure_ascii=False,
        )
    )

    assert payload["ready"] is False
    assert payload["backend_mode"] == "heuristic"
    assert "heuristic" in str(payload["message"])


def test_human_report_command_hint_displays_llm_backend_labels() -> None:
    command = (
        "INSIGHTSQL_LLM_BACKEND=local_api PYTHONDONTWRITEBYTECODE=1 "
        "PYTHONPATH=apps/api:. uv run --project apps/api python "
        "-m evaluation.workflows.refresh_training_ops_assets"
    )

    hint = _human_report_command_hint(command)

    assert "INSIGHTSQL_LLM_BACKEND='本地/API 路由'" in hint
    assert "INSIGHTSQL_LLM_BACKEND=local_api" not in hint


def test_model_backed_preflight_remediation_prefers_payload_hint() -> None:
    hint = _model_backed_preflight_remediation_hint(
        {
            "ready": False,
            "backend_mode": "api",
            "remote_api_http_status_code": 403,
            "message": "远程 API 对话补全预检失败：HTTP 403。",
            "remediation_hint": "请先处理统一远程 API 账户额度，再刷新训练运营资产。",
        }
    )

    assert hint == "请先处理统一远程 API 账户额度，再刷新训练运营资产。"


def test_release_scorecard_persists_repository_relative_report_paths(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    root = Path.cwd()
    output_path = tmp_path / "release-scorecard-latest.json"

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=root / "evaluation/reports/full-verify-latest.json",
        synthetic_eval_report_path=root / "evaluation/reports/suite-latest.json",
        demo_enterprise_eval_report_path=(
            root / "evaluation/reports/demo-enterprise-eval-latest.json"
        ),
        real_holdout_eval_report_path=(
            root / "evaluation/reports/real-holdout-eval-latest.json"
        ),
        demo_holdout_eval_report_path=(
            root / "evaluation/reports/demo-enterprise-holdout-eval-latest.json"
        ),
        data_governance_report_path=(
            root / "modeling/reports/data-governance-report-latest.json"
        ),
        holdout_review_dashboard_path=(
            root / "modeling/reports/holdout-review-dashboard-latest.json"
        ),
        holdout_gap_report_path=root / "modeling/reports/holdout-gap-report-latest.json",
        project_readiness_report_path=(
            root / "modeling/reports/project-readiness-report-latest.json"
        ),
        output_path=output_path,
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    persisted_payload = output_path.read_text(encoding="utf-8")
    for serialized in (serialized_payload, persisted_payload):
        assert str(root) not in serialized
    assert payload["operational_gates"]["full_verify"]["path"] == (
        "evaluation/reports/full-verify-latest.json"
    )
    assert payload["operational_gates"]["project_readiness"]["path"] == (
        "modeling/reports/project-readiness-report-latest.json"
    )
    assert payload["operational_gates"]["holdout_source_sufficiency"]["path"] == (
        "modeling/reports/holdout-gap-report-latest.json"
    )
    assert payload["report_sources"]["synthetic_eval_report"] == (
        "evaluation/reports/suite-latest.json"
    )


def test_release_scorecard_preflight_inputs_fall_back_to_training_ops_refresh(
    tmp_path,
) -> None:
    training_ops_refresh = tmp_path / "training-ops-refresh-latest.json"
    training_ops_refresh.write_text(
        json.dumps(
            {
                "model_backed_runtime_preflight": {
                    "ready": False,
                    "backend_mode": "api",
                    "message": "远程 API 对话补全预检失败：HTTP 403。",
                },
                "training_runtime_preflight": {
                    "ok": True,
                    "reason": "probe_passed",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    model_preflight, training_preflight = _resolve_release_scorecard_preflight_inputs(
        runtime_feedback_model_backed_preflight_json=None,
        training_runtime_preflight_json=None,
        training_ops_refresh_report_path=training_ops_refresh,
    )

    assert model_preflight == {
        "ready": False,
        "backend_mode": "api",
        "message": "远程 API 对话补全预检失败：HTTP 403。",
    }
    assert training_preflight == {"ok": True, "reason": "probe_passed"}


def test_release_scorecard_preflight_inputs_prefer_explicit_json(tmp_path) -> None:
    training_ops_refresh = tmp_path / "training-ops-refresh-latest.json"
    training_ops_refresh.write_text(
        json.dumps(
            {
                "model_backed_runtime_preflight": {
                    "ready": False,
                    "backend_mode": "api",
                },
                "training_runtime_preflight": {"ok": False},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    model_preflight, training_preflight = _resolve_release_scorecard_preflight_inputs(
        runtime_feedback_model_backed_preflight_json=json.dumps(
            {"ready": True, "backend_mode": "local_api"},
            ensure_ascii=False,
        ),
        training_runtime_preflight_json=json.dumps(
            {"ok": True, "reason": "explicit"},
            ensure_ascii=False,
        ),
        training_ops_refresh_report_path=training_ops_refresh,
    )

    assert model_preflight == {"ready": True, "backend_mode": "local_api"}
    assert training_preflight == {"ok": True, "reason": "explicit"}


def test_release_scorecard_recommends_local_api_preflight_refresh_when_remote_api_is_forbidden(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    full_verify.write_text(json.dumps({"ok": True}, ensure_ascii=False), encoding="utf-8")

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=tmp_path / "suite-latest.json",
        demo_enterprise_eval_report_path=tmp_path / "demo-enterprise-eval-latest.json",
        real_holdout_eval_report_path=tmp_path / "real-holdout-eval-latest.json",
        demo_holdout_eval_report_path=tmp_path
        / "demo-enterprise-holdout-eval-latest.json",
        data_governance_report_path=tmp_path / "data-governance-report-latest.json",
        holdout_review_dashboard_path=tmp_path / "holdout-review-dashboard-latest.json",
        holdout_gap_report_path=tmp_path / "holdout-gap-report-latest.json",
        project_readiness_report_path=tmp_path / "project-readiness-report-latest.json",
        runtime_feedback_model_backed_preflight={
            "ready": False,
            "backend_mode": "api",
            "remote_api_configured": True,
            "remote_api_reachable": False,
            "remote_api_http_status_code": 403,
            "remote_api_error_code": 30001,
            "message": "远程 API 对话补全预检失败：HTTP 403。",
        },
    )

    fallback_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "切换本地/API 路由刷新预检"
        ),
        None,
    )
    assert fallback_action is not None
    assert (
        "INSIGHTSQL_LLM_BACKEND=local_api PYTHONDONTWRITEBYTECODE=1"
        in fallback_action["command"]
    )
    assert "evaluation.workflows.refresh_training_ops_assets" in fallback_action["command"]
    assert "远程 API" in fallback_action["reason"]
    assert "本地/API 路由" in fallback_action["reason"]


def test_release_scorecard_does_not_count_release_gate_failure_as_system_failure(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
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

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=tmp_path / "suite-latest.json",
        demo_enterprise_eval_report_path=tmp_path / "demo-enterprise-eval-latest.json",
        real_holdout_eval_report_path=tmp_path / "real-holdout-eval-latest.json",
        demo_holdout_eval_report_path=tmp_path / "demo-enterprise-holdout-eval-latest.json",
        data_governance_report_path=tmp_path / "data-governance-report-latest.json",
        holdout_review_dashboard_path=tmp_path / "holdout-review-dashboard-latest.json",
        holdout_gap_report_path=tmp_path / "holdout-gap-report-latest.json",
        project_readiness_report_path=tmp_path / "project-readiness-report-latest.json",
    )

    assert payload["summary"]["full_verify_ok"] is True
    assert payload["summary"]["system_verify_ok"] is True
    assert not any("系统全链验证尚未通过" in item for item in payload["blockers"])


def test_release_scorecard_blocks_when_training_execution_evidence_field_is_missing(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"

    full_verify.write_text(json.dumps({"ok": True}, ensure_ascii=False), encoding="utf-8")
    for path in (synthetic_eval, demo_eval, real_holdout_eval, demo_holdout_eval):
        path.write_text(
            json.dumps({"case_count": 0, "summary": {}, "cases": []}, ensure_ascii=False),
            encoding="utf-8",
        )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_gap.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "runtime_feedback_record_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        training_runtime_preflight={
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "missing_executable",
            "python_command": "conda run -n dlcv python",
            "executable": "conda",
            "executable_available": False,
            "message": "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。",
        },
    )

    assert payload["summary"]["latest_training_execution_confirmed"] is False
    assert payload["summary"]["latest_training_execution_evidence_observed"] is False
    assert payload["summary"]["training_runtime_preflight_ok"] is False
    assert payload["summary"]["training_runtime_preflight_reason"] == "missing_executable"
    training_runtime_gate = payload["operational_gates"]["training_runtime_preflight"]
    assert training_runtime_gate["status"] == "review"
    assert training_runtime_gate["ok"] is False
    assert training_runtime_gate["executable"] == "conda"
    assert training_runtime_gate["remediation_hint"] == (
        "训练 Python 命令缺少可执行文件 `conda`；请安装 conda、或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。"
    )
    training_blockers = [
        item for item in payload["blockers"] if "真实训练执行证据" in item
    ]
    assert training_blockers == [
        "项目就绪报告未记录真实训练执行证据确认状态，发布评分卡不能作为发布依据。"
    ]
    assert "latest_training_execution_confirmed" not in training_blockers[0]
    training_report_action = next(
        item for item in payload["recommended_actions"] if item["label"] == "训练执行报告"
    )
    assert training_report_action["command"] == "make build-combined-training-execution-report"
    assert training_report_action["reason"] == (
        "把流水线清单、trainer_state 和适配器交接证据收束成正式报告。"
    )
    assert "pipeline manifest" not in training_report_action["reason"]
    assert "adapter handoff" not in training_report_action["reason"]
    dlcv_action = next(
        item for item in payload["recommended_actions"] if item["label"] == "dlcv 训练 smoke"
    )
    assert dlcv_action["reason"] == "在指定的 dlcv 环境里补齐真实训练执行证据与适配器产物。"
    assert "adapter 产物" not in dlcv_action["reason"]
    preflight_action = next(
        item for item in payload["recommended_actions"] if item["label"] == "dlcv 训练环境预检"
    )
    assert preflight_action["command"] == "make check-dlcv-training-runtime"
    assert preflight_action["reason"] == (
        "先验证 dlcv Python 命令、训练入口 import 和 PYTHONPATH，再运行真实训练 smoke；当前状态：训练 Python 命令的可执行文件 `conda` 不存在或不可执行；建议：训练 Python 命令缺少可执行文件 `conda`；请安装 conda、或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。"
    )
    action_labels = [item["label"] for item in payload["recommended_actions"]]
    assert action_labels.index("dlcv 训练环境预检") < action_labels.index("dlcv 训练 smoke")


def test_release_scorecard_distinguishes_training_evidence_from_confirmation(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"

    full_verify.write_text(json.dumps({"ok": True}, ensure_ascii=False), encoding="utf-8")
    for path in (synthetic_eval, demo_eval, real_holdout_eval, demo_holdout_eval):
        path.write_text(
            json.dumps({"case_count": 0, "summary": {}, "cases": []}, ensure_ascii=False),
            encoding="utf-8",
        )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    holdout_gap.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "latest_training_execution_evidence_observed": True,
                    "latest_training_execution_confirmed": False,
                    "runtime_feedback_record_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
    )

    assert payload["summary"]["latest_training_execution_state_observed"] is True
    assert payload["summary"]["latest_training_execution_evidence_observed"] is True
    assert payload["summary"]["latest_training_execution_confirmed"] is False
    project_readiness_gate = payload["operational_gates"]["project_readiness"]
    assert project_readiness_gate["latest_training_execution_evidence_observed"] is True
    assert any(
        "项目就绪报告已记录真实训练执行证据，但真实训练执行证据尚未通过确认"
        in item
        for item in payload["blockers"]
    )
    assert not any("未记录真实训练执行证据确认状态" in item for item in payload["blockers"])


def test_release_scorecard_builder_layers_evidence_and_status(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}, ensure_ascii=False, indent=2), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(
            {
                "case_count": 2,
                "summary": {
                    "completed_rate": 1.0,
                    "execution_success_rate": 1.0,
                    "intent_accuracy": 1.0,
                    "metric_accuracy": 1.0,
                    "dimension_accuracy": 1.0,
                    "clarification_accuracy": 1.0,
                    "strategy_accuracy": 1.0,
                    "avg_repair_attempt_count": 0.5,
                    "compiler_contract_drift_case_rate": 0.5,
                    "runtime_dependency_drift_case_rate": 0.5,
                    "runtime_binding_repair_activation_rate": 0.5,
                    "operator_chain_repair_activation_rate": 0.0,
                    "stage_success_funnel": {
                        "understanding": 1.0,
                        "planning": 1.0,
                        "compilation": 1.0,
                        "repair": 1.0,
                        "execution": 1.0,
                        "result_validation": 0.5,
                        "end_to_end": 0.5,
                    },
                    "sql_ir_preview_observed_case_count": 2,
                    "sql_ir_preview_observed_case_rate": 1.0,
                    "sql_ir_preview_available_case_count": 1,
                    "sql_ir_preview_available_case_rate": 0.5,
                    "sql_ir_preview_skipped_case_count": 1,
                    "sql_ir_preview_skipped_case_rate": 0.5,
                    "sql_ir_preview_mixed_case_count": 0,
                    "sql_ir_preview_mixed_case_rate": 0.0,
                    "sql_ir_preview_diff_case_count": 1,
                    "sql_ir_preview_diff_case_rate": 0.5,
                    "sql_ir_preview_diff_clause_counts": {"select": 1, "order by": 1},
                    "sql_generation_provenance_observed_step_rate": 0.75,
                    "sql_generation_dialect_observed_step_count": 1,
                    "sql_generation_dialect_missing_step_count": 1,
                    "sql_generation_dialect_observed_step_rate": 0.5,
                    "result_validation_failed_case_rate": 0.5,
                    "result_validation_semantic_mismatch_case_rate": 0.25,
                    "result_validation_empty_result_case_rate": 0.25,
                    "avg_visualization_chart_dataset_ref_drift_count": 0.5,
                    "first_blocking_stage_rate": {"pass": 0.5, "result_validation": 0.5},
                    "first_blocking_stage_count": {"pass": 1, "result_validation": 1},
                    "failure_root_cause_rate": {"PASS": 0.5, "C-dependency-drift": 0.5},
                    "repair_recovery_rate_by_failure_root_cause": {
                        "PASS": 0.0,
                        "C-dependency-drift": 1.0,
                    },
                    "avg_required_table_count": 1.0,
                    "avg_join_count": 0.5,
                    "plan_node_accuracy": 0.75,
                    "join_path_accuracy": 1.0,
                    "dependency_contract_accuracy": 0.5,
                    "cross_step_input_accuracy": 0.5,
                    "source_step_graph_accuracy": 0.5,
                    "wrapper_chain_accuracy": 0.5,
                    "post_node_chain_accuracy": 1.0,
                    "step_graph_accuracy": 0.5,
                    "plan_segment_accuracy": 0.5,
                    "complex_sql_coverage": 0.5,
                    "window_case_rate": 0.5,
                    "nested_operator_case_rate": 0.5,
                    "avg_wrapper_chain_length": 1.0,
                    "avg_post_node_chain_length": 2.0,
                    "sql_result_match_rate_by_join_bucket": {"join_0": 1.0, "join_1": 0.0},
                    "sql_result_match_rate_by_operator_bucket": {"simple": 1.0, "window": 0.0},
                    "sql_result_match_rate_by_nested_bucket": {
                        "flat": 1.0,
                        "wrapper_and_post": 0.0,
                    },
                },
                "cases": [
                    {
                        "repair_attempt_count": 1,
                        "initial_status": "clarify_pending",
                        "clarification_false_positive": False,
                        "clarification_false_negative": False,
                        "clarification_mismatch": False,
                        "clarification_matched": True,
                        "expected": {"requires_clarification": True},
                    },
                    {
                        "repair_attempt_count": 0,
                        "initial_status": "completed",
                        "clarification_false_positive": False,
                        "clarification_false_negative": False,
                        "clarification_mismatch": False,
                        "clarification_matched": True,
                        "expected": {"requires_clarification": False},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps(
            {
                "case_count": 1,
                "summary": {
                    "completed_rate": 1.0,
                    "execution_success_rate": 1.0,
                    "intent_accuracy": 1.0,
                    "metric_accuracy": 1.0,
                    "dimension_accuracy": 1.0,
                    "clarification_accuracy": 1.0,
                    "strategy_accuracy": 1.0,
                    "avg_repair_attempt_count": 0.0,
                    "compiler_contract_drift_case_rate": 0.0,
                    "runtime_dependency_drift_case_rate": 0.0,
                    "runtime_binding_repair_activation_rate": 0.0,
                    "operator_chain_repair_activation_rate": 1.0,
                    "stage_success_funnel": {
                        "understanding": 1.0,
                        "planning": 1.0,
                        "compilation": 1.0,
                        "repair": 1.0,
                        "execution": 1.0,
                        "result_validation": 1.0,
                        "end_to_end": 1.0,
                    },
                    "sql_ir_preview_observed_case_count": 1,
                    "sql_ir_preview_observed_case_rate": 1.0,
                    "sql_ir_preview_available_case_count": 1,
                    "sql_ir_preview_available_case_rate": 1.0,
                    "sql_ir_preview_skipped_case_count": 0,
                    "sql_ir_preview_skipped_case_rate": 0.0,
                    "sql_ir_preview_mixed_case_count": 0,
                    "sql_ir_preview_mixed_case_rate": 0.0,
                    "sql_ir_preview_diff_case_count": 0,
                    "sql_ir_preview_diff_case_rate": 0.0,
                    "first_blocking_stage_rate": {"pass": 1.0},
                    "first_blocking_stage_count": {"pass": 1},
                    "failure_root_cause_rate": {"PASS": 1.0},
                    "repair_recovery_rate_by_failure_root_cause": {"PASS": 0.0},
                    "avg_required_table_count": 2.0,
                    "avg_join_count": 1.0,
                    "plan_node_accuracy": 1.0,
                    "join_path_accuracy": 0.5,
                    "dependency_contract_accuracy": 1.0,
                    "cross_step_input_accuracy": 1.0,
                    "source_step_graph_accuracy": 1.0,
                    "wrapper_chain_accuracy": 1.0,
                    "post_node_chain_accuracy": 0.5,
                    "step_graph_accuracy": 1.0,
                    "plan_segment_accuracy": 1.0,
                    "complex_sql_coverage": 1.0,
                    "cte_case_rate": 1.0,
                    "nested_operator_case_rate": 1.0,
                    "avg_wrapper_chain_length": 2.0,
                    "avg_post_node_chain_length": 1.0,
                    "sql_result_match_rate_by_join_bucket": {"join_1": 1.0},
                    "sql_result_match_rate_by_operator_bucket": {"cte+subquery": 1.0},
                    "sql_result_match_rate_by_nested_bucket": {"wrapper_only": 1.0},
                },
                "cases": [
                    {
                        "repair_attempt_count": 0,
                        "initial_status": "completed",
                        "clarification_false_positive": False,
                        "clarification_false_negative": False,
                        "clarification_mismatch": False,
                        "clarification_matched": True,
                        "expected": {"requires_clarification": False},
                        "observed": {"understanding_trace": {"used_fallback": True}},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 5,
                    "demo_holdout_approved_count": 9,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps(
            {"summary": {"real_pending_count": 0, "demo_pending_count": 0}},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    holdout_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "real_target_count": 40,
                    "real_source_sufficient": False,
                    "real_source_gap": 40,
                    "demo_source_sufficient": False,
                    "demo_source_gap": 11,
                    "real_approved_model_backed_unique_question_count": 1,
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
                    "real_approved_duplicate_question_count": 1,
                    "real_context_bound_unique_question_count": 2,
                    "real_standalone_ready_unique_question_count": 1,
                    "real_standalone_ready_source_gap": 39,
                    "missing_session_export_dir_count": 1,
                    "missing_session_export_dirs": ["modeling/exports/sessions-local"],
                },
                "real_source_collection_plan": {
                    "target_model_backed_unique_question_count": 40,
                    "current_model_backed_unique_question_count": 0,
                    "remaining_model_backed_unique_question_count": 40,
                    "current_session_unique_question_count": 2,
                    "session_only_smoke_target_record_count": 10,
                    "session_only_smoke_unique_question_upper_bound": 10,
                    "remaining_after_session_only_smoke_best_case_gap": 30,
                    "requires_additional_question_collection_after_smoke": True,
                    "requires_model_backed_session_exports": True,
                    "candidate_refresh_can_clear_gap": False,
                },
                "blockers": [
                    "当前真实留出集可用源池中仅有 0 条非规则引擎或明确标注真实派生的唯一问题，源池本身不足以支撑真实留出集达到 40 条。"
                ],
                "recommended_actions": [
                    {
                        "label": "刷新 real holdout 候选池",
                        "command": (
                            "PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m "
                            "evaluation.holdout.build_real_holdout_candidates "
                            "--session-exports-dir modeling/exports/sessions-local "
                            "--only-model-backed --dedupe-by-question "
                            "--output configs/evaluation/real_holdout_candidates.json"
                        ),
                        "reason": "重新生成模型驱动、去重后的真实 holdout 候选池。",
                    },
                    {
                        "label": "补齐 real holdout session exports",
                        "command": (
                            "PYTHONPATH=apps/api:. apps/api/.venv/bin/python "
                            "-m evaluation.training.session_training_export "
                            "--output-dir modeling/exports/sessions-local"
                        ),
                        "reason": "补齐候选构建已声明但缺失的 session export 目录。",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 0,
                    "latest_training_execution_confirmed": True,
                    "real_holdout_current_review_pool_available": True,
                    "real_holdout_current_review_pool_candidate_count": 0,
                    "real_holdout_current_review_pool_pending_count": 0,
                    "real_holdout_current_review_pool_invalid_approved_count": 0,
                    "real_holdout_current_review_pool_evaluation_ready": False,
                    "real_holdout_sync_orphaned_review_count": 3,
                    "real_holdout_unarchived_orphaned_review_count": 0,
                    "real_holdout_orphaned_review_archive_clear": True,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "attention"
    assert payload["summary"]["status"] == "attention"
    assert payload["summary"]["ready"] is False
    assert payload["scorecard_status"] == payload["summary"]["scorecard_status"]
    assert payload["status"] == payload["summary"]["status"]
    assert payload["ready"] == payload["summary"]["ready"]
    assert payload["ok"] is True
    assert payload["blocker_count"] == payload["summary"]["blocker_count"]
    assert payload["review_note_count"] == payload["summary"]["review_note_count"]
    persisted_payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert persisted_payload["scorecard_status"] == payload["scorecard_status"]
    assert persisted_payload["status"] == payload["status"]
    assert persisted_payload["ready"] == payload["ready"]
    assert persisted_payload["ok"] == payload["ok"]
    assert persisted_payload["blocker_count"] == payload["blocker_count"]
    assert any("源池本身不足" in item for item in payload["blockers"])
    layer_notes = [
        str(layer.get("note", ""))
        for layer in payload["evaluation_layers"].values()
        if isinstance(layer, dict)
    ]
    assert any("真实留出集性能评测" in note for note in layer_notes)
    assert any("Demo 留出集性能评测" in note for note in layer_notes)
    assert not any("真实 holdout" in note for note in layer_notes)
    assert not any("demo holdout" in note for note in layer_notes)
    assert payload["summary"]["synthetic_suite_case_count"] == 2
    assert payload["summary"]["demo_enterprise_case_count"] == 1
    assert payload["summary"]["real_holdout_performance_available"] is False
    assert payload["summary"]["real_holdout_source_sufficient"] is False
    assert payload["summary"]["real_holdout_target_unique_question_count"] == 40
    assert payload["summary"]["real_holdout_source_gap"] == 40
    assert payload["summary"]["real_approved_model_backed_unique_question_count"] == 1
    assert payload["summary"]["real_candidate_model_backed_unique_question_count"] == 0
    assert payload["summary"]["model_backed_unique_question_source"] == "approved_holdout_dataset"
    assert payload["summary"]["real_candidate_included_count"] == 0
    assert payload["summary"]["real_candidate_included_unique_question_count"] == 0
    assert payload["summary"]["real_candidate_skipped_non_model_backed_count"] == 50
    assert payload["summary"]["real_candidate_skipped_duplicate_count"] == 38
    assert payload["summary"]["real_invalid_derived_candidate_count"] == 2
    assert payload["summary"]["real_invalid_derived_candidate_reason_distribution"] == {
        "缺少来源分类字段": 1,
        "target_ir 不是对象": 1,
    }
    assert payload["summary"]["missing_session_export_dir_count"] == 1
    assert payload["summary"]["real_holdout_duplicate_question_count"] == 1
    assert payload["summary"]["real_context_bound_unique_question_count"] == 2
    assert payload["summary"]["real_standalone_ready_unique_question_count"] == 1
    assert (
        payload["summary"][
            "real_holdout_collection_plan_target_model_backed_unique_question_count"
        ]
        == 40
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_current_model_backed_unique_question_count"
        ]
        == 0
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
        ]
        == 40
    )
    assert (
        payload["summary"]["real_holdout_collection_plan_current_session_unique_question_count"]
        == 2
    )
    assert (
        payload["summary"]["real_holdout_collection_plan_session_only_smoke_target_record_count"]
        == 10
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
        ]
        == 10
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
        ]
        == 30
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ]
        is True
    )
    assert (
        payload["summary"][
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        ]
        is True
    )
    assert (
        payload["summary"]["real_holdout_collection_plan_candidate_refresh_can_clear_gap"]
        is False
    )
    holdout_gate = payload["operational_gates"]["holdout_source_sufficiency"]
    assert (
        holdout_gate["collection_plan"][
            "remaining_after_session_only_smoke_best_case_gap"
        ]
        == 30
    )
    assert payload["summary"]["real_holdout_current_review_pool_available"] is True
    assert payload["summary"]["real_holdout_current_review_pool_candidate_count"] == 0
    assert payload["summary"]["real_holdout_current_review_pool_pending_count"] == 0
    assert payload["summary"]["real_holdout_current_review_pool_invalid_approved_count"] == 0
    assert payload["summary"]["real_holdout_current_review_pool_evaluation_ready"] is False
    assert payload["summary"]["real_holdout_sync_orphaned_review_count"] == 3
    assert payload["summary"]["real_holdout_unarchived_orphaned_review_count"] == 0
    assert payload["summary"]["real_holdout_orphaned_review_archive_clear"] is True
    assert (
        payload["operational_gates"]["real_holdout_review_sync"][
            "current_review_pool_candidate_count"
        ]
        == 0
    )
    assert (
        payload["operational_gates"]["real_holdout_review_sync"][
            "current_review_pool_evaluation_ready"
        ]
        is False
    )
    rendered_markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert (
        "真实留出集模型驱动源问题: 当前候选池 `0` / 已批准评测集 `1` / "
        "合并来源 `已批准评测集`"
    ) in rendered_markdown
    assert "approved_holdout_dataset" not in rendered_markdown
    assert "真实派生候选无效记录: `2` / 原因: `缺少来源分类字段: 1, target_ir 不是对象: 1`" in rendered_markdown
    assert payload["summary"]["round9_intent_accuracy_baseline"] == 0.94
    assert payload["summary"]["round9_metric_accuracy_baseline"] == 0.92
    assert payload["summary"]["round9_over_clarification_rate_baseline"] == 0.04
    assert payload["summary"]["round9_mis_clarification_rate_baseline"] == 0.04
    assert payload["summary"]["synthetic_meets_round9_intent_metric_baseline"] is True
    assert payload["summary"]["synthetic_clarification_errors_below_round9"] is True
    assert payload["evaluation_layers"]["synthetic_suite"]["repair_activation_count"] == 1
    assert payload["evaluation_layers"]["synthetic_suite"]["execution_evaluated_case_count"] == 2
    assert payload["evaluation_layers"]["synthetic_suite"]["placeholder_input_count"] == 0
    assert payload["evaluation_layers"]["synthetic_suite"]["complex_sql_coverage"] == 0.5
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["compiler_contract_drift_case_rate"] == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["runtime_dependency_drift_case_rate"] == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["runtime_binding_repair_activation_rate"]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["operator_chain_repair_activation_rate"]
        == 0.0
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["stage_success_funnel"]["result_validation"]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["first_blocking_stage_rate"][
            "result_validation"
        ]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["first_blocking_stage_count"][
            "result_validation"
        ]
        == 1
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["failure_root_cause_rate"][
            "C-dependency-drift"
        ]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "repair_recovery_rate_by_failure_root_cause"
        ]["C-dependency-drift"]
        == 1.0
    )
    assert payload["evaluation_layers"]["synthetic_suite"]["plan_node_accuracy"] == 0.75
    assert payload["evaluation_layers"]["synthetic_suite"]["join_path_accuracy"] == 1.0
    assert payload["evaluation_layers"]["synthetic_suite"]["dependency_contract_accuracy"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["cross_step_input_accuracy"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["source_step_graph_accuracy"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["wrapper_chain_accuracy"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["post_node_chain_accuracy"] == 1.0
    assert payload["evaluation_layers"]["synthetic_suite"]["step_graph_accuracy"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["plan_segment_accuracy"] == 0.5
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["clarification_false_positive_rate"] == 0.0
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["clarification_false_negative_rate"] == 0.0
    )
    assert payload["evaluation_layers"]["synthetic_suite"]["clarification_mismatch_rate"] == 0.0
    assert payload["evaluation_layers"]["synthetic_suite"]["over_clarification_rate"] == 0.0
    assert payload["evaluation_layers"]["synthetic_suite"]["mis_clarification_rate"] == 0.0
    assert payload["evaluation_layers"]["synthetic_suite"]["window_case_rate"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["nested_operator_case_rate"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["avg_wrapper_chain_length"] == 1.0
    assert payload["evaluation_layers"]["synthetic_suite"]["avg_post_node_chain_length"] == 2.0
    assert "understanding_success_rate" in payload["evaluation_layers"]["synthetic_suite"]
    assert "planning_success_rate" in payload["evaluation_layers"]["synthetic_suite"]
    assert "compilation_success_rate" in payload["evaluation_layers"]["synthetic_suite"]
    assert "repair_success_rate" in payload["evaluation_layers"]["synthetic_suite"]
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_ir_preview_observed_case_count"] == 2
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_ir_preview_available_case_rate"]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_ir_preview_skipped_case_rate"] == 0.5
    )
    assert payload["evaluation_layers"]["synthetic_suite"]["sql_ir_preview_diff_case_rate"] == 0.5
    assert payload["evaluation_layers"]["synthetic_suite"]["sql_ir_preview_diff_clause_counts"] == {
        "select": 1,
        "order by": 1,
    }
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "sql_generation_provenance_observed_step_rate"
        ]
        == 0.75
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "sql_generation_dialect_observed_step_count"
        ]
        == 1
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "sql_generation_dialect_missing_step_count"
        ]
        == 1
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "sql_generation_dialect_observed_step_rate"
        ]
        == 0.5
    )
    assert payload["evaluation_layers"]["synthetic_suite"][
        "result_validation_failed_case_rate"
    ] == 0.5
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "result_validation_semantic_mismatch_case_rate"
        ]
        == 0.25
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "result_validation_empty_result_case_rate"
        ]
        == 0.25
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"][
            "avg_visualization_chart_dataset_ref_drift_count"
        ]
        == 0.5
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_result_match_rate_by_join_bucket"][
            "join_0"
        ]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_result_match_rate_by_operator_bucket"][
            "window"
        ]
        == 0.0
    )
    assert (
        payload["evaluation_layers"]["synthetic_suite"]["sql_result_match_rate_by_nested_bucket"][
            "wrapper_and_post"
        ]
        == 0.0
    )
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["fallback_case_count"] == 1
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["compiler_contract_drift_case_rate"]
        == 0.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"][
            "operator_chain_repair_activation_rate"
        ]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["stage_success_funnel"]["end_to_end"]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["first_blocking_stage_rate"]["pass"]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["failure_root_cause_rate"]["PASS"]
        == 1.0
    )
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["cte_case_rate"] == 1.0
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["plan_node_accuracy"] == 1.0
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["join_path_accuracy"] == 0.5
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["dependency_contract_accuracy"] == 1.0
    )
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["cross_step_input_accuracy"] == 1.0
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["source_step_graph_accuracy"] == 1.0
    )
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["wrapper_chain_accuracy"] == 1.0
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["post_node_chain_accuracy"] == 0.5
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["step_graph_accuracy"] == 1.0
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["plan_segment_accuracy"] == 1.0
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["nested_operator_case_rate"] == 1.0
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"][
            "sql_ir_preview_available_case_rate"
        ]
        == 1.0
    )
    assert payload["evaluation_layers"]["demo_enterprise_suite"]["avg_wrapper_chain_length"] == 2.0
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"]["avg_post_node_chain_length"] == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"][
            "sql_result_match_rate_by_join_bucket"
        ]["join_1"]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"][
            "sql_result_match_rate_by_operator_bucket"
        ]["cte+subquery"]
        == 1.0
    )
    assert (
        payload["evaluation_layers"]["demo_enterprise_suite"][
            "sql_result_match_rate_by_nested_bucket"
        ]["wrapper_only"]
        == 1.0
    )
    assert any("源池不足" in item for item in payload["review_notes"])
    assert any("重复问题" in item for item in payload["review_notes"])
    assert any("隐式过滤条件" in item for item in payload["review_notes"])
    assert any("独立可用" in item for item in payload["review_notes"])
    assert not any("当前 真实留出集" in item for item in payload["review_notes"])
    assert not any("源池 中" in item for item in payload["review_notes"])
    assert not any("独立可用 的" in item for item in payload["review_notes"])
    assert not any("的 真实留出集" in item for item in payload["review_notes"])
    assert not any("真实留出集 唯一问题" in item for item in payload["review_notes"])
    assert not any("standalone-ready" in item for item in payload["review_notes"])
    assert not any("历史审核记录已脱离当前候选池" in item for item in payload["blockers"])
    holdout_gap_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "刷新真实留出集候选池"
        ),
        None,
    )
    assert holdout_gap_action is not None
    assert "evaluation.holdout.build_real_holdout_candidates" in holdout_gap_action["command"]
    assert "真实留出集候选池" in holdout_gap_action["reason"]
    assert any(
        item["label"] == "补齐真实留出集会话导出"
        and "evaluation.training.session_training_export" in item["command"]
        and "--provider local" not in item["command"]
        for item in payload["recommended_actions"]
    )
    observability_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "处理评测观测门禁"
        ),
        None,
    )
    assert observability_action is not None
    assert "evaluation.reporting.release_scorecard" in observability_action["command"]
    assert "Trace 事件覆盖率" in observability_action["reason"]
    assert "trace_event_coverage" not in observability_action["reason"]
    python_commands = [
        item["command"]
        for item in payload["recommended_actions"]
        if "evaluation." in item["command"] or "tools/dev/" in item["command"]
    ]
    assert python_commands
    assert not [command for command in python_commands if ".venv/bin/python" in command]
    assert all("uv run --project apps/api python" in command for command in python_commands)
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    rendered_markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "真实源池采集计划: `目标 40 / 当前 0 / 剩余 40`" in rendered_markdown
    assert (
        "真实源池会话探测: `当前唯一问题 2 / 探测目标 10 / 最多新增 10 / 最好仍缺 30`"
        in rendered_markdown
    )
    assert (
        "真实源池采集判断: `需模型驱动会话导出 是 / 需继续补题 是 / 刷新候选可清除 否`"
        in rendered_markdown
    )


def test_release_scorecard_distinguishes_holdout_report_from_execution_performance(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    holdout_understanding_report = {
        "case_count": 2,
        "summary": {
            "completed_rate": 0.0,
            "planning_completed_rate": 1.0,
            "understanding_success_rate": 1.0,
            "execution_requested_case_count": 0,
            "execution_evaluated_case_count": 0,
            "non_execution_case_count": 2,
            "placeholder_input_count": 0,
            "intent_accuracy": 1.0,
            "metric_accuracy": 1.0,
            "dimension_accuracy": 1.0,
            "clarification_accuracy": 1.0,
            "strategy_accuracy": 1.0,
        },
        "cases": [
            {"id": "holdout_001", "planning_completed": True, "execution_requested": False},
            {"id": "holdout_002", "planning_completed": True, "execution_requested": False},
        ],
    }
    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps(_make_synthetic_eval_payload([_make_case("demo_001", "overview", "L1")])),
        encoding="utf-8",
    )
    real_holdout_eval.write_text(json.dumps(holdout_understanding_report), encoding="utf-8")
    demo_holdout_eval.write_text(json.dumps(holdout_understanding_report), encoding="utf-8")
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 2,
                    "demo_holdout_approved_count": 2,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "real_source_sufficient": True,
                    "demo_source_sufficient": True,
                    "model_backed_unique_question_count": 2,
                    "real_approved_duplicate_question_count": 0,
                    "demo_approved_duplicate_question_count": 0,
                    "real_context_bound_unique_question_count": 0,
                    "real_standalone_ready_unique_question_count": 2,
                }
            }
        ),
        encoding="utf-8",
    )
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 0,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["real_holdout_performance_available"] is True
    assert payload["summary"]["demo_holdout_performance_available"] is True
    assert payload["summary"]["real_holdout_execution_performance_available"] is False
    assert payload["summary"]["demo_holdout_execution_performance_available"] is False
    assert not any("只有已审核资产" in item for item in payload["review_notes"])
    assert any(
        "真实留出集独立报告均为 execute=false" in item
        for item in payload["review_notes"]
    )
    assert any(
        "Demo 留出集独立报告均为 execute=false" in item
        for item in payload["review_notes"]
    )
    assert not any("demo holdout" in item for item in payload["review_notes"])


def test_release_scorecard_reviews_holdout_execution_result_validation_failures(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    holdout_execution_report = {
        "case_count": 2,
        "summary": {
            "completed_rate": 1.0,
            "planning_completed_rate": 1.0,
            "understanding_success_rate": 1.0,
            "execution_requested_case_count": 2,
            "execution_evaluated_case_count": 2,
            "non_execution_case_count": 0,
            "placeholder_input_count": 0,
            "intent_accuracy": 1.0,
            "metric_accuracy": 1.0,
            "dimension_accuracy": 1.0,
            "clarification_accuracy": 1.0,
            "strategy_accuracy": 1.0,
            "result_validation_failed_case_count": 1,
            "result_validation_not_evaluated_case_count": 1,
            "result_validation_reason_counts": {
                "row_value_mismatch": 1,
                "reference_sql_failed": 1,
            },
        },
        "cases": [
            {
                "id": "holdout_001",
                "completed": True,
                "execution_requested": True,
                "execution_evaluated": True,
                "result_validation_status": "failed",
                "result_validation_reason": "row_value_mismatch",
            },
            {
                "id": "holdout_002",
                "completed": True,
                "execution_requested": True,
                "execution_evaluated": True,
                "result_validation_status": "not_evaluated",
                "result_validation_reason": "reference_sql_failed",
            },
        ],
    }
    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps(_make_synthetic_eval_payload([_make_case("demo_001", "overview", "L1")])),
        encoding="utf-8",
    )
    real_holdout_eval.write_text(json.dumps(holdout_execution_report), encoding="utf-8")
    demo_holdout_eval.write_text(json.dumps(holdout_execution_report), encoding="utf-8")
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 2,
                    "demo_holdout_approved_count": 2,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "real_source_sufficient": True,
                    "demo_source_sufficient": True,
                    "model_backed_unique_question_count": 2,
                    "real_approved_duplicate_question_count": 0,
                    "demo_approved_duplicate_question_count": 0,
                    "real_context_bound_unique_question_count": 0,
                    "real_standalone_ready_unique_question_count": 2,
                }
            }
        ),
        encoding="utf-8",
    )
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 0,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["real_holdout_execution_performance_available"] is True
    assert payload["summary"]["demo_holdout_execution_performance_available"] is True
    assert any(
        "真实留出集执行结果校验未通过" in item
        for item in payload["review_notes"]
    )
    assert any(
        "Demo 留出集执行结果校验未通过" in item
        for item in payload["review_notes"]
    )
    assert not any("demo holdout" in item for item in payload["review_notes"])
    assert any("reference_sql_failed" in item for item in payload["review_notes"])


# ---------------------------------------------------------------------------
# 分层评测测试支撑构造器
# ---------------------------------------------------------------------------


def _make_case(case_id: str, category: str, complexity: str, *, reference_sql: str = "") -> dict:
    """构造分层评测覆盖所需的最小 case 字典。"""
    return {
        "id": case_id,
        "question": f"test question for {case_id}",
        "completed": True,
        "metadata": {"category": category, "complexity": complexity},
        "expected": {
            "intent_type": "overview",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "requires_clarification": False,
            "strategy": "single_sql",
            "reference_sql": reference_sql,
        },
        "initial_status": "completed",
        "execution_requested": True,
        "execution_evaluated": True,
        "clarification_matched": True,
        "clarification_false_positive": False,
        "clarification_false_negative": False,
        "clarification_mismatch": False,
        "repair_attempt_count": 0,
    }


def _make_synthetic_eval_payload(cases: list[dict]) -> dict:
    """将 cases 包装为 synthetic_eval 形态，验证分层汇总契约。"""
    return {
        "case_count": len(cases),
        "summary": {
            "completed_rate": 1.0,
            "task_completion_rate": 1.0,
            "understanding_success_rate": 1.0,
            "planning_success_rate": 1.0,
            "compilation_success_rate": 1.0,
            "repair_success_rate": 1.0,
            "planning_completed_rate": 1.0,
            "execution_success_rate": 1.0,
            "execution_accuracy": 1.0,
            "sql_result_match_rate": 1.0,
            "end_to_end_accuracy": 1.0,
            "stage_success_funnel": {
                "understanding": 1.0,
                "planning": 1.0,
                "compilation": 1.0,
                "repair": 1.0,
                "execution": 1.0,
                "result_validation": 1.0,
                "end_to_end": 1.0,
            },
            "execution_requested_case_count": len(cases),
            "execution_evaluated_case_count": len(cases),
            "non_execution_case_count": 0,
            "placeholder_input_count": 0,
            "placeholder_input_rate": 0.0,
            "intent_accuracy": 1.0,
            "metric_accuracy": 1.0,
            "dimension_accuracy": 1.0,
            "clarification_accuracy": 1.0,
            "clarification_false_positive_rate": 0.0,
            "clarification_false_negative_rate": 0.0,
            "clarification_mismatch_rate": 0.0,
            "over_clarification_rate": 0.0,
            "mis_clarification_rate": 0.0,
            "strategy_accuracy": 1.0,
            "clarification_trigger_rate": 0.0,
            "clarification_completion_rate": 0.0,
            "avg_repair_attempt_count": 0.0,
            "repair_recovery_rate": 1.0,
            "compiler_contract_drift_case_rate": 0.0,
            "runtime_dependency_drift_case_rate": 0.0,
            "runtime_binding_repair_activation_rate": 0.0,
            "operator_chain_repair_activation_rate": 0.0,
            "failure_root_cause_rate": {"PASS": 1.0},
            "first_blocking_stage_rate": {"pass": 1.0},
            "first_blocking_stage_count": {"pass": len(cases)},
            "repair_recovery_rate_by_failure_root_cause": {"PASS": 1.0},
            "avg_required_table_count": 1.0,
            "avg_join_count": 0.0,
            "plan_node_accuracy": 0.0,
            "join_path_accuracy": 0.0,
            "dependency_contract_accuracy": 0.0,
            "cross_step_input_accuracy": 0.0,
            "source_step_graph_accuracy": 0.0,
            "wrapper_chain_accuracy": 0.0,
            "post_node_chain_accuracy": 0.0,
            "step_graph_accuracy": 0.0,
            "plan_segment_accuracy": 0.0,
            "complex_sql_coverage": 0.0,
            "multi_table_case_rate": 0.0,
            "having_case_rate": 0.0,
            "window_case_rate": 0.0,
            "cte_case_rate": 0.0,
            "subquery_case_rate": 0.0,
            "nested_operator_case_rate": 0.0,
            "avg_wrapper_chain_length": 0.0,
            "avg_post_node_chain_length": 0.0,
            "sql_result_match_rate_by_join_bucket": {},
            "sql_result_match_rate_by_operator_bucket": {},
            "sql_result_match_rate_by_nested_bucket": {},
        },
        "cases": cases,
    }


def _build_representative_cases() -> list[dict]:
    """构造代表性 case 集合，覆盖 L1、复杂 L2 和对比类 L2 分层。"""
    return [
        _make_case("overview_001", "overview", "L1"),
        _make_case("overview_002", "overview", "L1"),
        _make_case("ranking_001", "ranking", "L1"),
        _make_case("ranking_002", "ranking", "L1"),
        _make_case("anomaly_001", "anomaly", "L1"),
        _make_case("anomaly_002", "anomaly", "L1"),
        _make_case(
            "join_001", "join", "L2", reference_sql="SELECT a.id FROM t1 a JOIN t2 b ON a.id=b.id"
        ),
        _make_case(
            "cte_001", "cte", "L2", reference_sql="WITH cte AS (SELECT * FROM t1) SELECT * FROM cte"
        ),
        _make_case("comparison_001", "comparison", "L2"),
        _make_case("comparison_002", "comparison", "L2"),
    ]


# ---------------------------------------------------------------------------
# 分层评测应返回三个标准层
# ---------------------------------------------------------------------------


def test_build_stratified_evaluation_layers_returns_three_layers() -> None:
    cases = _build_representative_cases()
    synthetic_eval = _make_synthetic_eval_payload(cases)
    layers = _build_stratified_evaluation_layers(synthetic_eval)

    assert set(layers.keys()) == {"sme_full", "simple_l1", "complex_gate"}
    assert layers["sme_full"]["case_count"] == 10
    assert layers["simple_l1"]["case_count"] == 6
    assert layers["complex_gate"]["case_count"] == 2
    # 每个分层都必须保留完整 KPI 字段。
    for key in ("sme_full", "simple_l1", "complex_gate"):
        layer = layers[key]
        assert "understanding_success_rate" in layer
        assert "sql_result_match_rate" in layer
        assert "first_blocking_stage_rate" in layer


def test_stratified_layers_do_not_treat_missing_execution_flags_as_evaluated() -> None:
    case = _make_case("overview_legacy", "overview", "L1")
    case.pop("execution_requested")
    case.pop("execution_evaluated")

    layers = _build_stratified_evaluation_layers(_make_synthetic_eval_payload([case]))

    assert layers["sme_full"]["execution_requested_case_count"] == 0
    assert layers["sme_full"]["execution_evaluated_case_count"] == 0


def test_stratified_layers_compute_failure_root_cause_rate_from_cases() -> None:
    cases = [
        {**_make_case("overview_001", "overview", "L1"), "failure_root_cause": "PASS"},
        {
            **_make_case("ranking_001", "ranking", "L1"),
            "failure_root_cause": "V-visualization",
        },
        {
            **_make_case("anomaly_001", "anomaly", "L1"),
            "failure_root_cause": "I-insight",
        },
        {
            **_make_case("join_001", "join", "L2"),
            "failure_root_cause": "C-sql-generation",
        },
    ]

    layers = _build_stratified_evaluation_layers(_make_synthetic_eval_payload(cases))

    assert layers["sme_full"]["failure_root_cause_rate"] == {
        "C-sql-generation": 0.25,
        "I-insight": 0.25,
        "PASS": 0.25,
        "V-visualization": 0.25,
    }
    assert layers["simple_l1"]["failure_root_cause_rate"] == {
        "I-insight": 0.3333,
        "PASS": 0.3333,
        "V-visualization": 0.3333,
    }


# ---------------------------------------------------------------------------
# simple_l1 分层应按 L1 complexity 过滤
# ---------------------------------------------------------------------------


def test_simple_l1_layer_filters_by_complexity_l1() -> None:
    cases = _build_representative_cases()
    synthetic_eval = _make_synthetic_eval_payload(cases)
    layers = _build_stratified_evaluation_layers(synthetic_eval)
    l1_layer = layers["simple_l1"]

    assert l1_layer["case_count"] == 6
    # L1 回归基线应保留 5 个关键指标。
    baseline = l1_layer["l1_regression_baseline"]
    assert "understanding_success_rate" in baseline
    assert "planning_success_rate" in baseline
    assert "compilation_success_rate" in baseline
    assert "execution_success_rate" in baseline
    assert "sql_result_match_rate" in baseline


def test_stratified_layers_compute_sql_ir_preview_coverage_from_cases() -> None:
    cases = [
        {
            **_make_case("overview_001", "overview", "L1"),
            "sql_ir_preview_observed": True,
            "sql_ir_preview_available": True,
            "sql_ir_preview_status": "available",
            "sql_ir_preview_diff_step_count": 1,
            "sql_ir_preview_diff_clause_counts": {"select": 1},
        },
        {
            **_make_case("join_001", "join", "L2"),
            "sql_ir_preview_observed": True,
            "sql_ir_preview_available": False,
            "sql_ir_preview_status": "skipped",
            "sql_ir_preview_diff_step_count": 0,
        },
    ]

    layers = _build_stratified_evaluation_layers(_make_synthetic_eval_payload(cases))

    assert layers["sme_full"]["sql_ir_preview_observed_case_count"] == 2
    assert layers["sme_full"]["sql_ir_preview_available_case_rate"] == 0.5
    assert layers["sme_full"]["sql_ir_preview_skipped_case_rate"] == 0.5
    assert layers["sme_full"]["sql_ir_preview_diff_case_rate"] == 0.5
    assert layers["sme_full"]["sql_ir_preview_diff_clause_counts"] == {"select": 1}


def test_stratified_layers_compute_slot_decision_observability_from_cases() -> None:
    cases = [
        {
            **_make_case("overview_001", "overview", "L1"),
            "slot_decision_observed": True,
            "slot_decision_slot_count": 3,
            "slot_decision_evidence_count": 5,
            "slot_decision_low_confidence_slot_count": 1,
            "slot_decision_source_counts": {"heuristic": 2, "llm_candidate": 1},
            "arbitration_rejection_observed": True,
            "arbitration_rejection_event_count": 1,
            "arbitration_rejection_reason_counts": {"implicit_global_top_one": 1},
            "arbitration_rejection_slot_counts": {"result_limit": 1},
            "grounding_evidence_observed": True,
            "grounding_evidence_count": 6,
            "grounding_evidence_scope_counts": {"metric": 1, "dimension": 1, "time": 1},
            "grounding_evidence_status_counts": {"grounded": 3},
            "grounding_sensitive_field_count": 1,
            "grounding_role_scope_applied_filter_count": 1,
            "grounding_evidence_trimmed": False,
            "repair_taxonomy_observed": True,
            "repair_taxonomy_attempt_count": 1,
            "repair_taxonomy_failure_family_counts": {"schema_reference": 1},
            "repair_taxonomy_category_counts": {"missing_column": 1},
            "repair_taxonomy_layer_counts": {"semantic_fix": 1},
            "repair_taxonomy_retryable_count": 1,
            "repair_taxonomy_needs_user_input_count": 1,
            "native_slot_decision_consistency_observed": True,
            "native_slot_decision_checked_slot_count": 2,
            "native_slot_decision_consistent_slot_count": 2,
            "native_slot_decision_inconsistent_slot_count": 0,
            "native_slot_decision_inconsistent_slots": [],
            "slot_level_observed": True,
            "slot_level_evaluated_slot_count": 4,
            "slot_level_matched_slot_count": 4,
            "slot_level_mismatched_slots": [],
            "slot_level_details": {
                "metrics": {"matched": True},
                "dimensions": {"matched": True},
                "filters": {"matched": True},
                "metric_filters": {"matched": True},
            },
        },
        {
            **_make_case("join_001", "join", "L2"),
            "slot_decision_observed": False,
            "slot_decision_slot_count": 0,
            "slot_decision_evidence_count": 0,
            "slot_decision_low_confidence_slot_count": 0,
            "slot_decision_source_counts": {},
            "arbitration_rejection_observed": False,
            "arbitration_rejection_event_count": 0,
            "arbitration_rejection_reason_counts": {},
            "arbitration_rejection_slot_counts": {},
            "grounding_evidence_observed": False,
            "grounding_evidence_count": 0,
            "grounding_evidence_scope_counts": {},
            "grounding_evidence_status_counts": {},
            "grounding_sensitive_field_count": 0,
            "grounding_role_scope_applied_filter_count": 0,
            "grounding_evidence_trimmed": True,
            "repair_taxonomy_observed": False,
            "repair_taxonomy_attempt_count": 0,
            "repair_taxonomy_failure_family_counts": {},
            "repair_taxonomy_category_counts": {},
            "repair_taxonomy_layer_counts": {},
            "repair_taxonomy_retryable_count": 0,
            "repair_taxonomy_needs_user_input_count": 0,
            "native_slot_decision_consistency_observed": True,
            "native_slot_decision_checked_slot_count": 2,
            "native_slot_decision_consistent_slot_count": 1,
            "native_slot_decision_inconsistent_slot_count": 1,
            "native_slot_decision_inconsistent_slots": [{"slot": "metrics"}],
            "slot_level_observed": True,
            "slot_level_evaluated_slot_count": 5,
            "slot_level_matched_slot_count": 2,
            "slot_level_mismatched_slots": ["metrics", "time_range", "metric_filters"],
            "slot_level_details": {
                "metrics": {"matched": False},
                "dimensions": {"matched": True},
                "time_range": {"matched": False},
                "filters": {"matched": True},
                "metric_filters": {"matched": False},
            },
        },
    ]

    layers = _build_stratified_evaluation_layers(_make_synthetic_eval_payload(cases))
    layer = layers["sme_full"]

    assert layer["slot_decision_observed_case_count"] == 1
    assert layer["slot_decision_observed_case_rate"] == 0.5
    assert layer["avg_slot_decision_slot_count"] == 1.5
    assert layer["avg_slot_decision_evidence_count"] == 2.5
    assert layer["slot_decision_low_confidence_case_count"] == 1
    assert layer["slot_decision_low_confidence_case_rate"] == 0.5
    assert layer["slot_decision_low_confidence_slot_count"] == 1
    assert layer["slot_decision_source_counts"] == {"heuristic": 2, "llm_candidate": 1}
    assert layer["arbitration_rejection_observed_case_count"] == 1
    assert layer["arbitration_rejection_observed_case_rate"] == 0.5
    assert layer["arbitration_rejection_event_count"] == 1
    assert layer["arbitration_rejection_reason_counts"] == {"implicit_global_top_one": 1}
    assert layer["arbitration_rejection_slot_counts"] == {"result_limit": 1}
    assert layer["grounding_evidence_observed_case_count"] == 1
    assert layer["grounding_evidence_observed_case_rate"] == 0.5
    assert layer["avg_grounding_evidence_count"] == 3.0
    assert layer["grounding_evidence_scope_counts"] == {
        "dimension": 1,
        "metric": 1,
        "time": 1,
    }
    assert layer["grounding_evidence_status_counts"] == {"grounded": 3}
    assert layer["grounding_sensitive_field_case_count"] == 1
    assert layer["grounding_role_scope_applied_filter_count"] == 1
    assert layer["grounding_evidence_trimmed_case_count"] == 1
    assert layer["repair_taxonomy_observed_case_count"] == 1
    assert layer["repair_taxonomy_observed_case_rate"] == 0.5
    assert layer["repair_taxonomy_attempt_count"] == 1
    assert layer["repair_taxonomy_failure_family_counts"] == {"schema_reference": 1}
    assert layer["repair_taxonomy_category_counts"] == {"missing_column": 1}
    assert layer["repair_taxonomy_layer_counts"] == {"semantic_fix": 1}
    assert layer["repair_taxonomy_retryable_count"] == 1
    assert layer["repair_taxonomy_needs_user_input_count"] == 1
    assert layer["native_slot_decision_observed_case_count"] == 2
    assert layer["native_slot_decision_consistency_rate"] == 0.75
    assert layer["native_slot_decision_inconsistent_case_count"] == 1
    assert layer["native_slot_decision_inconsistent_slot_counts"] == {"metrics": 1}
    assert layer["slot_level_observed_case_count"] == 2
    assert layer["slot_level_match_rate"] == 0.6667
    assert layer["slot_level_mismatch_counts"] == {
        "metrics": 1,
        "time_range": 1,
        "metric_filters": 1,
    }
    assert layer["slot_level_match_rate_by_slot"] == {
        "metrics": 0.5,
        "dimensions": 1.0,
        "filters": 1.0,
        "metric_filters": 0.5,
        "time_range": 0.0,
    }
    assert layer["metrics_slot_match_rate"] == 0.5
    assert layer["dimensions_slot_match_rate"] == 1.0
    assert layer["time_range_slot_match_rate"] == 0.0
    assert layer["filters_slot_match_rate"] == 1.0
    assert layer["metric_filters_slot_match_rate"] == 0.5


def test_stratified_layers_compute_trusted_query_observability_from_cases() -> None:
    cases = [
        {
            **_make_case("overview_001", "overview", "L1"),
            "trace_event_observed": True,
            "trace_event_count": 2,
            "trace_failed_stage_count": 1,
            "trace_failed_stage_counts": {"execution": 1},
            "trace_failed_event_samples": [
                {
                    "trace_id": "trace-2",
                    "stage": "execution",
                    "status": "failed",
                    "message": "SQL execution failed",
                    "error_type": "SQLITE_ERROR",
                    "risk_flags": ["runtime_binding_drift"],
                }
            ],
            "trace_risk_flag_count": 1,
            "trace_stage_counts": {"grounding": 1, "execution": 1},
            "trace_status_counts": {"succeeded": 1, "failed": 1},
            "safety_decision_observed": True,
            "safety_decision_count": 1,
            "safety_decision_block_count": 1,
            "safety_visible_block_count": 1,
            "safety_block_explanation_required_count": 2,
            "safety_block_explanation_complete_count": 1,
            "safety_block_explanation_missing_field_counts": {"remediation": 1},
            "safety_policy_counts": {"sensitive_field": 1},
            "safety_risk_level_counts": {"high": 1},
            "normalized_repair_attempt_count": 2,
            "normalized_repair_success_count": 1,
            "normalized_repair_category_counts": {
                "operator_chain": 1,
                "schema_reference": 1,
            },
            "normalized_repair_error_source_counts": {"schema_reference": 1},
            "repair_attempt_contract_required_count": 2,
            "repair_attempt_contract_complete_count": 1,
            "repair_attempt_contract_missing_field_counts": {
                "confidence": 1,
                "error_source": 1,
            },
            "evidence_type_distribution": {
                "repair_attempts": 2,
                "safety_decisions": 1,
                "semantic_context": 1,
                "sql_generation_provenance": 2,
                "trace_events": 2,
            },
            "missing_evidence_distribution": {},
        },
        {
            **_make_case("join_001", "join", "L2"),
            "trace_event_observed": False,
            "trace_event_count": 0,
            "safety_decision_observed": False,
            "normalized_repair_attempt_count": 0,
            "repair_attempt_contract_required_count": 0,
            "repair_attempt_contract_complete_count": 0,
            "evidence_type_distribution": {},
            "missing_evidence_distribution": {
                "safety_decisions": 1,
                "semantic_context": 1,
                "sql_generation_provenance": 1,
                "trace_events": 1,
            },
        },
    ]

    layers = _build_stratified_evaluation_layers(_make_synthetic_eval_payload(cases))
    layer = layers["sme_full"]

    assert layer["trace_event_observed_case_count"] == 1
    assert layer["trace_event_observed_case_rate"] == 0.5
    assert layer["trace_event_count"] == 2
    assert layer["trace_failed_stage_count"] == 1
    assert layer["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert layer["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-2",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]
    assert layer["trace_risk_flag_count"] == 1
    assert layer["trace_stage_counts"] == {"execution": 1, "grounding": 1}
    assert layer["trace_status_counts"] == {"failed": 1, "succeeded": 1}
    assert layer["safety_decision_observed_case_count"] == 1
    assert layer["safety_decision_observed_case_rate"] == 0.5
    assert layer["safety_decision_block_count"] == 1
    assert layer["safety_visible_block_count"] == 1
    assert layer["safety_block_explanation_required_count"] == 2
    assert layer["safety_block_explanation_complete_count"] == 1
    assert layer["safety_block_explanation_coverage"] == 0.5
    assert layer["safety_block_explanation_missing_field_counts"] == {"remediation": 1}
    assert layer["safety_policy_counts"] == {"sensitive_field": 1}
    assert layer["safety_risk_level_counts"] == {"high": 1}
    assert layer["normalized_repair_attempt_count"] == 2
    assert layer["normalized_repair_success_count"] == 1
    assert layer["normalized_repair_category_counts"] == {
        "operator_chain": 1,
        "schema_reference": 1,
    }
    assert layer["repair_attempt_contract_required_count"] == 2
    assert layer["repair_attempt_contract_complete_count"] == 1
    assert layer["repair_attempt_contract_coverage"] == 0.5
    assert layer["repair_attempt_contract_missing_field_counts"] == {
        "confidence": 1,
        "error_source": 1,
    }
    assert layer["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 2,
        "trace_events": 2,
    }
    assert layer["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }


def test_observability_gates_flag_low_coverage_and_contract_risk() -> None:
    gates = _build_observability_gates(
        {
            "sme_full": {
                "case_count": 10,
                "trace_event_observed_case_rate": 0.5,
                "grounding_evidence_observed_case_rate": 0.5,
                "safety_decision_observed_case_rate": 0.5,
                "safety_block_explanation_coverage": 0.5,
                "repair_attempt_contract_coverage": 0.5,
                "repair_taxonomy_attempt_count": 1,
                "repair_taxonomy_failure_family_counts": {"unknown": 1},
                "trusted_observability_evidence_type_distribution": {
                    "trace_events": 5,
                    "safety_decisions": 5,
                },
                "trusted_observability_missing_evidence_distribution": {
                    "semantic_context": 5,
                    "sql_generation_provenance": 3,
                },
                "sql_ir_preview_diff_case_rate": 0.5,
                "sql_generation_provenance_observed_step_rate": 0.75,
                "sql_generation_dialect_observed_step_rate": 0.5,
                "result_validation_observed_case_rate": 0.5,
                "result_validation_failed_case_rate": 0.5,
                "result_validation_semantic_mismatch_case_rate": 0.2,
                "result_validation_empty_result_case_rate": 0.2,
                "result_quality_observed_case_rate": 0.5,
                "visualization_needs_review_case_count": 2,
                "insight_needs_review_case_count": 2,
                "insight_fallback_case_rate": 0.5,
                "failure_root_cause_rate": {
                    "PASS": 0.6,
                    "unknown": 0.2,
                    "V-visualization": 0.2,
                    "I-insight": 0.2,
                },
                "first_blocking_stage_rate": {
                    "pass": 0.6,
                    "unknown": 0.2,
                    "visualization": 0.2,
                },
            }
        },
        {
            "repair_activation_count": 2,
            "contract_gate_required_case_count": 4,
            "contract_gate_blocked_case_count": 1,
        },
    )

    assert gates["trace_event_coverage"]["status"] == "review"
    assert gates["trace_event_coverage"]["observed"] == 0.5
    assert gates["grounding_evidence_coverage"]["status"] == "review"
    assert gates["safety_decision_coverage"]["status"] == "review"
    assert gates["safety_decision_coverage"]["observed"] == 0.5
    assert gates["safety_block_explanation_coverage"]["status"] == "review"
    assert gates["safety_block_explanation_coverage"]["observed"] == 0.5
    assert gates["repair_attempt_contract_coverage"]["status"] == "review"
    assert gates["repair_attempt_contract_coverage"]["observed"] == 0.5
    assert gates["repair_taxonomy_coverage"]["observed"] == 0.5
    assert gates["repair_taxonomy_coverage"]["status"] == "review"
    assert gates["repair_unknown_family_rate"]["observed"] == 1.0
    assert gates["repair_unknown_family_rate"]["status"] == "review"
    assert gates["trusted_observability_evidence_completeness"]["status"] == "review"
    assert gates["trusted_observability_evidence_completeness"][
        "evidence_type_distribution"
    ] == {
        "safety_decisions": 5,
        "trace_events": 5,
    }
    assert gates["trusted_observability_evidence_completeness"][
        "missing_evidence_distribution"
    ] == {
        "semantic_context": 5,
        "sql_generation_provenance": 3,
    }
    assert gates["sql_ir_preview_diff_rate"]["status"] == "review"
    assert gates["sql_generation_provenance_step_coverage"]["observed"] == 0.75
    assert gates["sql_generation_provenance_step_coverage"]["status"] == "review"
    assert gates["sql_generation_dialect_coverage"]["observed"] == 0.5
    assert gates["sql_generation_dialect_coverage"]["status"] == "review"
    assert gates["result_validation_coverage"]["observed"] == 0.5
    assert gates["result_validation_coverage"]["status"] == "review"
    assert gates["result_validation_failed_rate"]["observed"] == 0.5
    assert gates["result_validation_failed_rate"]["status"] == "review"
    assert gates["result_validation_semantic_mismatch_rate"]["observed"] == 0.2
    assert gates["result_validation_semantic_mismatch_rate"]["status"] == "review"
    assert gates["result_validation_empty_result_rate"]["observed"] == 0.2
    assert gates["result_validation_empty_result_rate"]["status"] == "review"
    assert gates["failure_root_cause_unknown_rate"]["observed"] == 0.2
    assert gates["failure_root_cause_unknown_rate"]["status"] == "review"
    assert gates["first_blocking_stage_unknown_rate"]["observed"] == 0.2
    assert gates["first_blocking_stage_unknown_rate"]["status"] == "review"
    assert gates["contract_gate_blocker_rate"]["observed"] == 0.25
    assert gates["contract_gate_blocker_rate"]["status"] == "review"
    assert gates["result_quality_coverage"]["status"] == "review"
    assert gates["visualization_needs_review_rate"]["observed"] == 0.2
    assert gates["visualization_needs_review_rate"]["status"] == "review"
    assert gates["insight_needs_review_rate"]["observed"] == 0.2
    assert gates["insight_needs_review_rate"]["status"] == "review"
    assert gates["insight_fallback_rate"]["status"] == "review"
    assert "洞察回退比例" in gates["insight_fallback_rate"]["message"]
    assert "fallback" not in gates["insight_fallback_rate"]["message"]
    assert gates["visualization_trace_failure_rate"]["observed"] == 0.2
    assert gates["visualization_trace_failure_rate"]["status"] == "review"
    assert gates["insight_trace_failure_rate"]["observed"] == 0.2
    assert gates["insight_trace_failure_rate"]["status"] == "review"
    gate_display_text = "\n".join(
        "\n".join(str(gate.get(field, "")) for field in ("message", "threshold"))
        for gate in gates.values()
    )
    assert "结果质量覆盖率" in gate_display_text
    assert "结果验证覆盖率" in gate_display_text
    assert "失败根因未知占比" in gate_display_text
    assert "首个阻塞阶段未知占比" in gate_display_text
    assert "修复分类" in gate_display_text
    assert "SQL 生成来源" in gate_display_text
    assert "SQL 生成方言" in gate_display_text
    assert "契约门禁" in gate_display_text
    assert "无缺失可信证据类型" in gate_display_text
    assert "0 个被阻断契约门禁" in gate_display_text
    for raw_fragment in (
        "result quality",
        "result validation",
        "unknown failure root cause",
        "unknown first blocking stage",
        "repair taxonomy",
        "unknown failure family",
        "trusted evidence",
        "SQL generation provenance",
        "SQL generation dialect",
        "result matched",
        "contract gate",
        "contract gates",
        "trusted evidence types",
        "SQL IR preview",
        "fallback",
        "trace/semantic/safety/repair/SQL generation",
    ):
        assert raw_fragment not in gate_display_text


def test_observability_gates_use_clear_pass_messages_when_thresholds_pass() -> None:
    gates = _build_observability_gates(
        {
            "sme_full": {
                "case_count": 10,
                "trace_event_observed_case_rate": 1.0,
                "grounding_evidence_observed_case_rate": 1.0,
                "safety_decision_observed_case_rate": 1.0,
                "safety_block_explanation_coverage": 1.0,
                "repair_attempt_contract_coverage": 1.0,
                "repair_taxonomy_attempt_count": 1,
                "repair_taxonomy_failure_family_counts": {"compilation": 1},
                "trusted_observability_evidence_type_distribution": {
                    "trace_events": 10,
                    "safety_decisions": 10,
                    "semantic_context": 10,
                    "sql_generation_provenance": 10,
                },
                "trusted_observability_missing_evidence_distribution": {},
                "sql_ir_preview_diff_case_rate": 0.0,
                "sql_generation_provenance_observed_step_rate": 1.0,
                "sql_generation_dialect_observed_step_rate": 1.0,
                "result_validation_observed_case_rate": 1.0,
                "result_validation_failed_case_rate": 0.0,
                "result_validation_semantic_mismatch_case_rate": 0.0,
                "result_validation_empty_result_case_rate": 0.0,
                "result_quality_observed_case_rate": 1.0,
                "visualization_needs_review_case_count": 0,
                "insight_needs_review_case_count": 0,
                "insight_fallback_case_rate": 0.0,
                "failure_root_cause_rate": {"PASS": 1.0},
                "first_blocking_stage_rate": {"pass": 1.0},
            }
        },
        {
            "repair_activation_count": 1,
            "contract_gate_required_case_count": 4,
            "contract_gate_blocked_case_count": 0,
        },
    )

    assert all(gate["status"] == "pass" for gate in gates.values())
    assert all(
        gate["message"] == "该观测门禁已达到发布阈值。"
        for gate in gates.values()
    )


def test_release_scorecard_blocks_when_runtime_feedback_result_quality_needs_review(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 50,
                    "runtime_feedback_result_quality_feedback_record_count": 5,
                    "runtime_feedback_result_quality_needs_review_record_count": 2,
                    "runtime_feedback_result_quality_review_action_record_count": 1,
                    "runtime_feedback_result_quality_review_clear": False,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "attention"
    assert payload["summary"]["runtime_feedback_result_quality_feedback_record_count"] == 5
    assert payload["summary"]["runtime_feedback_result_quality_needs_review_record_count"] == 2
    assert payload["summary"]["runtime_feedback_result_quality_review_action_record_count"] == 1
    assert payload["summary"]["runtime_feedback_result_quality_review_clear"] is False
    result_quality_gate = payload["operational_gates"]["runtime_feedback_result_quality"]
    assert result_quality_gate["status"] == "review"
    assert result_quality_gate["result_quality_needs_review_count"] == 2
    assert result_quality_gate["quarantined_needs_review_count"] == 0
    assert result_quality_gate["result_quality_review_clear"] is False
    assert result_quality_gate["result_quality_quarantine_clear"] is True
    assert any("结果质量" in item for item in payload["blockers"])
    assert "运行反馈结果质量待复核: `2`" in output_path.with_suffix(
        ".md"
    ).read_text(encoding="utf-8")
    assert "Runtime feedback result quality needs-review" not in output_path.with_suffix(
        ".md"
    ).read_text(encoding="utf-8")


def test_release_scorecard_blocks_when_runtime_feedback_gap_has_blockers(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 1,
                    "runtime_feedback_gap_blocker_count": 2,
                    "runtime_feedback_gap_blockers": [
                        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                    ],
                    "runtime_feedback_trusted_observability_observed_record_count": 1,
                    "runtime_feedback_trusted_observability_observed_rate": 1.0,
                    "runtime_feedback_trusted_observability_missing_record_count": 0,
                    "runtime_feedback_trusted_observability_coverage_clear": True,
                    "runtime_feedback_result_quality_feedback_record_count": 1,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 0,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "attention"
    assert payload["summary"]["runtime_feedback_gap_blocker_count"] == 2
    assert any("运行反馈目标为 50 条" in item for item in payload["blockers"])
    assert any("偏好反馈目标为 10 条" in item for item in payload["blockers"])
    assert not any("preference 目标为 10 条" in item for item in payload["blockers"])
    gap_action = next(
        item
        for item in payload["recommended_actions"]
        if item["label"] == "补齐运行反馈采集缺口"
    )
    assert gap_action["command"] == "GET /api/runtime-feedback/export/runtime_feedback_gap_report"
    assert "剩余偏好/修订标签" in gap_action["reason"]
    assert "preference/revision" not in gap_action["reason"]
    assert "training ops" not in gap_action["reason"]
    assert "release scorecard" not in gap_action["reason"]
    assert "运行反馈采集阻塞项: `2`" in output_path.with_suffix(
        ".md"
    ).read_text(encoding="utf-8")


def test_release_scorecard_blocks_when_runtime_feedback_export_db_refresh_failed(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 55,
                    "runtime_feedback_gap_blocker_count": 0,
                    "runtime_feedback_provider_mix_ready": True,
                    "runtime_feedback_model_backed_record_count": 10,
                    "runtime_feedback_target_model_backed_record_count": 10,
                    "runtime_feedback_remaining_model_backed_record_count": 0,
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
                    "runtime_feedback_trusted_observability_observed_record_count": 55,
                    "runtime_feedback_trusted_observability_observed_rate": 1.0,
                    "runtime_feedback_trusted_observability_missing_record_count": 0,
                    "runtime_feedback_trusted_observability_coverage_clear": True,
                    "runtime_feedback_training_pack_trusted_observability_coverage_clear": True,
                    "runtime_feedback_result_quality_feedback_record_count": 55,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 0,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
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
    assert summary["runtime_feedback_export_record_count"] == 55
    assert summary["runtime_feedback_export_preference_record_count"] == 55
    assert summary["runtime_feedback_export_revision_record_count"] == 14
    assert summary["scorecard_status"] == "attention"

    export_gate = payload["operational_gates"]["runtime_feedback_export_refresh"]
    assert export_gate["status"] == "review"
    assert export_gate["db_refresh_ok"] is False
    assert export_gate["error_type"] == "OperationalError"
    assert export_gate["system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert "system_database_url" not in export_gate
    assert any("运行反馈导出未从系统库刷新" in item for item in payload["blockers"])
    db_refresh_action = next(
        item
        for item in payload["recommended_actions"]
        if item["label"] == "恢复系统库并重刷运行反馈导出"
    )
    assert "evaluation.feedback.refresh_runtime_feedback_assets" in db_refresh_action["command"]
    assert "系统库" in db_refresh_action["reason"]

    serialized = json.dumps(payload, ensure_ascii=False)
    assert "System database unavailable" not in serialized
    assert "existing runtime feedback artifacts" not in serialized
    assert "insightsql:***" in serialized
    assert "insightsql:secret" not in serialized
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈导出系统库刷新: `否`" in markdown
    assert "运行反馈导出记录: `55` / `偏好 55` / `修订 14`" in markdown


def test_release_scorecard_reviews_when_runtime_feedback_provider_mix_is_not_ready(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(
        json.dumps(
            {
                "summary": {
                    "real_source_sufficient": False,
                    "real_source_gap": 35,
                    "model_backed_unique_question_count": 5,
                    "real_standalone_ready_unique_question_count": 5,
                    "real_standalone_ready_source_gap": 35,
                },
                "recommended_actions": [
                    {
                        "label": "采集模型驱动查询会话并刷新导出",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=local_api "
                            "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
                            "uv run --project apps/api python "
                            "tools/dev/run_runtime_feedback_smoke.py "
                            "--target-records 10 --negative-records 0 "
                            "--require-model-backed --session-only --refresh-assets"
                        ),
                        "reason": "通过真实查询会话接口采集模型驱动会话并刷新会话理解导出。",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 50,
                    "runtime_feedback_gap_blocker_count": 0,
                    "runtime_feedback_provider_mix_ready": False,
                    "runtime_feedback_model_backed_record_count": 2,
                    "runtime_feedback_target_model_backed_record_count": 10,
                    "runtime_feedback_remaining_model_backed_record_count": 8,
                    "runtime_feedback_collection_plan_queued_session_candidate_count": 2,
                    "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 0,
                    "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 2,
                    "runtime_feedback_collection_plan_requires_new_sessions": False,
                    "runtime_feedback_collection_plan_minimum_new_session_count": 0,
                    "runtime_feedback_collection_plan_requires_model_backed_sessions": True,
                    "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": 10,
                    "runtime_feedback_collection_plan_remaining_record_count": 0,
                    "runtime_feedback_collection_plan_remaining_preference_count": 0,
                    "runtime_feedback_collection_plan_remaining_revision_count": 0,
                    "runtime_feedback_collection_plan_needs_preference_labels": False,
                    "runtime_feedback_collection_plan_needs_revision_labels": False,
                    "runtime_feedback_trusted_observability_observed_record_count": 50,
                    "runtime_feedback_trusted_observability_observed_rate": 1.0,
                    "runtime_feedback_trusted_observability_missing_record_count": 0,
                    "runtime_feedback_trusted_observability_coverage_clear": True,
                    "runtime_feedback_result_quality_feedback_record_count": 50,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 0,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        runtime_feedback_model_backed_preflight={
            "ready": False,
            "backend_mode": "local_api",
            "local_configured": True,
            "local_reachable": False,
            "local_model": "xiyan_sql_qwencoder_7b",
            "local_selected_model_available": False,
            "local_project_ready": False,
            "local_supports_chat_completions": False,
            "remote_api_configured": False,
            "remote_api_host": "api.example.test",
            "remote_api_base_path": "/v1",
            "remote_api_model": "provider/model-a",
            "remote_api_http_status_code": 403,
            "remote_api_error_code": 30001,
            "remote_api_error_message": "Sorry, your account balance is insufficient",
            "message": (
                "远程 API chat completions 预检失败：HTTP 403，"
                "provider code=30001，provider message=Sorry, your account balance is insufficient。"
            ),
        },
        runtime_feedback_smoke_database_url=(
            "sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
        ),
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "attention"
    assert payload["summary"]["runtime_feedback_provider_mix_ready"] is False
    collection_gap_gate = payload["operational_gates"]["runtime_feedback_collection_gap"]
    assert collection_gap_gate["message"] == (
        "运行反馈采集规模、偏好反馈与修订反馈缺口均已清除。"
    )
    assert "偏好反馈 与 修订反馈" not in collection_gap_gate["message"]
    assert collection_gap_gate["collection_plan"] == {
        "queued_session_candidate_count": 2,
        "model_backed_queued_session_candidate_count": 0,
        "non_model_backed_queued_session_candidate_count": 2,
        "requires_new_sessions": False,
        "minimum_new_session_count": 0,
        "requires_model_backed_sessions": True,
        "minimum_new_model_backed_session_count": 10,
        "remaining_record_count": 0,
        "remaining_preference_count": 0,
        "remaining_revision_count": 0,
        "needs_preference_labels": False,
        "needs_revision_labels": False,
    }
    provider_mix_gate = payload["operational_gates"]["runtime_feedback_provider_mix"]
    assert provider_mix_gate["status"] == "review"
    assert provider_mix_gate["provider_mix_ready"] is False
    assert provider_mix_gate["model_backed_record_count"] == 2
    assert provider_mix_gate["target_model_backed_record_count"] == 10
    assert provider_mix_gate["remaining_model_backed_record_count"] == 8
    assert payload["summary"]["runtime_feedback_model_backed_record_count"] == 2
    assert payload["summary"]["runtime_feedback_target_model_backed_record_count"] == 10
    assert payload["summary"]["runtime_feedback_remaining_model_backed_record_count"] == 8
    assert payload["summary"]["runtime_feedback_collection_plan_queued_session_candidate_count"] == 2
    assert (
        payload["summary"][
            "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ]
        == 0
    )
    assert (
        payload["summary"][
            "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        ]
        == 2
    )
    assert payload["summary"]["runtime_feedback_collection_plan_requires_new_sessions"] is False
    assert (
        payload["summary"][
            "runtime_feedback_collection_plan_requires_model_backed_sessions"
        ]
        is True
    )
    assert (
        payload["summary"][
            "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
        ]
        == 10
    )
    assert payload["summary"]["runtime_feedback_model_backed_preflight_ready"] is False
    model_preflight_gate = payload["operational_gates"][
        "runtime_feedback_model_backed_preflight"
    ]
    assert model_preflight_gate["status"] == "review"
    assert model_preflight_gate["backend_mode"] == "local_api"
    assert model_preflight_gate["local_reachable"] is False
    assert model_preflight_gate["local_model"] == "xiyan_sql_qwencoder_7b"
    assert model_preflight_gate["local_selected_model_available"] is False
    assert model_preflight_gate["local_project_ready"] is False
    assert model_preflight_gate["local_supports_chat_completions"] is False
    assert model_preflight_gate["remote_api_configured"] is False
    assert model_preflight_gate["remote_api_reachable"] is None
    assert model_preflight_gate["remote_api_http_status_code"] == 403
    assert model_preflight_gate["remote_api_error_code"] == 30001
    assert model_preflight_gate["remediation_hint"] == (
        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        payload["summary"]["runtime_feedback_model_backed_preflight_remediation_hint"]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert (
        payload["summary"]["runtime_feedback_model_backed_preflight_local_model"]
        == "xiyan_sql_qwencoder_7b"
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_local_selected_model_available"
        ]
        is False
    )
    assert (
        payload["summary"]["runtime_feedback_model_backed_preflight_local_project_ready"]
        is False
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_local_supports_chat_completions"
        ]
        is False
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_remote_api_configured"
        ]
        is False
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_remote_api_reachable"
        ]
        is None
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ]
        == 403
    )
    assert (
        payload["summary"][
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    allowed_remote_status_keys = {"remote_api_configured", "remote_api_reachable"}
    allowed_remote_status_keys = {
        *allowed_remote_status_keys,
        "remote_api_http_status_code",
        "remote_api_error_code",
    }
    assert {
        key for key in model_preflight_gate if key.startswith("remote_api_")
    } <= allowed_remote_status_keys
    allowed_summary_remote_status_keys = {
        "runtime_feedback_model_backed_preflight_remote_api_configured",
        "runtime_feedback_model_backed_preflight_remote_api_reachable",
        "runtime_feedback_model_backed_preflight_remote_api_http_status_code",
        "runtime_feedback_model_backed_preflight_remote_api_error_code",
    }
    assert not any(
        key.startswith("runtime_feedback_model_backed_preflight_remote_api_")
        and key not in allowed_summary_remote_status_keys
        for key in payload["summary"]
    )
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    persisted_payload = output_path.read_text(encoding="utf-8")
    for serialized in (serialized_payload, persisted_payload):
        assert "remote_api_host" not in serialized
        assert "remote_api_base_path" not in serialized
        assert "remote_api_model" not in serialized
        assert "remote_api_error_message" not in serialized
        assert "api.example.test" not in serialized
        assert "provider/model-a" not in serialized
        assert "Sorry, your account balance is insufficient" not in serialized
        assert "供应商错误码" not in serialized
        assert "供应商错误信息" not in serialized
    assert any("模型驱动运行预检未通过" in item for item in payload["blockers"])
    assert not any("model-backed runtime" in item for item in payload["blockers"])
    assert any("模型驱动" in item for item in payload["review_notes"])
    assert not any("model-backed" in item for item in payload["review_notes"])
    human_preflight_texts = [
        *payload["blockers"],
        *payload["review_notes"],
        *(item["reason"] for item in payload["recommended_actions"]),
    ]
    assert any("远程 API 对话补全预检失败：HTTP 403" in item for item in human_preflight_texts)
    assert any("远程 API 错误码 30001" in item for item in human_preflight_texts)
    assert not any("Sorry, your account balance is insufficient" in item for item in human_preflight_texts)
    assert not any("供应商错误码" in item for item in human_preflight_texts)
    assert not any("供应商错误信息" in item for item in human_preflight_texts)
    assert not any("。；" in item for item in human_preflight_texts)
    rendered_markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈模型预检远程 API 状态码: `403`" in rendered_markdown
    assert "运行反馈模型预检远程 API 错误码: `30001`" in rendered_markdown
    local_llm_start_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "启动本地模型服务"
        ),
        None,
    )
    assert local_llm_start_action is not None
    assert local_llm_start_action["command"] == "make start-local-llm-vllm"
    assert "tools/dev/run_local_llm_vllm.sh" in local_llm_start_action["reason"]
    assert "xiyan_sql_qwencoder_7b" in local_llm_start_action["reason"]
    local_llm_verify_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "验证本地模型服务"
        ),
        None,
    )
    assert local_llm_verify_action is not None
    assert local_llm_verify_action["command"] == "make verify-local-llm"
    assert "tools/dev/verify_local_llm.sh" in local_llm_verify_action["reason"]
    assert any(
        item["label"] == "采集模型驱动运行反馈"
        and "run_runtime_feedback_smoke.py" in item["command"]
        and "INSIGHTSQL_LLM_BACKEND=local_api" in item["command"]
        and "local_hybrid_api" not in item["command"]
        and "--system-database-url sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
        in item["command"]
        and "--require-model-backed" in item["command"]
        for item in payload["recommended_actions"]
    )
    runtime_feedback_collection_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "采集模型驱动运行反馈"
        ),
        None,
    )
    assert runtime_feedback_collection_action is not None
    assert "真实查询会话路由" in runtime_feedback_collection_action["reason"]
    assert "训练运营" in runtime_feedback_collection_action["reason"]
    assert "发布评分卡" in runtime_feedback_collection_action["reason"]
    assert "query-session" not in runtime_feedback_collection_action["reason"]
    assert "training ops" not in runtime_feedback_collection_action["reason"]
    assert "release scorecard" not in runtime_feedback_collection_action["reason"]
    assert "后端 通过真实" not in runtime_feedback_collection_action["reason"]
    assert "真实 查询会话接口" not in runtime_feedback_collection_action["reason"]
    assert "接口 采集" not in runtime_feedback_collection_action["reason"]
    assert "刷新 运行反馈" not in runtime_feedback_collection_action["reason"]
    holdout_model_backed_collection_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "采集模型驱动查询会话并刷新导出"
        ),
        None,
    )
    assert holdout_model_backed_collection_action is not None
    assert "需先修复模型驱动运行预检" in holdout_model_backed_collection_action[
        "reason"
    ]
    model_backed_runtime_actions = [
        item
        for item in payload["recommended_actions"]
        if "--require-model-backed" in item["command"]
    ]
    assert model_backed_runtime_actions
    assert all(
        "需先修复模型驱动运行预检" in item["reason"]
        for item in model_backed_runtime_actions
    )
    preflight_repair_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "修复模型驱动运行预检"
        ),
        None,
    )
    assert preflight_repair_action is not None
    assert (
        "evaluation.workflows.refresh_training_ops_assets"
        in preflight_repair_action["command"]
    )
    assert "INSIGHTSQL_LLM_BACKEND=local_api" in preflight_repair_action["command"]
    assert (
        "--runtime-feedback-smoke-database-url "
        "sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
    ) in preflight_repair_action["command"]
    assert "远程 API 对话补全预检失败：HTTP 403" in preflight_repair_action["reason"]
    assert "远程 API 错误码 30001" in preflight_repair_action["reason"]
    assert "账户余额或额度不足" in preflight_repair_action["reason"]
    assert "先修复模型驱动供应商可达性" in preflight_repair_action["reason"]
    assert "发布评分卡预检证据" in preflight_repair_action["reason"]
    assert "先修复 模型驱动" not in preflight_repair_action["reason"]
    assert "发布评分卡 预检证据" not in preflight_repair_action["reason"]
    action_labels = [item["label"] for item in payload["recommended_actions"]]
    assert action_labels.index("启动本地模型服务") < action_labels.index(
        "验证本地模型服务"
    )
    assert action_labels.index("验证本地模型服务") < action_labels.index(
        "修复模型驱动运行预检"
    )
    assert action_labels.index("修复模型驱动运行预检") < action_labels.index(
        "采集模型驱动运行反馈"
    )
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈模型来源就绪: `否`" in markdown
    assert "INSIGHTSQL_LLM_BACKEND='本地/API 路由'" in markdown
    assert "INSIGHTSQL_LLM_BACKEND=local_api" not in markdown
    assert "INSIGHTSQL_LLM_BACKEND=<本地/API 路由>" not in markdown
    assert "运行反馈来源组合尚未就绪" in markdown
    assert "运行反馈来源组合 尚未" not in markdown
    assert "model-backed runtime" not in markdown
    assert "provider code" not in markdown
    assert "provider message" not in markdown
    assert "Sorry, your account balance is insufficient" not in markdown
    assert "供应商错误码" not in markdown
    assert "供应商错误信息" not in markdown


def test_release_scorecard_reviews_when_runtime_feedback_lacks_trusted_observability(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 10,
                    "runtime_feedback_trusted_observability_observed_record_count": 6,
                    "runtime_feedback_trusted_observability_observed_rate": 0.6,
                    "runtime_feedback_trusted_observability_evidence_type_distribution": {
                        "semantic_context": 4,
                        "trace_events": 6,
                    },
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 8,
                        "semantic_schema_warning_count": 2,
                    },
                    "runtime_feedback_trusted_observability_trace_failure_record_count": 1,
                    "runtime_feedback_trusted_observability_trace_failure_samples": [
                        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR"
                    ],
                    "runtime_feedback_result_quality_feedback_record_count": 5,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 2,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "review"
    assert (
        payload["summary"]["runtime_feedback_trusted_observability_observed_record_count"]
        == 6
    )
    assert payload["summary"]["runtime_feedback_trusted_observability_observed_rate"] == 0.6
    assert payload["summary"][
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 4,
        "trace_events": 6,
    }
    assert payload["summary"][
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 8,
        "semantic_schema_warning_count": 2,
    }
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
    gate = payload["operational_gates"]["runtime_feedback_trusted_observability"]
    assert gate["status"] == "review"
    assert gate["observed"] == 0.6
    assert gate["threshold"] == "运行反馈样本可信观测覆盖率 >= 0.95"
    assert "runtime feedback records" not in gate["threshold"]
    assert gate["observed_count"] == 6
    assert gate["record_count"] == 10
    assert gate["evidence_type_distribution"] == {
        "semantic_context": 4,
        "trace_events": 6,
    }
    assert gate["semantic_evidence_count_distribution"] == {
        "semantic_matched_metric_count": 8,
        "semantic_schema_warning_count": 2,
    }
    assert gate["trace_failure_record_count"] == 1
    assert gate["trace_failure_samples"] == [
        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR"
    ]
    assert any("运行反馈可信观测覆盖率" in item for item in payload["review_notes"])
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈可信观测覆盖率: `0.6`" in markdown
    assert "runtime feedback records" not in markdown
    assert (
        "运行反馈可信观测证据类型: "
        "`Trace 事件: 6 · 语义上下文: 4`"
        in output_path.with_suffix(".md").read_text(encoding="utf-8")
    )
    assert (
        "运行反馈可信观测语义证据: "
        "`命中指标: 8 · Schema 告警: 2`"
        in output_path.with_suffix(".md").read_text(encoding="utf-8")
    )
    assert "运行反馈可信观测失败轨迹记录: `1`" in output_path.with_suffix(".md").read_text(
        encoding="utf-8"
    )


def test_release_scorecard_reviews_when_runtime_feedback_gap_has_missing_trusted_observability(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 50,
                    "runtime_feedback_trusted_observability_observed_record_count": 48,
                    "runtime_feedback_trusted_observability_missing_record_count": 2,
                    "runtime_feedback_trusted_observability_observed_rate": 0.96,
                    "runtime_feedback_trusted_observability_coverage_clear": False,
                    "runtime_feedback_trusted_observability_evidence_type_distribution": {
                        "semantic_context": 48,
                        "trace_events": 48,
                    },
                    "runtime_feedback_trusted_observability_missing_evidence_distribution": {
                        "repair_attempts": 2,
                        "sql_generation_provenance": 2,
                    },
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 48,
                        "semantic_schema_warning_count": 2,
                    },
                    "runtime_feedback_result_quality_feedback_record_count": 5,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 2,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    gate = payload["operational_gates"]["runtime_feedback_trusted_observability"]
    assert gate["status"] == "review"
    assert gate["observed"] == 0.96
    assert gate["missing_count"] == 2
    assert gate["coverage_clear"] is False
    assert gate["missing_evidence_distribution"] == {
        "repair_attempts": 2,
        "sql_generation_provenance": 2,
    }
    assert payload["summary"]["runtime_feedback_trusted_observability_missing_record_count"] == 2
    assert payload["summary"]["runtime_feedback_trusted_observability_coverage_clear"] is False
    assert payload["summary"][
        "runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "sql_generation_provenance": 2,
    }
    assert any("2 条" in item and "可信观测" in item for item in payload["review_notes"])
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈可信观测缺失记录: `2`" in markdown
    assert "运行反馈可信观测准入: `否`" in markdown
    assert "运行反馈可信观测缺失证据: `SQL 生成证据: 2 · 修复尝试: 2`" in markdown
    assert "Runtime feedback trusted observability missing records" not in markdown


def test_release_scorecard_reviews_when_training_pack_has_missing_trusted_observability(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 50,
                    "runtime_feedback_trusted_observability_observed_record_count": 50,
                    "runtime_feedback_trusted_observability_missing_record_count": 0,
                    "runtime_feedback_trusted_observability_observed_rate": 1.0,
                    "runtime_feedback_trusted_observability_coverage_clear": True,
                    "runtime_feedback_training_pack_trusted_observability_coverage_clear": False,
                    "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": {
                        "semantic_context": 20,
                        "trace_events": 20,
                    },
                    "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": {
                        "sql_generation_provenance": 2,
                    },
                    "runtime_feedback_training_pack_trusted_observability_review_action_distribution": {
                        "fill_sql_generation_provenance": 2,
                    },
                    "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 20,
                    },
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": 2,
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": [
                        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
                    ],
                    "runtime_feedback_result_quality_feedback_record_count": 5,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 2,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_result_quality_quarantine_clear": True,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    runtime_gate = payload["operational_gates"]["runtime_feedback_trusted_observability"]
    training_pack_gate = payload["operational_gates"][
        "runtime_feedback_training_pack_trusted_observability"
    ]
    assert runtime_gate["status"] == "pass"
    assert runtime_gate["coverage_clear"] is True
    assert training_pack_gate["status"] == "review"
    assert training_pack_gate["coverage_clear"] is False
    assert training_pack_gate["missing_evidence_distribution"] == {
        "sql_generation_provenance": 2,
    }
    assert training_pack_gate["review_action_distribution"] == {
        "fill_sql_generation_provenance": 2,
    }
    assert training_pack_gate["trace_failure_record_count"] == 2
    assert training_pack_gate["trace_failure_samples"] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert payload["summary"][
        "runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] is False
    assert payload["summary"][
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "sql_generation_provenance": 2,
    }
    assert payload["summary"][
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {
        "fill_sql_generation_provenance": 2,
    }
    assert (
        payload["summary"][
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
        ]
        == 2
    )
    assert payload["summary"][
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert any("训练包" in item and "可信观测" in item for item in payload["review_notes"])
    training_pack_action = next(
        item
        for item in payload["recommended_actions"]
        if item["label"] == "刷新运行反馈训练包可信观测证据"
    )
    assert "偏好/修订训练样本" in training_pack_action["reason"]
    assert "preference/revision" not in training_pack_action["reason"]
    assert "semantic context" not in training_pack_action["reason"]
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "运行反馈训练包可信观测准入: `否`" in markdown
    assert "运行反馈训练包缺失证据: `SQL 生成证据: 2`" in markdown
    assert "运行反馈训练包复核行动: `补齐 SQL 生成证据: 2`" in markdown
    assert "运行反馈训练包失败轨迹记录: `2`" in markdown
    assert "Runtime feedback training-pack trusted observability coverage clear" not in markdown


def test_release_scorecard_blocks_when_result_quality_feedback_was_quarantined(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "evaluation.reporting.release_scorecard._round9_understanding_baseline",
        lambda: dict(_ROUND9_BASELINE_FIXTURE),
    )
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    synthetic_eval.write_text(
        json.dumps(_make_synthetic_eval_payload(_build_representative_cases())),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 50,
                    "runtime_feedback_result_quality_feedback_record_count": 5,
                    "runtime_feedback_result_quality_needs_review_record_count": 0,
                    "runtime_feedback_result_quality_review_action_record_count": 3,
                    "runtime_feedback_result_quality_review_clear": True,
                    "runtime_feedback_preference_skipped_result_quality_needs_review_count": 1,
                    "runtime_feedback_revision_skipped_result_quality_needs_review_count": 2,
                    "runtime_feedback_skipped_result_quality_needs_review_count": 3,
                    "runtime_feedback_skipped_result_quality_warning_code_distribution": {
                        "dataset_without_chart": 2,
                        "insight_evidence_ref_drift": 1,
                    },
                    "runtime_feedback_skipped_result_quality_warning_label_distribution": {
                        "数据集未覆盖": 2,
                        "洞察引用漂移": 1,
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
                    "runtime_feedback_result_quality_quarantine_clear": False,
                    "latest_training_execution_confirmed": True,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    assert payload["summary"]["scorecard_status"] == "attention"
    assert payload["summary"]["runtime_feedback_result_quality_review_clear"] is True
    assert payload["summary"]["runtime_feedback_result_quality_quarantine_clear"] is False
    assert payload["summary"]["runtime_feedback_preference_skipped_result_quality_needs_review_count"] == 1
    assert payload["summary"]["runtime_feedback_revision_skipped_result_quality_needs_review_count"] == 2
    assert payload["summary"]["runtime_feedback_skipped_result_quality_needs_review_count"] == 3
    assert payload["summary"]["runtime_feedback_skipped_result_quality_warning_code_distribution"] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_warning_label_distribution"] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_trace_failure_record_count"] == 2
    assert payload["summary"]["runtime_feedback_skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    result_quality_gate = payload["operational_gates"]["runtime_feedback_result_quality"]
    assert result_quality_gate["status"] == "review"
    assert result_quality_gate["result_quality_review_clear"] is True
    assert result_quality_gate["result_quality_quarantine_clear"] is False
    assert result_quality_gate["quarantined_needs_review_count"] == 3
    assert result_quality_gate["warning_code_distribution"] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert result_quality_gate["warning_label_distribution"] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert result_quality_gate["failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert result_quality_gate["skipped_result_quality_trace_failure_record_count"] == 2
    assert result_quality_gate["skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert any("隔离" in item for item in payload["blockers"])
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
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


# ---------------------------------------------------------------------------
# complex_gate 分层应复用 case_classification 逻辑
# ---------------------------------------------------------------------------


def test_complex_gate_layer_reuses_case_is_complex_gate_logic() -> None:
    cases = _build_representative_cases()
    synthetic_eval = _make_synthetic_eval_payload(cases)
    layers = _build_stratified_evaluation_layers(synthetic_eval)
    complex_layer = layers["complex_gate"]

    # 只有 join_001 和 cte_001 应被归类为 complex gate。
    assert complex_layer["case_count"] == 2
    # 验证分层结果与直接分类保持一致。
    expected_complex = [c for c in cases if is_complex_gate_case(c)]
    assert len(expected_complex) == 2
    # 验证实际使用统一分类函数，而不是复制一份逻辑。
    assert is_complex_gate_case(cases[6]) is True  # join_001
    assert is_complex_gate_case(cases[7]) is True  # cte_001
    assert is_complex_gate_case(cases[0]) is False  # overview_001
    assert is_complex_gate_case(cases[8]) is False  # comparison_001


# ---------------------------------------------------------------------------
# Markdown 输出应包含三层对比表
# ---------------------------------------------------------------------------


def test_render_markdown_contains_three_layer_comparison_table(tmp_path) -> None:
    full_verify = tmp_path / "full-verify-latest.json"
    synthetic_eval = tmp_path / "suite-latest.json"
    demo_eval = tmp_path / "demo-enterprise-eval-latest.json"
    real_holdout_eval = tmp_path / "real-holdout-eval-latest.json"
    demo_holdout_eval = tmp_path / "demo-enterprise-holdout-eval-latest.json"
    data_governance = tmp_path / "data-governance-report-latest.json"
    holdout_review = tmp_path / "holdout-review-dashboard-latest.json"
    holdout_gap = tmp_path / "holdout-gap-report-latest.json"
    project_readiness = tmp_path / "project-readiness-report-latest.json"
    output_path = tmp_path / "release-scorecard-latest.json"

    full_verify.write_text(json.dumps({"ok": True}), encoding="utf-8")
    # 使用代表性 case 构造 synthetic eval。
    cases = _build_representative_cases()
    cases = [
        {
            **case,
            "evidence_type_distribution": {
                "sql_generation_provenance": 1,
                "trace_events": 1,
            },
            "missing_evidence_distribution": (
                {"semantic_context": 1} if index == 0 else {}
            ),
            "failure_root_cause": (
                "V-visualization"
                if index == 0
                else "I-insight"
                if index == 1
                else "PASS"
            ),
        }
        for index, case in enumerate(cases)
    ]
    cases[0].update(
        {
            "trace_event_observed": True,
            "trace_event_count": 1,
            "trace_failed_stage_count": 1,
            "trace_failed_stage_counts": {"execution": 1},
            "trace_failed_event_samples": [
                {
                    "trace_id": "trace-2",
                    "stage": "execution",
                    "status": "failed",
                    "message": "SQL execution failed",
                    "error_type": "SQLITE_ERROR",
                    "risk_flags": ["runtime_binding_drift"],
                }
            ],
            "trace_stage_counts": {"execution": 1},
            "trace_status_counts": {"failed": 1},
            "grounding_evidence_observed": True,
            "grounding_evidence_count": 3,
            "grounding_evidence_status_counts": {
                "grounded": 2,
                "missing_grounded_field": 1,
            },
            "repair_taxonomy_observed": True,
            "repair_taxonomy_attempt_count": 1,
            "repair_taxonomy_failure_family_counts": {"schema_reference": 1},
            "repair_taxonomy_category_counts": {"missing_column": 1},
            "repair_taxonomy_layer_counts": {"semantic_fix": 1},
            "slot_decision_observed": True,
            "slot_decision_source_counts": {
                "heuristic_fallback": 2,
                "heuristic": 1,
                "context_inheritance": 1,
                "manual_override": 1,
            },
            "result_quality_observed": True,
            "visualization_quality_observed": True,
            "visualization_warning_codes": ["dataset_without_chart"],
            "insight_quality_observed": True,
            "insight_warning_codes": ["insight_suggestion_without_action"],
        }
    )
    synthetic_payload = _make_synthetic_eval_payload(cases)
    synthetic_payload["summary"].update(
        {
            "sql_result_match_rate_by_join_bucket": {"join_0": 1.0},
            "sql_result_match_rate_by_operator_bucket": {
                "having+cte": 1.0,
                "simple": 1.0,
            },
            "sql_result_match_rate_by_nested_bucket": {
                "flat": 1.0,
                "wrapper_and_post": 1.0,
            },
        }
    )
    synthetic_eval.write_text(
        json.dumps(synthetic_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    demo_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    real_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    demo_holdout_eval.write_text(
        json.dumps({"case_count": 0, "summary": {}, "cases": []}), encoding="utf-8"
    )
    data_governance.write_text(
        json.dumps(
            {
                "summary": {
                    "real_holdout_approved_count": 0,
                    "demo_holdout_approved_count": 0,
                    "real_holdout_invalid_approved_count": 0,
                    "demo_holdout_invalid_approved_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    holdout_review.write_text(
        json.dumps({"summary": {"real_pending_count": 0, "demo_pending_count": 0}}),
        encoding="utf-8",
    )
    holdout_gap.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    project_readiness.write_text(
        json.dumps(
            {
                "summary": {
                    "system_verify_ok": True,
                    "training_ready": True,
                    "runtime_feedback_record_count": 0,
                    "latest_training_execution_confirmed": False,
                }
            }
        ),
        encoding="utf-8",
    )

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=full_verify,
        synthetic_eval_report_path=synthetic_eval,
        demo_enterprise_eval_report_path=demo_eval,
        real_holdout_eval_report_path=real_holdout_eval,
        demo_holdout_eval_report_path=demo_holdout_eval,
        data_governance_report_path=data_governance,
        holdout_review_dashboard_path=holdout_review,
        holdout_gap_report_path=holdout_gap,
        project_readiness_report_path=project_readiness,
        output_path=output_path,
    )

    md_path = output_path.with_suffix(".md")
    assert md_path.exists()
    md_content = md_path.read_text(encoding="utf-8")
    assert payload["summary"]["latest_training_execution_state_observed"] is True
    assert payload["summary"]["latest_training_execution_evidence_observed"] is False
    assert payload["summary"]["latest_training_execution_confirmed"] is False
    project_readiness_gate = payload["operational_gates"]["project_readiness"]
    assert project_readiness_gate["latest_training_execution_state_observed"] is True
    assert project_readiness_gate["latest_training_execution_evidence_observed"] is False
    assert any(
        "项目就绪报告只记录到真实训练执行状态字段，尚未观察到可用真实训练执行证据"
        in item
        for item in payload["blockers"]
    )
    assert not any(
        "项目就绪报告已记录真实训练执行状态，但真实训练执行证据尚未通过确认" in item
        for item in payload["blockers"]
    )
    assert not any("项目就绪报告 已记录" in item for item in payload["blockers"])
    assert not any("纳入 项目就绪报告" in item for item in payload["blockers"])
    assert not any("项目就绪报告 的" in item for item in payload["blockers"])
    assert any(
        item["label"] == "dlcv 训练 smoke"
        and item["command"] == "make train-combined-nl-ir-pipeline-smoke-dlcv"
        for item in payload["recommended_actions"]
    )
    assert any(
        item["label"] == "训练执行报告"
        and item["command"] == "make build-combined-training-execution-report"
        for item in payload["recommended_actions"]
    )

    # 验证三层对比表标题存在，并且 Markdown 面向人读展示。
    assert "# 发布评分卡" in md_content
    assert "## 发布判断" in md_content
    assert "- 状态: `需关注`" in md_content
    assert "- 状态: `attention`" not in md_content
    assert "## 分层评测" in md_content
    assert "sme_full" in md_content
    assert "simple_l1" in md_content
    assert "complex_gate" in md_content
    assert "真实留出集已批准" in md_content
    assert "真实 holdout" not in md_content
    assert "真实留出集性能评测" in md_content
    assert "留出集 性能评测" not in md_content
    assert "synthetic" not in md_content
    assert "demo regression" not in md_content
    assert "enterprise schema" not in md_content
    assert "demo holdout" not in md_content
    assert "| `合成回归集` | `内部回归` |" in md_content
    assert "| `Demo 企业回归集` | `Demo 企业回归` |" in md_content
    assert "| `真实留出集评测` | `真实留出` |" in md_content
    assert "| `Demo 留出集评测` | `Demo 留出` |" in md_content
    for raw_key in (
        "synthetic_suite",
        "demo_enterprise_suite",
        "real_holdout_eval",
        "demo_holdout_eval",
        "internal_regression",
        "enterprise_demo_regression",
        "external_holdout",
        "demo_holdout",
    ):
        assert raw_key not in md_content
    # 验证 L1 回归基线区域存在。
    assert "L1 回归基线" in md_content
    assert "意图理解:" in md_content
    assert "SQL 匹配:" in md_content
    # 验证理解决策可观测性区域存在。
    assert "可信查询观测" in md_content
    assert "轨迹覆盖率" in md_content
    assert "证据类型" in md_content
    assert "缺失证据" in md_content
    assert "失败轨迹样本" in md_content
    assert "trace-2" in md_content
    assert "sql_execution" in md_content
    assert "SQL execution failed" in md_content
    assert "runtime_binding_drift" in md_content
    assert "SQL 生成证据" in md_content
    assert "运行门禁诊断" in md_content
    assert "可信观测证据完整性" in md_content
    assert "trusted_observability_evidence_completeness" not in md_content
    assert "语义上下文" in md_content
    assert "安全覆盖率" in md_content
    assert "安全拦截解释覆盖率" in md_content
    assert "理解决策观测" in md_content
    assert "槽位决策覆盖率" in md_content
    assert "原生一致率" in md_content
    assert "槽位匹配" in md_content
    assert "时间范围匹配" in md_content
    assert "过滤条件匹配" in md_content
    assert "拒绝原因" in md_content
    assert "结果质量观测" in md_content
    assert "图表待复核用例" in md_content
    assert "平均选项违约" in md_content
    assert "平均证据引用漂移" in md_content
    assert "平均证据字段漂移" in md_content
    assert "洞察回退比例" in md_content
    assert "图表轨迹失败率" in md_content
    assert "洞察轨迹失败率" in md_content
    assert "Result Quality Observability" not in md_content
    assert "Insight Fallback Rate" not in md_content
    assert "fallback 痕迹" not in md_content
    assert "| `sme_full` | 0.1000 | 0.1000 | 0.1000 |" in md_content
    trusted_observability_section = md_content.split(
        "### 可信查询观测",
        1,
    )[1].split("#### 失败轨迹样本", 1)[0]
    trusted_observability_lines = [
        line
        for line in trusted_observability_section.splitlines()
        if line.startswith("| `")
    ]
    assert trusted_observability_lines
    assert any("SQL 执行: 1" in line for line in trusted_observability_lines)
    assert all('{"' not in line for line in trusted_observability_lines)
    assert all("`{}`" not in line for line in trusted_observability_lines)
    assert all("sql_execution" not in line for line in trusted_observability_lines)
    result_quality_section = md_content.split(
        "### 结果质量观测",
        1,
    )[1].split("## 留出集资产", 1)[0]
    assert "数据集未覆盖: 1" in result_quality_section
    assert "建议不可行动: 1" in result_quality_section
    assert "dataset_without_chart" not in result_quality_section
    assert "insight_suggestion_without_action" not in result_quality_section
    assert "`{}`" not in result_quality_section
    complexity_section = md_content.split("## SQL 复杂度分桶", 1)[1].split(
        "## 漂移与修复",
        1,
    )[0]
    assert "无 Join: 1.0000" in complexity_section
    assert "HAVING + CTE: 1.0000" in complexity_section
    assert "简单查询: 1.0000" in complexity_section
    assert "扁平查询: 1.0000" in complexity_section
    assert "Wrapper + 后处理: 1.0000" in complexity_section
    assert "join_0" not in complexity_section
    assert "having+cte" not in complexity_section
    assert "wrapper_and_post" not in complexity_section
    assert "`{}`" not in complexity_section
    assert '{"' not in complexity_section
    stratified_section = md_content.split("## 分层评测", 1)[1].split(
        "### L1 回归基线",
        1,
    )[0]
    stratified_layer_lines = [
        line
        for line in stratified_section.splitlines()
        if line.startswith("| `sme_full` |")
    ]
    assert stratified_layer_lines
    assert any("未知阶段:" in line for line in stratified_layer_lines)
    assert all('{"pass"' not in line for line in stratified_layer_lines)
    assert all('{"unknown"' not in line for line in stratified_layer_lines)
    decision_observability_lines = [
        line
        for line in md_content.splitlines()
        if line.startswith("| `sme_full` |")
        and "规则回退:" in line
        and "规则引擎:" in line
    ]
    assert decision_observability_lines
    assert any(
        "规则回退: 2" in line
        and "规则引擎: 1" in line
        and "上下文继承: 1" in line
        and "人工覆盖: 1" in line
        for line in decision_observability_lines
    )
    assert all("heuristic_fallback" not in line for line in decision_observability_lines)
    assert all("context_inheritance" not in line for line in decision_observability_lines)
    assert all("manual_override" not in line for line in decision_observability_lines)
    assert all('{"' not in line for line in decision_observability_lines)
    grounding_repair_lines = [
        line
        for line in md_content.splitlines()
        if line.startswith("| `") and "已定位:" in line
    ]
    assert grounding_repair_lines
    assert any(
        "已定位: 2" in line
        and "缺少定位字段: 1" in line
        and "Schema 引用: 1" in line
        and "缺失字段: 1" in line
        and "语义层修复: 1" in line
        for line in grounding_repair_lines
    )
    assert all('{"' not in line for line in grounding_repair_lines)
    assert all("grounded" not in line for line in grounding_repair_lines)
    assert all("missing_grounded_field" not in line for line in grounding_repair_lines)
    assert all("schema_reference" not in line for line in grounding_repair_lines)
    assert all("missing_column" not in line for line in grounding_repair_lines)
    assert all("semantic_fix" not in line for line in grounding_repair_lines)
    stage_funnel_lines = [
        line for line in md_content.splitlines() if "阶段成功漏斗" in line
    ]
    assert stage_funnel_lines
    assert any(
        "意图理解: 1.0000" in line
        and "结果校验: 1.0000" in line
        and "整体端到端: 1.0000" in line
        for line in stage_funnel_lines
    )
    assert all("result_validation" not in line for line in stage_funnel_lines)
    assert all("end_to_end" not in line for line in stage_funnel_lines)
    first_blocking_stage_lines = [
        line for line in md_content.splitlines() if "首个阻塞阶段比例" in line
    ]
    assert first_blocking_stage_lines
    assert any("通过:" in line for line in first_blocking_stage_lines)
    assert all('{"' not in line for line in first_blocking_stage_lines)
    assert all('"pass"' not in line for line in first_blocking_stage_lines)
    assert all("result_validation" not in line for line in first_blocking_stage_lines)
    root_cause_lines = [
        line for line in md_content.splitlines() if "失败根因比例" in line
    ]
    repair_recovery_root_cause_lines = [
        line
        for line in md_content.splitlines()
        if "修复后按失败根因恢复率" in line
    ]
    assert root_cause_lines
    assert repair_recovery_root_cause_lines
    assert any("通过: " in line for line in root_cause_lines)
    assert all('{"' not in line for line in root_cause_lines)
    assert all('"PASS"' not in line for line in root_cause_lines)
    assert all("V-visualization" not in line for line in root_cause_lines)
    assert any("通过: " in line for line in repair_recovery_root_cause_lines)
    assert all('{"' not in line for line in repair_recovery_root_cause_lines)
    assert all('"PASS"' not in line for line in repair_recovery_root_cause_lines)
