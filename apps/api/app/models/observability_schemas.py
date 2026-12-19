from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TraceEventRead(BaseModel):
    """Unified trace event exposed to frontend and evaluation."""

    trace_id: str
    session_id: str
    stage: str
    status: str
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)
    risk_flags: list[dict[str, Any]] = Field(default_factory=list)
    duration_ms: int | None = None
    visible_level: str = "technical"
    error: dict[str, Any] | None = None
    user_summary: str | None = None
    technical_detail: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None
    module: str | None = None
    message: str | None = None


class SemanticContextRead(BaseModel):
    """Semantic evidence bundle for a query session."""

    semantic_version: str = "unversioned"
    semantic_revision: dict[str, Any] = Field(default_factory=dict)
    governance_signals: list[dict[str, Any]] = Field(default_factory=list)
    matched_metrics: list[dict[str, Any]] = Field(default_factory=list)
    matched_dimensions: list[dict[str, Any]] = Field(default_factory=list)
    matched_terms: list[dict[str, Any]] = Field(default_factory=list)
    time_rules: list[dict[str, Any]] = Field(default_factory=list)
    sensitive_fields: list[dict[str, Any]] = Field(default_factory=list)
    role_policies: list[dict[str, Any]] = Field(default_factory=list)
    example_queries: list[dict[str, Any]] = Field(default_factory=list)
    schema_warnings: list[str] = Field(default_factory=list)


class SafetyDecisionRead(BaseModel):
    """Explainable allow/block decision emitted by SQL safety checks."""

    decision: str
    reason: str
    policy: str
    visible_to_user: bool = True
    risk_level: str = "low"
    blocked_fields: list[dict[str, Any]] = Field(
        default_factory=list,
        exclude_if=lambda value: not value,
    )
    blocked_statement: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    remediation: str | None = Field(default=None, exclude_if=lambda value: value is None)

    model_config = ConfigDict(extra="allow")


class RepairAttemptRead(BaseModel):
    """Unified SQL repair attempt emitted by preflight and runtime repair loops."""

    attempt_no: int | None = None
    strategy: str | None = None
    categories: list[str] = Field(default_factory=list)
    category: str = "unknown"
    before_sql: str | None = None
    after_sql: str | None = None
    success: bool = False
    hint: str = ""
    confidence: float = 0.0
    error_source: str = "unknown"
    status: str = "unknown"
    trigger: str = "runtime"
    reason: str | None = None
    message: str | None = None
    error_type: str | None = None
    repair_taxonomy: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None

    model_config = ConfigDict(extra="allow")
