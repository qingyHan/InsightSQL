"""Runtime state contracts for the understanding application stage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingFusionParseError(ValueError):
    def __init__(self, message: str, *, trace_context: dict[str, Any]) -> None:
        super().__init__(message)
        self.trace_context = trace_context


@dataclass
class UnderstandingAnalysisState:
    question: str
    semantic: SemanticConfig
    snapshot: dict[str, Any]
    overrides: dict[str, str]
    parent_request: StructuredQueryRequest | None
    follow_up_context: dict[str, Any]
    context_request: StructuredQueryRequest | None = None
    heuristic_signals: dict[str, Any] = field(default_factory=dict)
    heuristic_projection: dict[str, Any] = field(default_factory=dict)
    heuristic_fallback_request: StructuredQueryRequest | None = None
    heuristic_evidence: dict[str, Any] = field(default_factory=dict)
    preliminary_clarification_questions: list[ClarificationQuestion] = field(default_factory=list)
    feedback_signal_trace: dict[str, Any] = field(default_factory=dict)
    signal_effects: list[dict[str, Any]] = field(default_factory=list)
    llm_seed_request: StructuredQueryRequest | None = None
    llm_candidate: dict[str, Any] = field(default_factory=dict)
    validated_llm_candidate: dict[str, Any] = field(default_factory=dict)
    llm_materialized_request: StructuredQueryRequest | None = None
    feedback_reranked_request: StructuredQueryRequest | None = None
    llm_arbitration_contract: dict[str, Any] = field(default_factory=dict)
    llm_trace: dict[str, Any] = field(default_factory=dict)
    analysis_stage_trace: list[dict[str, Any]] = field(default_factory=list)
    structured_request: StructuredQueryRequest | None = None
    clarification_questions: list[ClarificationQuestion] = field(default_factory=list)
    slot_arbitration: dict[str, dict[str, Any]] = field(default_factory=dict)
    uncertainty_reasons: list[dict[str, Any]] = field(default_factory=list)
    grounding_issues: list[dict[str, Any]] = field(default_factory=list)
    slot_confidence: dict[str, dict[str, Any]] = field(default_factory=dict)
    confidence_breakdown: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
