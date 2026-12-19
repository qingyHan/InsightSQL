from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import EvidenceLevel, ExecutionErrorType
from app.models.observability_schemas import SafetyDecisionRead


class ExecutionDataset(BaseModel):
    step_id: str
    title: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    masked_fields: list[str] = Field(default_factory=list)


class ExecutionResult(BaseModel):
    status: str
    datasets: list[ExecutionDataset] = Field(default_factory=list)
    elapsed_ms: int = 0
    warnings: list[str] = Field(default_factory=list)
    error_type: ExecutionErrorType | None = None
    message: str | None = None
    failed_step_id: str | None = None
    failed_sql: str | None = None
    safety_decisions: list[SafetyDecisionRead] = Field(default_factory=list)
    derived_metrics: dict[str, Any] = Field(default_factory=dict)


class ChartSpec(BaseModel):
    chart_type: str
    title: str
    dataset_step_id: str
    option: dict[str, Any]
    option_candidates: dict[str, dict[str, Any]] = Field(default_factory=dict)
    data_binding: dict[str, Any] = Field(default_factory=dict)
    interaction: dict[str, Any] = Field(default_factory=dict)
    highlight_rules: list[dict[str, Any]] = Field(default_factory=list)
    layout: dict[str, Any] = Field(default_factory=dict)
    recommendation: dict[str, Any] = Field(default_factory=dict)
    explanation: dict[str, Any] = Field(default_factory=dict)


class InsightItem(BaseModel):
    level: EvidenceLevel
    statement: str
    evidence_refs: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    actionability: bool = False


class InsightReport(BaseModel):
    summary: str = ""
    current_state: list[InsightItem] = Field(default_factory=list)
    comparison: list[InsightItem] = Field(default_factory=list)
    anomalies: list[InsightItem] = Field(default_factory=list)
    reasons: list[InsightItem] = Field(default_factory=list)
    suggestions: list[InsightItem] = Field(default_factory=list)
