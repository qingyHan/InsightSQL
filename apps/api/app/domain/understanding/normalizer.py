from __future__ import annotations

import re
from typing import Any, Literal, cast

from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.semantic_signal_resolver import UnderstandingSemanticSignalResolver
from app.models.enums import IntentType
from app.models.query_contracts import (
    FilterCondition,
    MetricFilterCondition,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.time_parser import (
    normalize_time_range_payload,
    resolve_local_today,
)

FilterOperator = Literal["=", "!=", ">", "<", ">=", "<=", "LIKE", "IN"]


class UnderstandingNormalizerMixin:
    """Normalization, signal building, and utility methods for UnderstandingService.

    Extracted from UnderstandingService. Covers:
    - Aggregation mode / evidence derivation
    - Filter / time range / metric filter normalization
    - Result limit / ranking normalization
    - Semantic name resolution
    - Intent resolution / signal bundles
    - Heuristic signal collection
    - Business object selection
    """

    continuation_keywords: list[str]
    evidence_resolver: UnderstandingEvidenceResolver
    clarification_policy: UnderstandingClarificationPolicy
    metric_filter_operator_aliases: dict[str, set[str]]
    metric_filter_value_pattern: str
    multi_metric_connector_keywords: list[str]
    partition_group_keywords: list[str]
    ranking_asc_keywords: list[str]
    ranking_dense_rank_keywords: list[str]
    ranking_desc_keywords: list[str]
    ranking_rank_keywords: list[str]
    result_limit_patterns: list[re.Pattern[str]]
    semantic_signal_resolver: UnderstandingSemanticSignalResolver

    def _detect_intent_with_trace(self, question: str) -> tuple[IntentType, list[dict[str, Any]]]:
        raise NotImplementedError

    def _derive_aggregation_mode(
        self,
        question: str,
        intent: IntentType,
        comparison_basis: str | None,
    ) -> str:
        if any(keyword in question for keyword in ["贡献", "占比", "构成"]):
            return "share_of_total"
        if comparison_basis or intent == IntentType.COMPARISON:
            return "comparison"
        if intent == IntentType.RANKING:
            return "ranking"
        if intent == IntentType.TREND:
            return "trend"
        return "aggregate"

    def _derive_evidence_expectation(self, intent: IntentType) -> str:
        if intent in {IntentType.REASON, IntentType.ANOMALY}:
            return "strict"
        if intent in {IntentType.COMPARISON, IntentType.TREND}:
            return "standard"
        return "basic"

    def _derive_clarified_slots(self, overrides: dict[str, str]) -> list[str]:
        slot_aliases = {
            "metric": "metric",
            "dimension": "dimension",
            "business_object": "business_object",
            "time_range": "time_range",
            "time_range_start": "time_range",
            "time_range_end": "time_range",
            "result_limit": "result_limit",
            "partition_dimensions": "partition_dimensions",
            "ranking_order": "ranking_order",
            "ranking_window_function": "ranking_window_function",
        }
        slots: list[str] = []
        for key in overrides:
            normalized = slot_aliases.get(key)
            if normalized and normalized not in slots:
                slots.append(normalized)
        return slots

    def _filter_name_list(
        self,
        values: Any,
        allowed_names: set[str],
        alias_map: dict[str, str] | None = None,
    ) -> list[str]:
        if not isinstance(values, list):
            return []
        normalized: list[str] = []
        for value in values:
            resolved_value = self._resolve_semantic_name(value, allowed_names, alias_map or {})
            if resolved_value and resolved_value not in normalized:
                normalized.append(resolved_value)
        return normalized

    def _normalize_time_range(self, payload: Any) -> dict[str, str] | None:
        return normalize_time_range_payload(payload, today=resolve_local_today())

    _allowed_filter_operators: set[FilterOperator] = {"=", "!=", ">", "<", ">=", "<=", "LIKE", "IN"}

    def _normalize_filters(
        self,
        payload: Any,
        allowed_dimensions: set[str],
        alias_map: dict[str, str] | None = None,
    ) -> list[FilterCondition]:
        if not isinstance(payload, list):
            return []
        filters: list[FilterCondition] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            dimension_name = self._resolve_semantic_name(
                item.get("dimension_name"), allowed_dimensions, alias_map or {}
            )
            value = item.get("value")
            operator = (item.get("operator") or "=").upper()
            if not dimension_name:
                continue
            if operator not in self._allowed_filter_operators:
                continue
            normalized_operator = cast(FilterOperator, operator)
            if value is None:
                continue
            if operator == "IN" and not isinstance(value, list):
                continue
            filters.append(
                FilterCondition(
                    dimension_name=dimension_name,
                    operator=normalized_operator,
                    value=value,
                )
            )
        return filters

    def _normalize_metric_filters(
        self,
        payload: Any,
        allowed_metrics: set[str],
        alias_map: dict[str, str] | None = None,
    ) -> list[MetricFilterCondition]:
        if not isinstance(payload, list):
            return []
        metric_filters: list[MetricFilterCondition] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            metric_name = self._resolve_semantic_name(
                item.get("metric_name") or item.get("field"),
                allowed_metrics,
                alias_map or {},
            )
            operator = self._normalize_metric_filter_operator(item.get("operator"))
            value = self._normalize_metric_filter_value(item.get("value"))
            if not metric_name or not operator or value is None:
                continue
            metric_filters.append(
                MetricFilterCondition(
                    metric_name=metric_name,
                    operator=operator,
                    value=value,
                )
            )
        return metric_filters

    def _extract_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        return self.semantic_signal_resolver.extract_metric_filters(
            question,
            semantic,
            matched_metrics=matched_metrics,
        )

    def _extract_average_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        return self.semantic_signal_resolver.extract_average_metric_filters(
            question,
            semantic,
            matched_metrics=matched_metrics,
        )

    def _extract_period_change_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        return self.semantic_signal_resolver.extract_period_change_metric_filters(
            question,
            semantic,
            matched_metrics,
        )

    def _build_metric_alias_terms(self, semantic: SemanticConfig) -> dict[str, list[str]]:
        return self.semantic_signal_resolver._build_metric_alias_terms(semantic)

    def _normalize_metric_filter_operator(self, raw_operator: Any) -> FilterOperator | None:
        return self.semantic_signal_resolver._normalize_metric_filter_operator(raw_operator)

    def _normalize_metric_filter_value(self, raw_value: Any) -> Any:
        return self.semantic_signal_resolver._normalize_metric_filter_value(raw_value)

    def _normalize_result_limit(self, raw_value: Any) -> int | None:
        return self.evidence_resolver.normalize_result_limit(raw_value)

    def _parse_chinese_result_limit(self, raw_value: str) -> int | None:
        return self.evidence_resolver.parse_chinese_result_limit(raw_value)

    def _extract_result_limit(self, question: str) -> int | None:
        return self.semantic_signal_resolver.extract_result_limit(question)

    def _normalize_ranking_order(self, raw_value: Any) -> str | None:
        if not isinstance(raw_value, str):
            return None
        normalized = raw_value.strip().lower()
        if normalized in {"asc", "desc"}:
            return normalized
        return None

    def _normalize_ranking_window_function(self, raw_value: Any) -> str | None:
        if not isinstance(raw_value, str):
            return None
        normalized = raw_value.strip().lower()
        if normalized in {"row_number", "rank", "dense_rank"}:
            return normalized
        return None

    def _extract_ranking_order(self, question: str, *, intent: IntentType) -> str | None:
        return self.semantic_signal_resolver.extract_ranking_order(question, intent=intent)

    def _extract_ranking_window_function(self, question: str, *, intent: IntentType) -> str | None:
        return self.semantic_signal_resolver.extract_ranking_window_function(
            question,
            intent=intent,
        )

    def _question_implies_single_rank(self, question: str) -> bool:
        return self.semantic_signal_resolver.question_implies_single_rank(question)

    def _signals_partitioned_ranking(self, question: str) -> bool:
        return self.semantic_signal_resolver.signals_partitioned_ranking(question)

    def _extract_partition_dimensions(
        self,
        question: str,
        dimensions: list[str],
        *,
        intent: IntentType,
    ) -> list[str]:
        return self.semantic_signal_resolver.extract_partition_dimensions(
            question,
            dimensions,
            intent=intent,
        )

    def _merge_metric_names(self, base_metrics: list[str], extra_metrics: list[str]) -> list[str]:
        return self.semantic_signal_resolver.merge_metric_names(base_metrics, extra_metrics)

    def _build_semantic_alias_map(self, items: list[Any]) -> dict[str, str]:
        alias_map: dict[str, str] = {}
        for item in items:
            canonical_name = getattr(item, "name", None)
            if not isinstance(canonical_name, str) or not canonical_name:
                continue
            aliases = [
                canonical_name,
                getattr(item, "display_name", None),
                *(getattr(item, "synonyms", []) or []),
            ]
            for alias in aliases:
                normalized_alias = self._normalize_semantic_key(alias)
                if normalized_alias and normalized_alias not in alias_map:
                    alias_map[normalized_alias] = canonical_name
        return alias_map

    def _resolve_semantic_name(
        self,
        value: Any,
        allowed_names: set[str],
        alias_map: dict[str, str],
    ) -> str | None:
        if not isinstance(value, str):
            return None
        stripped_value = value.strip()
        if not stripped_value:
            return None
        if stripped_value in allowed_names:
            return stripped_value
        normalized_key = self._normalize_semantic_key(stripped_value)
        resolved = alias_map.get(normalized_key)
        if resolved in allowed_names:
            return resolved
        return None

    def _normalize_semantic_key(self, value: Any) -> str:
        if not isinstance(value, str):
            return ""
        return value.strip().casefold()

    def _normalize_intent(self, raw_intent: Any) -> IntentType | None:
        if not isinstance(raw_intent, str):
            return None
        for intent in IntentType:
            if raw_intent == intent.value:
                return intent
        return None

    def _llm_route_score(
        self,
        request: StructuredQueryRequest,
    ) -> int:
        score = 0
        if len(request.metrics) > 1:
            score += 1
        if len(request.dimensions) >= 2:
            score += 1
        if request.comparison_basis:
            score += 1
        if request.intent_type in {IntentType.REASON, IntentType.ANOMALY}:
            score += 1
        if request.metric_filters:
            score += 1
        if request.result_limit:
            score += 1
        if request.partition_dimensions:
            score += 1
        if request.ranking_window_function:
            score += 1
        return score

    def _resolve_intent(
        self,
        question: str,
        metrics: list[str],
        detected_intent: IntentType,
    ) -> IntentType:
        return self.semantic_signal_resolver.resolve_intent(
            question,
            metrics,
            detected_intent,
        )

    def _build_metric_signal_bundle(
        self,
        question: str,
        semantic: SemanticConfig,
    ) -> dict[str, Any]:
        return self.semantic_signal_resolver.build_metric_signal_bundle(question, semantic)

    def _semantic_candidate_spans_from_trace(
        self,
        match_trace: list[dict[str, Any]],
        names: list[str],
        *,
        include_sources: set[str],
        excluded_spans: list[tuple[int, int]] | None = None,
    ) -> list[tuple[int, int]]:
        return self.semantic_signal_resolver.semantic_candidate_spans_from_trace(
            match_trace,
            names,
            include_sources=include_sources,
            excluded_spans=excluded_spans,
        )

    def _build_dimension_signal_bundle(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        excluded_spans: list[tuple[int, int]] | None = None,
    ) -> dict[str, Any]:
        return self.semantic_signal_resolver.build_dimension_signal_bundle(
            question,
            semantic,
            excluded_spans=excluded_spans,
        )

    def _build_intent_signal_bundle(
        self,
        question: str,
        metrics: list[str],
    ) -> dict[str, Any]:
        return self.semantic_signal_resolver.build_intent_signal_bundle(question, metrics)

    def _collect_heuristic_signals(
        self,
        question: str,
        semantic: SemanticConfig,
    ) -> dict[str, Any]:
        return self.semantic_signal_resolver.collect_heuristic_signals(question, semantic)

    def _supports_multi_metric_request(
        self, question: str, request: StructuredQueryRequest
    ) -> bool:
        return self.clarification_policy.supports_multi_metric_request(question, request)

    def _choose_business_object(
        self,
        metrics: list[str],
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
    ) -> str | None:
        if metrics:
            metric_map = {metric.name: metric for metric in semantic.metrics}
            # 收集所有 metric 对应的来源表
            source_tables: list[str] = []
            for m_name in metrics:
                metric = metric_map.get(m_name)
                if metric and metric.source_table:
                    source_tables.append(metric.source_table)
            unique_tables = list(dict.fromkeys(source_tables))

            if len(unique_tables) == 1:
                return unique_tables[0]

            if len(unique_tables) > 1:
                # 多表场景：优先选 join_relations 中的 from_table（通常是主事实表）
                join_relations = semantic.join_relations
                from_tables: list[str] = []
                for rel in join_relations:
                    if isinstance(rel, dict):
                        lt = rel.get("from_table", "")
                    else:
                        lt = rel.from_table
                    if lt in unique_tables:
                        from_tables.append(lt)
                if from_tables:
                    return from_tables[0]
                # 无 join_relations 时选出现次数最多的表
                from collections import Counter

                table_counts = Counter(source_tables)
                return table_counts.most_common(1)[0][0]

            # 没有任何 metric 的 source_table
            if len(unique_tables) == 0 and metrics:
                metric = metric_map.get(metrics[0])
                if metric:
                    return metric.source_table
        if semantic.default_entity_table:
            return semantic.default_entity_table
        tables = snapshot.get("tables", [])
        if tables:
            return cast(str | None, tables[0].get("name"))
        return None

    def _business_object_options(
        self,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
    ) -> list[str]:
        return self.clarification_policy.business_object_options(semantic, snapshot)

    def _is_continuation(self, question: str) -> bool:
        return any(keyword in question for keyword in self.continuation_keywords)
