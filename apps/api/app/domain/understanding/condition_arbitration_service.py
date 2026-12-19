from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.understanding.arbitration_specs import build_condition_slot_arbitration_specs
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.models.query_contracts import (
    StructuredQueryRequest,
)


class UnderstandingConditionArbitrationService:
    """Apply condition-list slot arbitration for filters and metric filters."""

    def __init__(
        self,
        *,
        evidence_resolver: UnderstandingEvidenceResolver | None = None,
    ) -> None:
        self.evidence_resolver = evidence_resolver or UnderstandingEvidenceResolver()

    def apply(
        self,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        rejection_events: list[dict[str, Any]] | None = None,
    ) -> None:
        for spec in build_condition_slot_arbitration_specs():
            cond_attr = spec.attr_name
            if (
                cond_attr == "metric_filters"
                and not getattr(merged, "metric_filters")
                and getattr(llm_request, "metric_filters")
                and not self.evidence_resolver.question_has_metric_filter_evidence(
                    merged.source_question or "",
                    getattr(llm_request, "metric_filters"),
                )
            ):
                message = "LLM 给出的指标过滤缺少用户阈值证据，已忽略。"
                self.append_rejection_event(
                    rejection_events,
                    slot="metric_filters",
                    reason="missing_metric_filter_evidence",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue

            merged_items, added = self.merge_condition_items(
                getattr(merged, cond_attr),
                getattr(llm_request, cond_attr),
                signature_builder=spec.signature_builder,
                slot_confidence=self._slot_confidence_score(slot_confidence, spec.slot_name),
            )
            setattr(merged, cond_attr, merged_items)
            if not added:
                continue
            if spec.merge_metrics_from_metric_filters:
                merged.metrics = self.merge_metric_names(
                    merged.metrics,
                    [item.metric_name for item in llm_request.metric_filters],
                )
            self.append_unique_assumption(merged, spec.assumption_text)

    @staticmethod
    def merge_condition_items(
        current_items: list[Any],
        llm_items: list[Any],
        *,
        signature_builder: Callable[[Any], tuple[Any, str, str]],
        slot_confidence: float | None = None,
    ) -> tuple[list[Any], bool]:
        confidence_score = 0.99 if slot_confidence is None else float(slot_confidence)
        if current_items and confidence_score < 0.65:
            return [item.model_copy(deep=True) for item in current_items], False
        if not current_items and llm_items and confidence_score >= 0.3:
            return [item.model_copy(deep=True) for item in llm_items], True

        merged_items = [item.model_copy(deep=True) for item in current_items]
        existing_signatures = {signature_builder(item) for item in merged_items}
        added = False
        for item in llm_items:
            signature = signature_builder(item)
            if signature in existing_signatures:
                continue
            merged_items.append(item.model_copy(deep=True))
            existing_signatures.add(signature)
            added = True
        return merged_items, added

    @staticmethod
    def merge_metric_names(base_metrics: list[str], extra_metrics: list[str]) -> list[str]:
        return list(
            dict.fromkeys(
                metric_name
                for metric_name in [*base_metrics, *extra_metrics]
                if isinstance(metric_name, str) and metric_name
            )
        )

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
