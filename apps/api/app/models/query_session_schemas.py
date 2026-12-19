from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ApprovalStatus, QuerySessionStatus, UserRole
from app.models.observability_schemas import (
    RepairAttemptRead,
    SafetyDecisionRead,
    SemanticContextRead,
    TraceEventRead,
)
from app.models.query_contracts import (
    ClarificationQuestion,
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.result_schemas import ChartSpec, ExecutionResult, InsightReport


class QuerySessionCreate(BaseModel):
    datasource_id: str
    question: str = Field(min_length=2)
    user_id: str | None = None
    user_role: str | None = None


class QuerySuggestionItemRead(BaseModel):
    id: str
    title: str
    question: str
    source: str
    reason: str
    datasource_id: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    tags: list[str] = Field(default_factory=list)


class QuerySuggestionRead(BaseModel):
    datasource_id: str | None = None
    query: str | None = None
    generated_at: datetime
    suggestions: list[QuerySuggestionItemRead] = Field(default_factory=list)
    strategy: str = "semantic_and_recent_sessions"
    boundaries: list[str] = Field(default_factory=list)


class QuerySessionFollowUpCreate(BaseModel):
    question: str = Field(min_length=2)
    focus_dimension: str | None = None
    focus_value: str | None = None
    target_dimension: str | None = None
    inherit_time_range: bool = True


class QuerySessionClarify(BaseModel):
    answers: dict[str, str]
    expected_version: int | None = None


class QuerySessionApprove(BaseModel):
    approved: bool = True
    comment: str | None = None
    expected_version: int | None = None


class QuerySessionClose(BaseModel):
    comment: str | None = None
    expected_version: int | None = None


class QuerySessionFeedbackCreate(BaseModel):
    feedback_type: str = "result_quality"
    helpful: bool = True
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = None
    tags: list[str] = Field(default_factory=list)
    ui_context: dict[str, Any] = Field(default_factory=dict)


class QuerySessionSummaryRead(BaseModel):
    id: str
    parent_session_id: str | None = None
    tenant_id: str = "default"
    user_id: str
    user_role: str
    datasource_id: str
    raw_question: str
    status: QuerySessionStatus
    approval_status: ApprovalStatus
    understanding_summary: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class QuerySessionFeedbackRead(BaseModel):
    id: str
    session_id: str
    tenant_id: str = "default"
    actor_user_id: str
    actor_role: UserRole
    feedback_type: str
    helpful: bool
    rating: int | None = None
    comment: str | None = None
    tags: list[str] = Field(default_factory=list)
    ui_context: dict[str, Any] = Field(default_factory=dict)
    trace: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class QuerySessionRead(BaseModel):
    id: str
    parent_session_id: str | None = None
    tenant_id: str = "default"
    user_id: str
    user_role: str
    datasource_id: str
    raw_question: str
    status: QuerySessionStatus
    approval_status: ApprovalStatus
    understanding_summary: str | None = None
    understanding_trace: dict[str, Any] | None = None
    clarification_questions: list[ClarificationQuestion] = Field(default_factory=list)
    clarification_answers: dict[str, Any] = Field(default_factory=dict)
    structured_request: StructuredQueryRequest | None = None
    query_plan: QueryPlan | None = None
    grounded_context: dict[str, Any] = Field(default_factory=dict)
    sql_draft: SqlDraft | None = None
    execution_result: ExecutionResult | None = None
    chart_specs: list[ChartSpec] = Field(default_factory=list)
    insight_report: InsightReport | None = None
    insight_trace: dict[str, Any] | None = None
    follow_up_context: dict[str, Any] = Field(default_factory=dict)
    trace_events: list[TraceEventRead] = Field(default_factory=list)
    semantic_context: SemanticContextRead | None = None
    safety_decisions: list[SafetyDecisionRead] = Field(default_factory=list)
    repair_attempts: list[RepairAttemptRead] = Field(default_factory=list)
    state_history: list[dict[str, Any]] = Field(default_factory=list)
    audit_log: list[dict[str, Any]] = Field(default_factory=list)
    version: int = 1
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class QuerySessionResult(BaseModel):
    session: QuerySessionRead


class QuerySessionEvidencePackRead(BaseModel):
    exported_at: datetime
    session: QuerySessionRead
    feedback_entries: list[QuerySessionFeedbackRead] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    trace_summary: dict[str, Any] = Field(default_factory=dict)
    next_actions: list[dict[str, str]] = Field(default_factory=list)


class QuerySessionBriefingRead(BaseModel):
    exported_at: datetime
    session_id: str
    current_stage: str
    stage_summary: list[dict[str, str]] = Field(default_factory=list)
    blockers: list[dict[str, str]] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    recommended_follow_ups: list[str] = Field(default_factory=list)
    memory_summary: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class QuerySessionHandoffRead(BaseModel):
    exported_at: datetime
    session_id: str
    briefing: QuerySessionBriefingRead
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    feedback_highlights: list[dict[str, Any]] = Field(default_factory=list)
    operational_highlights: list[dict[str, str]] = Field(default_factory=list)
    export_targets: list[dict[str, str]] = Field(default_factory=list)
