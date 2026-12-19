from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any

from app.query_runtime.contracts import PipelineStage, PipelineStageEvent, PipelineStageStatus


def build_pipeline_stage_event(
    session_id: str,
    *,
    stage: PipelineStage | str,
    status: PipelineStageStatus | str,
    module: str | None = None,
    message: str | None = None,
    trace_id: str | None = None,
    input_summary: dict[str, Any] | None = None,
    output_summary: dict[str, Any] | None = None,
    evidence_refs: list[dict[str, Any]] | None = None,
    risk_flags: list[dict[str, Any]] | None = None,
    duration_ms: int | None = None,
    visible_level: str = "technical",
    error: dict[str, Any] | None = None,
    user_summary: str | None = None,
    technical_detail: dict[str, Any] | None = None,
    summary: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    guard_flags: list[dict[str, Any]] | None = None,
    repair_hints: list[dict[str, Any]] | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Build the standard event envelope used by query runtime stages."""

    stage_event = PipelineStageEvent(
        session_id=session_id,
        stage=_coerce_stage(stage),
        status=_coerce_status(status),
        timestamp=timestamp or datetime.now(UTC).isoformat(),
        module=module,
        message=message,
        trace_id=trace_id,
        input_summary=_json_safe_dict(input_summary),
        output_summary=_json_safe_dict(output_summary),
        evidence_refs=_json_safe_dict_list(evidence_refs),
        risk_flags=_json_safe_dict_list(risk_flags),
        duration_ms=duration_ms,
        visible_level=str(visible_level or "technical"),
        error=_json_safe_dict(error) if isinstance(error, dict) else None,
        user_summary=user_summary,
        technical_detail=_json_safe_dict(technical_detail),
        summary=_json_safe_dict(summary),
        metrics=_json_safe_dict(metrics),
        warnings=[str(item) for item in warnings or []],
        guard_flags=_json_safe_dict_list(guard_flags),
        repair_hints=_json_safe_dict_list(repair_hints),
    )
    return {
        "event_type": "pipeline_stage",
        "session_id": session_id,
        "timestamp": stage_event.timestamp,
        "payload": stage_event.model_dump(),
    }


def _coerce_stage(stage: PipelineStage | str) -> PipelineStage:
    if isinstance(stage, PipelineStage):
        return stage
    return PipelineStage(str(stage))


def _coerce_status(status: PipelineStageStatus | str) -> PipelineStageStatus:
    if isinstance(status, PipelineStageStatus):
        return status
    return PipelineStageStatus(str(status))


def _json_safe_dict(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    return {str(key): _json_safe_value(value) for key, value in payload.items()}


def _json_safe_dict_list(payload: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    return [_json_safe_dict(item) for item in payload if isinstance(item, dict)]


def _json_safe_value(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set):
        return [_json_safe_value(item) for item in value]
    if hasattr(value, "model_dump"):
        return _json_safe_value(value.model_dump(mode="json"))
    return str(value)
