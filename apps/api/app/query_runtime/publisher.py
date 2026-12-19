from __future__ import annotations

from typing import Any

from app.query_runtime.contracts import PipelineStage, PipelineStageStatus
from app.query_runtime.events import build_pipeline_stage_event


def publish_pipeline_stage_event(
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
) -> None:
    """Publish a standard pipeline stage event through the current event broker."""

    from app.infrastructure.events.query_event_broker import query_event_broker

    query_event_broker.publish(
        session_id,
        build_pipeline_stage_event(
            session_id,
            stage=stage,
            status=status,
            module=module,
            message=message,
            trace_id=trace_id,
            input_summary=input_summary,
            output_summary=output_summary,
            evidence_refs=evidence_refs,
            risk_flags=risk_flags,
            duration_ms=duration_ms,
            visible_level=visible_level,
            error=error,
            user_summary=user_summary,
            technical_detail=technical_detail,
            summary=summary,
            metrics=metrics,
            warnings=warnings,
            guard_flags=guard_flags,
            repair_hints=repair_hints,
        ),
    )
