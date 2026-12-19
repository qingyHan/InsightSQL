"""Final LLM request fusion for the understanding application stage."""

from __future__ import annotations

import re
from typing import Any

from app.domain.understanding.arbitration_contract_service import (
    UnderstandingArbitrationContractService,
)
from app.domain.understanding.condition_arbitration_service import (
    UnderstandingConditionArbitrationService,
)
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.scalar_arbitration_service import (
    UnderstandingScalarArbitrationService,
)
from app.domain.understanding.semantic_arbitration_service import (
    UnderstandingSemanticArbitrationService,
)
from app.domain.understanding.semantic_signal_resolver import (
    UnderstandingSemanticSignalResolver,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingLLMFusionService:
    """Build and apply the final LLM arbitration contract."""

    ranking_desc_keywords = ("最高", "最大", "最多", "top", "Top", "TOP", "前", "排名靠前", "第一")
    ranking_asc_keywords = ("最低", "最小", "最少", "倒数", "后", "靠后")

    def __init__(
        self,
        *,
        arbitration_contract_service: UnderstandingArbitrationContractService,
        semantic_arbitration_service: UnderstandingSemanticArbitrationService,
        scalar_arbitration_service: UnderstandingScalarArbitrationService,
        condition_arbitration_service: UnderstandingConditionArbitrationService,
        evidence_resolver: UnderstandingEvidenceResolver,
        semantic_signal_resolver: UnderstandingSemanticSignalResolver,
    ) -> None:
        self.arbitration_contract_service = arbitration_contract_service
        self.semantic_arbitration_service = semantic_arbitration_service
        self.scalar_arbitration_service = scalar_arbitration_service
        self.condition_arbitration_service = condition_arbitration_service
        self.evidence_resolver = evidence_resolver
        self.semantic_signal_resolver = semantic_signal_resolver

    def merge(
        self,
        request: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        semantic: SemanticConfig,
        overrides: dict[str, str],
        *,
        candidate_confidence: float,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        arbitration_contract_out: dict[str, Any] | None = None,
    ) -> StructuredQueryRequest:
        contract = self.build_contract(
            request,
            llm_request,
            semantic=semantic,
            overrides=overrides,
            candidate_confidence=candidate_confidence,
            slot_confidence=slot_confidence,
        )
        if isinstance(arbitration_contract_out, dict):
            arbitration_contract_out.clear()
            arbitration_contract_out.update(contract)
        return self.apply_contract(request, contract)

    def build_contract(
        self,
        request: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        semantic: SemanticConfig,
        overrides: dict[str, str],
        *,
        candidate_confidence: float,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        merged = request.model_copy(deep=True)
        slot_confidence = slot_confidence or {}
        question_text = request.source_question or ""
        rejection_events: list[dict[str, Any]] = []
        next_intent, intent_resolution = self._arbitrate_intent_slot(
            merged.intent_type,
            llm_request.intent_type,
            slot_confidence=self._slot_confidence_score(slot_confidence, "intent_type"),
        )
        if next_intent != IntentType.RANKING and self.evidence_resolver.has_explicit_ranking_evidence(
            question_text, merged
        ):
            next_intent = IntentType.RANKING
            intent_resolution = None
            self._append_unique_assumption(
                merged,
                "用户问题存在明确排名证据，LLM 给出的非排名意图已忽略。",
            )
        if next_intent != merged.intent_type:
            merged.intent_type = next_intent
            self._append_unique_assumption(
                merged,
                "LLM 融合理解补充了问题意图"
                if intent_resolution == "replace_empty"
                else "LLM 融合理解调整问题意图",
            )
        self.semantic_arbitration_service.apply(
            merged,
            llm_request,
            question_text=question_text,
            semantic=semantic,
            overrides=overrides,
            candidate_confidence=candidate_confidence,
            slot_confidence=slot_confidence,
            rejection_events=rejection_events,
        )
        self.scalar_arbitration_service.apply(
            merged,
            llm_request,
            question_text=question_text,
            overrides=overrides,
            slot_confidence=slot_confidence,
            signals_partitioned_ranking=(
                self.semantic_signal_resolver.signals_partitioned_ranking(question_text)
            ),
            explicitly_requests_single_ranking_result=(
                self.evidence_resolver.question_explicitly_requests_single_ranking_result(
                    question_text
                )
            ),
            rejection_events=rejection_events,
        )
        self.condition_arbitration_service.apply(
            merged,
            llm_request,
            slot_confidence=slot_confidence,
            rejection_events=rejection_events,
        )
        self._merge_llm_annotation_slots(
            merged,
            llm_request,
            candidate_confidence=candidate_confidence,
        )
        contract = self.arbitration_contract_service.extract_contract(
            request,
            merged,
            candidate_confidence=candidate_confidence,
        )
        contract["rejection_events"] = rejection_events
        return contract

    def apply_contract(
        self,
        base_request: StructuredQueryRequest,
        contract: dict[str, Any] | None,
    ) -> StructuredQueryRequest:
        return self.arbitration_contract_service.apply_contract(base_request, contract)

    def question_requests_parent_limited_breakdown(
        self,
        question_text: str,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
    ) -> bool:
        normalized_question = question_text.strip()
        if not (merged.drilldown_target or llm_request.drilldown_target):
            return False
        dimensions = list(dict.fromkeys([*merged.dimensions, *llm_request.dimensions]))
        if len(dimensions) < 2:
            return False
        if not re.search(r"(?:分布|构成|明细|拆分|下钻|展开)", normalized_question):
            return False
        if not (
            merged.ranking_order
            or llm_request.ranking_order
            or any(
                keyword in normalized_question
                for keyword in [*self.ranking_desc_keywords, *self.ranking_asc_keywords]
            )
        ):
            return False
        assumption_text = " ".join([*merged.assumptions, *llm_request.assumptions])
        return bool(
            re.search(
                r"(?:父级|Top1|TOP1|top1|最高|最低|最多|最少)",
                assumption_text + normalized_question,
            )
        )

    @staticmethod
    def _arbitrate_intent_slot(
        current_intent: IntentType,
        llm_intent: IntentType,
        *,
        slot_confidence: float | None = None,
    ) -> tuple[IntentType, str | None]:
        if llm_intent == IntentType.UNKNOWN:
            return current_intent, None
        confidence_score = 0.99 if slot_confidence is None else float(slot_confidence)
        if current_intent == IntentType.UNKNOWN and confidence_score >= 0.3:
            return llm_intent, "replace_empty"
        if current_intent != llm_intent and confidence_score >= 0.7:
            return llm_intent, "replace_llm_preferred"
        return current_intent, None

    @staticmethod
    def _merge_llm_annotation_slots(
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        candidate_confidence: float,
    ) -> None:
        if candidate_confidence:
            merged.confidence = float(candidate_confidence)
        merged.assumptions = _merge_string_values(merged.assumptions, llm_request.assumptions)
        merged.clarified_slots = _merge_string_values(
            merged.clarified_slots, llm_request.clarified_slots
        )
        merged.assumptions = list(dict.fromkeys(merged.assumptions))
        merged.clarified_slots = list(dict.fromkeys(merged.clarified_slots))

    @staticmethod
    def _append_unique_assumption(request: StructuredQueryRequest, text: str | None) -> None:
        if isinstance(text, str) and text.strip():
            request.assumptions.append(text.strip())

    @staticmethod
    def _slot_confidence_score(
        slot_confidence: dict[str, dict[str, Any]] | None,
        slot_name: str,
        *,
        default: float = 0.99,
    ) -> float:
        if not isinstance(slot_confidence, dict):
            return float(default)
        payload = slot_confidence.get(slot_name)
        if not isinstance(payload, dict):
            return float(default)
        score = payload.get("score", default)
        try:
            return float(score)
        except (TypeError, ValueError):
            return float(default)


def _merge_string_values(current_values: list[str], extra_values: list[str]) -> list[str]:
    return list(
        dict.fromkeys(
            value
            for value in [*current_values, *extra_values]
            if isinstance(value, str) and value
        )
    )
