from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class PipelineStage(StrEnum):
    """Stable stage names for the query runtime pipeline."""

    UNDERSTANDING = "understanding"
    ROLE_SCOPE = "role_scope"
    GROUNDING = "grounding"
    PLANNING = "planning"
    SQL_GENERATION = "sql_generation"
    PREFLIGHT = "preflight"
    APPROVAL = "approval"
    EXECUTION_PREPARE = "execution_prepare"
    EXECUTION = "execution"
    REPAIR = "repair"
    POST_PROCESSING = "post_processing"
    VISUALIZATION = "visualization"
    INSIGHT = "insight"


class PipelineStageStatus(StrEnum):
    """Normalized status values for stage-level runtime events."""

    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    PENDING = "pending"


@dataclass(frozen=True)
class PipelineStageEvent:
    """A frontend/evaluation friendly event emitted by a pipeline stage."""

    session_id: str
    stage: PipelineStage
    status: PipelineStageStatus
    timestamp: str
    module: str | None = None
    message: str | None = None
    trace_id: str | None = None
    input_summary: dict[str, Any] = field(default_factory=dict)
    output_summary: dict[str, Any] = field(default_factory=dict)
    evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    risk_flags: list[dict[str, Any]] = field(default_factory=list)
    duration_ms: int | None = None
    visible_level: str = "technical"
    error: dict[str, Any] | None = None
    user_summary: str | None = None
    technical_detail: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    guard_flags: list[dict[str, Any]] = field(default_factory=list)
    repair_hints: list[dict[str, Any]] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "stage": self.stage.value,
            "status": self.status.value,
            "timestamp": self.timestamp,
            "module": self.module,
            "message": self.message,
            "trace_id": self.trace_id
            or f"{self.session_id}:{self.stage.value}:{self.status.value}:{self.timestamp}",
            "input_summary": self.input_summary,
            "output_summary": self.output_summary,
            "evidence_refs": self.evidence_refs,
            "risk_flags": self.risk_flags,
            "duration_ms": self.duration_ms,
            "visible_level": self.visible_level,
            "error": self.error,
            "user_summary": self.user_summary,
            "technical_detail": self.technical_detail,
            "summary": self.summary,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "guard_flags": self.guard_flags,
            "repair_hints": self.repair_hints,
        }


@dataclass(frozen=True)
class PipelineStepResult:
    """Reusable result object for future explicit PipelineStep implementations."""

    status: PipelineStageStatus
    output: Any = None
    message: str | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    guard_flags: list[dict[str, Any]] = field(default_factory=list)
    repair_hints: list[dict[str, Any]] = field(default_factory=list)
