"""Validation and materialization for understanding LLM candidates."""

from __future__ import annotations

from typing import Any

from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.normalizer import UnderstandingNormalizerMixin
from app.domain.understanding.semantic_arbitration_service import (
    UnderstandingSemanticArbitrationService,
)
from app.domain.understanding.semantic_signal_resolver import (
    UnderstandingSemanticSignalResolver,
)
from app.domain.understanding.time_resolver import UnderstandingTimeResolver
from app.models.enums import IntentType
from app.models.query_contracts import (
    FilterCondition,
    MetricFilterCondition,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingLLMCandidateMaterializer(UnderstandingNormalizerMixin):
    """Normalize raw LLM candidate payloads and materialize request slots."""

    def __init__(
        self,
        *,
        evidence_resolver: UnderstandingEvidenceResolver,
        semantic_signal_resolver: UnderstandingSemanticSignalResolver,
        semantic_arbitration_service: UnderstandingSemanticArbitrationService,
        time_resolver: UnderstandingTimeResolver,
        clarification_policy: UnderstandingClarificationPolicy,
    ) -> None:
        self.evidence_resolver = evidence_resolver
        self.semantic_signal_resolver = semantic_signal_resolver
        self.semantic_arbitration_service = semantic_arbitration_service
        self.time_resolver = time_resolver
        self.clarification_policy = clarification_policy

    def validate(
        self,
        candidate: dict[str, Any],
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        available_metrics = {metric.name for metric in semantic.metrics}
        available_dimensions = {dimension.name for dimension in semantic.dimensions}
        metric_alias_map = self._build_semantic_alias_map(semantic.metrics)
        dimension_alias_map = self._build_semantic_alias_map(semantic.dimensions)
        available_business_objects = set(self._business_object_options(semantic, snapshot))

        normalized_intent = self._normalize_intent(
            candidate.get("intent") or candidate.get("intent_type")
        )
        normalized_business_object = candidate.get("business_object")
        if not (
            isinstance(normalized_business_object, str)
            and normalized_business_object in available_business_objects
        ):
            normalized_business_object = None

        normalized_comparison_basis = candidate.get("comparison_basis")
        if normalized_comparison_basis not in {"year_over_year", "period_over_period"}:
            normalized_comparison_basis = None

        normalized_aggregation_mode = candidate.get("aggregation_mode")
        if normalized_aggregation_mode not in {
            "auto",
            "aggregate",
            "comparison",
            "share_of_total",
            "ranking",
            "trend",
        }:
            normalized_aggregation_mode = None

        normalized_evidence_expectation = candidate.get("evidence_expectation")
        if normalized_evidence_expectation not in {"basic", "standard", "strict"}:
            normalized_evidence_expectation = None

        normalized_assumptions = [
            assumption.strip()
            for assumption in candidate.get("assumptions", [])
            if isinstance(assumption, str) and assumption.strip()
        ]
        normalized_clarified_slots = [
            slot.strip()
            for slot in candidate.get("clarified_slots", [])
            if isinstance(slot, str) and slot.strip()
        ]

        normalized_confidence = candidate.get("confidence")
        if isinstance(normalized_confidence, (int, float)):
            normalized_confidence = max(0.1, min(float(normalized_confidence), 0.99))
        else:
            normalized_confidence = None

        return {
            "intent_type": normalized_intent.value if normalized_intent else None,
            "metrics": self._filter_name_list(
                candidate.get("metrics"), available_metrics, metric_alias_map
            ),
            "dimensions": self._filter_name_list(
                candidate.get("dimensions"), available_dimensions, dimension_alias_map
            ),
            "time_range": self._normalize_time_range(candidate.get("time_range")),
            "business_object": normalized_business_object,
            "result_limit": self._normalize_result_limit(candidate.get("result_limit")),
            "partition_dimensions": self._filter_name_list(
                candidate.get("partition_dimensions"),
                available_dimensions,
                dimension_alias_map,
            ),
            "ranking_order": self._normalize_ranking_order(candidate.get("ranking_order")),
            "ranking_window_function": self._normalize_ranking_window_function(
                candidate.get("ranking_window_function")
            ),
            "comparison_basis": normalized_comparison_basis,
            "drilldown_target": self._resolve_semantic_name(
                candidate.get("drilldown_target"),
                available_dimensions,
                dimension_alias_map,
            ),
            "aggregation_mode": normalized_aggregation_mode,
            "evidence_expectation": normalized_evidence_expectation,
            "filters": [
                item.model_dump(mode="json")
                for item in self._normalize_filters(
                    candidate.get("filters"), available_dimensions, dimension_alias_map
                )
            ],
            "metric_filters": [
                item.model_dump(mode="json")
                for item in self._normalize_metric_filters(
                    candidate.get("metric_filters"), available_metrics, metric_alias_map
                )
            ],
            "confidence": normalized_confidence,
            "assumptions": normalized_assumptions,
            "clarified_slots": normalized_clarified_slots,
        }

    def materialize(
        self,
        request: StructuredQueryRequest,
        candidate: dict[str, Any],
        *,
        overrides: dict[str, str],
    ) -> StructuredQueryRequest:
        materialized = request.model_copy(deep=True)

        candidate_intent = self._normalize_intent(candidate.get("intent_type"))
        if (
            candidate_intent
            and candidate_intent != IntentType.UNKNOWN
            and not overrides.get("intent_type")
        ):
            materialized.intent_type = candidate_intent

        candidate_metrics = list(candidate.get("metrics", []))
        if candidate_metrics and not overrides.get("metric"):
            materialized.metrics = list(candidate_metrics)

        candidate_dimensions = list(candidate.get("dimensions", []))
        if candidate_dimensions and not overrides.get("dimension"):
            if self.semantic_arbitration_service.should_reject_llm_inferred_dimensions(
                request.source_question,
                request,
                candidate_dimensions,
                overrides=overrides,
            ):
                self._append_unique_assumption(
                    materialized,
                    "模糊原因问题未显式指定分析维度，已忽略 LLM 自动补充的维度。",
                )
            else:
                materialized.dimensions = list(dict.fromkeys(candidate_dimensions))

        candidate_time_range = candidate.get("time_range")
        llm_time_range_rejected = False
        if candidate_time_range and not (
            overrides.get("time_range_start") and overrides.get("time_range_end")
        ):
            if self.time_resolver.llm_time_range_allowed(
                request,
                question_text=request.source_question,
                overrides=overrides,
            ):
                materialized.time_range = dict(candidate_time_range)
            else:
                llm_time_range_rejected = True
                self._append_unique_assumption(
                    materialized,
                    "LLM 给出的时间范围缺少用户问题或上下文证据，已忽略。",
                )

        candidate_business_object = candidate.get("business_object")
        if candidate_business_object and not overrides.get("business_object"):
            materialized.business_object = candidate_business_object

        candidate_result_limit = candidate.get("result_limit")
        if candidate_result_limit is not None and not overrides.get("result_limit"):
            materialized.result_limit = candidate_result_limit

        candidate_partition_dimensions = list(candidate.get("partition_dimensions", []))
        if candidate_partition_dimensions and not overrides.get("partition_dimensions"):
            materialized.partition_dimensions = list(candidate_partition_dimensions)

        candidate_ranking_order = candidate.get("ranking_order")
        if candidate_ranking_order and not overrides.get("ranking_order"):
            materialized.ranking_order = candidate_ranking_order

        candidate_ranking_window_function = candidate.get("ranking_window_function")
        if candidate_ranking_window_function and not overrides.get("ranking_window_function"):
            materialized.ranking_window_function = candidate_ranking_window_function

        candidate_comparison = candidate.get("comparison_basis")
        if candidate_comparison:
            materialized.comparison_basis = candidate_comparison

        candidate_drilldown_target = candidate.get("drilldown_target")
        if candidate_drilldown_target:
            materialized.drilldown_target = candidate_drilldown_target

        candidate_aggregation_mode = candidate.get("aggregation_mode")
        if candidate_aggregation_mode:
            materialized.aggregation_mode = candidate_aggregation_mode

        candidate_evidence_expectation = candidate.get("evidence_expectation")
        if candidate_evidence_expectation:
            materialized.evidence_expectation = candidate_evidence_expectation

        self._materialize_filters(materialized, candidate.get("filters", []))
        candidate_metric_filters = self._materialize_metric_filters(
            materialized,
            candidate.get("metric_filters", []),
        )
        if candidate_metric_filters:
            materialized.metrics = self.semantic_signal_resolver.merge_metric_names(
                materialized.metrics,
                [item.metric_name for item in candidate_metric_filters],
            )

        if isinstance(candidate.get("confidence"), (int, float)):
            materialized.confidence = float(candidate["confidence"])

        candidate_assumptions = candidate.get("assumptions")
        if isinstance(candidate_assumptions, list):
            for assumption in candidate_assumptions:
                if isinstance(assumption, str) and assumption.strip():
                    if llm_time_range_rejected and self.time_resolver.assumption_mentions_time_range(
                        assumption
                    ):
                        continue
                    materialized.assumptions.append(assumption.strip())

        candidate_clarified_slots = candidate.get("clarified_slots")
        if isinstance(candidate_clarified_slots, list):
            for slot in candidate_clarified_slots:
                if isinstance(slot, str) and slot not in materialized.clarified_slots:
                    materialized.clarified_slots.append(slot)

        materialized.assumptions = list(dict.fromkeys(materialized.assumptions))
        materialized.clarified_slots = list(dict.fromkeys(materialized.clarified_slots))
        return materialized

    def _materialize_filters(
        self,
        materialized: StructuredQueryRequest,
        filters_payload: Any,
    ) -> None:
        candidate_filters = [
            FilterCondition(**item) for item in filters_payload if isinstance(item, dict)
        ]
        existing_filter_signatures = {
            (item.dimension_name, str(item.operator or "="), str(item.value))
            for item in materialized.filters
        }
        for filter_item in candidate_filters:
            signature = (
                filter_item.dimension_name,
                str(filter_item.operator or "="),
                str(filter_item.value),
            )
            if signature in existing_filter_signatures:
                continue
            materialized.filters.append(filter_item)
            existing_filter_signatures.add(signature)

    def _materialize_metric_filters(
        self,
        materialized: StructuredQueryRequest,
        metric_filters_payload: Any,
    ) -> list[MetricFilterCondition]:
        candidate_metric_filters = [
            MetricFilterCondition(**item)
            for item in metric_filters_payload
            if isinstance(item, dict)
        ]
        existing_metric_filter_signatures = {
            (item.metric_name, str(item.operator or "="), str(item.value))
            for item in materialized.metric_filters
        }
        for metric_filter in candidate_metric_filters:
            signature = (
                metric_filter.metric_name,
                str(metric_filter.operator or "="),
                str(metric_filter.value),
            )
            if signature in existing_metric_filter_signatures:
                continue
            materialized.metric_filters.append(metric_filter)
            existing_metric_filter_signatures.add(signature)
        return candidate_metric_filters

    @staticmethod
    def _append_unique_assumption(request: StructuredQueryRequest, text: str | None) -> None:
        if isinstance(text, str) and text.strip():
            request.assumptions.append(text.strip())
