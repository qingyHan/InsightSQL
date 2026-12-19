from __future__ import annotations

from typing import Any

from app.domain.understanding.arbitration_specs import (
    build_semantic_slot_arbitration_specs,
)
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingSemanticArbitrationService:
    """Apply semantic list-slot arbitration for metrics and dimensions."""

    def apply(
        self,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        question_text: str,
        semantic: SemanticConfig,
        overrides: dict[str, str],
        candidate_confidence: float,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        rejection_events: list[dict[str, Any]] | None = None,
    ) -> None:
        for spec in build_semantic_slot_arbitration_specs(semantic):
            if overrides.get(spec.override_key):
                continue

            llm_values = list(getattr(llm_request, spec.attr_name))
            if not llm_values:
                continue

            current_values = list(getattr(merged, spec.attr_name))
            if spec.attr_name == "dimensions" and self.should_reject_llm_inferred_dimensions(
                question_text,
                merged,
                llm_values,
                overrides=overrides,
            ):
                message = "模糊原因问题未显式指定分析维度，已忽略 LLM 自动补充的维度。"
                self.append_rejection_event(
                    rejection_events,
                    slot="dimensions",
                    reason="ambiguous_reason_without_dimension",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue

            next_values, resolution = self.arbitrate_name_list(
                current_values=current_values,
                llm_values=llm_values,
                question_text=question_text,
                semantic_items=spec.semantic_items,
                candidate_confidence=candidate_confidence,
                slot_confidence=self._slot_confidence_score(slot_confidence, spec.slot_name),
            )
            if next_values == current_values:
                continue

            setattr(merged, spec.attr_name, next_values)
            if resolution == "merge_extra":
                self.append_unique_assumption(merged, spec.merge_extra_assumption)
            else:
                self.append_unique_assumption(
                    merged,
                    spec.replace_assumption_if_empty
                    if not current_values
                    else spec.replace_assumption_if_present,
                )

    def should_reject_llm_inferred_dimensions(
        self,
        question_text: str | None,
        base_request: StructuredQueryRequest,
        llm_dimensions: list[str],
        *,
        overrides: dict[str, str],
    ) -> bool:
        if overrides.get("dimension"):
            return False
        if not llm_dimensions:
            return False
        return self.question_is_ambiguous_reason_without_dimension(question_text, base_request)

    @staticmethod
    def question_is_ambiguous_reason_without_dimension(
        question_text: str | None,
        request: StructuredQueryRequest,
    ) -> bool:
        normalized_question = (question_text or request.source_question or "").strip()
        if not normalized_question or request.dimensions:
            return False
        reason_terms = ("为什么", "原因", "怎么回事", "出在哪", "导致", "拉低", "拖累")
        change_terms = ("下降", "下滑", "降低", "减少", "增长", "上涨", "提升", "增加", "变化")
        return any(term in normalized_question for term in reason_terms) and any(
            term in normalized_question for term in change_terms
        )

    def arbitrate_name_list(
        self,
        *,
        current_values: list[str],
        llm_values: list[str],
        question_text: str,
        semantic_items: list[Any],
        candidate_confidence: float,
        slot_confidence: float | None = None,
    ) -> tuple[list[str], str | None]:
        if not llm_values:
            return list(current_values), None
        if not current_values:
            return list(dict.fromkeys(llm_values)), "replace_empty"

        confidence_score = 0.99 if slot_confidence is None else float(slot_confidence)
        if confidence_score < 0.65:
            return list(current_values), None
        if confidence_score >= 0.7 and set(llm_values) != set(current_values):
            return list(dict.fromkeys(llm_values)), "replace_llm_preferred"
        if set(llm_values) != set(current_values) and confidence_score >= 0.65:
            llm_extra = [item for item in llm_values if item not in current_values]
            if llm_extra:
                return list(dict.fromkeys([*current_values, *llm_extra])), "merge_extra"
        return list(current_values), None

    @staticmethod
    def append_unique_assumption(request: StructuredQueryRequest, text: str | None) -> None:
        if isinstance(text, str) and text.strip():
            request.assumptions.append(text.strip())

    @staticmethod
    def append_rejection_event(
        rejection_events: list[dict[str, Any]] | None,
        *,
        slot: str,
        reason: str,
        message: str,
    ) -> None:
        if isinstance(rejection_events, list):
            rejection_events.append({"slot": slot, "reason": reason, "message": message})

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
