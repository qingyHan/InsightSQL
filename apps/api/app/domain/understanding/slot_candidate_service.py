from __future__ import annotations

from typing import Any

from app.domain.semantic.evidence_service import SemanticEvidenceService
from app.models.semantic_schemas import (
    SemanticConfig,
)

SLOT_CANDIDATE_ORDER: tuple[str, ...] = (
    "metrics",
    "dimensions",
    "intent_type",
    "time_range",
    "business_object",
    "result_limit",
    "comparison_basis",
    "partition_dimensions",
    "ranking_order",
    "ranking_window_function",
    "drilldown_target",
    "aggregation_mode",
    "evidence_expectation",
    "filters",
    "metric_filters",
)


class UnderstandingSlotCandidateService:
    """Build the canonical slot candidate view for understanding traces."""

    def __init__(self, semantic_evidence_service: SemanticEvidenceService | None = None) -> None:
        self.semantic_evidence_service = semantic_evidence_service or SemanticEvidenceService()

    def build_candidate_views(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        slot_arbitration: dict[str, dict[str, Any]],
        slot_confidence: dict[str, dict[str, Any]],
        heuristic_evidence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        heuristic_evidence = heuristic_evidence or {}
        metric_matches = self._semantic_matches(
            question,
            semantic,
            heuristic_evidence,
            evidence_key="metric_matches",
            source_type="metric",
        )
        dimension_matches = self._semantic_matches(
            question,
            semantic,
            heuristic_evidence,
            evidence_key="dimension_matches",
            source_type="dimension",
        )

        candidates: dict[str, Any] = {}
        for slot in SLOT_CANDIDATE_ORDER:
            view = self._build_one_slot_candidate_view(
                slot_arbitration[slot],
                slot_confidence[slot],
            )
            if slot == "metrics":
                view = {"heuristic_matches": metric_matches, **view}
            elif slot == "dimensions":
                view = {"heuristic_matches": dimension_matches, **view}
            candidates[slot] = view
        return candidates

    def _semantic_matches(
        self,
        question: str,
        semantic: SemanticConfig,
        heuristic_evidence: dict[str, Any],
        *,
        evidence_key: str,
        source_type: str,
    ) -> list[dict[str, Any]]:
        matches = heuristic_evidence.get(evidence_key)
        if isinstance(matches, list):
            return matches
        objects = semantic.metrics if source_type == "metric" else semantic.dimensions
        return self.semantic_evidence_service.build_match_trace(
            question,
            objects,
            source_type=source_type,
        )

    @staticmethod
    def _build_one_slot_candidate_view(
        arbitration_view: dict[str, Any],
        confidence_view: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "heuristic_candidate": arbitration_view["heuristic_value"],
            "llm_raw_candidate": arbitration_view["llm_raw_value"],
            "llm_normalized_candidate": arbitration_view["llm_normalized_value"],
            "llm_materialized_candidate": arbitration_view["llm_materialized_value"],
            "final_value": arbitration_view["final_value"],
            "decision_source": arbitration_view["decision_source"],
            "resolution_code": arbitration_view["resolution_code"],
            "confidence": confidence_view["score"],
            "confidence_reasons": confidence_view["reasons"],
        }
