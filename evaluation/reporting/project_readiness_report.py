from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from app.query_runtime.failure_attribution import normalize_failure_stage_distribution
from evaluation.holdout.holdout_review_status import derive_real_holdout_review_status
from evaluation.reporting.display_labels import (
    format_boolean_label,
    format_failure_stage_distribution,
    format_result_quality_warning_distribution,
    format_trusted_observability_evidence_distribution,
    format_trusted_observability_review_action_distribution,
    format_trusted_observability_semantic_evidence_distribution,
)
from evaluation.reporting.full_verify_status import full_verify_system_ok


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _read_int_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        count = int(raw_count or 0)
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return dict(sorted(distribution.items()))


def _read_failure_stage_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    return normalize_failure_stage_distribution(payload.get(key, {}))


def _read_str_dict(payload: dict[str, Any], key: str) -> dict[str, str]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    return {
        str(raw_key): str(raw_value)
        for raw_key, raw_value in value.items()
        if str(raw_key).strip() and str(raw_value).strip()
    }


def _read_string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _optional_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _optional_string(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _read_manifest_record_count(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return 0
    return int(value.get("record_count", 0) or 0)


def _summarize_runtime_feedback_export_source(
    *,
    training_summary: dict[str, Any],
    runtime_feedback_export_refresh: dict[str, Any],
) -> dict[str, Any]:
    has_refresh_payload = bool(runtime_feedback_export_refresh)
    db_refresh_ok_source = (
        runtime_feedback_export_refresh.get("db_refresh_ok")
        if has_refresh_payload
        else training_summary.get("runtime_feedback_export_db_refresh_ok")
    )
    return {
        "runtime_feedback_export_db_refresh_ok": _optional_bool(db_refresh_ok_source),
        "runtime_feedback_export_db_refresh_error_type": _optional_string(
            runtime_feedback_export_refresh.get("db_refresh_error_type")
            if has_refresh_payload
            else training_summary.get("runtime_feedback_export_db_refresh_error_type")
        ),
        "runtime_feedback_export_db_refresh_message": _humanize_governance_message(
            runtime_feedback_export_refresh.get("db_refresh_message")
            if has_refresh_payload
            else training_summary.get("runtime_feedback_export_db_refresh_message")
        ),
        "runtime_feedback_export_system_database_url_redacted": _optional_string(
            runtime_feedback_export_refresh.get("system_database_url_redacted")
            if has_refresh_payload
            else training_summary.get(
                "runtime_feedback_export_system_database_url_redacted"
            )
        ),
        "runtime_feedback_export_system_database_driver": _optional_string(
            runtime_feedback_export_refresh.get("system_database_driver")
            if has_refresh_payload
            else training_summary.get("runtime_feedback_export_system_database_driver")
        ),
        "runtime_feedback_export_system_database_database": _optional_string(
            runtime_feedback_export_refresh.get("system_database_database")
            if has_refresh_payload
            else training_summary.get("runtime_feedback_export_system_database_database")
        ),
        "runtime_feedback_export_record_count": (
            _read_manifest_record_count(
                runtime_feedback_export_refresh,
                "runtime_feedback_manifest",
            )
            if has_refresh_payload
            else int(training_summary.get("runtime_feedback_export_record_count", 0) or 0)
        ),
        "runtime_feedback_export_preference_record_count": (
            _read_manifest_record_count(runtime_feedback_export_refresh, "preference_manifest")
            if has_refresh_payload
            else int(
                training_summary.get(
                    "runtime_feedback_export_preference_record_count", 0
                )
                or 0
            )
        ),
        "runtime_feedback_export_revision_record_count": (
            _read_manifest_record_count(runtime_feedback_export_refresh, "revision_manifest")
            if has_refresh_payload
            else int(
                training_summary.get("runtime_feedback_export_revision_record_count", 0)
                or 0
            )
        ),
    }


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labelled: dict[str, int] = {}
    for code, count in distribution.items():
        label = labels.get(code, code)
        labelled[label] = labelled.get(label, 0) + count
    return dict(sorted(labelled.items()))


def _read_step_name(step: Any) -> str:
    if isinstance(step, dict):
        return str(step.get("name") or step.get("id") or "unknown").strip() or "unknown"
    return str(step or "unknown").strip() or "unknown"


def _read_failed_step_names(full_verify: dict[str, Any]) -> list[str]:
    failed_steps = full_verify.get("failed_steps")
    if isinstance(failed_steps, list) and failed_steps:
        return [_read_step_name(step) for step in failed_steps]

    steps = full_verify.get("steps")
    if not isinstance(steps, list):
        return []
    return [
        _read_step_name(step)
        for step in steps
        if not isinstance(step, dict) or not bool(step.get("ok"))
    ]


def _read_failed_gate_names(full_verify: dict[str, Any]) -> list[str]:
    failed_gates = full_verify.get("failed_gates")
    if not isinstance(failed_gates, list):
        return []
    return [_read_step_name(gate) for gate in failed_gates]


def _humanize_governance_message(value: Any) -> str:
    text = str(value or "").strip()
    replacements = (
        ("runtime feedback 目标", "运行反馈目标"),
        ("preference 目标", "偏好反馈目标"),
        ("revision 目标", "修订反馈目标"),
        (
            "System database unavailable; refreshed governance reports from existing "
            "runtime feedback artifacts.",
            "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
        ),
        (
            "refreshed governance reports from existing runtime feedback artifacts",
            "已基于现有运行反馈导出物刷新治理报告",
        ),
        ("System database unavailable", "系统数据库不可用"),
        ("INSIGHTSQL_LLM_BACKEND 为 heuristic", "模型后端为规则引擎"),
        ("chat completions", "对话补全"),
        ("provider code", "供应商错误码"),
        ("provider message", "供应商错误信息"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed", "模型驱动"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("heuristic", "规则引擎"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = re.sub(r"[，,；;]\s*供应商错误码\s*[=:：]\s*[^，。；;]+", "", text)
    text = re.sub(r"[，,；;]\s*供应商错误信息\s*[=:：]\s*[^。；;]+", "", text)
    text = text.replace("，。", "。")
    text = text.replace("；。", "。")
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("运行反馈 目标", "运行反馈目标")
    text = text.replace("偏好反馈 目标", "偏好反馈目标")
    text = text.replace("修订反馈 目标", "修订反馈目标")
    text = text.replace("; ", "，")
    return text


def _humanize_release_scorecard_gate_value(key: str, value: Any) -> Any:
    if key in {
        "runtime_feedback_model_backed_preflight_message",
        "runtime_feedback_gap_blockers",
    }:
        if isinstance(value, list):
            return [_humanize_governance_message(item) for item in value]
        return _humanize_governance_message(value)
    return value


def _humanize_runtime_feedback_gap_report(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    report = dict(value)
    blockers = report.get("blockers")
    if isinstance(blockers, list):
        report["blockers"] = [
            _humanize_governance_message(item) if isinstance(item, str) else item
            for item in blockers
        ]
    return report


def _summarize_release_scorecard_gate(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    keys = (
        "ok",
        "ready",
        "status",
        "blocker_count",
        "review_note_count",
        "real_holdout_source_sufficient",
        "real_holdout_target_unique_question_count",
        "real_holdout_source_gap",
        "model_backed_unique_question_count",
        "real_standalone_ready_source_gap",
        "runtime_feedback_record_count",
        "runtime_feedback_gap_blocker_count",
        "runtime_feedback_gap_blockers",
        "runtime_feedback_model_backed_preflight_ready",
        "runtime_feedback_model_backed_preflight_backend_mode",
        "runtime_feedback_model_backed_preflight_message",
        "output",
    )
    return {
        key: _humanize_release_scorecard_gate_value(key, value[key])
        for key in keys
        if key in value
    }


def _summarize_full_verify(
    full_verify: dict[str, Any],
    *,
    report_path: Path,
) -> dict[str, Any]:
    steps = full_verify.get("steps")
    step_count = len(steps) if isinstance(steps, list) else 0
    failed_step_names = _read_failed_step_names(full_verify)
    failed_gate_names = _read_failed_gate_names(full_verify)
    return {
        "report_path": str(report_path),
        "generated_at": full_verify.get("generated_at"),
        "source_revision": full_verify.get("source_revision"),
        "reported_ok": bool(full_verify.get("ok")),
        "system_ok": full_verify_system_ok(full_verify),
        "status": str(full_verify.get("status") or ""),
        "incomplete": bool(full_verify.get("incomplete")),
        "system_steps_complete": bool(full_verify.get("system_steps_complete")),
        "step_count": step_count,
        "failed_step_count": len(failed_step_names),
        "failed_steps": failed_step_names,
        "failed_gate_count": len(failed_gate_names),
        "failed_gates": failed_gate_names,
        "release_scorecard": _summarize_release_scorecard_gate(
            full_verify.get("release_scorecard")
        ),
    }


class ProjectReadinessReportBuilder:
    def build(
        self,
        *,
        full_verify_report_path: Path,
        training_readiness_bundle_path: Path,
        data_governance_report_path: Path,
        holdout_review_dashboard_path: Path,
        runtime_feedback_dashboard_path: Path,
        runtime_feedback_gap_report_path: Path | None = None,
        runtime_feedback_export_refresh_report_path: Path | None = None,
        runtime_feedback_export_refresh_payload: dict[str, Any] | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        full_verify = _read_json(full_verify_report_path)
        training_readiness = _read_json(training_readiness_bundle_path)
        data_governance = _read_json(data_governance_report_path)
        holdout_dashboard = _read_json(holdout_review_dashboard_path)
        runtime_feedback_dashboard = _read_json(runtime_feedback_dashboard_path)
        runtime_feedback_gap = (
            _read_json(runtime_feedback_gap_report_path)
            if runtime_feedback_gap_report_path is not None
            else {}
        )
        runtime_feedback_gap = _humanize_runtime_feedback_gap_report(runtime_feedback_gap)
        runtime_feedback_export_refresh = (
            runtime_feedback_export_refresh_payload
            if isinstance(runtime_feedback_export_refresh_payload, dict)
            else (
                _read_json(runtime_feedback_export_refresh_report_path)
                if runtime_feedback_export_refresh_report_path is not None
                else {}
            )
        )

        training_summary = training_readiness.get("summary", {})
        governance_summary = data_governance.get("summary", {})
        holdout_summary = holdout_dashboard.get("summary", {})
        runtime_feedback_summary = runtime_feedback_dashboard.get("summary", {})
        runtime_feedback_export_summary = _summarize_runtime_feedback_export_source(
            training_summary=training_summary,
            runtime_feedback_export_refresh=runtime_feedback_export_refresh,
        )
        runtime_feedback_gap_summary = runtime_feedback_gap.get("summary", {})
        if not isinstance(runtime_feedback_gap_summary, dict):
            runtime_feedback_gap_summary = {}
        runtime_feedback_collection_plan = runtime_feedback_gap.get(
            "collection_plan", {}
        )
        if not isinstance(runtime_feedback_collection_plan, dict):
            runtime_feedback_collection_plan = {}
        runtime_feedback_gap_blockers = [
            _humanize_governance_message(item)
            for item in _read_string_list(runtime_feedback_gap, "blockers")
        ]
        runtime_feedback_distributions = runtime_feedback_dashboard.get("distributions", {})
        if not isinstance(runtime_feedback_distributions, dict):
            runtime_feedback_distributions = {}
        real_holdout_review_status = derive_real_holdout_review_status(holdout_summary)
        runtime_feedback_training_pack_ready = bool(
            training_summary.get("runtime_feedback_ready_for_tuning")
        )
        runtime_feedback_training_pack_trusted_observability_evidence_type_distribution = (
            _read_int_distribution(
                training_summary,
                "runtime_feedback_trusted_observability_evidence_type_distribution",
            )
        )
        runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution = (
            _read_int_distribution(
                training_summary,
                "runtime_feedback_trusted_observability_missing_evidence_distribution",
            )
        )
        runtime_feedback_training_pack_trusted_observability_review_action_distribution = (
            _read_int_distribution(
                training_summary,
                "runtime_feedback_trusted_observability_review_action_distribution",
            )
        )
        runtime_feedback_training_pack_trusted_observability_coverage_clear = (
            bool(training_summary.get("runtime_feedback_trusted_observability_coverage_clear", True))
            and not runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution
        )
        runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution = (
            _read_int_distribution(
                training_summary,
                "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            )
        )
        runtime_feedback_training_pack_trusted_observability_trace_failure_samples = _read_string_list(
            training_summary,
            "runtime_feedback_trusted_observability_trace_failure_samples",
        )
        runtime_feedback_training_pack_trusted_observability_trace_failure_record_count = int(
            training_summary.get(
                "runtime_feedback_trusted_observability_trace_failure_record_count",
                0,
            )
            or 0
        )
        if (
            runtime_feedback_training_pack_trusted_observability_trace_failure_record_count
            == 0
            and runtime_feedback_training_pack_trusted_observability_trace_failure_samples
        ):
            runtime_feedback_training_pack_trusted_observability_trace_failure_record_count = len(
                runtime_feedback_training_pack_trusted_observability_trace_failure_samples
            )
        runtime_feedback_provider_mix_ready = bool(
            runtime_feedback_summary.get("provider_mix_ready")
        )
        runtime_feedback_model_backed_record_count = int(
            runtime_feedback_summary.get("model_backed_feedback_record_count", 0) or 0
        )
        runtime_feedback_target_model_backed_record_count = int(
            runtime_feedback_summary.get("target_model_backed_record_count", 0) or 0
        )
        runtime_feedback_remaining_model_backed_record_count = int(
            runtime_feedback_summary.get("remaining_model_backed_record_count", 0) or 0
        )
        runtime_feedback_trusted_observability_observed_count = int(
            (
                runtime_feedback_gap_summary
                if "trusted_observability_observed_record_count"
                in runtime_feedback_gap_summary
                else runtime_feedback_summary
            ).get("trusted_observability_observed_record_count", 0)
            or 0
        )
        runtime_feedback_trusted_observability_observed_rate = float(
            (
                runtime_feedback_gap_summary
                if "trusted_observability_observed_rate" in runtime_feedback_gap_summary
                else runtime_feedback_summary
            ).get("trusted_observability_observed_rate", 0.0)
            or 0.0
        )
        runtime_feedback_trusted_observability_missing_count = int(
            runtime_feedback_gap_summary.get("trusted_observability_missing_record_count", 0)
            or 0
        )
        runtime_feedback_trusted_observability_coverage_clear = (
            bool(runtime_feedback_gap_summary.get("trusted_observability_coverage_clear"))
            if "trusted_observability_coverage_clear" in runtime_feedback_gap_summary
            else runtime_feedback_trusted_observability_missing_count == 0
        )
        runtime_feedback_trusted_observability_evidence_type_distribution = (
            _read_int_distribution(
                runtime_feedback_gap_summary,
                "trusted_observability_evidence_type_distribution",
            )
        )
        if not runtime_feedback_trusted_observability_evidence_type_distribution:
            runtime_feedback_trusted_observability_evidence_type_distribution = (
                _read_int_distribution(
                    runtime_feedback_distributions,
                    "trusted_observability_evidence_type_distribution",
                )
            )
        runtime_feedback_trusted_observability_missing_evidence_distribution = (
            _read_int_distribution(
                runtime_feedback_gap_summary,
                "trusted_observability_missing_evidence_distribution",
            )
        )
        if not runtime_feedback_trusted_observability_missing_evidence_distribution:
            runtime_feedback_trusted_observability_missing_evidence_distribution = (
                _read_int_distribution(
                    runtime_feedback_distributions,
                    "trusted_observability_missing_evidence_distribution",
                )
            )
        runtime_feedback_trusted_observability_semantic_evidence_count_distribution = (
            _read_int_distribution(
                runtime_feedback_gap_summary,
                "trusted_observability_semantic_evidence_count_distribution",
            )
        )
        if not runtime_feedback_trusted_observability_semantic_evidence_count_distribution:
            runtime_feedback_trusted_observability_semantic_evidence_count_distribution = (
                _read_int_distribution(
                    runtime_feedback_distributions,
                    "trusted_observability_semantic_evidence_count_distribution",
                )
            )
        runtime_feedback_trusted_observability_trace_failure_source = (
            runtime_feedback_gap_summary
            if (
                "trusted_observability_trace_failure_record_count"
                in runtime_feedback_gap_summary
                or "trusted_observability_trace_failure_samples"
                in runtime_feedback_gap_summary
            )
            else runtime_feedback_summary
        )
        runtime_feedback_trusted_observability_trace_failure_samples = _read_string_list(
            runtime_feedback_trusted_observability_trace_failure_source,
            "trusted_observability_trace_failure_samples",
        )
        runtime_feedback_trusted_observability_trace_failure_record_count = int(
            runtime_feedback_trusted_observability_trace_failure_source.get(
                "trusted_observability_trace_failure_record_count",
                0,
            )
            or 0
        )
        if (
            runtime_feedback_trusted_observability_trace_failure_record_count == 0
            and runtime_feedback_trusted_observability_trace_failure_samples
        ):
            runtime_feedback_trusted_observability_trace_failure_record_count = len(
                runtime_feedback_trusted_observability_trace_failure_samples
            )
        runtime_feedback_result_quality_feedback_count = int(
            runtime_feedback_summary.get("result_quality_feedback_record_count", 0) or 0
        )
        runtime_feedback_result_quality_needs_review_count = int(
            runtime_feedback_summary.get("result_quality_needs_review_record_count", 0) or 0
        )
        runtime_feedback_result_quality_review_action_count = int(
            runtime_feedback_summary.get("result_quality_review_action_record_count", 0) or 0
        )
        runtime_feedback_result_quality_review_clear = (
            runtime_feedback_result_quality_needs_review_count == 0
        )
        runtime_feedback_preference_skipped_result_quality_needs_review_count = int(
            training_summary.get(
                "runtime_feedback_preference_skipped_result_quality_needs_review_count",
                0,
            )
            or 0
        )
        runtime_feedback_revision_skipped_result_quality_needs_review_count = int(
            training_summary.get(
                "runtime_feedback_revision_skipped_result_quality_needs_review_count",
                0,
            )
            or 0
        )
        runtime_feedback_skipped_result_quality_needs_review_count = int(
            training_summary.get(
                "runtime_feedback_skipped_result_quality_needs_review_count", 0
            )
            or 0
        )
        runtime_feedback_skipped_result_quality_warning_code_distribution = _read_int_distribution(
            training_summary,
            "runtime_feedback_skipped_result_quality_warning_code_distribution",
        )
        runtime_feedback_warning_labels = _read_str_dict(
            runtime_feedback_dashboard,
            "result_quality_warning_labels",
        )
        runtime_feedback_skipped_result_quality_warning_label_distribution = _label_distribution(
            runtime_feedback_skipped_result_quality_warning_code_distribution,
            runtime_feedback_warning_labels,
        )
        runtime_feedback_skipped_result_quality_failed_trace_stage_distribution = _read_failure_stage_distribution(
            training_summary,
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
        )
        runtime_feedback_skipped_result_quality_trace_failure_samples = _read_string_list(
            training_summary,
            "runtime_feedback_skipped_result_quality_trace_failure_samples",
        )
        runtime_feedback_skipped_result_quality_trace_failure_record_count = int(
            training_summary.get(
                "runtime_feedback_skipped_result_quality_trace_failure_record_count",
                0,
            )
            or 0
        )
        if (
            runtime_feedback_skipped_result_quality_trace_failure_record_count == 0
            and runtime_feedback_skipped_result_quality_trace_failure_samples
        ):
            runtime_feedback_skipped_result_quality_trace_failure_record_count = len(
                runtime_feedback_skipped_result_quality_trace_failure_samples
            )
        runtime_feedback_result_quality_quarantine_clear = (
            runtime_feedback_skipped_result_quality_needs_review_count == 0
        )
        runtime_feedback_ready_for_operational_tuning = bool(
            runtime_feedback_summary.get("ready_for_operational_tuning")
            and runtime_feedback_result_quality_review_clear
            and runtime_feedback_result_quality_quarantine_clear
            and runtime_feedback_trusted_observability_coverage_clear
            and not runtime_feedback_gap_blockers
        )
        runtime_feedback_ready_for_tuning = bool(
            runtime_feedback_training_pack_ready and runtime_feedback_provider_mix_ready
            and runtime_feedback_result_quality_review_clear
            and runtime_feedback_result_quality_quarantine_clear
            and runtime_feedback_trusted_observability_coverage_clear
            and runtime_feedback_training_pack_trusted_observability_coverage_clear
            and not runtime_feedback_gap_blockers
        )
        if "latest_training_execution_evidence_observed" in training_summary:
            latest_training_execution_evidence_observed = bool(
                training_summary.get("latest_training_execution_evidence_observed")
            )
        else:
            latest_training_execution_evidence_observed = bool(
                training_summary.get("training_execution_report_available")
                or training_summary.get("latest_training_execution_confirmed")
            )

        payload = {
            "summary": {
                "system_verify_ok": full_verify_system_ok(full_verify),
                "training_ready": bool(training_summary.get("ready_for_training")),
                "training_missing_required_modules": list(
                    training_summary.get("missing_required_modules", [])
                ),
                "combined_train_count": int(training_summary.get("train_count", 0) or 0),
                "adapter_exact_match_rate": float(
                    training_summary.get("adapter_exact_match_rate", 0.0) or 0.0
                ),
                "adapter_fallback_case_count": int(
                    training_summary.get("adapter_fallback_case_count", 0) or 0
                ),
                "latest_training_execution_confirmed": bool(
                    training_summary.get("latest_training_execution_confirmed")
                ),
                "latest_training_execution_evidence_observed": latest_training_execution_evidence_observed,
                "latest_training_run_label": training_summary.get("latest_training_run_label"),
                "latest_training_global_step": int(
                    training_summary.get("latest_training_global_step", 0) or 0
                ),
                "latest_training_adapter_artifacts_ready": bool(
                    training_summary.get("latest_training_adapter_artifacts_ready")
                ),
                "runtime_feedback_preference_count": int(
                    training_summary.get("runtime_feedback_preference_count", 0) or 0
                ),
                "runtime_feedback_revision_count": int(
                    training_summary.get("runtime_feedback_revision_count", 0) or 0
                ),
                "runtime_feedback_supervised_mix_count": int(
                    training_summary.get("runtime_feedback_supervised_mix_count", 0) or 0
                ),
                "runtime_feedback_instruction_mix_count": int(
                    training_summary.get("runtime_feedback_instruction_mix_count", 0) or 0
                ),
                "runtime_feedback_chat_mix_count": int(
                    training_summary.get("runtime_feedback_chat_mix_count", 0) or 0
                ),
                **runtime_feedback_export_summary,
                "runtime_feedback_training_pack_ready_for_tuning": runtime_feedback_training_pack_ready,
                "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
                "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
                "runtime_feedback_training_pack_trusted_observability_review_action_distribution": runtime_feedback_training_pack_trusted_observability_review_action_distribution,
                "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
                "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
                "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
                "runtime_feedback_training_pack_trusted_observability_coverage_clear": runtime_feedback_training_pack_trusted_observability_coverage_clear,
                "runtime_feedback_provider_mix_ready": runtime_feedback_provider_mix_ready,
                "runtime_feedback_model_backed_record_count": runtime_feedback_model_backed_record_count,
                "runtime_feedback_target_model_backed_record_count": runtime_feedback_target_model_backed_record_count,
                "runtime_feedback_remaining_model_backed_record_count": runtime_feedback_remaining_model_backed_record_count,
                "runtime_feedback_trusted_observability_observed_record_count": runtime_feedback_trusted_observability_observed_count,
                "runtime_feedback_trusted_observability_missing_record_count": runtime_feedback_trusted_observability_missing_count,
                "runtime_feedback_trusted_observability_observed_rate": runtime_feedback_trusted_observability_observed_rate,
                "runtime_feedback_trusted_observability_coverage_clear": runtime_feedback_trusted_observability_coverage_clear,
                "runtime_feedback_trusted_observability_evidence_type_distribution": runtime_feedback_trusted_observability_evidence_type_distribution,
                "runtime_feedback_trusted_observability_missing_evidence_distribution": runtime_feedback_trusted_observability_missing_evidence_distribution,
                "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
                "runtime_feedback_trusted_observability_trace_failure_record_count": runtime_feedback_trusted_observability_trace_failure_record_count,
                "runtime_feedback_trusted_observability_trace_failure_samples": runtime_feedback_trusted_observability_trace_failure_samples,
                "runtime_feedback_result_quality_feedback_record_count": runtime_feedback_result_quality_feedback_count,
                "runtime_feedback_result_quality_needs_review_record_count": runtime_feedback_result_quality_needs_review_count,
                "runtime_feedback_result_quality_review_action_record_count": runtime_feedback_result_quality_review_action_count,
                "runtime_feedback_result_quality_review_clear": runtime_feedback_result_quality_review_clear,
                "runtime_feedback_preference_skipped_result_quality_needs_review_count": runtime_feedback_preference_skipped_result_quality_needs_review_count,
                "runtime_feedback_revision_skipped_result_quality_needs_review_count": runtime_feedback_revision_skipped_result_quality_needs_review_count,
                "runtime_feedback_skipped_result_quality_needs_review_count": runtime_feedback_skipped_result_quality_needs_review_count,
                "runtime_feedback_skipped_result_quality_warning_code_distribution": runtime_feedback_skipped_result_quality_warning_code_distribution,
                "runtime_feedback_skipped_result_quality_warning_label_distribution": runtime_feedback_skipped_result_quality_warning_label_distribution,
                "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
                "runtime_feedback_skipped_result_quality_trace_failure_record_count": runtime_feedback_skipped_result_quality_trace_failure_record_count,
                "runtime_feedback_skipped_result_quality_trace_failure_samples": runtime_feedback_skipped_result_quality_trace_failure_samples,
                "runtime_feedback_result_quality_quarantine_clear": runtime_feedback_result_quality_quarantine_clear,
                "runtime_feedback_ready_for_operational_tuning": runtime_feedback_ready_for_operational_tuning,
                "runtime_feedback_ready_for_tuning": runtime_feedback_ready_for_tuning,
                "runtime_feedback_ready_for_revision_tuning": bool(
                    training_summary.get("runtime_feedback_ready_for_revision_tuning")
                )
                and runtime_feedback_training_pack_trusted_observability_coverage_clear,
                "runtime_feedback_ready_for_supervised_mix_tuning": bool(
                    training_summary.get("runtime_feedback_ready_for_supervised_mix_tuning")
                )
                and runtime_feedback_training_pack_trusted_observability_coverage_clear,
                "real_holdout_pending_count": int(
                    real_holdout_review_status["effective_pending_count"] or 0
                ),
                "real_holdout_historical_pending_count": int(
                    real_holdout_review_status["historical_pending_count"] or 0
                ),
                "real_holdout_current_review_pool_available": bool(
                    real_holdout_review_status["current_review_pool_available"]
                ),
                "real_holdout_current_review_pool_candidate_count": int(
                    real_holdout_review_status["current_candidate_count"] or 0
                ),
                "real_holdout_current_review_pool_pending_count": int(
                    real_holdout_review_status["current_pending_count"] or 0
                ),
                "real_holdout_current_review_pool_invalid_approved_count": int(
                    real_holdout_review_status["current_invalid_approved_count"] or 0
                ),
                "real_holdout_current_review_pool_evaluation_ready": bool(
                    real_holdout_review_status["current_evaluation_ready"]
                ),
                "real_holdout_cleanup_queue_count": int(
                    real_holdout_review_status["cleanup_queue_count"] or 0
                ),
                "real_holdout_cleanup_queue_unique_question_count": int(
                    real_holdout_review_status["cleanup_queue_unique_question_count"] or 0
                ),
                "real_holdout_cleanup_queue_pending_count": int(
                    real_holdout_review_status["cleanup_queue_pending_count"] or 0
                ),
                "real_holdout_cleanup_queue_resolved_count": int(
                    real_holdout_review_status["cleanup_queue_resolved_count"] or 0
                ),
                "real_holdout_cleanup_queue_excluded_count": int(
                    real_holdout_review_status["cleanup_queue_excluded_count"] or 0
                ),
                "real_holdout_cleanup_suggested_resolved_count": int(
                    real_holdout_review_status["cleanup_suggested_resolved_count"] or 0
                ),
                "real_holdout_cleanup_suggested_excluded_count": int(
                    real_holdout_review_status["cleanup_suggested_excluded_count"] or 0
                ),
                "real_holdout_cleanup_manual_review_count": int(
                    real_holdout_review_status["cleanup_manual_review_count"] or 0
                ),
                "real_holdout_sync_conflict_overlap_count": int(
                    real_holdout_review_status["sync_conflict_overlap_count"] or 0
                ),
                "real_holdout_sync_orphaned_review_count": int(
                    real_holdout_review_status["sync_orphaned_review_count"] or 0
                ),
                "real_holdout_unarchived_orphaned_review_count": int(
                    real_holdout_review_status["unarchived_orphaned_review_count"] or 0
                ),
                "real_holdout_orphaned_review_archive_clear": bool(
                    real_holdout_review_status["orphaned_review_archive_clear"]
                ),
                "demo_holdout_pending_count": int(
                    holdout_summary.get("demo_pending_count", 0) or 0
                ),
                "real_holdout_invalid_approved_count": int(
                    governance_summary.get("real_holdout_invalid_approved_count", 0) or 0
                ),
                "demo_holdout_invalid_approved_count": int(
                    governance_summary.get("demo_holdout_invalid_approved_count", 0) or 0
                ),
                "contract_count": int(governance_summary.get("contract_count", 0) or 0),
                "combined_record_count": int(
                    governance_summary.get("combined_record_count", 0) or 0
                ),
                "mapping_raw_coverage_rate": float(
                    governance_summary.get("mapping_raw_coverage_rate", 0.0) or 0.0
                ),
                "mapping_analytics_coverage_rate": float(
                    governance_summary.get("mapping_analytics_coverage_rate", 0.0) or 0.0
                ),
                "runtime_feedback_record_count": int(
                    runtime_feedback_summary.get("record_count", 0) or 0
                ),
                "runtime_feedback_gap_blocker_count": len(runtime_feedback_gap_blockers),
                "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
                "runtime_feedback_collection_plan_queued_session_candidate_count": int(
                    runtime_feedback_collection_plan.get(
                        "queued_session_candidate_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": int(
                    runtime_feedback_collection_plan.get(
                        "model_backed_queued_session_candidate_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": int(
                    runtime_feedback_collection_plan.get(
                        "non_model_backed_queued_session_candidate_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_requires_new_sessions": bool(
                    runtime_feedback_collection_plan.get(
                        "requires_new_sessions", False
                    )
                ),
                "runtime_feedback_collection_plan_minimum_new_session_count": int(
                    runtime_feedback_collection_plan.get(
                        "minimum_new_session_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_requires_model_backed_sessions": bool(
                    runtime_feedback_collection_plan.get(
                        "requires_model_backed_sessions", False
                    )
                ),
                "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": int(
                    runtime_feedback_collection_plan.get(
                        "minimum_new_model_backed_session_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_remaining_record_count": int(
                    runtime_feedback_collection_plan.get("remaining_record_count", 0)
                    or 0
                ),
                "runtime_feedback_collection_plan_remaining_preference_count": int(
                    runtime_feedback_collection_plan.get(
                        "remaining_preference_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_collection_plan_remaining_revision_count": int(
                    runtime_feedback_collection_plan.get("remaining_revision_count", 0)
                    or 0
                ),
                "runtime_feedback_collection_plan_needs_preference_labels": bool(
                    runtime_feedback_collection_plan.get(
                        "needs_preference_labels", False
                    )
                ),
                "runtime_feedback_collection_plan_needs_revision_labels": bool(
                    runtime_feedback_collection_plan.get("needs_revision_labels", False)
                ),
                "runtime_feedback_helpful_rate": float(
                    runtime_feedback_summary.get("helpful_rate", 0.0) or 0.0
                ),
                "runtime_feedback_accepted_rate": float(
                    runtime_feedback_summary.get("accepted_rate", 0.0) or 0.0
                ),
            },
            "full_verify": _summarize_full_verify(
                full_verify,
                report_path=full_verify_report_path,
            ),
            "training_readiness": training_readiness,
            "data_governance": data_governance,
            "holdout_review_dashboard": holdout_dashboard,
            "runtime_feedback_dashboard": runtime_feedback_dashboard,
            "runtime_feedback_gap_report": runtime_feedback_gap,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self._render_markdown(payload), encoding="utf-8"
            )
        return payload

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        missing_modules = ", ".join(summary["training_missing_required_modules"]) or "-"
        real_pending_line = f"- 真实留出集待审核: `{summary['real_holdout_pending_count']}`"
        if summary["real_holdout_current_review_pool_available"]:
            real_pending_line = f"- 真实留出集当前审核池待审核: `{summary['real_holdout_current_review_pool_pending_count']}`"
        return "\n".join(
            [
                "# 项目就绪报告",
                "",
                "## 总览",
                "",
                f"- 系统全链验证: `{format_boolean_label(summary['system_verify_ok'])}`",
                f"- 训练就绪: `{format_boolean_label(summary['training_ready'])}`",
                f"- 缺失训练模块: `{missing_modules}`",
                f"- 合并训练样本: `{summary['combined_train_count']}`",
                f"- Adapter 精确匹配率: `{summary['adapter_exact_match_rate']}`",
                f"- Adapter 回退样本: `{summary['adapter_fallback_case_count']}`",
                f"- 最新训练执行证据已观察: `{format_boolean_label(summary['latest_training_execution_evidence_observed'])}`",
                f"- 最新训练执行已确认: `{format_boolean_label(summary['latest_training_execution_confirmed'])}`",
                f"- 最新训练运行标签: `{summary['latest_training_run_label']}`",
                f"- 最新训练 global step: `{summary['latest_training_global_step']}`",
                f"- 最新训练 Adapter 产物就绪: `{format_boolean_label(summary['latest_training_adapter_artifacts_ready'])}`",
                f"- 运行反馈偏好记录: `{summary['runtime_feedback_preference_count']}`",
                f"- 运行反馈修订记录: `{summary['runtime_feedback_revision_count']}`",
                f"- 运行反馈监督混合记录: `{summary['runtime_feedback_supervised_mix_count']}`",
                f"- 运行反馈 instruction 混合记录: `{summary['runtime_feedback_instruction_mix_count']}`",
                f"- 运行反馈 chat 混合记录: `{summary['runtime_feedback_chat_mix_count']}`",
                f"- 运行反馈导出系统库刷新: `{format_boolean_label(summary['runtime_feedback_export_db_refresh_ok'])}`",
                f"- 运行反馈导出刷新类型: `{summary['runtime_feedback_export_db_refresh_error_type'] or '-'}`",
                f"- 运行反馈导出刷新消息: `{summary['runtime_feedback_export_db_refresh_message'] or '-'}`",
                f"- 运行反馈导出数据源: `{summary['runtime_feedback_export_system_database_url_redacted'] or '-'}`",
                f"- 运行反馈导出记录: `{summary['runtime_feedback_export_record_count']}` / `偏好 {summary['runtime_feedback_export_preference_record_count']}` / `修订 {summary['runtime_feedback_export_revision_record_count']}`",
                f"- 运行反馈训练包就绪: `{format_boolean_label(summary['runtime_feedback_training_pack_ready_for_tuning'])}`",
                f"- 运行反馈训练包证据类型: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_evidence_type_distribution'])}`",
                f"- 运行反馈训练包缺失证据: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution'])}`",
                f"- 运行反馈训练包复核行动: `{format_trusted_observability_review_action_distribution(summary['runtime_feedback_training_pack_trusted_observability_review_action_distribution'])}`",
                f"- 运行反馈训练包语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution'])}`",
                f"- 运行反馈训练包失败轨迹记录: `{summary['runtime_feedback_training_pack_trusted_observability_trace_failure_record_count']}`",
                f"- 运行反馈训练包可信观测准入: `{format_boolean_label(summary['runtime_feedback_training_pack_trusted_observability_coverage_clear'])}`",
                f"- 运行反馈模型来源就绪: `{format_boolean_label(summary['runtime_feedback_provider_mix_ready'])}`",
                f"- 运行反馈模型驱动反馈: `{summary['runtime_feedback_model_backed_record_count']}` / `目标 {summary['runtime_feedback_target_model_backed_record_count']}` / `剩余 {summary['runtime_feedback_remaining_model_backed_record_count']}`",
                f"- 运行反馈可信观测已覆盖记录: `{summary['runtime_feedback_trusted_observability_observed_record_count']}`",
                f"- 运行反馈可信观测缺失记录: `{summary['runtime_feedback_trusted_observability_missing_record_count']}`",
                f"- 运行反馈可信观测覆盖率: `{summary['runtime_feedback_trusted_observability_observed_rate']}`",
                f"- 运行反馈可信观测准入: `{format_boolean_label(summary['runtime_feedback_trusted_observability_coverage_clear'])}`",
                f"- 运行反馈可信观测证据类型: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_evidence_type_distribution'])}`",
                f"- 运行反馈可信观测缺失证据: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_missing_evidence_distribution'])}`",
                f"- 运行反馈可信观测语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['runtime_feedback_trusted_observability_semantic_evidence_count_distribution'])}`",
                f"- 运行反馈可信观测失败轨迹记录: `{summary['runtime_feedback_trusted_observability_trace_failure_record_count']}`",
                f"- 运行反馈结果质量记录: `{summary['runtime_feedback_result_quality_feedback_record_count']}`",
                f"- 运行反馈结果质量待复核: `{summary['runtime_feedback_result_quality_needs_review_record_count']}`",
                f"- 运行反馈结果质量复核行动: `{summary['runtime_feedback_result_quality_review_action_record_count']}`",
                f"- 运行反馈结果质量复核已清除: `{format_boolean_label(summary['runtime_feedback_result_quality_review_clear'])}`",
                f"- 偏好样本隔离待复核: `{summary['runtime_feedback_preference_skipped_result_quality_needs_review_count']}`",
                f"- 修订样本隔离待复核: `{summary['runtime_feedback_revision_skipped_result_quality_needs_review_count']}`",
                f"- 运行反馈隔离样本待复核: `{summary['runtime_feedback_skipped_result_quality_needs_review_count']}`",
                f"- 运行反馈隔离复核信号: `{format_result_quality_warning_distribution(summary['runtime_feedback_skipped_result_quality_warning_code_distribution'])}`",
                f"- 运行反馈隔离失败轨迹阶段: `{format_failure_stage_distribution(summary['runtime_feedback_skipped_result_quality_failed_trace_stage_distribution'])}`",
                f"- 运行反馈隔离失败轨迹记录: `{summary['runtime_feedback_skipped_result_quality_trace_failure_record_count']}`",
                f"- 运行反馈训练隔离已清除: `{format_boolean_label(summary['runtime_feedback_result_quality_quarantine_clear'])}`",
                f"- 运行反馈调优运营准入: `{format_boolean_label(summary['runtime_feedback_ready_for_operational_tuning'])}`",
                f"- 运行反馈偏好调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_tuning'])}`",
                f"- 运行反馈修订调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_revision_tuning'])}`",
                f"- 运行反馈混合监督调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_supervised_mix_tuning'])}`",
                real_pending_line,
                f"- 真实留出集历史待审核: `{summary['real_holdout_historical_pending_count']}`",
                f"- 真实留出集当前审核池候选: `{summary['real_holdout_current_review_pool_candidate_count']}`",
                f"- 真实留出集当前审核池异常批准: `{summary['real_holdout_current_review_pool_invalid_approved_count']}`",
                f"- 真实留出集清理队列: `总计 {summary['real_holdout_cleanup_queue_count']}` / `待确认 {summary['real_holdout_cleanup_queue_pending_count']}` / `已解决 {summary['real_holdout_cleanup_queue_resolved_count']}` / `已排除 {summary['real_holdout_cleanup_queue_excluded_count']}` / 唯一问题 `{summary['real_holdout_cleanup_queue_unique_question_count']}`",
                f"- 真实留出集清理建议: `改写 {summary['real_holdout_cleanup_suggested_resolved_count']}` / `排除 {summary['real_holdout_cleanup_suggested_excluded_count']}` / `人工复核 {summary['real_holdout_cleanup_manual_review_count']}`",
                f"- 真实留出集同步冲突: `{summary['real_holdout_sync_conflict_overlap_count']}` / 孤立历史审核 `{summary['real_holdout_sync_orphaned_review_count']}`",
                f"- 真实留出集当前审核池评测就绪: `{format_boolean_label(summary['real_holdout_current_review_pool_evaluation_ready'])}`",
                f"- Demo 留出集待审核: `{summary['demo_holdout_pending_count']}`",
                f"- 真实留出集异常批准: `{summary['real_holdout_invalid_approved_count']}`",
                f"- Demo 留出集异常批准: `{summary['demo_holdout_invalid_approved_count']}`",
                f"- 契约数量: `{summary['contract_count']}`",
                f"- 合并记录数: `{summary['combined_record_count']}`",
                f"- 原始映射覆盖率: `{summary['mapping_raw_coverage_rate']}`",
                f"- 分析层映射覆盖率: `{summary['mapping_analytics_coverage_rate']}`",
                f"- 运行反馈记录: `{summary['runtime_feedback_record_count']}`",
                f"- 运行反馈采集阻塞项: `{summary['runtime_feedback_gap_blocker_count']}`",
                f"- 运行反馈有用率: `{summary['runtime_feedback_helpful_rate']}`",
                f"- 运行反馈采纳率: `{summary['runtime_feedback_accepted_rate']}`",
                "",
            ]
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a unified project readiness report for InsightSQL."
    )
    parser.add_argument("--full-verify-report", required=True)
    parser.add_argument("--training-readiness-bundle", required=True)
    parser.add_argument("--data-governance-report", required=True)
    parser.add_argument("--holdout-review-dashboard", required=True)
    parser.add_argument("--runtime-feedback-dashboard", required=True)
    parser.add_argument("--runtime-feedback-gap-report")
    parser.add_argument("--runtime-feedback-export-refresh-report")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=Path(args.full_verify_report),
        training_readiness_bundle_path=Path(args.training_readiness_bundle),
        data_governance_report_path=Path(args.data_governance_report),
        holdout_review_dashboard_path=Path(args.holdout_review_dashboard),
        runtime_feedback_dashboard_path=Path(args.runtime_feedback_dashboard),
        runtime_feedback_gap_report_path=(
            Path(args.runtime_feedback_gap_report)
            if args.runtime_feedback_gap_report
            else None
        ),
        runtime_feedback_export_refresh_report_path=(
            Path(args.runtime_feedback_export_refresh_report)
            if args.runtime_feedback_export_refresh_report
            else None
        ),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
