"""Build delivery-center summaries, briefings, handoff payloads, and archives."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy.orm import Session, selectinload

from app.application.delivery_center import policy
from app.application.delivery_center.dependencies import DeliveryCenterBuilderDependencies
from app.application.governance_labels import (
    governance_status_label,
    runtime_feedback_provider_label,
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.application.operations.command_hints import api_python_script_command
from app.core.config import get_settings
from app.core.request_context import RequestContext
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.db import AuditLogModel, DatasourceModel
from app.models.operation_schemas import (
    DeliveryCenterBriefingRead,
    DeliveryCenterHandoffEvidenceSummaryRead,
    DeliveryCenterHandoffRead,
    DeliveryCenterOverviewRead,
    DeliveryCenterSummaryRead,
    FailureAttributionStageCatalogItemRead,
)
from app.query_runtime.failure_attribution import (
    failure_stage_catalog,
    normalize_failure_stage_distribution,
)

_ARCHIVE_REMOTE_API_PUBLIC_STATUS_KEYS = {
    "remote_api_configured",
    "remote_api_reachable",
    "remote_api_http_status_code",
    "remote_api_error_code",
    "runtime_feedback_model_backed_preflight_remote_api_configured",
    "runtime_feedback_model_backed_preflight_remote_api_reachable",
    "runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    "runtime_feedback_model_backed_preflight_remote_api_error_code",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code",
}
_ARCHIVE_REMOTE_API_SENSITIVE_KEY_SUFFIXES = (
    "remote_api_host",
    "remote_api_base_path",
    "remote_api_model",
    "remote_api_chat_path",
    "remote_api_error_message",
    "remote_api_error",
    "remote_api_response_body",
)
_ARCHIVE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)
_ARCHIVE_TEXT_REPORT_SUFFIXES = {".csv", ".jsonl", ".md", ".txt", ".yaml", ".yml"}


def _read_json(dependencies: DeliveryCenterBuilderDependencies, path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], dependencies.training_artifact_store.read_json(path))


def _is_archive_sensitive_remote_api_key(key: str) -> bool:
    if key in _ARCHIVE_REMOTE_API_PUBLIC_STATUS_KEYS:
        return False
    return any(key.endswith(suffix) for suffix in _ARCHIVE_REMOTE_API_SENSITIVE_KEY_SUFFIXES)


def _redact_archive_secret_text(value: Any) -> str:
    redacted = str(value or "").strip()
    for pattern in _ARCHIVE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:delivery_center_secret]", redacted)
    return redacted


def _humanize_archive_report_text(value: Any) -> str:
    text = str(value or "").strip()
    replacements = (
        ("INSIGHTSQL_LLM_BACKEND 为 heuristic", "模型后端为规则引擎"),
        ("INSIGHTSQL_LLM_BACKEND 为", "模型后端为"),
        ("chat completions", "对话补全"),
        ("provider code", "供应商错误码"),
        ("provider message", "供应商错误信息"),
        (
            "refreshed governance reports from existing runtime feedback artifacts",
            "已基于现有运行反馈导出物刷新治理报告",
        ),
        ("System database unavailable", "系统数据库不可用"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed query sessions", "模型驱动查询会话"),
        ("model-backed provider", "模型驱动供应商"),
        ("model-backed backend", "模型驱动后端"),
        ("model-backed", "模型驱动"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("heuristic", "规则引擎"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = re.sub(r"(?:^|[，,；;]\s*)供应商错误码\s*[=:：]\s*[^，。；;]+", "", text)
    text = re.sub(r"(?:^|[，,；;]\s*)供应商错误信息\s*[=:：]\s*[^。；;]+", "", text)
    text = text.replace("当前 模型后端", "当前模型后端")
    text = text.replace("采集 模型驱动反馈", "采集模型驱动反馈")
    text = text.replace("足够 模型驱动反馈", "足够模型驱动反馈")
    text = text.replace("模型驱动运行 预检", "模型驱动运行预检")
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("运行反馈 目标", "运行反馈目标")
    text = text.replace("偏好反馈 目标", "偏好反馈目标")
    text = text.replace("修订反馈 目标", "修订反馈目标")
    text = text.replace("; ", "，")
    text = text.replace("，。", "。")
    text = text.replace("；。", "。")
    text = _redact_archive_secret_text(text)
    return "" if text.strip() == "。" else text


def _humanize_delivery_action_text(value: Any) -> str:
    text = str(value or "").strip()
    protected_metadata_fields: dict[str, str] = {}
    for index, field in enumerate(dict.fromkeys(re.findall(r"metadata\.[A-Za-z0-9_]+", text))):
        token = f"__INSIGHTSQL_DELIVERY_METADATA_FIELD_{index}__"
        protected_metadata_fields[token] = field
        text = text.replace(field, token)
    replacements = (
        ("project readiness", "项目就绪报告"),
        ("training ops", "训练运营"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("readiness", "就绪报告"),
        ("model-backed", "模型驱动"),
    )
    text = _humanize_archive_report_text(text)
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = text.replace("项目 就绪报告", "项目就绪报告")
    text = text.replace("运行反馈 就绪报告", "运行反馈就绪报告")
    text = text.replace("运行反馈 修订反馈", "运行反馈修订反馈")
    for token, field in protected_metadata_fields.items():
        text = text.replace(token, field)
    return text


def _sanitize_archive_report_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _humanize_archive_report_text(value)
    if isinstance(value, list):
        return [_sanitize_archive_report_payload(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _is_archive_sensitive_remote_api_key(key_text):
                continue
            sanitized[key_text] = _sanitize_archive_report_payload(item)
        return sanitized
    return value


def _archive_report_bytes(dependencies: DeliveryCenterBuilderDependencies, path: Path) -> bytes:
    raw_bytes = dependencies.training_artifact_store.read_bytes(path)
    suffix = path.suffix.lower()
    if suffix in _ARCHIVE_TEXT_REPORT_SUFFIXES:
        try:
            return _archive_text_bytes(raw_bytes.decode("utf-8"))
        except UnicodeDecodeError:
            return raw_bytes
    if suffix != ".json":
        return raw_bytes
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw_bytes
    sanitized = _sanitize_archive_report_payload(payload)
    return json.dumps(sanitized, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def _archive_json_bytes(payload: Any) -> bytes:
    sanitized = _sanitize_archive_report_payload(payload)
    return json.dumps(sanitized, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def _archive_text_bytes(text: str) -> bytes:
    return _humanize_archive_report_text(text).encode("utf-8")


def _path_updated_at(dependencies: DeliveryCenterBuilderDependencies, path: Path) -> str | None:
    return cast(str | None, dependencies.training_artifact_store.updated_at(path))


def _path_entry(
    dependencies: DeliveryCenterBuilderDependencies,
    key: str,
    label: str,
    path: Path,
    kind: str,
) -> dict[str, Any]:
    snapshot_kind = "artifact" if kind == "report" and path.suffix != ".json" else kind
    return cast(
        dict[str, Any],
        dependencies.training_artifact_store.snapshot_entry(key, label, path, kind=snapshot_kind),
    )


def _build_acceptance_checks(full_verify_payload: dict[str, Any]) -> list[dict[str, Any]]:
    steps = full_verify_payload.get("steps", [])
    checks: list[dict[str, Any]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        name = str(step.get("name", "check"))
        command = step.get("command", [])
        checks.append(
            {
                "key": name,
                "label": policy.CHECK_LABELS.get(name, name),
                "ok": bool(step.get("ok", False)),
                "duration_seconds": step.get("duration_seconds", 0),
                "returncode": step.get("returncode"),
                "command": " ".join(str(item) for item in command)
                if isinstance(command, list)
                else str(command),
                "summary": _acceptance_stdout_summary(step.get("stdout")),
            }
        )
    return checks


def _acceptance_stdout_summary(stdout: Any) -> str:
    text = str(stdout or "").strip()
    if not text:
        return ""
    payload = _parse_structured_stdout_payload(text)
    if isinstance(payload, (dict, list)):
        return "结构化输出已记录，详见全链验收报告。"
    last_line = text.splitlines()[-1].strip()
    return last_line


def _parse_structured_stdout_payload(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    lines = text.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if not lines[index].lstrip().startswith(("{", "[")):
            continue
        candidate = "\n".join(lines[index:]).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    try:
        return json.loads(lines[-1].strip())
    except json.JSONDecodeError:
        return None


def _full_verify_system_steps_ok(full_verify_payload: dict[str, Any]) -> bool:
    if full_verify_payload.get("incomplete"):
        return False
    failed_steps = full_verify_payload.get("failed_steps")
    if isinstance(failed_steps, list) and failed_steps:
        return False
    steps = full_verify_payload.get("steps")
    if not isinstance(steps, list) or not steps:
        return False
    return all(isinstance(step, dict) and bool(step.get("ok")) for step in steps)


def _is_release_gate_only_full_verify_failure(
    full_verify_payload: dict[str, Any],
    full_verify_release_scorecard_gate: dict[str, Any],
) -> bool:
    if bool(full_verify_payload.get("ok")):
        return False
    scorecard = full_verify_payload.get("release_scorecard", {})
    if not isinstance(scorecard, dict):
        return False
    scorecard_ok = scorecard.get("ok")
    if scorecard_ok is False:
        return False
    if scorecard_ok is not True and full_verify_release_scorecard_gate["ready"] is not False:
        return False
    return (
        _full_verify_system_steps_ok(full_verify_payload)
        and full_verify_release_scorecard_gate["ready"] is False
    )


def _build_snapshot_drift(
    project_summary: dict[str, Any], refresh_summary: dict[str, Any]
) -> list[dict[str, Any]]:
    drift: list[dict[str, Any]] = []
    for key, label in policy.SUMMARY_DRIFT_LABELS.items():
        left = project_summary.get(key)
        right = refresh_summary.get(key)
        if left != right:
            drift.append(
                {
                    "key": key,
                    "label": label,
                    "project_value": left,
                    "refresh_value": right,
                }
            )
    return drift


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _optional_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _optional_int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _optional_string(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _optional_string_or_int(value: Any) -> str | int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    return text or None


_RELEASE_FEEDBACK_SOURCE_GAP_DEFAULTS: dict[str, Any] = {
    "release_scorecard_runtime_feedback_model_backed_preflight_ready": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_message": "",
    "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": "",
    "release_scorecard_runtime_feedback_model_backed_preflight_local_model": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": None,
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": None,
    "runtime_feedback_model_backed_record_count": 0,
    "runtime_feedback_target_model_backed_record_count": 0,
    "runtime_feedback_remaining_model_backed_record_count": 0,
    "runtime_feedback_export_db_refresh_ok": None,
    "runtime_feedback_export_db_refresh_error_type": None,
    "runtime_feedback_export_db_refresh_message": "",
    "runtime_feedback_export_system_database_url_redacted": None,
    "runtime_feedback_export_system_database_driver": None,
    "runtime_feedback_export_system_database_database": None,
    "runtime_feedback_export_record_count": 0,
    "runtime_feedback_export_preference_record_count": 0,
    "runtime_feedback_export_revision_record_count": 0,
    "real_holdout_source_sufficient": None,
    "real_holdout_source_gap": 0,
    "demo_holdout_source_sufficient": None,
    "demo_holdout_source_gap": 0,
    "real_approved_model_backed_unique_question_count": 0,
    "real_candidate_model_backed_unique_question_count": 0,
    "model_backed_unique_question_count": 0,
    "model_backed_unique_question_source": "",
    "real_candidate_included_count": 0,
    "real_candidate_included_unique_question_count": 0,
    "real_candidate_skipped_non_model_backed_count": 0,
    "real_candidate_skipped_duplicate_count": 0,
    "real_invalid_derived_candidate_count": 0,
    "real_invalid_derived_candidate_reason_distribution": {},
    "real_holdout_standalone_ready_unique_question_count": 0,
    "real_holdout_standalone_ready_source_gap": 0,
    "real_holdout_collection_plan_target_model_backed_unique_question_count": 0,
    "real_holdout_collection_plan_current_model_backed_unique_question_count": 0,
    "real_holdout_collection_plan_remaining_model_backed_unique_question_count": 0,
    "real_holdout_collection_plan_current_session_unique_question_count": 0,
    "real_holdout_collection_plan_session_only_smoke_target_record_count": 0,
    "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": 0,
    "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": 0,
    "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": False,
    "real_holdout_collection_plan_requires_model_backed_session_exports": False,
    "real_holdout_collection_plan_candidate_refresh_can_clear_gap": False,
    "real_holdout_sync_orphaned_review_count": 0,
    "real_holdout_unarchived_orphaned_review_count": 0,
    "real_holdout_orphaned_review_archive_clear": True,
    "missing_session_export_dir_count": 0,
    "missing_session_export_dirs": [],
}


_FULL_VERIFY_RELEASE_SCORECARD_DEFAULTS: dict[str, Any] = {
    "full_verify_release_scorecard_ready": None,
    "full_verify_release_scorecard_status": "missing",
    "full_verify_release_scorecard_blocker_count": 0,
    "full_verify_release_scorecard_blockers": [],
    "full_verify_release_scorecard_review_note_count": 0,
    "full_verify_release_scorecard_review_notes": [],
    "full_verify_release_scorecard_recommended_actions": [],
    "full_verify_release_scorecard_real_holdout_target_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_source_gap": 0,
    "full_verify_release_scorecard_real_holdout_current_review_pool_available": False,
    "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count": 0,
    "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count": 0,
    "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count": 0,
    "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready": False,
    "full_verify_release_scorecard_real_approved_model_backed_unique_question_count": 0,
    "full_verify_release_scorecard_real_standalone_ready_unique_question_count": 0,
    "full_verify_release_scorecard_model_backed_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": 0,
    "full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke": False,
    "full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports": False,
    "full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap": False,
    "full_verify_release_scorecard_runtime_feedback_gap_blocker_count": 0,
    "full_verify_release_scorecard_runtime_feedback_gap_blockers": [],
    "full_verify_release_scorecard_runtime_feedback_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_provider_mix_ready": None,
    "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok": None,
    "full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type": None,
    "full_verify_release_scorecard_runtime_feedback_export_db_refresh_message": "",
    "full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted": None,
    "full_verify_release_scorecard_runtime_feedback_export_system_database_driver": None,
    "full_verify_release_scorecard_runtime_feedback_export_system_database_database": None,
    "full_verify_release_scorecard_runtime_feedback_export_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_export_preference_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_export_revision_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_model_backed_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": None,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions": None,
    "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": 0,
    "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": 0,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message": "",
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": "",
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": None,
    "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": None,
}


def _release_feedback_source_gap_fields(overview: dict[str, Any]) -> dict[str, Any]:
    return {
        key: overview.get(key, default)
        for key, default in _RELEASE_FEEDBACK_SOURCE_GAP_DEFAULTS.items()
    }


def _full_verify_release_scorecard_fields(overview: dict[str, Any]) -> dict[str, Any]:
    return {
        key: overview.get(key, default)
        for key, default in _FULL_VERIFY_RELEASE_SCORECARD_DEFAULTS.items()
    }


def _read_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        count = _optional_int(raw_count)
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return dict(sorted(distribution.items()))


def _read_failure_stage_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    return normalize_failure_stage_distribution(payload.get(key, {}))


def _read_string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _read_recommended_actions(payload: dict[str, Any], key: str) -> list[dict[str, str]]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    actions: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        label = _humanize_delivery_action_text(item.get("label"))
        command = _redact_archive_secret_text(item.get("command"))
        reason = _humanize_delivery_action_text(item.get("reason"))
        if not label or not command:
            continue
        actions.append({"label": label, "command": command, "reason": reason})
    return actions


def _merge_recommended_actions(
    *action_lists: list[dict[str, str]],
) -> list[dict[str, str]]:
    merged: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for actions in action_lists:
        for item in actions:
            label = _humanize_delivery_action_text(item.get("label"))
            command = _redact_archive_secret_text(item.get("command"))
            reason = _humanize_delivery_action_text(item.get("reason"))
            if not label or not command:
                continue
            key = (label, command)
            if key in seen:
                continue
            seen.add(key)
            merged.append({"label": label, "command": command, "reason": reason})
    return merged


def _read_first_int(payload: dict[str, Any], *keys: str) -> int:
    for key in keys:
        if key in payload:
            return _optional_int(payload.get(key))
    return 0


def _read_first_string_list(payload: dict[str, Any], *keys: str) -> list[str]:
    for key in keys:
        value = _read_string_list(payload, key)
        if value:
            return value
    return []


def _distribution_total(distribution: dict[str, int]) -> int:
    return sum(max(_optional_int(count), 0) for count in distribution.values())


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labeled: dict[str, int] = {}
    for key, count in distribution.items():
        label = labels.get(key, key)
        labeled[label] = labeled.get(label, 0) + count
    return dict(sorted(labeled.items()))


def _trusted_observability_status_text(missing_count: int, coverage_clear: bool) -> str:
    if missing_count > 0:
        return f"可信观测缺失 {missing_count} 条"
    if not coverage_clear:
        return "可信观测准入未清除"
    return "可信观测证据已补齐"


def _training_pack_trusted_observability_status_text(
    missing_count: int, coverage_clear: bool
) -> str:
    if missing_count > 0:
        return f"训练包可信观测缺失 {missing_count} 条"
    if not coverage_clear:
        return "训练包可信观测准入未清除"
    return "训练包可信观测证据已补齐"


def _release_feedback_quality_gate_detail(
    *,
    status: Any,
    quarantined_count: Any,
    review_count: Any,
    trusted_observability_missing_count: Any,
    trusted_observability_coverage_clear: Any,
    collection_gap_blocker_count: Any = 0,
    training_pack_trusted_observability_missing_count: Any = 0,
    training_pack_trusted_observability_coverage_clear: Any = True,
    training_pack_trusted_observability_present: Any = False,
    model_backed_preflight_ready: Any = None,
    model_backed_preflight_backend_mode: Any = None,
    real_holdout_source_sufficient: Any = None,
    real_holdout_source_gap: Any = 0,
    real_holdout_standalone_ready_source_gap: Any = 0,
    real_holdout_unarchived_orphaned_review_count: Any = 0,
    real_holdout_orphaned_review_archive_clear: Any = True,
    missing_session_export_dir_count: Any = 0,
) -> str:
    trusted_missing_count = _optional_int(trusted_observability_missing_count)
    trusted_coverage_clear = bool(trusted_observability_coverage_clear)
    collection_gap_count = _optional_int(collection_gap_blocker_count)
    training_pack_missing_count = _optional_int(
        training_pack_trusted_observability_missing_count
    )
    training_pack_coverage_clear = bool(
        training_pack_trusted_observability_coverage_clear
    )
    detail_parts = [
        f"状态 {governance_status_label(status)}",
        f"隔离 {_optional_int(quarantined_count)} 条",
        f"待复核门禁 {_optional_int(review_count)} 项",
        _trusted_observability_status_text(
            trusted_missing_count,
            trusted_coverage_clear,
        ),
    ]
    if collection_gap_count > 0:
        detail_parts.append(f"采集缺口 {collection_gap_count} 项")
    if model_backed_preflight_ready is False:
        backend_mode = (
            str(model_backed_preflight_backend_mode).strip()
            if model_backed_preflight_backend_mode
            else "未记录"
        )
        detail_parts.append(f"模型后端预检未通过({runtime_feedback_provider_label(backend_mode)})")
    source_gap = _optional_int(real_holdout_source_gap)
    if real_holdout_source_sufficient is False or source_gap > 0:
        detail_parts.append(f"真实留出集源池缺口 {source_gap} 条")
    standalone_source_gap = _optional_int(real_holdout_standalone_ready_source_gap)
    if standalone_source_gap > 0:
        detail_parts.append(f"独立可用源池缺口 {standalone_source_gap} 条")
    unarchived_orphaned_count = _optional_int(
        real_holdout_unarchived_orphaned_review_count
    )
    if unarchived_orphaned_count > 0 or not bool(
        real_holdout_orphaned_review_archive_clear
    ):
        detail_parts.append(f"未归档历史审核 {unarchived_orphaned_count} 条")
    missing_export_count = _optional_int(missing_session_export_dir_count)
    if missing_export_count > 0:
        detail_parts.append(f"会话导出缺失 {missing_export_count} 个")
    if (
        bool(training_pack_trusted_observability_present)
        or training_pack_missing_count > 0
        or not training_pack_coverage_clear
    ):
        detail_parts.append(
            _training_pack_trusted_observability_status_text(
                training_pack_missing_count,
                training_pack_coverage_clear,
            )
        )
    return "，".join(detail_parts) + "。"


def _release_feedback_quality_gate_detail_from_overview(overview: dict[str, Any]) -> str:
    return _release_feedback_quality_gate_detail(
        status=overview.get(
            "release_scorecard_runtime_feedback_result_quality_status",
            "missing",
        ),
        quarantined_count=overview.get(
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            0,
        ),
        review_count=overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_count",
            0,
        ),
        trusted_observability_missing_count=overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        trusted_observability_coverage_clear=overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        collection_gap_blocker_count=overview.get(
            "release_scorecard_runtime_feedback_collection_gap_blocker_count",
            0,
        ),
        training_pack_trusted_observability_missing_count=overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            0,
        ),
        training_pack_trusted_observability_coverage_clear=overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ),
        training_pack_trusted_observability_present=(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
            in overview
        ),
        model_backed_preflight_ready=overview.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_ready"
        ),
        model_backed_preflight_backend_mode=overview.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
        ),
        real_holdout_source_sufficient=overview.get("real_holdout_source_sufficient"),
        real_holdout_source_gap=overview.get("real_holdout_source_gap", 0),
        real_holdout_standalone_ready_source_gap=overview.get(
            "real_holdout_standalone_ready_source_gap",
            0,
        ),
        real_holdout_unarchived_orphaned_review_count=overview.get(
            "real_holdout_unarchived_orphaned_review_count",
            0,
        ),
        real_holdout_orphaned_review_archive_clear=overview.get(
            "real_holdout_orphaned_review_archive_clear",
            True,
        ),
        missing_session_export_dir_count=overview.get(
            "missing_session_export_dir_count",
            0,
        ),
    )


def _build_full_verify_release_scorecard_gate(
    full_verify_payload: dict[str, Any],
) -> dict[str, Any]:
    scorecard = full_verify_payload.get("release_scorecard", {})
    if not isinstance(scorecard, dict):
        scorecard = {}
    raw_backend_mode = scorecard.get(
        "runtime_feedback_model_backed_preflight_backend_mode"
    )
    backend_mode = (
        raw_backend_mode.strip()
        if isinstance(raw_backend_mode, str) and raw_backend_mode.strip()
        else None
    )
    return {
        "ready": _optional_bool(scorecard.get("ready")),
        "status": str(scorecard.get("status") or "missing"),
        "blocker_count": _optional_int(scorecard.get("blocker_count")),
        "blockers": [
            _humanize_archive_report_text(item)
            for item in _read_string_list(scorecard, "blockers")
        ],
        "review_note_count": _optional_int(scorecard.get("review_note_count")),
        "review_notes": [
            _humanize_archive_report_text(item)
            for item in _read_string_list(scorecard, "review_notes")
        ],
        "recommended_actions": _read_recommended_actions(
            scorecard,
            "recommended_actions",
        ),
        "real_holdout_source_gap": _optional_int(
            scorecard.get("real_holdout_source_gap")
        ),
        "real_holdout_target_unique_question_count": _optional_int(
            scorecard.get("real_holdout_target_unique_question_count")
        ),
        "real_holdout_current_review_pool_available": (
            _optional_bool(
                scorecard.get("real_holdout_current_review_pool_available")
            )
            or False
        ),
        "real_holdout_current_review_pool_candidate_count": _optional_int(
            scorecard.get("real_holdout_current_review_pool_candidate_count")
        ),
        "real_holdout_current_review_pool_pending_count": _optional_int(
            scorecard.get("real_holdout_current_review_pool_pending_count")
        ),
        "real_holdout_current_review_pool_invalid_approved_count": _optional_int(
            scorecard.get("real_holdout_current_review_pool_invalid_approved_count")
        ),
        "real_holdout_current_review_pool_evaluation_ready": (
            _optional_bool(
                scorecard.get("real_holdout_current_review_pool_evaluation_ready")
            )
            or False
        ),
        "real_approved_model_backed_unique_question_count": _optional_int(
            scorecard.get("real_approved_model_backed_unique_question_count")
        ),
        "real_candidate_model_backed_unique_question_count": _optional_int(
            scorecard.get("real_candidate_model_backed_unique_question_count")
        ),
        "real_standalone_ready_unique_question_count": _optional_int(
            scorecard.get("real_standalone_ready_unique_question_count")
        ),
        "model_backed_unique_question_count": _optional_int(
            scorecard.get("model_backed_unique_question_count")
        ),
        "model_backed_unique_question_source": _optional_string(
            scorecard.get("model_backed_unique_question_source")
        )
        or "",
        "real_holdout_collection_plan_target_model_backed_unique_question_count": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_current_model_backed_unique_question_count": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_current_session_unique_question_count": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_current_session_unique_question_count"
            )
        ),
        "real_holdout_collection_plan_session_only_smoke_target_record_count": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_session_only_smoke_target_record_count"
            )
        ),
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            )
        ),
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": _optional_int(
            scorecard.get(
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            )
        ),
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": _optional_bool(
            scorecard.get(
                "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
            )
        )
        or False,
        "real_holdout_collection_plan_requires_model_backed_session_exports": _optional_bool(
            scorecard.get("real_holdout_collection_plan_requires_model_backed_session_exports")
        )
        or False,
        "real_holdout_collection_plan_candidate_refresh_can_clear_gap": _optional_bool(
            scorecard.get("real_holdout_collection_plan_candidate_refresh_can_clear_gap")
        )
        or False,
        "runtime_feedback_gap_blocker_count": _optional_int(
            scorecard.get("runtime_feedback_gap_blocker_count")
        ),
        "runtime_feedback_gap_blockers": [
            _humanize_archive_report_text(item)
            for item in _read_string_list(
                scorecard,
                "runtime_feedback_gap_blockers",
            )
        ],
        "runtime_feedback_record_count": _optional_int(
            scorecard.get("runtime_feedback_record_count")
        ),
        "runtime_feedback_provider_mix_ready": _optional_bool(
            scorecard.get("runtime_feedback_provider_mix_ready")
        ),
        "runtime_feedback_export_db_refresh_ok": _optional_bool(
            scorecard.get("runtime_feedback_export_db_refresh_ok")
        ),
        "runtime_feedback_export_db_refresh_error_type": _optional_string(
            scorecard.get("runtime_feedback_export_db_refresh_error_type")
        ),
        "runtime_feedback_export_db_refresh_message": _optional_string(
            scorecard.get("runtime_feedback_export_db_refresh_message")
        )
        or "",
        "runtime_feedback_export_system_database_url_redacted": _optional_string(
            scorecard.get("runtime_feedback_export_system_database_url_redacted")
        ),
        "runtime_feedback_export_system_database_driver": _optional_string(
            scorecard.get("runtime_feedback_export_system_database_driver")
        ),
        "runtime_feedback_export_system_database_database": _optional_string(
            scorecard.get("runtime_feedback_export_system_database_database")
        ),
        "runtime_feedback_export_record_count": _optional_int(
            scorecard.get("runtime_feedback_export_record_count")
        ),
        "runtime_feedback_export_preference_record_count": _optional_int(
            scorecard.get("runtime_feedback_export_preference_record_count")
        ),
        "runtime_feedback_export_revision_record_count": _optional_int(
            scorecard.get("runtime_feedback_export_revision_record_count")
        ),
        "runtime_feedback_model_backed_record_count": _optional_int(
            scorecard.get("runtime_feedback_model_backed_record_count")
        ),
        "runtime_feedback_target_model_backed_record_count": _optional_int(
            scorecard.get("runtime_feedback_target_model_backed_record_count")
        ),
        "runtime_feedback_remaining_model_backed_record_count": _optional_int(
            scorecard.get("runtime_feedback_remaining_model_backed_record_count")
        ),
        "runtime_feedback_collection_plan_requires_new_sessions": _optional_bool(
            scorecard.get("runtime_feedback_collection_plan_requires_new_sessions")
        ),
        "runtime_feedback_collection_plan_minimum_new_session_count": _optional_int(
            scorecard.get("runtime_feedback_collection_plan_minimum_new_session_count")
        ),
        "runtime_feedback_collection_plan_queued_session_candidate_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_plan_queued_session_candidate_count"
            )
        ),
        "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
            )
        ),
        "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
            )
        ),
        "runtime_feedback_collection_plan_requires_model_backed_sessions": _optional_bool(
            scorecard.get(
                "runtime_feedback_collection_plan_requires_model_backed_sessions"
            )
        ),
        "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
            )
        ),
        "runtime_feedback_collection_workbook_planned_feedback_record_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_workbook_planned_feedback_record_count"
            )
        ),
        "runtime_feedback_collection_workbook_planned_preference_label_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_workbook_planned_preference_label_count"
            )
        ),
        "runtime_feedback_collection_workbook_planned_revision_label_count": _optional_int(
            scorecard.get(
                "runtime_feedback_collection_workbook_planned_revision_label_count"
            )
        ),
        "runtime_feedback_model_backed_preflight_ready": _optional_bool(
            scorecard.get("runtime_feedback_model_backed_preflight_ready")
        ),
        "runtime_feedback_model_backed_preflight_backend_mode": backend_mode,
        "runtime_feedback_model_backed_preflight_message": _optional_string(
            scorecard.get("runtime_feedback_model_backed_preflight_message")
        )
        or "",
        "runtime_feedback_model_backed_preflight_remediation_hint": _optional_string(
            scorecard.get("runtime_feedback_model_backed_preflight_remediation_hint")
        )
        or "",
        "runtime_feedback_model_backed_preflight_local_model": _optional_string(
            scorecard.get("runtime_feedback_model_backed_preflight_local_model")
        ),
        "runtime_feedback_model_backed_preflight_local_selected_model_available": _optional_bool(
            scorecard.get(
                "runtime_feedback_model_backed_preflight_local_selected_model_available"
            )
        ),
        "runtime_feedback_model_backed_preflight_local_project_ready": _optional_bool(
            scorecard.get("runtime_feedback_model_backed_preflight_local_project_ready")
        ),
        "runtime_feedback_model_backed_preflight_local_supports_chat_completions": _optional_bool(
            scorecard.get(
                "runtime_feedback_model_backed_preflight_local_supports_chat_completions"
            )
        ),
        "runtime_feedback_model_backed_preflight_remote_api_http_status_code": (
            _optional_int_or_none(
                scorecard.get(
                    "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
                )
            )
        ),
        "runtime_feedback_model_backed_preflight_remote_api_error_code": (
            _optional_string_or_int(
                scorecard.get(
                    "runtime_feedback_model_backed_preflight_remote_api_error_code"
                )
            )
        ),
    }


def _full_verify_release_scorecard_gate_detail(overview: dict[str, Any]) -> str:
    status = overview.get("full_verify_release_scorecard_status", "missing")
    blocker_count = _optional_int(
        overview.get("full_verify_release_scorecard_blocker_count")
    )
    review_note_count = _optional_int(
        overview.get("full_verify_release_scorecard_review_note_count")
    )
    pending_count = max(blocker_count, review_note_count)
    source_gap = _optional_int(
        overview.get("full_verify_release_scorecard_real_holdout_source_gap")
    )
    target_unique_question_count = _optional_int(
        overview.get(
            "full_verify_release_scorecard_real_holdout_target_unique_question_count"
        )
    )
    backend_mode = overview.get(
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
    )
    detail_parts = [
        f"发布门禁状态 {governance_status_label(status)}",
        f"{pending_count} 项待处理",
    ]
    if source_gap > 0:
        source_gap_text = f"{source_gap} 条"
        if target_unique_question_count > 0:
            source_gap_text = f"{source_gap}/{target_unique_question_count} 条"
        detail_parts.append(f"真实留出集源池缺口 {source_gap_text}")
    if backend_mode:
        detail_parts.append(f"模型预检：{runtime_feedback_provider_label(backend_mode)}")
    export_db_refresh_ok = overview.get(
        "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok"
    )
    if export_db_refresh_ok is False:
        detail_parts.append("运行反馈导出未从系统库刷新")
    preflight_message = _optional_string(
        overview.get(
            "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message"
        )
    )
    if preflight_message:
        detail_parts.append(preflight_message.rstrip("。；"))
    runtime_feedback_model_backed_count = _optional_int(
        overview.get(
            "full_verify_release_scorecard_runtime_feedback_model_backed_record_count"
        )
    )
    runtime_feedback_target_model_backed_count = _optional_int(
        overview.get(
            "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count"
        )
    )
    runtime_feedback_remaining_model_backed_count = _optional_int(
        overview.get(
            "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count"
        )
    )
    if (
        runtime_feedback_model_backed_count > 0
        or runtime_feedback_target_model_backed_count > 0
        or runtime_feedback_remaining_model_backed_count > 0
    ):
        detail_parts.append(
            "模型驱动反馈 "
            f"{runtime_feedback_model_backed_count}/"
            f"{runtime_feedback_target_model_backed_count} 条，"
            f"仍缺 {runtime_feedback_remaining_model_backed_count} 条"
        )
    return "；".join(detail_parts) + "。"


def _summary_overview_dict(summary: DeliveryCenterSummaryRead) -> dict[str, Any]:
    return cast(dict[str, Any], summary.overview.model_dump(mode="json"))


def _release_feedback_quality_issue_present(gate: dict[str, Any]) -> bool:
    return bool(
        str(gate.get("status") or "").lower()
        in {"review", "fail", "failed", "block", "blocked"}
        or _optional_int(gate.get("needs_review_count")) > 0
        or _optional_int(gate.get("quarantined_needs_review_count")) > 0
        or _optional_int(gate.get("review_count")) > 0
        or gate.get("review_clear") is False
        or gate.get("quarantine_clear") is False
        or _optional_int(gate.get("trusted_observability_missing_record_count")) > 0
        or gate.get("trusted_observability_coverage_clear") is False
        or _optional_int(
            gate.get("training_pack_trusted_observability_missing_evidence_count")
        )
        > 0
        or gate.get("training_pack_trusted_observability_coverage_clear") is False
    )


def _build_release_feedback_quality_gate(refresh_summary: dict[str, Any]) -> dict[str, Any]:
    status = str(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_status") or "missing"
    )
    result_quality_message = str(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_message")
        or ""
    )
    feedback_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_feedback_count")
    )
    needs_review_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_needs_review_count")
    )
    review_action_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_review_action_count")
    )
    quarantined_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_quarantined_needs_review_count")
    )
    review_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_review_count")
    )
    collection_gap_status = str(
        refresh_summary.get("release_scorecard_runtime_feedback_collection_gap_status")
        or "missing"
    )
    collection_gap_blocker_count = _optional_int(
        refresh_summary.get("release_scorecard_runtime_feedback_collection_gap_blocker_count")
    )
    if collection_gap_blocker_count == 0:
        collection_gap_blocker_count = _optional_int(
            refresh_summary.get("runtime_feedback_gap_blocker_count")
        )
    collection_gap_blockers = _read_string_list(
        refresh_summary,
        "release_scorecard_runtime_feedback_collection_gap_blockers",
    )
    if not collection_gap_blockers:
        collection_gap_blockers = _read_string_list(
            refresh_summary,
            "runtime_feedback_gap_blockers",
        )
    if collection_gap_blocker_count == 0 and collection_gap_blockers:
        collection_gap_blocker_count = len(collection_gap_blockers)
    if collection_gap_status == "missing" and collection_gap_blocker_count > 0:
        collection_gap_status = "review"
    collection_gap_clear = bool(
        collection_gap_blocker_count == 0
        and collection_gap_status not in {"review", "fail", "failed", "block", "blocked"}
    )
    collection_gap_message = str(
        refresh_summary.get("release_scorecard_runtime_feedback_collection_gap_message") or ""
    )
    if not collection_gap_message and collection_gap_blocker_count > 0:
        collection_gap_message = "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。"
    collection_plan_requires_new_sessions = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            False,
        )
    )
    collection_plan_minimum_new_session_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count"
        )
    )
    collection_plan_queued_session_candidate_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count"
        )
    )
    collection_plan_model_backed_queued_session_candidate_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        )
    )
    collection_plan_non_model_backed_queued_session_candidate_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        )
    )
    collection_plan_remaining_record_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_record_count"
        )
    )
    collection_plan_remaining_preference_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count"
        )
    )
    collection_plan_remaining_revision_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count"
        )
    )
    collection_plan_needs_preference_labels = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels",
            False,
        )
    )
    collection_plan_needs_revision_labels = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels",
            False,
        )
    )
    collection_workbook_planned_feedback_record_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
        )
    )
    collection_workbook_planned_preference_label_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
        )
    )
    collection_workbook_planned_revision_label_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
        )
    )
    model_backed_preflight_ready = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_ready"
        )
    )
    raw_model_backed_preflight_backend_mode = refresh_summary.get(
        "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
    )
    model_backed_preflight_backend_mode = (
        raw_model_backed_preflight_backend_mode.strip()
        if isinstance(raw_model_backed_preflight_backend_mode, str)
        and raw_model_backed_preflight_backend_mode.strip()
        else None
    )
    model_backed_preflight_message = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_message"
        )
        or ""
    )
    model_backed_preflight_remediation_hint = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
        )
        or ""
    )
    model_backed_preflight_local_model = _optional_string(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_local_model"
        )
    )
    model_backed_preflight_local_selected_model_available = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available"
        )
    )
    model_backed_preflight_local_project_ready = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready"
        )
    )
    model_backed_preflight_local_supports_chat_completions = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions"
        )
    )
    model_backed_preflight_remote_api_configured = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
        )
    )
    model_backed_preflight_remote_api_reachable = _optional_bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
        )
    )
    model_backed_preflight_remote_api_http_status_code = _optional_int_or_none(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        )
    )
    model_backed_preflight_remote_api_error_code = _optional_string_or_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
        )
    )
    runtime_feedback_model_backed_record_count = _optional_int(
        refresh_summary.get("runtime_feedback_model_backed_record_count")
    )
    runtime_feedback_target_model_backed_record_count = _optional_int(
        refresh_summary.get("runtime_feedback_target_model_backed_record_count")
    )
    runtime_feedback_remaining_model_backed_record_count = _optional_int(
        refresh_summary.get("runtime_feedback_remaining_model_backed_record_count")
    )
    real_holdout_source_sufficient = _optional_bool(
        refresh_summary.get("real_holdout_source_sufficient")
    )
    real_holdout_source_gap = _optional_int(
        refresh_summary.get("real_holdout_source_gap")
    )
    demo_holdout_source_sufficient = _optional_bool(
        refresh_summary.get("demo_holdout_source_sufficient")
    )
    demo_holdout_source_gap = _optional_int(
        refresh_summary.get("demo_holdout_source_gap")
    )
    model_backed_unique_question_count = _optional_int(
        refresh_summary.get("model_backed_unique_question_count")
    )
    model_backed_unique_question_source = _optional_string(
        refresh_summary.get("model_backed_unique_question_source")
    ) or ""
    real_approved_model_backed_unique_question_count = _optional_int(
        refresh_summary.get("real_approved_model_backed_unique_question_count")
    )
    real_candidate_model_backed_unique_question_count = _optional_int(
        refresh_summary.get("real_candidate_model_backed_unique_question_count")
    )
    real_candidate_included_count = _optional_int(
        refresh_summary.get("real_candidate_included_count")
    )
    real_candidate_included_unique_question_count = _optional_int(
        refresh_summary.get("real_candidate_included_unique_question_count")
    )
    real_candidate_skipped_non_model_backed_count = _optional_int(
        refresh_summary.get("real_candidate_skipped_non_model_backed_count")
    )
    real_candidate_skipped_duplicate_count = _optional_int(
        refresh_summary.get("real_candidate_skipped_duplicate_count")
    )
    real_invalid_derived_candidate_count = _optional_int(
        refresh_summary.get("real_invalid_derived_candidate_count")
    )
    real_invalid_derived_candidate_reason_distribution = _read_distribution(
        refresh_summary,
        "real_invalid_derived_candidate_reason_distribution",
    )
    real_holdout_standalone_ready_unique_question_count = _optional_int(
        refresh_summary.get("real_holdout_standalone_ready_unique_question_count")
    )
    real_holdout_standalone_ready_source_gap = _optional_int(
        refresh_summary.get("real_holdout_standalone_ready_source_gap")
    )
    real_holdout_collection_plan_target_model_backed_unique_question_count = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            )
        )
    )
    real_holdout_collection_plan_current_model_backed_unique_question_count = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            )
        )
    )
    real_holdout_collection_plan_remaining_model_backed_unique_question_count = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            )
        )
    )
    real_holdout_collection_plan_current_session_unique_question_count = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_current_session_unique_question_count"
            )
        )
    )
    real_holdout_collection_plan_session_only_smoke_target_record_count = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_session_only_smoke_target_record_count"
            )
        )
    )
    real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            )
        )
    )
    real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap = (
        _optional_int(
            refresh_summary.get(
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            )
        )
    )
    real_holdout_collection_plan_requires_additional_question_collection_after_smoke = (
        _optional_bool(
            refresh_summary.get(
                "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
            )
        )
        or False
    )
    real_holdout_collection_plan_requires_model_backed_session_exports = (
        _optional_bool(
            refresh_summary.get(
                "real_holdout_collection_plan_requires_model_backed_session_exports"
            )
        )
        or False
    )
    real_holdout_collection_plan_candidate_refresh_can_clear_gap = (
        _optional_bool(
            refresh_summary.get(
                "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
            )
        )
        or False
    )
    real_holdout_sync_orphaned_review_count = _optional_int(
        refresh_summary.get("real_holdout_sync_orphaned_review_count")
    )
    if "real_holdout_unarchived_orphaned_review_count" in refresh_summary:
        real_holdout_unarchived_orphaned_review_count = _optional_int(
            refresh_summary.get("real_holdout_unarchived_orphaned_review_count")
        )
    else:
        real_holdout_unarchived_orphaned_review_count = (
            real_holdout_sync_orphaned_review_count
        )
    real_holdout_orphaned_review_archive_clear = bool(
        refresh_summary.get(
            "real_holdout_orphaned_review_archive_clear",
            real_holdout_unarchived_orphaned_review_count == 0,
        )
    )
    if real_holdout_unarchived_orphaned_review_count > 0:
        real_holdout_orphaned_review_archive_clear = False
    missing_session_export_dirs = _read_string_list(
        refresh_summary,
        "missing_session_export_dirs",
    )
    missing_session_export_dir_count = _optional_int(
        refresh_summary.get("missing_session_export_dir_count")
    )
    if missing_session_export_dir_count == 0 and missing_session_export_dirs:
        missing_session_export_dir_count = len(missing_session_export_dirs)
    review_clear = bool(
        refresh_summary.get("release_scorecard_runtime_feedback_result_quality_review_clear")
        if "release_scorecard_runtime_feedback_result_quality_review_clear"
        in refresh_summary
        else needs_review_count == 0 and review_count == 0
    )
    quarantine_clear = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
        )
        if "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
        in refresh_summary
        else quarantined_count == 0
    )
    gate_present = status != "missing" or any(
        [
            feedback_count,
            needs_review_count,
            review_action_count,
            quarantined_count,
            review_count,
            collection_gap_blocker_count,
            model_backed_preflight_ready is not None,
            model_backed_preflight_backend_mode,
            model_backed_preflight_message,
            model_backed_preflight_local_model,
            model_backed_preflight_local_selected_model_available is not None,
            model_backed_preflight_local_project_ready is not None,
            model_backed_preflight_local_supports_chat_completions is not None,
            model_backed_preflight_remote_api_configured is not None,
            model_backed_preflight_remote_api_reachable is not None,
            runtime_feedback_model_backed_record_count,
            runtime_feedback_target_model_backed_record_count,
            runtime_feedback_remaining_model_backed_record_count,
            real_holdout_source_sufficient is not None,
            real_holdout_source_gap,
            demo_holdout_source_sufficient is not None,
            demo_holdout_source_gap,
            real_approved_model_backed_unique_question_count,
            real_candidate_model_backed_unique_question_count,
            model_backed_unique_question_count,
            model_backed_unique_question_source,
            real_candidate_included_count,
            real_candidate_included_unique_question_count,
            real_candidate_skipped_non_model_backed_count,
            real_candidate_skipped_duplicate_count,
            real_holdout_standalone_ready_unique_question_count,
            real_holdout_standalone_ready_source_gap,
            real_holdout_collection_plan_target_model_backed_unique_question_count,
            real_holdout_collection_plan_current_model_backed_unique_question_count,
            real_holdout_collection_plan_remaining_model_backed_unique_question_count,
            real_holdout_collection_plan_current_session_unique_question_count,
            real_holdout_collection_plan_session_only_smoke_target_record_count,
            real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
            real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
            real_holdout_collection_plan_requires_additional_question_collection_after_smoke,
            real_holdout_collection_plan_requires_model_backed_session_exports,
            real_holdout_collection_plan_candidate_refresh_can_clear_gap,
            real_holdout_sync_orphaned_review_count,
            real_holdout_unarchived_orphaned_review_count,
            not real_holdout_orphaned_review_archive_clear,
            missing_session_export_dir_count,
        ]
    )
    warning_code_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_warning_code_distribution",
    )
    warning_label_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_warning_label_distribution",
    )
    if not warning_label_distribution:
        warning_label_distribution = _label_distribution(
            warning_code_distribution,
            RESULT_QUALITY_WARNING_LABELS,
        )
    trusted_observability_evidence_type_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
    )
    trusted_observability_missing_evidence_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
    )
    trusted_observability_missing_record_count = _optional_int(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        )
    )
    trusted_observability_coverage_clear = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            trusted_observability_missing_record_count == 0,
        )
    )
    trusted_observability_status = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_status"
        )
        or ("ready" if trusted_observability_coverage_clear else "review")
    )
    trusted_observability_message = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_message"
        )
        or ""
    )
    trusted_observability_semantic_evidence_count_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
    )
    trusted_observability_trace_failure_samples = _read_first_string_list(
        refresh_summary,
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples",
        "runtime_feedback_trusted_observability_trace_failure_samples",
    )
    trusted_observability_trace_failure_record_count = _read_first_int(
        refresh_summary,
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count",
        "runtime_feedback_trusted_observability_trace_failure_record_count",
    )
    if (
        trusted_observability_trace_failure_record_count == 0
        and trusted_observability_trace_failure_samples
    ):
        trusted_observability_trace_failure_record_count = len(
            trusted_observability_trace_failure_samples
        )
    training_pack_trusted_observability_evidence_type_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
    )
    training_pack_trusted_observability_missing_evidence_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
    )
    training_pack_trusted_observability_missing_evidence_count = _distribution_total(
        training_pack_trusted_observability_missing_evidence_distribution
    )
    training_pack_trusted_observability_coverage_clear = bool(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            training_pack_trusted_observability_missing_evidence_count == 0,
        )
    )
    if training_pack_trusted_observability_missing_evidence_count > 0:
        training_pack_trusted_observability_coverage_clear = False
    training_pack_trusted_observability_status = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
        )
        or ("ready" if training_pack_trusted_observability_coverage_clear else "review")
    )
    training_pack_trusted_observability_message = str(
        refresh_summary.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
        )
        or ""
    )
    training_pack_trusted_observability_semantic_evidence_count_distribution = (
        _read_distribution(
            refresh_summary,
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
        )
    )
    training_pack_trusted_observability_review_action_distribution = _read_distribution(
        refresh_summary,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
    )
    training_pack_trusted_observability_trace_failure_samples = _read_first_string_list(
        refresh_summary,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
    )
    training_pack_trusted_observability_trace_failure_record_count = _read_first_int(
        refresh_summary,
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
    )
    if (
        training_pack_trusted_observability_trace_failure_record_count == 0
        and training_pack_trusted_observability_trace_failure_samples
    ):
        training_pack_trusted_observability_trace_failure_record_count = len(
            training_pack_trusted_observability_trace_failure_samples
        )
    skipped_result_quality_trace_failure_samples = _read_first_string_list(
        refresh_summary,
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples",
        "runtime_feedback_skipped_result_quality_trace_failure_samples",
    )
    skipped_result_quality_trace_failure_record_count = _read_first_int(
        refresh_summary,
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count",
        "runtime_feedback_skipped_result_quality_trace_failure_record_count",
    )
    if (
        skipped_result_quality_trace_failure_record_count == 0
        and skipped_result_quality_trace_failure_samples
    ):
        skipped_result_quality_trace_failure_record_count = len(
            skipped_result_quality_trace_failure_samples
        )
    gate_present = (
        gate_present
        or trusted_observability_missing_record_count > 0
        or training_pack_trusted_observability_missing_evidence_count > 0
        or collection_gap_blocker_count > 0
        or collection_plan_requires_new_sessions
        or collection_plan_remaining_record_count > 0
        or collection_plan_remaining_preference_count > 0
        or collection_plan_remaining_revision_count > 0
        or model_backed_preflight_ready is False
        or real_holdout_source_sufficient is False
        or real_holdout_source_gap > 0
        or real_holdout_standalone_ready_source_gap > 0
        or real_holdout_unarchived_orphaned_review_count > 0
        or not real_holdout_orphaned_review_archive_clear
        or missing_session_export_dir_count > 0
        or (
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
            in refresh_summary
        )
        or (
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
            in refresh_summary
        )
    )
    quality_gate = {
        "status": status,
        "needs_review_count": needs_review_count,
        "quarantined_needs_review_count": quarantined_count,
        "review_count": review_count,
        "review_clear": review_clear if gate_present else True,
        "quarantine_clear": quarantine_clear if gate_present else True,
        "trusted_observability_missing_record_count": trusted_observability_missing_record_count,
        "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
        "training_pack_trusted_observability_missing_evidence_count": training_pack_trusted_observability_missing_evidence_count,
        "training_pack_trusted_observability_coverage_clear": training_pack_trusted_observability_coverage_clear,
    }
    quality_clear = not _release_feedback_quality_issue_present(quality_gate)
    clear = bool(
        not gate_present
        or (
            quality_clear
            and collection_gap_clear
            and model_backed_preflight_ready is not False
            and real_holdout_source_sufficient is not False
            and real_holdout_source_gap == 0
            and real_holdout_standalone_ready_source_gap == 0
            and real_holdout_unarchived_orphaned_review_count == 0
            and real_holdout_orphaned_review_archive_clear
            and missing_session_export_dir_count == 0
        )
    )

    return {
        "status": status,
        "result_quality_message": result_quality_message,
        "feedback_count": feedback_count,
        "needs_review_count": needs_review_count,
        "review_action_count": review_action_count,
        "review_clear": review_clear if gate_present else True,
        "collection_gap_status": collection_gap_status,
        "collection_gap_blocker_count": collection_gap_blocker_count,
        "collection_gap_blockers": collection_gap_blockers,
        "collection_gap_clear": collection_gap_clear,
        "collection_gap_message": collection_gap_message,
        "collection_plan_requires_new_sessions": collection_plan_requires_new_sessions,
        "collection_plan_minimum_new_session_count": collection_plan_minimum_new_session_count,
        "collection_plan_queued_session_candidate_count": collection_plan_queued_session_candidate_count,
        "collection_plan_model_backed_queued_session_candidate_count": collection_plan_model_backed_queued_session_candidate_count,
        "collection_plan_non_model_backed_queued_session_candidate_count": collection_plan_non_model_backed_queued_session_candidate_count,
        "collection_plan_remaining_record_count": collection_plan_remaining_record_count,
        "collection_plan_remaining_preference_count": collection_plan_remaining_preference_count,
        "collection_plan_remaining_revision_count": collection_plan_remaining_revision_count,
        "collection_plan_needs_preference_labels": collection_plan_needs_preference_labels,
        "collection_plan_needs_revision_labels": collection_plan_needs_revision_labels,
        "collection_workbook_planned_feedback_record_count": collection_workbook_planned_feedback_record_count,
        "collection_workbook_planned_preference_label_count": collection_workbook_planned_preference_label_count,
        "collection_workbook_planned_revision_label_count": collection_workbook_planned_revision_label_count,
        "model_backed_preflight_ready": model_backed_preflight_ready,
        "model_backed_preflight_backend_mode": model_backed_preflight_backend_mode,
        "model_backed_preflight_message": model_backed_preflight_message,
        "model_backed_preflight_remediation_hint": model_backed_preflight_remediation_hint,
        "model_backed_preflight_local_model": model_backed_preflight_local_model,
        "model_backed_preflight_local_selected_model_available": model_backed_preflight_local_selected_model_available,
        "model_backed_preflight_local_project_ready": model_backed_preflight_local_project_ready,
        "model_backed_preflight_local_supports_chat_completions": model_backed_preflight_local_supports_chat_completions,
        "model_backed_preflight_remote_api_configured": model_backed_preflight_remote_api_configured,
        "model_backed_preflight_remote_api_reachable": model_backed_preflight_remote_api_reachable,
        "model_backed_preflight_remote_api_http_status_code": model_backed_preflight_remote_api_http_status_code,
        "model_backed_preflight_remote_api_error_code": model_backed_preflight_remote_api_error_code,
        "runtime_feedback_model_backed_record_count": runtime_feedback_model_backed_record_count,
        "runtime_feedback_target_model_backed_record_count": runtime_feedback_target_model_backed_record_count,
        "runtime_feedback_remaining_model_backed_record_count": runtime_feedback_remaining_model_backed_record_count,
        "real_holdout_source_sufficient": real_holdout_source_sufficient,
        "real_holdout_source_gap": real_holdout_source_gap,
        "demo_holdout_source_sufficient": demo_holdout_source_sufficient,
        "demo_holdout_source_gap": demo_holdout_source_gap,
        "real_approved_model_backed_unique_question_count": real_approved_model_backed_unique_question_count,
        "real_candidate_model_backed_unique_question_count": real_candidate_model_backed_unique_question_count,
        "model_backed_unique_question_count": model_backed_unique_question_count,
        "model_backed_unique_question_source": model_backed_unique_question_source,
        "real_candidate_included_count": real_candidate_included_count,
        "real_candidate_included_unique_question_count": real_candidate_included_unique_question_count,
        "real_candidate_skipped_non_model_backed_count": real_candidate_skipped_non_model_backed_count,
        "real_candidate_skipped_duplicate_count": real_candidate_skipped_duplicate_count,
        "real_invalid_derived_candidate_count": real_invalid_derived_candidate_count,
        "real_invalid_derived_candidate_reason_distribution": real_invalid_derived_candidate_reason_distribution,
        "real_holdout_standalone_ready_unique_question_count": real_holdout_standalone_ready_unique_question_count,
        "real_holdout_standalone_ready_source_gap": real_holdout_standalone_ready_source_gap,
        "real_holdout_collection_plan_target_model_backed_unique_question_count": real_holdout_collection_plan_target_model_backed_unique_question_count,
        "real_holdout_collection_plan_current_model_backed_unique_question_count": real_holdout_collection_plan_current_model_backed_unique_question_count,
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count": real_holdout_collection_plan_remaining_model_backed_unique_question_count,
        "real_holdout_collection_plan_current_session_unique_question_count": real_holdout_collection_plan_current_session_unique_question_count,
        "real_holdout_collection_plan_session_only_smoke_target_record_count": real_holdout_collection_plan_session_only_smoke_target_record_count,
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": real_holdout_collection_plan_requires_additional_question_collection_after_smoke,
        "real_holdout_collection_plan_requires_model_backed_session_exports": real_holdout_collection_plan_requires_model_backed_session_exports,
        "real_holdout_collection_plan_candidate_refresh_can_clear_gap": real_holdout_collection_plan_candidate_refresh_can_clear_gap,
        "real_holdout_sync_orphaned_review_count": real_holdout_sync_orphaned_review_count,
        "real_holdout_unarchived_orphaned_review_count": real_holdout_unarchived_orphaned_review_count,
        "real_holdout_orphaned_review_archive_clear": real_holdout_orphaned_review_archive_clear,
        "missing_session_export_dir_count": missing_session_export_dir_count,
        "missing_session_export_dirs": missing_session_export_dirs,
        "quarantined_needs_review_count": quarantined_count,
        "warning_code_distribution": warning_code_distribution,
        "warning_label_distribution": warning_label_distribution,
        "trusted_observability_evidence_type_distribution": trusted_observability_evidence_type_distribution,
        "trusted_observability_missing_evidence_distribution": trusted_observability_missing_evidence_distribution,
        "trusted_observability_missing_record_count": trusted_observability_missing_record_count,
        "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
        "trusted_observability_status": trusted_observability_status,
        "trusted_observability_message": trusted_observability_message,
        "trusted_observability_semantic_evidence_count_distribution": trusted_observability_semantic_evidence_count_distribution,
        "trusted_observability_trace_failure_record_count": trusted_observability_trace_failure_record_count,
        "trusted_observability_trace_failure_samples": trusted_observability_trace_failure_samples,
        "training_pack_trusted_observability_evidence_type_distribution": training_pack_trusted_observability_evidence_type_distribution,
        "training_pack_trusted_observability_missing_evidence_distribution": training_pack_trusted_observability_missing_evidence_distribution,
        "training_pack_trusted_observability_missing_evidence_count": training_pack_trusted_observability_missing_evidence_count,
        "training_pack_trusted_observability_coverage_clear": training_pack_trusted_observability_coverage_clear,
        "training_pack_trusted_observability_status": training_pack_trusted_observability_status,
        "training_pack_trusted_observability_message": training_pack_trusted_observability_message,
        "training_pack_trusted_observability_semantic_evidence_count_distribution": training_pack_trusted_observability_semantic_evidence_count_distribution,
        "training_pack_trusted_observability_review_action_distribution": training_pack_trusted_observability_review_action_distribution,
        "training_pack_trusted_observability_trace_failure_record_count": training_pack_trusted_observability_trace_failure_record_count,
        "training_pack_trusted_observability_trace_failure_samples": training_pack_trusted_observability_trace_failure_samples,
        "skipped_result_quality_trace_failure_record_count": skipped_result_quality_trace_failure_record_count,
        "skipped_result_quality_trace_failure_samples": skipped_result_quality_trace_failure_samples,
        "failed_trace_stage_distribution": _read_failure_stage_distribution(
            refresh_summary,
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
        ),
        "quarantine_clear": quarantine_clear if gate_present else True,
        "review_count": review_count,
        "quality_clear": quality_clear,
        "clear": clear,
    }


def _build_report_metadata_gaps(
    dependencies: DeliveryCenterBuilderDependencies,
    report_snapshots: list[dict[str, Any]],
) -> dict[str, Any]:
    settings = get_settings()
    now = datetime.now(UTC)
    max_age = timedelta(hours=max(settings.delivery_report_max_age_hours, 1))
    current_revision = dependencies.resolve_git_revision()
    stale_reports: list[dict[str, Any]] = []
    missing_generated_at_reports: list[dict[str, Any]] = []
    missing_revision_reports: list[dict[str, Any]] = []
    revision_mismatch_reports: list[dict[str, Any]] = []

    for report in report_snapshots:
        if not bool(report.get("exists")):
            continue
        if report.get("kind") != "report":
            continue

        generated_at = _parse_iso_datetime(report.get("generated_at") or report.get("updated_at"))
        source_revision = report.get("source_revision")
        if generated_at is None:
            missing_generated_at_reports.append(
                {
                    "key": str(report.get("key", "report")),
                    "label": str(report.get("label", "报告")),
                }
            )
        elif now - generated_at > max_age:
            stale_reports.append(
                {
                    "key": str(report.get("key", "report")),
                    "label": str(report.get("label", "报告")),
                    "generated_at": generated_at.isoformat(),
                    "age_hours": round((now - generated_at).total_seconds() / 3600, 2),
                }
            )

        normalized_revision = source_revision.strip() if isinstance(source_revision, str) else ""
        if not normalized_revision:
            missing_revision_reports.append(
                {
                    "key": str(report.get("key", "report")),
                    "label": str(report.get("label", "报告")),
                }
            )
        elif current_revision and normalized_revision != current_revision:
            revision_mismatch_reports.append(
                {
                    "key": str(report.get("key", "report")),
                    "label": str(report.get("label", "报告")),
                    "source_revision": normalized_revision,
                    "current_revision": current_revision,
                }
            )

    return {
        "current_source_revision": current_revision,
        "max_report_age_hours": max(settings.delivery_report_max_age_hours, 1),
        "stale_reports": stale_reports,
        "missing_generated_at_reports": missing_generated_at_reports,
        "missing_revision_reports": missing_revision_reports,
        "revision_mismatch_reports": revision_mismatch_reports,
    }


def _report_alignment_detail(
    *,
    stale_count: int = 0,
    missing_revision_count: int = 0,
    revision_mismatch_count: int = 0,
) -> str:
    parts: list[str] = []
    if stale_count > 0:
        parts.append(f"{stale_count} 份报告已超过新鲜度窗口")
    if missing_revision_count > 0:
        parts.append(f"{missing_revision_count} 份报告缺少版本标记")
    if revision_mismatch_count > 0:
        parts.append(f"{revision_mismatch_count} 份报告与当前代码版本不一致")
    return "当前有 " + "，".join(parts) + "。"


def build_delivery_summary(
    dependencies: DeliveryCenterBuilderDependencies,
    db: Session,
    actor: RequestContext,
) -> DeliveryCenterSummaryRead:
    project_payload = _read_json(dependencies, dependencies.paths.project_readiness_report)
    refresh_payload = _read_json(dependencies, dependencies.paths.training_ops_refresh_report)
    full_verify_payload = _read_json(dependencies, dependencies.paths.full_verify_report)
    release_scorecard_payload = _read_json(
        dependencies,
        dependencies.paths.release_scorecard_report,
    )
    # 多租户隔离：交付中心汇总需按 actor.tenant_id 过滤，否则跨租户计数/指标外泄。
    datasources = (
        db.query(DatasourceModel)
        .filter(DatasourceModel.tenant_id == actor.tenant_id)
        .options(selectinload(DatasourceModel.semantic_model))
        .order_by(DatasourceModel.created_at.asc())
        .all()
    )
    # 添加 limit 防止审计日志过多导致 OOM（与 access_control.py 保持一致）
    # 同步限定 tenant_id。
    access_audit_logs = (
        db.query(AuditLogModel)
        .filter(AuditLogModel.tenant_id == actor.tenant_id)
        .filter(AuditLogModel.entity_type.in_(["datasource", "semantic_model"]))
        .order_by(AuditLogModel.created_at.desc())
        .limit(500)
        .all()
    )
    llm_audit_logs = (
        db.query(AuditLogModel)
        .filter(AuditLogModel.tenant_id == actor.tenant_id)
        .filter(AuditLogModel.entity_type == "query_session")
        .filter(
            AuditLogModel.action.in_(
                ["query_session.llm_understanding", "query_session.llm_insight"]
            )
        )
        .order_by(AuditLogModel.created_at.desc())
        .limit(200)
        .all()
    )
    project_summary = (
        project_payload.get("summary", {})
        if isinstance(project_payload.get("summary"), dict)
        else {}
    )
    refresh_summary = (
        refresh_payload.get("summary", {})
        if isinstance(refresh_payload.get("summary"), dict)
        else {}
    )
    llm_data_policy = dependencies.llm_data_policy_service.build_access_summary(llm_audit_logs)
    llm_policy_summary = (
        llm_data_policy.get("summary", {})
        if isinstance(llm_data_policy.get("summary"), dict)
        else {}
    )
    security_baseline = dependencies.security_baseline_service.build(
        datasources=datasources,
        access_audit_log_count=len(access_audit_logs),
        llm_policy_summary=llm_policy_summary,
    )
    security_summary = (
        security_baseline.get("summary", {})
        if isinstance(security_baseline.get("summary"), dict)
        else {}
    )
    acceptance_checks = _build_acceptance_checks(full_verify_payload)
    report_snapshots = [
        _path_entry(dependencies, key, label, path, "report")
        for key, (label, path) in dependencies.report_paths.items()
    ]
    documentation_assets = [
        _path_entry(dependencies, key, label, path, "documentation")
        for key, (label, path) in dependencies.documentation_paths.items()
    ]
    snapshot_drift = _build_snapshot_drift(project_summary, refresh_summary)
    report_metadata_gaps = _build_report_metadata_gaps(dependencies, report_snapshots)
    release_feedback_quality_gate = _build_release_feedback_quality_gate(refresh_summary)
    full_verify_release_scorecard_gate = _build_full_verify_release_scorecard_gate(
        full_verify_payload
    )
    release_scorecard_recommended_actions = _read_recommended_actions(
        release_scorecard_payload,
        "recommended_actions",
    )

    acceptance_passed_count = sum(1 for item in acceptance_checks if item.get("ok"))
    missing_reports = [item for item in report_snapshots if not item["exists"]]
    missing_docs = [item for item in documentation_assets if not item["exists"]]
    full_verify_ok = bool(full_verify_payload.get("ok", False))
    full_verify_failed_gates = _read_string_list(full_verify_payload, "failed_gates")
    system_verify_ok = bool(project_summary.get("system_verify_ok", False))
    release_gate_only_full_verify_failure = _is_release_gate_only_full_verify_failure(
        full_verify_payload,
        full_verify_release_scorecard_gate,
    )
    delivery_ready = (
        full_verify_ok
        and system_verify_ok
        and not snapshot_drift
        and not report_metadata_gaps["stale_reports"]
        and not report_metadata_gaps["missing_generated_at_reports"]
        and not report_metadata_gaps["missing_revision_reports"]
        and not report_metadata_gaps["revision_mismatch_reports"]
        and not missing_reports
        and not missing_docs
        and security_summary.get("ready") is True
        and bool(release_feedback_quality_gate["clear"])
        and full_verify_release_scorecard_gate["ready"] is True
    )

    overview = {
        "delivery_ready": delivery_ready,
        "full_verify_ok": full_verify_ok,
        "full_verify_failed_gates": full_verify_failed_gates,
        "system_verify_ok": system_verify_ok,
        "acceptance_check_count": len(acceptance_checks),
        "acceptance_passed_count": acceptance_passed_count,
        "report_snapshot_count": sum(1 for item in report_snapshots if item["exists"]),
        "documentation_asset_count": sum(1 for item in documentation_assets if item["exists"]),
        "snapshot_drift_count": len(snapshot_drift),
        "stale_report_count": len(report_metadata_gaps["stale_reports"]),
        "report_missing_generated_at_count": len(
            report_metadata_gaps["missing_generated_at_reports"]
        ),
        "report_missing_revision_count": len(report_metadata_gaps["missing_revision_reports"]),
        "report_revision_mismatch_count": len(report_metadata_gaps["revision_mismatch_reports"]),
        "current_source_revision": report_metadata_gaps.get("current_source_revision"),
        "security_baseline_ready": bool(security_summary.get("ready", False)),
        "security_baseline_check_count": int(security_summary.get("check_count", 0) or 0),
        "security_baseline_ready_check_count": int(
            security_summary.get("ready_check_count", 0) or 0
        ),
        "full_verify_release_scorecard_ready": full_verify_release_scorecard_gate[
            "ready"
        ],
        "full_verify_release_scorecard_status": full_verify_release_scorecard_gate[
            "status"
        ],
        "full_verify_release_scorecard_blocker_count": full_verify_release_scorecard_gate[
            "blocker_count"
        ],
        "full_verify_release_scorecard_blockers": full_verify_release_scorecard_gate[
            "blockers"
        ],
        "full_verify_release_scorecard_review_note_count": full_verify_release_scorecard_gate[
            "review_note_count"
        ],
        "full_verify_release_scorecard_review_notes": full_verify_release_scorecard_gate[
            "review_notes"
        ],
        "full_verify_release_scorecard_recommended_actions": full_verify_release_scorecard_gate[
            "recommended_actions"
        ],
        "release_scorecard_recommended_actions": release_scorecard_recommended_actions,
        "full_verify_release_scorecard_real_holdout_source_gap": full_verify_release_scorecard_gate[
            "real_holdout_source_gap"
        ],
        "full_verify_release_scorecard_real_holdout_target_unique_question_count": full_verify_release_scorecard_gate[
            "real_holdout_target_unique_question_count"
        ],
        "full_verify_release_scorecard_real_holdout_current_review_pool_available": full_verify_release_scorecard_gate[
            "real_holdout_current_review_pool_available"
        ],
        "full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count": full_verify_release_scorecard_gate[
            "real_holdout_current_review_pool_candidate_count"
        ],
        "full_verify_release_scorecard_real_holdout_current_review_pool_pending_count": full_verify_release_scorecard_gate[
            "real_holdout_current_review_pool_pending_count"
        ],
        "full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count": full_verify_release_scorecard_gate[
            "real_holdout_current_review_pool_invalid_approved_count"
        ],
        "full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready": full_verify_release_scorecard_gate[
            "real_holdout_current_review_pool_evaluation_ready"
        ],
        "full_verify_release_scorecard_real_approved_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "real_approved_model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_real_candidate_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "real_candidate_model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_real_standalone_ready_unique_question_count": full_verify_release_scorecard_gate[
            "real_standalone_ready_unique_question_count"
        ],
        "full_verify_release_scorecard_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_model_backed_unique_question_source": full_verify_release_scorecard_gate[
            "model_backed_unique_question_source"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_target_model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_current_model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_current_session_unique_question_count"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_session_only_smoke_target_record_count"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        ],
        "full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap": full_verify_release_scorecard_gate[
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        ],
        "full_verify_release_scorecard_runtime_feedback_gap_blocker_count": full_verify_release_scorecard_gate[
            "runtime_feedback_gap_blocker_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_gap_blockers": full_verify_release_scorecard_gate[
            "runtime_feedback_gap_blockers"
        ],
        "full_verify_release_scorecard_runtime_feedback_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_provider_mix_ready": full_verify_release_scorecard_gate[
            "runtime_feedback_provider_mix_ready"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok": full_verify_release_scorecard_gate[
            "runtime_feedback_export_db_refresh_ok"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type": full_verify_release_scorecard_gate[
            "runtime_feedback_export_db_refresh_error_type"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_db_refresh_message": full_verify_release_scorecard_gate[
            "runtime_feedback_export_db_refresh_message"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted": full_verify_release_scorecard_gate[
            "runtime_feedback_export_system_database_url_redacted"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_system_database_driver": full_verify_release_scorecard_gate[
            "runtime_feedback_export_system_database_driver"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_system_database_database": full_verify_release_scorecard_gate[
            "runtime_feedback_export_system_database_database"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_export_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_preference_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_export_preference_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_export_revision_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_export_revision_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_target_model_backed_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_remaining_model_backed_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_requires_new_sessions"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_minimum_new_session_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_queued_session_candidate_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_requires_model_backed_sessions"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_workbook_planned_feedback_record_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_workbook_planned_preference_label_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": full_verify_release_scorecard_gate[
            "runtime_feedback_collection_workbook_planned_revision_label_count"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_ready"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_backend_mode"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_message"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_remediation_hint"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_local_model"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_local_selected_model_available"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_local_project_ready"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_local_supports_chat_completions"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ],
        "full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": full_verify_release_scorecard_gate[
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        ],
        "release_scorecard_runtime_feedback_result_quality_status": release_feedback_quality_gate[
            "status"
        ],
        "release_scorecard_runtime_feedback_result_quality_message": release_feedback_quality_gate[
            "result_quality_message"
        ],
        "release_scorecard_runtime_feedback_result_quality_feedback_count": release_feedback_quality_gate[
            "feedback_count"
        ],
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": release_feedback_quality_gate[
            "needs_review_count"
        ],
        "release_scorecard_runtime_feedback_result_quality_review_action_count": release_feedback_quality_gate[
            "review_action_count"
        ],
        "release_scorecard_runtime_feedback_result_quality_review_clear": release_feedback_quality_gate[
            "review_clear"
        ],
        "release_scorecard_runtime_feedback_collection_gap_status": release_feedback_quality_gate[
            "collection_gap_status"
        ],
        "release_scorecard_runtime_feedback_collection_gap_blocker_count": release_feedback_quality_gate[
            "collection_gap_blocker_count"
        ],
        "release_scorecard_runtime_feedback_collection_gap_blockers": release_feedback_quality_gate[
            "collection_gap_blockers"
        ],
        "release_scorecard_runtime_feedback_collection_gap_clear": release_feedback_quality_gate[
            "collection_gap_clear"
        ],
        "release_scorecard_runtime_feedback_collection_gap_message": release_feedback_quality_gate[
            "collection_gap_message"
        ],
        "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": release_feedback_quality_gate[
            "collection_plan_requires_new_sessions"
        ],
        "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": release_feedback_quality_gate[
            "collection_plan_minimum_new_session_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": release_feedback_quality_gate[
            "collection_plan_queued_session_candidate_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": release_feedback_quality_gate[
            "collection_plan_model_backed_queued_session_candidate_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": release_feedback_quality_gate[
            "collection_plan_non_model_backed_queued_session_candidate_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_remaining_record_count": release_feedback_quality_gate[
            "collection_plan_remaining_record_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count": release_feedback_quality_gate[
            "collection_plan_remaining_preference_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count": release_feedback_quality_gate[
            "collection_plan_remaining_revision_count"
        ],
        "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels": release_feedback_quality_gate[
            "collection_plan_needs_preference_labels"
        ],
        "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels": release_feedback_quality_gate[
            "collection_plan_needs_revision_labels"
        ],
        "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": release_feedback_quality_gate[
            "collection_workbook_planned_feedback_record_count"
        ],
        "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": release_feedback_quality_gate[
            "collection_workbook_planned_preference_label_count"
        ],
        "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": release_feedback_quality_gate[
            "collection_workbook_planned_revision_label_count"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_ready": release_feedback_quality_gate[
            "model_backed_preflight_ready"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": release_feedback_quality_gate[
            "model_backed_preflight_backend_mode"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_message": release_feedback_quality_gate[
            "model_backed_preflight_message"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint": release_feedback_quality_gate[
            "model_backed_preflight_remediation_hint"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_local_model": release_feedback_quality_gate[
            "model_backed_preflight_local_model"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available": release_feedback_quality_gate[
            "model_backed_preflight_local_selected_model_available"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready": release_feedback_quality_gate[
            "model_backed_preflight_local_project_ready"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions": release_feedback_quality_gate[
            "model_backed_preflight_local_supports_chat_completions"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": release_feedback_quality_gate[
            "model_backed_preflight_remote_api_configured"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": release_feedback_quality_gate[
            "model_backed_preflight_remote_api_reachable"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code": release_feedback_quality_gate[
            "model_backed_preflight_remote_api_http_status_code"
        ],
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code": release_feedback_quality_gate[
            "model_backed_preflight_remote_api_error_code"
        ],
        "runtime_feedback_model_backed_record_count": release_feedback_quality_gate[
            "runtime_feedback_model_backed_record_count"
        ],
        "runtime_feedback_target_model_backed_record_count": release_feedback_quality_gate[
            "runtime_feedback_target_model_backed_record_count"
        ],
        "runtime_feedback_remaining_model_backed_record_count": release_feedback_quality_gate[
            "runtime_feedback_remaining_model_backed_record_count"
        ],
        "runtime_feedback_export_db_refresh_ok": _optional_bool(
            refresh_summary.get("runtime_feedback_export_db_refresh_ok")
        ),
        "runtime_feedback_export_db_refresh_error_type": _optional_string(
            refresh_summary.get("runtime_feedback_export_db_refresh_error_type")
        ),
        "runtime_feedback_export_db_refresh_message": str(
            refresh_summary.get("runtime_feedback_export_db_refresh_message") or ""
        ),
        "runtime_feedback_export_system_database_url_redacted": _optional_string(
            refresh_summary.get("runtime_feedback_export_system_database_url_redacted")
        ),
        "runtime_feedback_export_system_database_driver": _optional_string(
            refresh_summary.get("runtime_feedback_export_system_database_driver")
        ),
        "runtime_feedback_export_system_database_database": _optional_string(
            refresh_summary.get("runtime_feedback_export_system_database_database")
        ),
        "runtime_feedback_export_record_count": _optional_int(
            refresh_summary.get("runtime_feedback_export_record_count")
        ),
        "runtime_feedback_export_preference_record_count": _optional_int(
            refresh_summary.get("runtime_feedback_export_preference_record_count")
        ),
        "runtime_feedback_export_revision_record_count": _optional_int(
            refresh_summary.get("runtime_feedback_export_revision_record_count")
        ),
        "real_holdout_source_sufficient": release_feedback_quality_gate[
            "real_holdout_source_sufficient"
        ],
        "real_holdout_source_gap": release_feedback_quality_gate["real_holdout_source_gap"],
        "demo_holdout_source_sufficient": release_feedback_quality_gate[
            "demo_holdout_source_sufficient"
        ],
        "demo_holdout_source_gap": release_feedback_quality_gate["demo_holdout_source_gap"],
        "real_approved_model_backed_unique_question_count": release_feedback_quality_gate[
            "real_approved_model_backed_unique_question_count"
        ],
        "real_candidate_model_backed_unique_question_count": release_feedback_quality_gate[
            "real_candidate_model_backed_unique_question_count"
        ],
        "model_backed_unique_question_count": release_feedback_quality_gate[
            "model_backed_unique_question_count"
        ],
        "model_backed_unique_question_source": release_feedback_quality_gate[
            "model_backed_unique_question_source"
        ],
        "real_candidate_included_count": release_feedback_quality_gate[
            "real_candidate_included_count"
        ],
        "real_candidate_included_unique_question_count": release_feedback_quality_gate[
            "real_candidate_included_unique_question_count"
        ],
        "real_candidate_skipped_non_model_backed_count": release_feedback_quality_gate[
            "real_candidate_skipped_non_model_backed_count"
        ],
        "real_candidate_skipped_duplicate_count": release_feedback_quality_gate[
            "real_candidate_skipped_duplicate_count"
        ],
        "real_invalid_derived_candidate_count": release_feedback_quality_gate[
            "real_invalid_derived_candidate_count"
        ],
        "real_invalid_derived_candidate_reason_distribution": release_feedback_quality_gate[
            "real_invalid_derived_candidate_reason_distribution"
        ],
        "real_holdout_standalone_ready_unique_question_count": release_feedback_quality_gate[
            "real_holdout_standalone_ready_unique_question_count"
        ],
        "real_holdout_standalone_ready_source_gap": release_feedback_quality_gate[
            "real_holdout_standalone_ready_source_gap"
        ],
        "real_holdout_collection_plan_target_model_backed_unique_question_count": release_feedback_quality_gate[
            "real_holdout_collection_plan_target_model_backed_unique_question_count"
        ],
        "real_holdout_collection_plan_current_model_backed_unique_question_count": release_feedback_quality_gate[
            "real_holdout_collection_plan_current_model_backed_unique_question_count"
        ],
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count": release_feedback_quality_gate[
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
        ],
        "real_holdout_collection_plan_current_session_unique_question_count": release_feedback_quality_gate[
            "real_holdout_collection_plan_current_session_unique_question_count"
        ],
        "real_holdout_collection_plan_session_only_smoke_target_record_count": release_feedback_quality_gate[
            "real_holdout_collection_plan_session_only_smoke_target_record_count"
        ],
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": release_feedback_quality_gate[
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
        ],
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": release_feedback_quality_gate[
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
        ],
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": release_feedback_quality_gate[
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        ],
        "real_holdout_collection_plan_requires_model_backed_session_exports": release_feedback_quality_gate[
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        ],
        "real_holdout_collection_plan_candidate_refresh_can_clear_gap": release_feedback_quality_gate[
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        ],
        "real_holdout_sync_orphaned_review_count": release_feedback_quality_gate[
            "real_holdout_sync_orphaned_review_count"
        ],
        "real_holdout_unarchived_orphaned_review_count": release_feedback_quality_gate[
            "real_holdout_unarchived_orphaned_review_count"
        ],
        "real_holdout_orphaned_review_archive_clear": release_feedback_quality_gate[
            "real_holdout_orphaned_review_archive_clear"
        ],
        "missing_session_export_dir_count": release_feedback_quality_gate[
            "missing_session_export_dir_count"
        ],
        "missing_session_export_dirs": release_feedback_quality_gate[
            "missing_session_export_dirs"
        ],
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": release_feedback_quality_gate[
            "quarantined_needs_review_count"
        ],
        "release_scorecard_runtime_feedback_warning_code_distribution": release_feedback_quality_gate[
            "warning_code_distribution"
        ],
        "release_scorecard_runtime_feedback_warning_label_distribution": release_feedback_quality_gate[
            "warning_label_distribution"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": release_feedback_quality_gate[
            "trusted_observability_evidence_type_distribution"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": release_feedback_quality_gate[
            "trusted_observability_missing_evidence_distribution"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": release_feedback_quality_gate[
            "trusted_observability_missing_record_count"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": release_feedback_quality_gate[
            "trusted_observability_coverage_clear"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_status": release_feedback_quality_gate[
            "trusted_observability_status"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_message": release_feedback_quality_gate[
            "trusted_observability_message"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": release_feedback_quality_gate[
            "trusted_observability_semantic_evidence_count_distribution"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count": release_feedback_quality_gate[
            "trusted_observability_trace_failure_record_count"
        ],
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples": release_feedback_quality_gate[
            "trusted_observability_trace_failure_samples"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": release_feedback_quality_gate[
            "training_pack_trusted_observability_evidence_type_distribution"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": release_feedback_quality_gate[
            "training_pack_trusted_observability_missing_evidence_distribution"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count": release_feedback_quality_gate[
            "training_pack_trusted_observability_missing_evidence_count"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear": release_feedback_quality_gate[
            "training_pack_trusted_observability_coverage_clear"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status": release_feedback_quality_gate[
            "training_pack_trusted_observability_status"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message": release_feedback_quality_gate[
            "training_pack_trusted_observability_message"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": release_feedback_quality_gate[
            "training_pack_trusted_observability_semantic_evidence_count_distribution"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution": release_feedback_quality_gate[
            "training_pack_trusted_observability_review_action_distribution"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": release_feedback_quality_gate[
            "training_pack_trusted_observability_trace_failure_record_count"
        ],
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples": release_feedback_quality_gate[
            "training_pack_trusted_observability_trace_failure_samples"
        ],
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count": release_feedback_quality_gate[
            "skipped_result_quality_trace_failure_record_count"
        ],
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples": release_feedback_quality_gate[
            "skipped_result_quality_trace_failure_samples"
        ],
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": release_feedback_quality_gate[
            "failed_trace_stage_distribution"
        ],
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": release_feedback_quality_gate[
            "quarantine_clear"
        ],
        "release_scorecard_runtime_feedback_result_quality_review_count": release_feedback_quality_gate[
            "review_count"
        ],
        "release_scorecard_runtime_feedback_quality_gate_clear": release_feedback_quality_gate[
            "clear"
        ],
        "latest_training_execution_state_observed": bool(
            refresh_summary.get("latest_training_execution_state_observed", False)
        ),
        "latest_training_execution_evidence_observed": bool(
            refresh_summary.get("latest_training_execution_evidence_observed", False)
        ),
        "latest_training_execution_confirmed": bool(
            refresh_summary.get("latest_training_execution_confirmed", False)
        ),
        "latest_full_verify_generated_at": full_verify_payload.get("generated_at"),
        "latest_project_readiness_updated_at": _path_updated_at(
            dependencies, dependencies.paths.project_readiness_report
        ),
        "latest_training_ops_refresh_updated_at": _path_updated_at(
            dependencies,
            dependencies.paths.training_ops_refresh_report,
        ),
    }

    blockers: list[dict[str, str]] = []
    if missing_reports:
        blockers.append(
            {
                "key": "missing_reports",
                "level": "high",
                "title": "交付报告不完整",
                "description": f"当前缺少 {len(missing_reports)} 份核心报告，交付中心还不能作为稳定归档入口。",
            }
        )
    if missing_docs:
        blockers.append(
            {
                "key": "missing_docs",
                "level": "medium",
                "title": "启动或说明文档缺失",
                "description": f"当前缺少 {len(missing_docs)} 份关键文档，会影响环境复现和项目交接。",
            }
        )
    if release_gate_only_full_verify_failure:
        blockers.append(
            {
                "key": "release_scorecard_gate_open",
                "level": "high",
                "title": "发布门禁尚未清除",
                "description": (
                    "全链验收的系统检查已通过，但发布门禁尚未进入就绪："
                    f"{_full_verify_release_scorecard_gate_detail(overview)}"
                ),
            }
        )
    elif not full_verify_ok:
        full_verify_detail = ""
        if full_verify_release_scorecard_gate["ready"] is False:
            full_verify_detail = "，" + _full_verify_release_scorecard_gate_detail(
                overview
            )
        blockers.append(
            {
                "key": "full_verify_failed",
                "level": "high",
                "title": "全链验收尚未通过",
                "description": (
                    "当前全链验收结果不是通过态，需要先把后端、前端、Docker "
                    f"或发布门禁重新跑通{full_verify_detail}"
                ),
            }
        )
    if not system_verify_ok:
        blockers.append(
            {
                "key": "system_verify_attention",
                "level": "high",
                "title": "项目就绪报告仍提示主系统链待关注",
                "description": "当前项目就绪报告里的主系统链状态不是通过态，说明主系统链还没有稳定进入交付态。",
            }
        )
    if snapshot_drift:
        blockers.append(
            {
                "key": "snapshot_drift",
                "level": "high",
                "title": "项目就绪报告与最新运营快照存在漂移",
                "description": f"当前发现 {len(snapshot_drift)} 处关键指标不一致，交付前应先统一刷新报告快照。",
            }
        )
    if (
        report_metadata_gaps["stale_reports"]
        or report_metadata_gaps["missing_generated_at_reports"]
    ):
        blockers.append(
            {
                "key": "stale_reports",
                "level": "high",
                "title": "交付报告已过期或缺少生成时间",
                "description": (
                    f"当前有 {len(report_metadata_gaps['stale_reports'])} 份报告超过新鲜度窗口，"
                    f"{len(report_metadata_gaps['missing_generated_at_reports'])} 份报告缺少 generated_at。"
                ),
            }
        )
    if (
        report_metadata_gaps["missing_revision_reports"]
        or report_metadata_gaps["revision_mismatch_reports"]
    ):
        blockers.append(
            {
                "key": "report_revision_mismatch",
                "level": "high",
                "title": "交付报告与当前代码版本不一致",
                "description": _report_alignment_detail(
                    missing_revision_count=len(
                        report_metadata_gaps["missing_revision_reports"]
                    ),
                    revision_mismatch_count=len(
                        report_metadata_gaps["revision_mismatch_reports"]
                    ),
                ),
            }
        )
    if (
        not bool(security_summary.get("ready", False))
        and int(security_summary.get("attention_check_count", 0) or 0) > 0
    ):
        blockers.append(
            {
                "key": "security_baseline_attention",
                "level": "medium",
                "title": "安全基线仍有待收口项",
                "description": "当前安全基线中的只读账号、敏感字段、审计留痕或私有化预案仍有待复核项，交付前需要逐项确认。",
            }
        )
    if not bool(release_feedback_quality_gate["quality_clear"]):
        release_feedback_gate_detail = _release_feedback_quality_gate_detail(
            status=release_feedback_quality_gate["status"],
            quarantined_count=release_feedback_quality_gate["quarantined_needs_review_count"],
            review_count=release_feedback_quality_gate["review_count"],
            trusted_observability_missing_count=release_feedback_quality_gate[
                "trusted_observability_missing_record_count"
            ],
            trusted_observability_coverage_clear=release_feedback_quality_gate[
                "trusted_observability_coverage_clear"
            ],
            collection_gap_blocker_count=release_feedback_quality_gate[
                "collection_gap_blocker_count"
            ],
            training_pack_trusted_observability_missing_count=release_feedback_quality_gate[
                "training_pack_trusted_observability_missing_evidence_count"
            ],
            training_pack_trusted_observability_coverage_clear=release_feedback_quality_gate[
                "training_pack_trusted_observability_coverage_clear"
            ],
            training_pack_trusted_observability_present=(
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
                in refresh_summary
            ),
            model_backed_preflight_ready=release_feedback_quality_gate[
                "model_backed_preflight_ready"
            ],
            model_backed_preflight_backend_mode=release_feedback_quality_gate[
                "model_backed_preflight_backend_mode"
            ],
            real_holdout_source_sufficient=release_feedback_quality_gate[
                "real_holdout_source_sufficient"
            ],
            real_holdout_source_gap=release_feedback_quality_gate[
                "real_holdout_source_gap"
            ],
            real_holdout_standalone_ready_source_gap=release_feedback_quality_gate[
                "real_holdout_standalone_ready_source_gap"
            ],
            real_holdout_unarchived_orphaned_review_count=release_feedback_quality_gate[
                "real_holdout_unarchived_orphaned_review_count"
            ],
            real_holdout_orphaned_review_archive_clear=release_feedback_quality_gate[
                "real_holdout_orphaned_review_archive_clear"
            ],
            missing_session_export_dir_count=release_feedback_quality_gate[
                "missing_session_export_dir_count"
            ],
        )
        blockers.append(
            {
                "key": "release_scorecard_runtime_feedback_quality_gate",
                "level": "high",
                "title": "发布反馈质量门禁尚未清除",
                "description": (
                    "发布评分卡仍提示运行反馈结果质量或训练隔离待复核，"
                    f"{release_feedback_gate_detail}"
                ),
            }
        )
    if int(release_feedback_quality_gate["collection_gap_blocker_count"] or 0) > 0:
        blockers.append(
            {
                "key": "release_scorecard_runtime_feedback_collection_gap",
                "level": "high",
                "title": "运行反馈采集缺口仍阻断发布",
                "description": (
                    "发布评分卡仍提示运行反馈采集规模、偏好反馈或修订反馈"
                    f"存在 {release_feedback_quality_gate['collection_gap_blocker_count']} 项缺口。"
                ),
            }
        )
    if overview.get("runtime_feedback_export_db_refresh_ok") is False:
        db_refresh_message = _humanize_archive_report_text(
            overview.get("runtime_feedback_export_db_refresh_message")
        )
        db_refresh_detail = (
            f" 刷新说明：{db_refresh_message}" if db_refresh_message else ""
        )
        blockers.append(
            {
                "key": "runtime_feedback_export_db_refresh_failed",
                "level": "high",
                "title": "运行反馈导出未从系统库刷新",
                "description": (
                    "训练运营刷新未能从系统数据库重新导出运行反馈，当前交付结论"
                    f"可能只基于现有运行反馈导出物。{db_refresh_detail}"
                ),
            }
        )

    next_actions: list[dict[str, str]] = []
    if snapshot_drift:
        next_actions.append(
            {
                "key": "resync_reports",
                "label": "先统一刷新报告快照",
                "target": "training-ops",
                "reason": "优先把训练运营报告与项目就绪报告刷到同一时间点，避免拿过期数字做交付判断。",
            }
        )
    if (
        report_metadata_gaps["stale_reports"]
        or report_metadata_gaps["missing_generated_at_reports"]
    ):
        next_actions.append(
            {
                "key": "refresh_stale_reports",
                "label": "重刷过期报告",
                "target": "training-ops",
                "reason": "交付前应先把项目就绪、反馈与训练运营报告刷新到新鲜时间窗口内。",
            }
        )
    if (
        report_metadata_gaps["missing_revision_reports"]
        or report_metadata_gaps["revision_mismatch_reports"]
    ):
        next_actions.append(
            {
                "key": "realign_report_revision",
                "label": "让交付报告对齐当前代码版本",
                "target": "delivery-center",
                "reason": "需要在当前代码版本上重新生成项目就绪与验收报告，避免引用过期结论。",
            }
        )
    if release_gate_only_full_verify_failure:
        next_actions.append(
            {
                "key": "review_release_scorecard_gate",
                "label": "处理发布评分卡门禁",
                "target": "training-ops",
                "reason": (
                    "全链验收的系统检查已通过，当前应优先处理发布评分卡"
                    f"仍未就绪的阻塞项：{_full_verify_release_scorecard_gate_detail(overview)}"
                ),
            }
        )
    elif not full_verify_ok:
        next_actions.append(
            {
                "key": "rerun_acceptance",
                "label": "重跑全链验收",
                "target": "delivery-center",
                "reason": "先确认后端、前端、Schema 和 Docker 验收都通过，再进入最终交付。",
            }
        )
    if overview.get("runtime_feedback_export_db_refresh_ok") is False:
        next_actions.append(
            {
                "key": "refresh_runtime_feedback_export_from_system_db",
                "label": "恢复系统库并重刷运行反馈导出",
                "target": "training-ops",
                "reason": (
                    "先恢复系统数据库连接并重刷运行反馈导出，再刷新训练运营、"
                    "项目就绪和发布评分卡，避免用旧导出物做交付判断。"
                ),
            }
        )
    if not bool(security_summary.get("ready", False)):
        next_actions.append(
            {
                "key": "review_security_baseline",
                "label": "去权限中心复核安全基线",
                "target": "access-control",
                "reason": "交付前需要把只读账号、敏感字段、LLM 最小外发和私有化预案统一复核到同一视图里。",
            }
        )
    if not bool(release_feedback_quality_gate["quality_clear"]):
        next_actions.append(
            {
                "key": "review_release_feedback_quality_gate",
                "label": "先清理发布反馈质量门禁",
                "target": "training-ops",
                "reason": (
                    "交付前应先处理发布评分卡中的结果质量复核、训练隔离和可信观测证据，"
                    f"当前{release_feedback_gate_detail}"
                ),
            }
        )
    next_actions.append(
        {
            "key": "rehearse_runtime",
            "label": "回系统运行总览复核主链",
            "target": "workbench",
            "reason": "交付前最后一次复核运行态、启动入口和系统健康状态。",
        }
    )
    next_actions.append(
        {
            "key": "verify_workbench",
            "label": "回查询工作台走一轮主链",
            "target": "workbench",
            "reason": "最终交付仍要回到真实的 NL->SQL->执行->图表->洞察 主链验证用户视角。",
        }
    )

    return DeliveryCenterSummaryRead(
        exported_at=datetime.now(UTC),
        current_actor={
            "user_id": actor.user_id,
            "user_role": actor.user_role.value,
            "role_label": policy.ROLE_LABELS.get(actor.user_role.value, actor.user_role.value),
            "scope_note": "交付中心聚合的是项目级验收与交接资产，当前角色可直接查看统一快照。",
        },
        overview=cast(DeliveryCenterOverviewRead, overview),
        result_quality_warning_labels=dict(RESULT_QUALITY_WARNING_LABELS),
        failure_attribution_stage_catalog=cast(
            list[FailureAttributionStageCatalogItemRead], failure_stage_catalog()
        ),
        trusted_observability_evidence_type_labels=trusted_observability_evidence_type_labels(),
        trusted_observability_review_action_labels=trusted_observability_review_action_labels(),
        trusted_observability_semantic_evidence_labels=trusted_observability_semantic_evidence_labels(),
        security_baseline=security_baseline,
        acceptance_checks=acceptance_checks,
        report_snapshots=report_snapshots,
        documentation_assets=documentation_assets,
        snapshot_drift=snapshot_drift,
        report_metadata_gaps=report_metadata_gaps,
        blockers=blockers,
        next_actions=next_actions,
    )


def _summary_cache_key(actor: RequestContext) -> str:
    return f"{actor.tenant_id}:{actor.user_role.value}:{actor.user_id}"


def get_cached_delivery_summary(
    dependencies: DeliveryCenterBuilderDependencies,
    db: Session,
    actor: RequestContext,
) -> DeliveryCenterSummaryRead:
    cache_key = _summary_cache_key(actor)
    cached = dependencies.summary_cache.get(cache_key)
    if cached is not None:
        return cast(DeliveryCenterSummaryRead, cached)
    summary = build_delivery_summary(dependencies, db, actor)
    dependencies.summary_cache.set(cache_key, summary)
    return summary


def build_delivery_briefing(summary: DeliveryCenterSummaryRead) -> DeliveryCenterBriefingRead:
    overview = _summary_overview_dict(summary)
    release_feedback_gate_detail = _release_feedback_quality_gate_detail_from_overview(overview)
    full_verify_release_scorecard_gate_detail = (
        _full_verify_release_scorecard_gate_detail(overview)
    )
    acceptance_passed_count = _optional_int(overview.get("acceptance_passed_count"))
    acceptance_check_count = _optional_int(overview.get("acceptance_check_count"))
    acceptance_steps_ready = (
        acceptance_check_count > 0 and acceptance_passed_count == acceptance_check_count
    )
    release_scorecard_gate_open = overview.get("full_verify_release_scorecard_ready") is not True
    acceptance_ready = bool(overview.get("full_verify_ok", False)) or (
        bool(overview.get("system_verify_ok", False))
        and acceptance_steps_ready
        and release_scorecard_gate_open
    )
    acceptance_detail = (
        f"当前验收通过 {acceptance_passed_count} / {acceptance_check_count} 项。"
    )
    if acceptance_ready and not bool(overview.get("full_verify_ok", False)):
        acceptance_detail = (
            f"当前系统检查已通过 {acceptance_passed_count} / {acceptance_check_count} 项，"
            "发布评分卡门禁单独处理。"
        )

    current_stage = "acceptance_attention"
    if int(overview.get("snapshot_drift_count", 0) or 0) > 0:
        current_stage = "snapshot_resync_required"
    elif (
        int(overview.get("stale_report_count", 0) or 0) > 0
        or int(overview.get("report_missing_generated_at_count", 0) or 0) > 0
        or int(overview.get("report_missing_revision_count", 0) or 0) > 0
        or int(overview.get("report_revision_mismatch_count", 0) or 0) > 0
    ):
        current_stage = "report_freshness_review_required"
    elif release_scorecard_gate_open or not bool(
        overview.get("release_scorecard_runtime_feedback_quality_gate_clear", True)
    ):
        current_stage = "release_quality_review_required"
    elif not bool(overview.get("security_baseline_ready", False)):
        current_stage = "security_baseline_review_required"
    elif bool(overview.get("delivery_ready", False)):
        current_stage = "delivery_ready"
    elif bool(overview.get("full_verify_ok", False)):
        current_stage = "acceptance_ready"

    stage_summary = [
        {
            "key": "acceptance",
            "label": "验收通过情况",
            "status": "ready" if acceptance_ready else "attention",
            "detail": acceptance_detail,
        },
        {
            "key": "full_verify_release_scorecard_gate",
            "label": "全链验收发布门禁",
            "status": "attention"
            if overview.get("full_verify_release_scorecard_ready") is not True
            else "ready",
            "detail": full_verify_release_scorecard_gate_detail,
        },
        {
            "key": "report_sync",
            "label": "报告快照同步",
            "status": "attention"
            if int(overview.get("snapshot_drift_count", 0) or 0) > 0
            else "ready",
            "detail": (
                f"当前存在 {overview.get('snapshot_drift_count', 0)} 处关键指标漂移，"
                "需要确认项目就绪报告与最新运营快照是否一致。"
            ),
        },
        {
            "key": "report_freshness",
            "label": "报告新鲜度与版本一致性",
            "status": (
                "attention"
                if int(overview.get("stale_report_count", 0) or 0) > 0
                or int(overview.get("report_missing_revision_count", 0) or 0) > 0
                or int(overview.get("report_revision_mismatch_count", 0) or 0) > 0
                else "ready"
            ),
            "detail": (
                f"当前过期报告 {overview.get('stale_report_count', 0)} 份，"
                f"缺少版本标记 {overview.get('report_missing_revision_count', 0)} 份，"
                f"版本不一致 {overview.get('report_revision_mismatch_count', 0)} 份。"
            ),
        },
        {
            "key": "documentation",
            "label": "启动与说明文档",
            "status": "ready"
            if int(overview.get("documentation_asset_count", 0) or 0) >= 2
            else "attention",
            "detail": (
                f"当前已纳入 {overview.get('documentation_asset_count', 0)} 份关键文档，"
                "用于环境复现、命令查阅和交付说明。"
            ),
        },
        {
            "key": "runtime",
            "label": "主系统链就绪状态",
            "status": "ready" if bool(overview.get("system_verify_ok", False)) else "attention",
            "detail": (
                "项目就绪报告中的主系统链状态为"
                f"{'已通过' if overview.get('system_verify_ok', False) else '需关注'}。"
            ),
        },
        {
            "key": "security_baseline",
            "label": "安全基线自查",
            "status": "ready"
            if bool(overview.get("security_baseline_ready", False))
            else "attention",
            "detail": (
                f"当前安全基线通过 {overview.get('security_baseline_ready_check_count', 0)} / "
                f"{overview.get('security_baseline_check_count', 0)} 项检查。"
            ),
        },
        {
            "key": "release_feedback_quality_gate",
            "label": "发布反馈质量门禁",
            "status": "ready"
            if bool(overview.get("release_scorecard_runtime_feedback_quality_gate_clear", True))
            else "attention",
            "detail": (f"发布评分卡反馈质量门禁：{release_feedback_gate_detail}"),
        },
    ]

    latest_release_scorecard_recommended_commands = _read_recommended_actions(
        overview,
        "release_scorecard_recommended_actions",
    )
    full_verify_release_scorecard_recommended_commands = _read_recommended_actions(
        overview,
        "full_verify_release_scorecard_recommended_actions",
    )
    release_scorecard_recommended_commands = _merge_recommended_actions(
        latest_release_scorecard_recommended_commands,
        full_verify_release_scorecard_recommended_commands,
    )
    recommended_commands = [
        *release_scorecard_recommended_commands,
        {
            "label": "一键交付收口",
            "command": "powershell -ExecutionPolicy Bypass -File tools/dev/run_delivery_ready_refresh.ps1 -UseDlcv",
            "reason": "在 dlcv 环境里重跑全链验收，并按当前系统库刷新运行反馈与项目就绪快照，适合最终交付前统一收口。",
        },
        {
            "label": "启动本地栈",
            "command": ".\\tools\\dev\\start_local_stack.ps1",
            "reason": "用于快速复现前端、后端和依赖服务。",
        },
        {
            "label": "验证运行栈",
            "command": "python tools/dev/verify_runtime_stack.py",
            "reason": "用于确认网页、API、数据库和运行栈是否正常。",
        },
        {
            "label": "统一刷新报告",
            "command": "powershell -ExecutionPolicy Bypass -File tools/dev/run_runtime_feedback_refresh.ps1 -UseDlcv",
            "reason": "用于按当前系统库重导出反馈与会话样本，并联动刷新项目就绪、运行反馈、治理与留出集快照。",
        },
        {
            "label": "全链验收",
            "command": api_python_script_command("tools/dev/full_verify.py"),
            "reason": "用于重跑后端单测、前端构建、Schema 检查与容器联调。",
        },
    ]

    documentation_targets = [
        {
            "key": item.get("key", "doc"),
            "label": item.get("label", "文档"),
            "path": item.get("path", ""),
            "filename": item.get("filename", ""),
        }
        for item in summary.documentation_assets
        if item.get("exists")
    ]
    report_targets = [
        {
            "key": item.get("key", "report"),
            "label": item.get("label", "报告"),
            "path": item.get("path", ""),
            "filename": item.get("filename", ""),
            "updated_at": item.get("updated_at", ""),
        }
        for item in summary.report_snapshots
        if item.get("exists")
    ]

    metrics = {
        "delivery_ready": overview.get("delivery_ready", False),
        "full_verify_ok": overview.get("full_verify_ok", False),
        "full_verify_failed_gates": overview.get("full_verify_failed_gates", []),
        "system_verify_ok": overview.get("system_verify_ok", False),
        "acceptance_passed_count": overview.get("acceptance_passed_count", 0),
        "acceptance_check_count": overview.get("acceptance_check_count", 0),
        "report_snapshot_count": overview.get("report_snapshot_count", 0),
        "documentation_asset_count": overview.get("documentation_asset_count", 0),
        "snapshot_drift_count": overview.get("snapshot_drift_count", 0),
        "stale_report_count": overview.get("stale_report_count", 0),
        "report_missing_generated_at_count": overview.get("report_missing_generated_at_count", 0),
        "report_missing_revision_count": overview.get("report_missing_revision_count", 0),
        "report_revision_mismatch_count": overview.get("report_revision_mismatch_count", 0),
        "security_baseline_ready": overview.get("security_baseline_ready", False),
        "security_baseline_check_count": overview.get("security_baseline_check_count", 0),
        "security_baseline_ready_check_count": overview.get(
            "security_baseline_ready_check_count", 0
        ),
        "latest_training_execution_state_observed": overview.get(
            "latest_training_execution_state_observed",
            False,
        ),
        "latest_training_execution_evidence_observed": overview.get(
            "latest_training_execution_evidence_observed",
            False,
        ),
        "latest_training_execution_confirmed": overview.get(
            "latest_training_execution_confirmed",
            False,
        ),
        "runtime_feedback_model_backed_record_count": overview.get(
            "runtime_feedback_model_backed_record_count",
            0,
        ),
        "runtime_feedback_target_model_backed_record_count": overview.get(
            "runtime_feedback_target_model_backed_record_count",
            0,
        ),
        "runtime_feedback_remaining_model_backed_record_count": overview.get(
            "runtime_feedback_remaining_model_backed_record_count",
            0,
        ),
        **_full_verify_release_scorecard_fields(overview),
        "release_scorecard_recommended_actions": overview.get(
            "release_scorecard_recommended_actions",
            [],
        ),
        "release_scorecard_runtime_feedback_result_quality_status": overview.get(
            "release_scorecard_runtime_feedback_result_quality_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_result_quality_feedback_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_action_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_clear": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": overview.get(
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_gap_status": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_collection_gap_blocker_count": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_blocker_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_gap_blockers": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_blockers",
            [],
        ),
        "release_scorecard_runtime_feedback_collection_gap_message": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_message",
            "",
        ),
        "release_scorecard_runtime_feedback_collection_gap_clear": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_record_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            0,
        ),
        "release_scorecard_runtime_feedback_warning_code_distribution": overview.get(
            "release_scorecard_runtime_feedback_warning_code_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_warning_label_distribution": overview.get(
            "release_scorecard_runtime_feedback_warning_label_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_message": overview.get(
            "release_scorecard_runtime_feedback_result_quality_message",
            "",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_status": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_message": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_message",
            "",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            0,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_message",
            "",
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": overview.get(
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": overview.get(
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_quality_gate_clear": overview.get(
            "release_scorecard_runtime_feedback_quality_gate_clear",
            True,
        ),
        **_release_feedback_source_gap_fields(overview),
    }

    return DeliveryCenterBriefingRead(
        exported_at=summary.exported_at,
        current_stage=current_stage,
        stage_summary=stage_summary,
        blockers=summary.blockers,
        next_actions=summary.next_actions,
        recommended_commands=recommended_commands,
        documentation_targets=documentation_targets,
        report_targets=report_targets,
        metrics=metrics,
    )


def build_delivery_handoff(
    summary: DeliveryCenterSummaryRead, briefing: DeliveryCenterBriefingRead
) -> DeliveryCenterHandoffRead:
    overview = _summary_overview_dict(summary)
    release_feedback_gate_detail = _release_feedback_quality_gate_detail_from_overview(overview)
    full_verify_release_scorecard_gate_detail = (
        _full_verify_release_scorecard_gate_detail(overview)
    )
    operational_highlights: list[dict[str, str]] = []
    if bool(overview.get("delivery_ready", False)):
        operational_highlights.append(
            {
                "key": "delivery_ready",
                "title": "交付中心已进入稳定交付态",
                "detail": "当前验收、文档和报告快照已经基本对齐，可以作为项目交接与答辩入口。",
                "target": "delivery-center",
            }
        )
    if int(overview.get("snapshot_drift_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "snapshot_drift",
                "title": "存在快照漂移需要先收口",
                "detail": f"当前仍有 {overview.get('snapshot_drift_count', 0)} 处关键指标不一致，交付前应先统一刷新。",
                "target": "training-ops",
            }
        )
    if (
        int(overview.get("stale_report_count", 0) or 0) > 0
        or int(overview.get("report_missing_generated_at_count", 0) or 0) > 0
        or int(overview.get("report_missing_revision_count", 0) or 0) > 0
        or int(overview.get("report_revision_mismatch_count", 0) or 0) > 0
    ):
        operational_highlights.append(
            {
                "key": "report_freshness_attention",
                "title": "交付报告仍未与当前版本完全对齐",
                "detail": _report_alignment_detail(
                    stale_count=int(overview.get("stale_report_count", 0) or 0),
                    missing_revision_count=int(
                        overview.get("report_missing_revision_count", 0) or 0
                    ),
                    revision_mismatch_count=int(
                        overview.get("report_revision_mismatch_count", 0) or 0
                    ),
                ),
                "target": "delivery-center",
            }
        )
    if not bool(overview.get("release_scorecard_runtime_feedback_quality_gate_clear", True)):
        operational_highlights.append(
            {
                "key": "release_scorecard_runtime_feedback_quality_gate",
                "title": "发布反馈质量门禁仍需处理",
                "detail": (f"发布评分卡反馈质量门禁：{release_feedback_gate_detail}"),
                "target": "training-ops",
            }
        )
    if overview.get("full_verify_release_scorecard_ready") is not True:
        operational_highlights.append(
            {
                "key": "full_verify_release_scorecard_gate",
                "title": "全链验收发布门禁未清除",
                "detail": full_verify_release_scorecard_gate_detail,
                "target": "training-ops",
            }
        )
    if bool(overview.get("full_verify_ok", False)):
        operational_highlights.append(
            {
                "key": "full_verify_ok",
                "title": "全链验收报告已通过",
                "detail": "后端单测、前端构建、Schema 校验和容器联调已经纳入统一验收报告。",
                "target": "delivery-center",
            }
        )
    if not bool(overview.get("security_baseline_ready", False)):
        operational_highlights.append(
            {
                "key": "security_baseline_attention",
                "title": "安全基线仍需在交付前复核",
                "detail": (
                    f"当前安全基线仅通过 {overview.get('security_baseline_ready_check_count', 0)} / "
                    f"{overview.get('security_baseline_check_count', 0)} 项检查，建议继续去权限中心逐项收口。"
                ),
                "target": "access-control",
            }
        )
    elif bool(overview.get("security_baseline_ready", False)):
        operational_highlights.append(
            {
                "key": "security_baseline_ready",
                "title": "安全基线已纳入交付判断",
                "detail": "只读账号、敏感字段、LLM 最小外发、结果行数限制与私有化预案都已进入统一自查视图。",
                "target": "access-control",
            }
        )
    if int(overview.get("documentation_asset_count", 0) or 0) >= 2:
        operational_highlights.append(
            {
                "key": "docs_ready",
                "title": "部署与使用说明已齐备",
                "detail": "部署、启动和使用说明已纳入交付归档，接手人员可以按统一入口复现运行环境。",
                "target": "delivery-center",
            }
        )
    if not operational_highlights:
        operational_highlights.append(
            {
                "key": "delivery_attention",
                "title": "交付中心仍需继续收口",
                "detail": "当前还有验收、快照或文档问题需要先处理，交付中心暂不建议直接对外使用。",
                "target": "delivery-center",
            }
        )

    export_targets = [
        {
            "key": "share_md",
            "label": "交付中心分享摘要",
            "path": "/api/delivery-center/export/share.md",
            "filename": "delivery-center-share-latest.md",
            "description": "适合做阶段验收、答辩同步和项目交接的一页摘要。",
            "recommended_for": "status_sync,handoff",
        },
        {
            "key": "briefing_md",
            "label": "交付中心简报 MD",
            "path": "/api/delivery-center/export/briefing.md",
            "filename": "delivery-center-briefing-latest.md",
            "description": "聚焦验收状态、快照同步、文档资产和下一步动作。",
            "recommended_for": "review,operations",
        },
        {
            "key": "handoff_json",
            "label": "交付中心交接 JSON",
            "path": "/api/delivery-center/export/handoff",
            "filename": "delivery-center-handoff-latest.json",
            "description": "结构化交付快照，适合机器处理和归档。",
            "recommended_for": "integration,archive",
        },
        {
            "key": "handoff_md",
            "label": "交付中心交接 MD",
            "path": "/api/delivery-center/export/handoff.md",
            "filename": "delivery-center-handoff-latest.md",
            "description": "适合交接项目现状、验收状态和复现入口。",
            "recommended_for": "handoff,review",
        },
        {
            "key": "archive_manifest",
            "label": "交付中心归档清单",
            "path": "/api/delivery-center/export/archive-manifest",
            "filename": "delivery-center-archive-manifest-latest.json",
            "description": "说明归档包中文档、报告与交接资产的阅读顺序。",
            "recommended_for": "archive,handoff",
        },
        {
            "key": "archive_zip",
            "label": "交付中心归档 ZIP",
            "path": "/api/delivery-center/export/archive.zip",
            "filename": "delivery-center-archive-latest.zip",
            "description": "打包分享摘要、简报、交接单、项目文档和验收报告。",
            "recommended_for": "archive,handoff",
        },
    ]

    evidence_summary = {
        "delivery_ready": overview.get("delivery_ready", False),
        "full_verify_ok": overview.get("full_verify_ok", False),
        "full_verify_failed_gates": overview.get("full_verify_failed_gates", []),
        "system_verify_ok": overview.get("system_verify_ok", False),
        "acceptance_check_count": overview.get("acceptance_check_count", 0),
        "acceptance_passed_count": overview.get("acceptance_passed_count", 0),
        "report_snapshot_count": overview.get("report_snapshot_count", 0),
        "documentation_asset_count": overview.get("documentation_asset_count", 0),
        "snapshot_drift_count": overview.get("snapshot_drift_count", 0),
        "stale_report_count": overview.get("stale_report_count", 0),
        "report_missing_generated_at_count": overview.get("report_missing_generated_at_count", 0),
        "report_missing_revision_count": overview.get("report_missing_revision_count", 0),
        "report_revision_mismatch_count": overview.get("report_revision_mismatch_count", 0),
        "security_baseline_ready": overview.get("security_baseline_ready", False),
        "security_baseline_check_count": overview.get("security_baseline_check_count", 0),
        "security_baseline_ready_check_count": overview.get(
            "security_baseline_ready_check_count", 0
        ),
        "latest_training_execution_state_observed": overview.get(
            "latest_training_execution_state_observed",
            False,
        ),
        "latest_training_execution_evidence_observed": overview.get(
            "latest_training_execution_evidence_observed",
            False,
        ),
        "latest_training_execution_confirmed": overview.get(
            "latest_training_execution_confirmed",
            False,
        ),
        "runtime_feedback_model_backed_record_count": overview.get(
            "runtime_feedback_model_backed_record_count",
            0,
        ),
        "runtime_feedback_target_model_backed_record_count": overview.get(
            "runtime_feedback_target_model_backed_record_count",
            0,
        ),
        "runtime_feedback_remaining_model_backed_record_count": overview.get(
            "runtime_feedback_remaining_model_backed_record_count",
            0,
        ),
        **_full_verify_release_scorecard_fields(overview),
        "release_scorecard_recommended_actions": overview.get(
            "release_scorecard_recommended_actions",
            [],
        ),
        "release_scorecard_runtime_feedback_result_quality_status": overview.get(
            "release_scorecard_runtime_feedback_result_quality_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_result_quality_feedback_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_action_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_clear": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": overview.get(
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_gap_status": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_collection_gap_blocker_count": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_blocker_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_gap_blockers": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_blockers",
            [],
        ),
        "release_scorecard_runtime_feedback_collection_gap_message": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_message",
            "",
        ),
        "release_scorecard_runtime_feedback_collection_gap_clear": overview.get(
            "release_scorecard_runtime_feedback_collection_gap_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_requires_new_sessions",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_record_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_preference_labels",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels": overview.get(
            "release_scorecard_runtime_feedback_collection_plan_needs_revision_labels",
            False,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": overview.get(
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count",
            0,
        ),
        "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": overview.get(
            "full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count",
            0,
        ),
        "release_scorecard_runtime_feedback_warning_code_distribution": overview.get(
            "release_scorecard_runtime_feedback_warning_code_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_warning_label_distribution": overview.get(
            "release_scorecard_runtime_feedback_warning_label_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_message": overview.get(
            "release_scorecard_runtime_feedback_result_quality_message",
            "",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_status": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_message": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_message",
            "",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            0,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_message",
            "",
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count": overview.get(
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples": overview.get(
            "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": overview.get(
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": overview.get(
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_count": overview.get(
            "release_scorecard_runtime_feedback_result_quality_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_quality_gate_clear": overview.get(
            "release_scorecard_runtime_feedback_quality_gate_clear",
            True,
        ),
        **_release_feedback_source_gap_fields(overview),
    }

    return DeliveryCenterHandoffRead(
        exported_at=summary.exported_at,
        briefing=briefing,
        operational_highlights=operational_highlights,
        export_targets=export_targets,
        evidence_summary=DeliveryCenterHandoffEvidenceSummaryRead.model_validate(
            evidence_summary
        ),
    )


def build_delivery_archive(
    dependencies: DeliveryCenterBuilderDependencies,
    summary: DeliveryCenterSummaryRead,
    briefing: DeliveryCenterBriefingRead,
    handoff: DeliveryCenterHandoffRead,
) -> bytes:
    share_markdown = dependencies.operational_export_service.render_share_markdown(
        "delivery_center", briefing, handoff
    )
    archive_manifest = dependencies.operational_export_service.build_archive_manifest(
        "delivery_center", briefing, handoff
    )
    archive_readme = dependencies.operational_export_service.render_archive_readme(archive_manifest)
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", _archive_text_bytes(archive_readme))
        archive.writestr("delivery-center-share-latest.md", _archive_text_bytes(share_markdown))
        archive.writestr(
            "delivery-center-archive-manifest-latest.json",
            _archive_json_bytes(archive_manifest),
        )
        archive.writestr(
            "delivery-center-summary-latest.json",
            _archive_json_bytes(summary.model_dump(mode="json")),
        )
        archive.writestr(
            "delivery-center-briefing-latest.md",
            _archive_text_bytes(
                dependencies.operational_export_service.render_briefing_markdown(
                    "delivery_center", briefing
                )
            ),
        )
        archive.writestr(
            "delivery-center-handoff-latest.json",
            _archive_json_bytes(handoff.model_dump(mode="json")),
        )
        archive.writestr(
            "delivery-center-handoff-latest.md",
            _archive_text_bytes(
                dependencies.operational_export_service.render_handoff_markdown(
                    "delivery_center", handoff
                )
            ),
        )
        if dependencies.paths.readme_doc.exists():
            archive.writestr(
                "project-README.md",
                dependencies.training_artifact_store.read_text(dependencies.paths.readme_doc),
            )
        if dependencies.paths.startup_guide_doc.exists():
            archive.writestr(
                "startup-guide.md",
                dependencies.training_artifact_store.read_text(
                    dependencies.paths.startup_guide_doc
                ),
            )
        for _key, (_label, path) in dependencies.report_paths.items():
            if path.exists():
                archive.writestr(path.name, _archive_report_bytes(dependencies, path))
    archive_buffer.seek(0)
    return archive_buffer.read()
