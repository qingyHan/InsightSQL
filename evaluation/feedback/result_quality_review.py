from __future__ import annotations

from typing import Any

from app.query_runtime.failure_attribution import failure_stage_from_trace_event

RESULT_QUALITY_REVIEW_ACTION_KEYS = frozenset(
    {
        "result_quality_review",
        "mark_for_revision",
    }
)


def _read_mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _failed_trace_stages(trace: dict[str, Any]) -> list[str]:
    trace_events = trace.get("trace_events")
    if not isinstance(trace_events, list):
        return []
    stages: list[str] = []
    for event in trace_events:
        if not isinstance(event, dict):
            continue
        failure_stage = failure_stage_from_trace_event(event)
        if failure_stage is None:
            continue
        stages.append(failure_stage)
    return stages


def result_quality_failed_trace_stages(row: dict[str, Any]) -> list[str]:
    trace = _read_mapping(row.get("trace"))
    return _failed_trace_stages(trace)


def result_quality_warning_codes(row: dict[str, Any]) -> list[str]:
    trace = _read_mapping(row.get("trace"))
    ui_context = _read_mapping(row.get("ui_context"))
    result_quality_summary = _read_mapping(trace.get("result_quality_summary"))
    return sorted(
        set(
            _read_string_list(result_quality_summary.get("warning_codes"))
            + _read_string_list(ui_context.get("result_quality_warning_codes"))
        )
    )


def result_quality_review_action_key(row: dict[str, Any]) -> str | None:
    ui_context = _read_mapping(row.get("ui_context"))
    review_action = _read_mapping(ui_context.get("result_quality_review_action"))
    action_key = review_action.get("key")
    if not isinstance(action_key, str):
        return None
    normalized = action_key.strip()
    if normalized not in RESULT_QUALITY_REVIEW_ACTION_KEYS:
        return None
    return normalized


def result_quality_reviewed(row: dict[str, Any]) -> bool:
    return result_quality_review_action_key(row) is not None


def result_quality_needs_review(row: dict[str, Any]) -> bool:
    if result_quality_reviewed(row):
        return False
    trace = _read_mapping(row.get("trace"))
    ui_context = _read_mapping(row.get("ui_context"))
    result_quality_summary = _read_mapping(trace.get("result_quality_summary"))
    warning_codes = result_quality_warning_codes(row)
    return bool(
        result_quality_summary.get("needs_review")
        or ui_context.get("result_quality_needs_review")
        or warning_codes
        or result_quality_failed_trace_stages(row)
    )


def result_quality_observed(row: dict[str, Any]) -> bool:
    trace = _read_mapping(row.get("trace"))
    ui_context = _read_mapping(row.get("ui_context"))
    result_quality_summary = _read_mapping(trace.get("result_quality_summary"))
    warning_codes = result_quality_warning_codes(row)
    return bool(
        result_quality_summary.get("observed")
        or ui_context.get("result_quality_observed")
        or warning_codes
        or result_quality_needs_review(row)
    )
