"""Grounding validation for LLM understanding candidates."""

from __future__ import annotations

from typing import Any

from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.normalizer import UnderstandingNormalizerMixin
from app.domain.understanding.semantic_signal_resolver import (
    UnderstandingSemanticSignalResolver,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingCandidateGroundingService(UnderstandingNormalizerMixin):
    """Build explainable grounding issues for LLM candidate slots."""

    def __init__(
        self,
        *,
        clarification_policy: UnderstandingClarificationPolicy | None = None,
        evidence_resolver: UnderstandingEvidenceResolver | None = None,
        semantic_signal_resolver: UnderstandingSemanticSignalResolver | None = None,
    ) -> None:
        self.clarification_policy = clarification_policy or UnderstandingClarificationPolicy()
        self.evidence_resolver = evidence_resolver or UnderstandingEvidenceResolver()
        self.semantic_signal_resolver = (
            semantic_signal_resolver
            or UnderstandingSemanticSignalResolver(evidence_resolver=self.evidence_resolver)
        )

    def build_issues(
        self,
        llm_candidate: dict[str, Any],
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not llm_candidate:
            return []

        issues: list[dict[str, Any]] = []
        available_metrics = {metric.name for metric in semantic.metrics}
        available_dimensions = {dimension.name for dimension in semantic.dimensions}
        metric_alias_map = self._build_semantic_alias_map(semantic.metrics)
        dimension_alias_map = self._build_semantic_alias_map(semantic.dimensions)
        allowed_tables = set(self._business_object_options(semantic, snapshot))

        raw_metrics = [item for item in llm_candidate.get("metrics", []) if isinstance(item, str)]
        normalized_metrics = self._filter_name_list(
            raw_metrics, available_metrics, metric_alias_map
        )
        rejected_metrics = [
            item
            for item in raw_metrics
            if self._resolve_semantic_name(item, available_metrics, metric_alias_map) is None
        ]
        if rejected_metrics:
            issues.append(
                {
                    "slot": "metrics",
                    "issue_code": "metric_not_grounded",
                    "raw_values": rejected_metrics,
                    "normalized_values": normalized_metrics,
                }
            )

        raw_dimensions = [
            item for item in llm_candidate.get("dimensions", []) if isinstance(item, str)
        ]
        normalized_dimensions = self._filter_name_list(
            raw_dimensions, available_dimensions, dimension_alias_map
        )
        rejected_dimensions = [
            item
            for item in raw_dimensions
            if self._resolve_semantic_name(item, available_dimensions, dimension_alias_map) is None
        ]
        if rejected_dimensions:
            issues.append(
                {
                    "slot": "dimensions",
                    "issue_code": "dimension_not_grounded",
                    "raw_values": rejected_dimensions,
                    "normalized_values": normalized_dimensions,
                }
            )

        raw_business_object = llm_candidate.get("business_object")
        if (
            isinstance(raw_business_object, str)
            and raw_business_object
            and raw_business_object not in allowed_tables
        ):
            issues.append(
                {
                    "slot": "business_object",
                    "issue_code": "business_object_not_allowed",
                    "raw_value": raw_business_object,
                }
            )

        raw_time_range = llm_candidate.get("time_range")
        if raw_time_range is not None and self._normalize_time_range(raw_time_range) is None:
            issues.append(
                {
                    "slot": "time_range",
                    "issue_code": "time_range_invalid",
                    "raw_value": raw_time_range,
                }
            )

        raw_filters = llm_candidate.get("filters")
        normalized_filters = self._normalize_filters(
            raw_filters, available_dimensions, dimension_alias_map
        )
        raw_filter_count = len(raw_filters) if isinstance(raw_filters, list) else 0
        if raw_filter_count and len(normalized_filters) != raw_filter_count:
            issues.append(
                {
                    "slot": "filters",
                    "issue_code": "filter_not_grounded",
                    "raw_count": raw_filter_count,
                    "normalized_count": len(normalized_filters),
                }
            )

        raw_metric_filters = llm_candidate.get("metric_filters")
        normalized_metric_filters = self._normalize_metric_filters(
            raw_metric_filters, available_metrics, metric_alias_map
        )
        raw_metric_filter_count = (
            len(raw_metric_filters) if isinstance(raw_metric_filters, list) else 0
        )
        if raw_metric_filter_count and len(normalized_metric_filters) != raw_metric_filter_count:
            issues.append(
                {
                    "slot": "metric_filters",
                    "issue_code": "metric_filter_not_grounded",
                    "raw_count": raw_metric_filter_count,
                    "normalized_count": len(normalized_metric_filters),
                }
            )

        raw_partition_dimensions = llm_candidate.get("partition_dimensions")
        normalized_partition_dimensions = self._filter_name_list(
            raw_partition_dimensions,
            available_dimensions,
            dimension_alias_map,
        )
        raw_partition_dimension_count = (
            len(raw_partition_dimensions) if isinstance(raw_partition_dimensions, list) else 0
        )
        if (
            raw_partition_dimension_count
            and len(normalized_partition_dimensions) != raw_partition_dimension_count
        ):
            issues.append(
                {
                    "slot": "partition_dimensions",
                    "issue_code": "partition_dimension_not_grounded",
                    "raw_count": raw_partition_dimension_count,
                    "normalized_count": len(normalized_partition_dimensions),
                }
            )

        raw_ranking_order = llm_candidate.get("ranking_order")
        if (
            raw_ranking_order is not None
            and self._normalize_ranking_order(raw_ranking_order) is None
        ):
            issues.append(
                {
                    "slot": "ranking_order",
                    "issue_code": "ranking_order_invalid",
                    "raw_value": raw_ranking_order,
                }
            )

        raw_ranking_window_function = llm_candidate.get("ranking_window_function")
        if (
            raw_ranking_window_function is not None
            and self._normalize_ranking_window_function(raw_ranking_window_function) is None
        ):
            issues.append(
                {
                    "slot": "ranking_window_function",
                    "issue_code": "ranking_window_function_invalid",
                    "raw_value": raw_ranking_window_function,
                }
            )

        return issues
