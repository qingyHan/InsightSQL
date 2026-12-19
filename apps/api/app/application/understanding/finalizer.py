"""Finalize understanding analysis state after candidate arbitration."""

from __future__ import annotations

from typing import Any

from app.application.understanding.state import UnderstandingAnalysisState
from app.domain.understanding.candidate_grounding_service import (
    UnderstandingCandidateGroundingService,
)
from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.confidence_service import UnderstandingConfidenceService
from app.domain.understanding.slot_arbitration_view_service import (
    UnderstandingSlotArbitrationViewService,
)
from app.domain.understanding.trace_serialization_service import (
    UnderstandingTraceSerializationService,
)
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingFinalizer:
    """Compute final clarification, confidence, flags, and summary for a state."""

    def __init__(
        self,
        *,
        slot_arbitration_view_service: UnderstandingSlotArbitrationViewService,
        confidence_service: UnderstandingConfidenceService,
        clarification_policy: UnderstandingClarificationPolicy,
        trace_serialization_service: UnderstandingTraceSerializationService,
        candidate_grounding_service: UnderstandingCandidateGroundingService,
    ) -> None:
        self.slot_arbitration_view_service = slot_arbitration_view_service
        self.confidence_service = confidence_service
        self.clarification_policy = clarification_policy
        self.trace_serialization_service = trace_serialization_service
        self.candidate_grounding_service = candidate_grounding_service

    def finalize(self, state: UnderstandingAnalysisState) -> None:
        assert state.structured_request is not None
        slot_arbitration_for_decisioning = self.slot_arbitration_view_service.build_views(
            state.heuristic_projection,
            state.llm_materialized_request,
            state.structured_request,
            state.llm_candidate,
            state.validated_llm_candidate,
            state.overrides,
            [],
        )
        uncertainty_reasons_for_clarification = (
            self.confidence_service.build_uncertainty_reason_trace(
                state.llm_candidate,
                slot_arbitration_for_decisioning,
            )
        )
        grounding_issues_for_clarification = self.candidate_grounding_service.build_issues(
            state.llm_candidate,
            state.semantic,
            state.snapshot,
        )
        slot_confidence_for_clarification = self.confidence_service.build_slot_confidence_map(
            slot_arbitration_for_decisioning,
            uncertainty_reasons_for_clarification,
            grounding_issues_for_clarification,
            state.feedback_signal_trace,
        )
        state.clarification_questions = self.build_clarification_questions(
            state.structured_request,
            state.semantic,
            state.snapshot,
            question=state.question,
            heuristic_projection=state.heuristic_projection,
            llm_candidate=state.llm_candidate,
            slot_arbitration=slot_arbitration_for_decisioning,
            slot_confidence=slot_confidence_for_clarification,
            uncertainty_reasons=uncertainty_reasons_for_clarification,
            grounding_issues=grounding_issues_for_clarification,
        )
        self._finalize_structured_request_flags(state)
        slot_arbitration_for_confidence = self.slot_arbitration_view_service.build_views(
            state.heuristic_projection,
            state.llm_materialized_request,
            state.structured_request,
            state.llm_candidate,
            state.validated_llm_candidate,
            state.overrides,
            state.clarification_questions,
        )
        uncertainty_reasons_for_confidence = self.confidence_service.build_uncertainty_reason_trace(
            state.llm_candidate,
            slot_arbitration_for_confidence,
        )
        grounding_issues_for_confidence = self.candidate_grounding_service.build_issues(
            state.llm_candidate,
            state.semantic,
            state.snapshot,
        )
        slot_confidence_for_confidence = self.confidence_service.build_slot_confidence_map(
            slot_arbitration_for_confidence,
            uncertainty_reasons_for_confidence,
            grounding_issues_for_confidence,
            state.feedback_signal_trace,
        )
        state.slot_arbitration = slot_arbitration_for_confidence
        state.uncertainty_reasons = uncertainty_reasons_for_confidence
        state.grounding_issues = grounding_issues_for_confidence
        state.slot_confidence = slot_confidence_for_confidence
        feedback_summary = (
            state.feedback_signal_trace.get("summary", {})
            if isinstance(state.feedback_signal_trace.get("summary"), dict)
            else {}
        )
        confidence_penalty = self.confidence_service.feedback_confidence_penalty(
            state.signal_effects
        )
        state.confidence_breakdown = self.confidence_service.build_confidence_breakdown(
            state.structured_request,
            has_parent_request=state.parent_request is not None,
            llm_candidate_applied=bool(state.llm_candidate),
            clarification_count=len(state.clarification_questions),
            feedback_penalty=confidence_penalty,
            slot_arbitration=slot_arbitration_for_confidence,
            uncertainty_reasons=uncertainty_reasons_for_confidence,
            grounding_issues=grounding_issues_for_confidence,
            active_feedback_signal_count=int(feedback_summary.get("active_signal_count", 0) or 0),
        )
        state.structured_request.confidence = float(state.confidence_breakdown["final_confidence"])
        state.summary = self.trace_serialization_service.build_summary(state.structured_request)
        state.feedback_signal_trace["effects"] = state.signal_effects
        state.feedback_signal_trace["summary"] = {
            **(
                state.feedback_signal_trace.get("summary", {})
                if isinstance(state.feedback_signal_trace.get("summary"), dict)
                else {}
            ),
            "prompt_included": bool(state.feedback_signal_trace.get("signals")),
            "confidence_penalty": confidence_penalty,
            "used_signal_count": len(state.signal_effects),
        }
        state.analysis_stage_trace.append(
            {
                "stage": "clarification_and_confidence",
                "status": "completed",
                "clarification_count": len(state.clarification_questions),
            }
        )

    def build_clarification_questions(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        question: str | None = None,
        heuristic_projection: dict[str, Any] | None = None,
        llm_candidate: dict[str, Any] | None = None,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        uncertainty_reasons: list[dict[str, Any]] | None = None,
        grounding_issues: list[dict[str, Any]] | None = None,
    ) -> list[ClarificationQuestion]:
        candidate = llm_candidate or {}
        resolved_grounding_issues = (
            grounding_issues
            if grounding_issues is not None
            else self.candidate_grounding_service.build_issues(candidate, semantic, snapshot)
        )
        resolved_uncertainty_reasons = (
            uncertainty_reasons
            if uncertainty_reasons is not None
            else self.confidence_service.build_uncertainty_reason_trace(
                candidate, slot_arbitration or {}
            )
        )
        clarification_reasons = (
            self.clarification_policy.build_structured_clarification_reasons(
                request,
                semantic,
                snapshot,
                question=question,
                heuristic_projection=heuristic_projection,
                llm_candidate=candidate,
                slot_arbitration=slot_arbitration,
                slot_confidence=slot_confidence,
                uncertainty_reasons=resolved_uncertainty_reasons,
                grounding_issues=resolved_grounding_issues,
            )
        )
        return self.clarification_policy.clarification_questions_from_reasons(
            clarification_reasons
        )

    def _finalize_structured_request_flags(self, state: UnderstandingAnalysisState) -> None:
        assert state.structured_request is not None
        if state.structured_request.time_range:
            state.structured_request.assumptions = list(
                dict.fromkeys(
                    [
                        *state.structured_request.assumptions,
                        (
                            f"时间范围按 {state.structured_request.time_range['start']} "
                            f"到 {state.structured_request.time_range['end']} 处理"
                        ),
                    ]
                )
            )
        state.structured_request.requires_clarification = len(state.clarification_questions) > 0
        if (
            not state.structured_request.metrics
            and not state.structured_request.requires_clarification
        ):
            state.structured_request.assumptions = list(
                dict.fromkeys(
                    [
                        *state.structured_request.assumptions,
                        "未显式识别到指标，先使用记录数作为默认指标",
                    ]
                )
            )
