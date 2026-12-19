"""Assemble the understanding debug trace from finalized application state."""

from __future__ import annotations

from typing import Any

from app.application.understanding.state import UnderstandingAnalysisState
from app.domain.semantic.evidence_service import SemanticEvidenceService
from app.domain.understanding.arbitration_contract_service import (
    UnderstandingArbitrationContractService,
)
from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.decision_service import UnderstandingDecisionService
from app.domain.understanding.slot_candidate_service import UnderstandingSlotCandidateService
from app.domain.understanding.trace_serialization_service import (
    UnderstandingTraceSerializationService,
)


class UnderstandingTraceAssembler:
    """Build trace payloads without owning understanding decision logic."""

    def __init__(
        self,
        *,
        trace_serialization_service: UnderstandingTraceSerializationService,
        arbitration_contract_service: UnderstandingArbitrationContractService,
        clarification_policy: UnderstandingClarificationPolicy,
        slot_candidate_service: UnderstandingSlotCandidateService,
        decision_service: UnderstandingDecisionService,
        semantic_evidence_service: SemanticEvidenceService,
    ) -> None:
        self.trace_serialization_service = trace_serialization_service
        self.arbitration_contract_service = arbitration_contract_service
        self.clarification_policy = clarification_policy
        self.slot_candidate_service = slot_candidate_service
        self.decision_service = decision_service
        self.semantic_evidence_service = semantic_evidence_service

    def assemble(self, state: UnderstandingAnalysisState) -> dict[str, Any]:
        assert state.structured_request is not None
        assert state.heuristic_fallback_request is not None
        assert state.llm_seed_request is not None
        assert state.context_request is not None
        trace = dict(state.llm_trace)
        trace["context_request"] = state.context_request.model_dump(mode="json")
        trace["heuristic_signals"] = self.trace_serialization_service.dump_heuristic_signals(
            state.heuristic_signals
        )
        trace["heuristic_projection"] = (
            self.trace_serialization_service.dump_heuristic_projection(
                state.heuristic_projection
            )
        )
        trace["heuristic_fallback_request"] = state.heuristic_fallback_request.model_dump(
            mode="json"
        )
        trace["llm_seed_request"] = state.llm_seed_request.model_dump(mode="json")
        trace["heuristic_evidence"] = state.heuristic_evidence
        trace["validated_llm_candidate"] = state.validated_llm_candidate
        trace["llm_materialized_request"] = (
            state.llm_materialized_request.model_dump(mode="json")
            if state.llm_materialized_request is not None
            else {}
        )
        trace["llm_arbitration_contract"] = self.arbitration_contract_service.dump_contract(
            state.llm_arbitration_contract
        )
        trace["feedback_reranked_request"] = (
            state.feedback_reranked_request.model_dump(mode="json")
            if state.feedback_reranked_request is not None
            else {}
        )
        trace["analysis_stage_trace"] = [dict(item) for item in state.analysis_stage_trace]
        trace["preliminary_clarification_questions"] = [
            question_item.model_dump(mode="json")
            for question_item in state.preliminary_clarification_questions
        ]
        trace["structured_request"] = state.structured_request.model_dump(mode="json")
        trace["clarification_questions"] = [
            question_item.model_dump(mode="json") for question_item in state.clarification_questions
        ]
        trace["slot_arbitration"] = state.slot_arbitration
        trace["uncertainty_reasons"] = state.uncertainty_reasons
        trace["grounding_issues"] = state.grounding_issues
        trace["slot_confidence"] = state.slot_confidence
        trace["llm_arbitration_decisions"] = (
            self.arbitration_contract_service.build_decision_trace(
                state.llm_arbitration_contract,
                state.slot_arbitration,
                state.slot_confidence,
            )
        )
        trace["clarification_reasons"] = (
            self.clarification_policy.build_clarification_reason_trace(
                state.structured_request,
                state.clarification_questions,
                state.semantic,
                state.snapshot,
                question=state.question,
                heuristic_projection=state.heuristic_projection,
                llm_candidate=state.llm_candidate,
                slot_arbitration=state.slot_arbitration,
                slot_confidence=state.slot_confidence,
                uncertainty_reasons=state.uncertainty_reasons,
                grounding_issues=state.grounding_issues,
            )
        )
        trace["slot_candidates"] = self.slot_candidate_service.build_candidate_views(
            state.question,
            state.semantic,
            slot_arbitration=state.slot_arbitration,
            slot_confidence=state.slot_confidence,
            heuristic_evidence=state.heuristic_evidence,
        )
        trace["slot_decisions"] = self.decision_service.build_trace(
            state.slot_arbitration,
            state.slot_confidence,
            slot_candidates=trace["slot_candidates"],
        ).model_dump()
        trace["native_slot_decisions"] = self.decision_service.build_native_sidecar(
            ("metrics", "dimensions", "time_range", "filters", "metric_filters"),
            state.slot_arbitration,
            state.slot_confidence,
            trace["slot_candidates"],
        )
        trace["slot_decision_consistency"] = self.decision_service.build_consistency_trace(
            trace["native_slot_decisions"],
            trace["slot_decisions"],
        )
        trace["understanding_confidence_breakdown"] = state.confidence_breakdown
        trace["summary"] = state.summary
        trace["feedback_signal_trace"] = state.feedback_signal_trace
        metric_matches, dimension_matches = self._heuristic_matches(state)
        trace["field_level_trace"] = self.trace_serialization_service.build_field_level_trace(
            slot_arbitration=state.slot_arbitration,
            metric_matches=metric_matches,
            dimension_matches=dimension_matches,
        )
        trace["conflict_trace"] = self.trace_serialization_service.build_conflict_trace(
            state.slot_arbitration,
        )
        trace["arbitration_trace"] = self.trace_serialization_service.build_arbitration_trace(
            state.slot_arbitration,
        )
        return trace

    def _heuristic_matches(
        self,
        state: UnderstandingAnalysisState,
    ) -> tuple[list[Any], list[Any]]:
        heuristic_evidence = state.heuristic_evidence or {}
        metric_matches = heuristic_evidence.get("metric_matches")
        if not isinstance(metric_matches, list):
            metric_matches = self.semantic_evidence_service.build_match_trace(
                state.question,
                state.semantic.metrics,
                source_type="metric",
            )
        dimension_matches = heuristic_evidence.get("dimension_matches")
        if not isinstance(dimension_matches, list):
            dimension_matches = self.semantic_evidence_service.build_match_trace(
                state.question,
                state.semantic.dimensions,
                source_type="dimension",
            )
        return metric_matches, dimension_matches
