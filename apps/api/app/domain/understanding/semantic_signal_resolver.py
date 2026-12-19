from __future__ import annotations

import re
from typing import Any, Literal, cast

from app.domain.semantic.evidence_service import SemanticEvidenceService
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.intent_detection_policy import UnderstandingIntentDetectionPolicy
from app.models.enums import IntentType
from app.models.query_contracts import (
    FilterCondition,
    MetricFilterCondition,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.time_parser import detect_comparison_basis, parse_time_range

FilterOperator = Literal["=", "!=", ">", "<", ">=", "<=", "LIKE", "IN"]


class UnderstandingSemanticSignalResolver:
    """Build heuristic semantic signals from user text and semantic config."""

    multi_metric_connector_keywords = [
        "和",
        "与",
        "及",
        "以及",
        "同时",
        "分别",
        "一起",
        "对比",
        "对照",
        "但",
        "却",
        "并",
        "并且",
    ]
    ranking_desc_keywords = ["最高", "最大", "最多", "top", "Top", "TOP", "前", "排名靠前", "第一"]
    ranking_asc_keywords = ["最低", "最小", "最少", "倒数", "后", "靠后"]
    partition_group_keywords = ["每个", "每家", "各", "各个", "分别按", "按各"]
    ranking_rank_keywords = ["含并列", "并列", "并列第一", "并列第"]
    ranking_dense_rank_keywords = ["密集排名", "不跳名次", "连续名次"]

    def __init__(
        self,
        *,
        semantic_evidence_service: SemanticEvidenceService | None = None,
        evidence_resolver: UnderstandingEvidenceResolver | None = None,
        intent_detection_policy: UnderstandingIntentDetectionPolicy | None = None,
    ) -> None:
        self.semantic_evidence_service = semantic_evidence_service or SemanticEvidenceService()
        self.evidence_resolver = evidence_resolver or UnderstandingEvidenceResolver()
        self.intent_detection_policy = (
            intent_detection_policy
            or UnderstandingIntentDetectionPolicy(self.evidence_resolver)
        )

    def build_metric_signal_bundle(
        self,
        question: str,
        semantic: SemanticConfig,
    ) -> dict[str, Any]:
        metric_match_trace = self.semantic_match_trace(
            question,
            semantic.metrics,
            source_type="metric",
            business_term_map=self.build_business_term_trace_map(
                semantic,
                target_type="metric",
                allowed_names={metric.name for metric in semantic.metrics},
            ),
        )
        match_metrics, metric_spans = self.resolve_semantic_candidates_from_trace(
            metric_match_trace,
            include_sources={"name", "display_name"},
        )
        metric_synonym_hints, metric_synonym_spans = (
            self.resolve_semantic_candidates_from_trace(
                metric_match_trace,
                include_sources={"synonym"},
            )
        )
        metric_business_term_hints, _ = self.resolve_semantic_candidates_from_trace(
            metric_match_trace,
            include_sources={"business_term"},
        )
        candidate_source = "direct"
        selected_metrics = list(match_metrics)
        selected_metric_spans = list(metric_spans)
        if not selected_metrics and metric_synonym_hints:
            candidate_source = "synonym_hint_only"
        if selected_metrics and metric_synonym_hints:
            for hint, hint_span in zip(metric_synonym_hints, metric_synonym_spans, strict=False):
                if any(
                    direct_start <= hint_span[0] and hint_span[1] <= direct_end
                    for direct_start, direct_end in selected_metric_spans
                ):
                    continue
                if hint not in selected_metrics:
                    selected_metrics.append(hint)
                    selected_metric_spans.append(hint_span)
                    candidate_source = "direct+synonym"
        metric_filters = self.extract_metric_filters(
            question, semantic, matched_metrics=selected_metrics
        )
        for item in self.extract_period_change_metric_filters(
            question, semantic, selected_metrics
        ):
            signature = (item.metric_name, item.operator, str(item.value))
            if signature not in {
                (existing.metric_name, existing.operator, str(existing.value))
                for existing in metric_filters
            }:
                metric_filters.append(item)
        merged_metrics = self.merge_metric_names(
            selected_metrics, [item.metric_name for item in metric_filters]
        )
        return {
            "match_metrics": selected_metrics,
            "metrics": merged_metrics,
            "metric_spans": selected_metric_spans,
            "metric_match_trace": metric_match_trace,
            "metric_candidate_source": candidate_source,
            "metric_synonym_hints": metric_synonym_hints,
            "metric_business_term_hints": metric_business_term_hints,
            "metric_filters": metric_filters,
        }

    def semantic_candidate_spans_from_trace(
        self,
        match_trace: list[dict[str, Any]],
        names: list[str],
        *,
        include_sources: set[str],
        excluded_spans: list[tuple[int, int]] | None = None,
    ) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        seen_names: set[str] = set()
        blocked_spans = list(excluded_spans or [])
        allowed_names = set(names)
        for item in match_trace:
            canonical_name = item.get("canonical_name")
            start_index = item.get("start_index")
            end_index = item.get("end_index")
            match_source = str(item.get("match_source") or "").strip()
            if canonical_name not in allowed_names or canonical_name in seen_names:
                continue
            if match_source not in include_sources:
                continue
            if not isinstance(start_index, int) or not isinstance(end_index, int):
                continue
            term_span = (start_index, end_index)
            if any(
                term_span[0] < blocked_end and blocked_start < term_span[1]
                for blocked_start, blocked_end in blocked_spans
            ):
                continue
            spans.append(term_span)
            seen_names.add(canonical_name)
        return spans

    def build_dimension_signal_bundle(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        excluded_spans: list[tuple[int, int]] | None = None,
    ) -> dict[str, Any]:
        dimension_match_trace = self.semantic_match_trace(
            question,
            semantic.dimensions,
            source_type="dimension",
            business_term_map=self.build_business_term_trace_map(
                semantic,
                target_type="dimension",
                allowed_names={dimension.name for dimension in semantic.dimensions},
            ),
        )
        dimensions, _dimension_spans = self.resolve_semantic_candidates_from_trace(
            dimension_match_trace,
            excluded_spans=excluded_spans,
            include_sources={"name", "display_name"},
        )
        dimension_spans = self.semantic_candidate_spans_from_trace(
            dimension_match_trace,
            dimensions,
            include_sources={"name", "display_name"},
            excluded_spans=excluded_spans,
        )
        dimension_synonym_hints, _dimension_synonym_spans = (
            self.resolve_semantic_candidates_from_trace(
                dimension_match_trace,
                excluded_spans=excluded_spans,
                include_sources={"synonym"},
            )
        )
        dimension_synonym_spans = self.semantic_candidate_spans_from_trace(
            dimension_match_trace,
            dimension_synonym_hints,
            include_sources={"synonym"},
            excluded_spans=excluded_spans,
        )
        dimension_business_term_hints, _ = self.resolve_semantic_candidates_from_trace(
            dimension_match_trace,
            include_sources={"business_term"},
        )
        candidate_source = "direct"
        selected_dimensions = list(dimensions)
        selected_dimension_spans = list(dimension_spans)
        if not selected_dimensions and dimension_synonym_hints:
            candidate_source = "synonym_hint_only"
        if selected_dimensions and dimension_synonym_hints:
            for hint, hint_span in zip(
                dimension_synonym_hints,
                dimension_synonym_spans,
                strict=False,
            ):
                if any(
                    direct_start <= hint_span[0] and hint_span[1] <= direct_end
                    for direct_start, direct_end in selected_dimension_spans
                ):
                    continue
                if hint not in selected_dimensions:
                    selected_dimensions.append(hint)
                    selected_dimension_spans.append(hint_span)
                    candidate_source = "direct+synonym"
        return {
            "dimensions": selected_dimensions,
            "dimension_spans": selected_dimension_spans,
            "dimension_match_trace": dimension_match_trace,
            "dimension_candidate_source": candidate_source,
            "dimension_synonym_hints": dimension_synonym_hints,
            "dimension_business_term_hints": dimension_business_term_hints,
        }

    def collect_heuristic_signals(
        self,
        question: str,
        semantic: SemanticConfig,
    ) -> dict[str, Any]:
        metric_bundle = self.build_metric_signal_bundle(question, semantic)
        dimension_bundle = self.build_dimension_signal_bundle(
            question,
            semantic,
            excluded_spans=metric_bundle["metric_spans"],
        )
        result_limit = self.extract_result_limit(question)
        intent_bundle = self.build_intent_signal_bundle(
            question,
            metric_bundle["metrics"],
            dimension_bundle["dimensions"],
        )
        resolved_intent = intent_bundle["intent"]
        ranking_order = self.extract_ranking_order(question, intent=resolved_intent)
        ranking_window_function = self.extract_ranking_window_function(
            question, intent=resolved_intent
        )
        partition_dimensions = self.extract_partition_dimensions(
            question,
            dimension_bundle["dimensions"],
            intent=resolved_intent,
        )
        filters = self.extract_dimension_value_filters(question, semantic)
        time_range = parse_time_range(question, time_rules=semantic.time_rules)
        comparison_basis = detect_comparison_basis(question)
        if comparison_basis is None and any(
            str(item.value or "").strip().lower() == "previous_period"
            for item in metric_bundle["metric_filters"]
        ):
            comparison_basis = "period_over_period"
        if (
            resolved_intent == IntentType.REASON
            and comparison_basis == "period_over_period"
            and not self.question_has_explicit_comparison_basis_evidence(question)
        ):
            comparison_basis = None
        return {
            "metrics": metric_bundle["metrics"],
            "metric_candidate_source": metric_bundle["metric_candidate_source"],
            "metric_spans": metric_bundle["metric_spans"],
            "metric_match_trace": metric_bundle["metric_match_trace"],
            "metric_synonym_hints": metric_bundle["metric_synonym_hints"],
            "metric_business_term_hints": metric_bundle["metric_business_term_hints"],
            "dimensions": dimension_bundle["dimensions"],
            "dimension_candidate_source": dimension_bundle["dimension_candidate_source"],
            "dimension_match_trace": dimension_bundle["dimension_match_trace"],
            "dimension_synonym_hints": dimension_bundle["dimension_synonym_hints"],
            "dimension_business_term_hints": dimension_bundle["dimension_business_term_hints"],
            "metric_filters": metric_bundle["metric_filters"],
            "result_limit": result_limit,
            "detected_intent": intent_bundle["detected_intent"],
            "intent": resolved_intent,
            "intent_candidate_details": intent_bundle["intent_candidate_details"],
            "ranking_order": ranking_order,
            "ranking_window_function": ranking_window_function,
            "partition_dimensions": partition_dimensions,
            "filters": filters,
            "time_range": time_range,
            "comparison_basis": comparison_basis,
        }

    def build_business_term_trace_map(
        self,
        semantic: SemanticConfig,
        *,
        target_type: str,
        allowed_names: set[str],
    ) -> dict[str, list[str]]:
        return self.semantic_evidence_service.build_business_term_trace_map(
            semantic,
            target_type=target_type,
            allowed_names=allowed_names,
        )

    def semantic_match_trace(
        self,
        question: str,
        items: list[Any],
        *,
        source_type: str,
        business_term_map: dict[str, list[str]] | None = None,
    ) -> list[dict[str, Any]]:
        return self.semantic_evidence_service.build_match_trace(
            question,
            items,
            source_type=source_type,
            business_term_map=business_term_map,
        )

    def resolve_semantic_candidates_from_trace(
        self,
        match_trace: list[dict[str, Any]],
        *,
        excluded_spans: list[tuple[int, int]] | None = None,
        include_sources: set[str] | None = None,
    ) -> tuple[list[str], list[tuple[int, int]]]:
        return self.semantic_evidence_service.resolve_candidates_from_trace(
            match_trace,
            excluded_spans=excluded_spans,
            include_sources=include_sources,
        )

    def extract_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        metric_aliases = self._build_metric_alias_terms(semantic)
        extracted: list[MetricFilterCondition] = []
        seen: set[tuple[str, str, str]] = set()
        for metric_name in self.merge_metric_names([], matched_metrics):
            for alias in metric_aliases.get(metric_name, [metric_name]):
                if not alias or alias not in question:
                    continue
                operator_pattern = "|".join(
                    sorted(
                        (
                            re.escape(term)
                            for aliases in self.evidence_resolver.metric_filter_operator_aliases.values()
                            for term in aliases
                        ),
                        key=len,
                        reverse=True,
                    )
                )
                direct_pattern = re.compile(
                    rf"{re.escape(alias)}(?:[^\d%％万千亿A-Za-z]{{0,6}}?)"
                    rf"(?P<operator>{operator_pattern})\s*"
                    rf"(?P<value>{self.evidence_resolver.metric_filter_value_pattern})"
                )
                suffix_pattern = re.compile(
                    rf"{re.escape(alias)}(?:[^\d%％万千亿A-Za-z]{{0,6}}?)"
                    rf"(?P<value>{self.evidence_resolver.metric_filter_value_pattern})\s*"
                    r"(?P<suffix>及以上|以上|以内|以下)"
                )
                for match in [
                    *direct_pattern.finditer(question),
                    *suffix_pattern.finditer(question),
                ]:
                    operator_token = match.groupdict().get("operator") or match.groupdict().get(
                        "suffix"
                    )
                    operator = self._normalize_metric_filter_operator(operator_token)
                    value = self._normalize_metric_filter_value(match.groupdict().get("value"))
                    if not operator or value is None:
                        continue
                    signature = (metric_name, operator, str(value))
                    if signature in seen:
                        continue
                    seen.add(signature)
                    extracted.append(
                        MetricFilterCondition(
                            metric_name=metric_name,
                            operator=operator,
                            value=value,
                        )
                    )
        for item in self.extract_average_metric_filters(
            question,
            semantic,
            matched_metrics=matched_metrics,
        ):
            signature = (item.metric_name, item.operator, str(item.value))
            if signature in seen:
                continue
            seen.add(signature)
            extracted.append(item)
        return extracted

    def extract_average_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        *,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        metric_aliases = self._build_metric_alias_terms(semantic)
        operator_pattern = "|".join(
            sorted(
                (
                    re.escape(term)
                    for aliases in self.evidence_resolver.metric_filter_operator_aliases.values()
                    for term in aliases
                    if term
                ),
                key=len,
                reverse=True,
            )
        )
        if not operator_pattern or not re.search(r"(?:平均|均值)", question):
            return []
        extracted: list[MetricFilterCondition] = []
        seen: set[tuple[str, str, str]] = set()
        for metric_name in self.merge_metric_names([], matched_metrics):
            for alias in metric_aliases.get(metric_name, [metric_name]):
                if not alias or alias not in question:
                    continue
                patterns = [
                    re.compile(
                        rf"{re.escape(alias)}.{{0,12}}?"
                        rf"(?P<operator>{operator_pattern}).{{0,12}}?(?:平均|均值)"
                    ),
                    re.compile(
                        rf"(?P<operator>{operator_pattern}).{{0,12}}?"
                        rf"(?:平均|均值).{{0,8}}?{re.escape(alias)}"
                    ),
                ]
                for pattern in patterns:
                    match = pattern.search(question)
                    if match is None:
                        continue
                    operator = self._normalize_metric_filter_operator(
                        match.groupdict().get("operator")
                    )
                    if operator not in {">", "<", ">=", "<="}:
                        continue
                    signature = (metric_name, operator, "average")
                    if signature in seen:
                        continue
                    seen.add(signature)
                    extracted.append(
                        MetricFilterCondition(
                            metric_name=metric_name,
                            operator=operator,
                            value="average",
                        )
                    )
        return extracted

    def extract_period_change_metric_filters(
        self,
        question: str,
        semantic: SemanticConfig,
        matched_metrics: list[str],
    ) -> list[MetricFilterCondition]:
        if not matched_metrics:
            return []
        decline_terms = ["下降", "下滑", "降低", "减少", "变少", "掉得厉害", "拉低"]
        growth_terms = ["增长", "上涨", "提升", "增加", "变多"]
        metric_aliases = self._build_metric_alias_terms(semantic)

        def nearest_operator(
            alias_start: int,
            alias_end: int,
        ) -> tuple[FilterOperator, int] | None:
            window_start = max(0, alias_start - 12)
            window_end = min(len(question), alias_end + 12)
            candidates: list[tuple[int, int, FilterOperator]] = []
            for operator, terms in (("<", decline_terms), (">", growth_terms)):
                for term in terms:
                    for match in re.finditer(re.escape(term), question):
                        if match.end() < window_start or match.start() > window_end:
                            continue
                        if match.end() <= alias_start:
                            distance = alias_start - match.end()
                            direction_bias = 1
                        elif match.start() >= alias_end:
                            distance = match.start() - alias_end
                            direction_bias = 0
                        else:
                            distance = 0
                            direction_bias = 0
                        candidates.append((distance, direction_bias, cast(FilterOperator, operator)))
            if not candidates:
                return None
            candidates.sort(key=lambda item: (item[0], item[1]))
            return candidates[0][2], candidates[0][0]

        metric_operators: dict[str, FilterOperator] = {}
        for metric_name in self.merge_metric_names([], matched_metrics):
            aliases = sorted(
                metric_aliases.get(metric_name, [metric_name]),
                key=len,
                reverse=True,
            )
            best_match: tuple[int, FilterOperator] | None = None
            for alias in aliases:
                if not alias:
                    continue
                for match in re.finditer(re.escape(alias), question):
                    operator_match = nearest_operator(match.start(), match.end())
                    if operator_match is None:
                        continue
                    operator, distance_to_term = operator_match
                    if best_match is None or distance_to_term < best_match[0]:
                        best_match = (distance_to_term, operator)
            if best_match is not None:
                metric_operators[metric_name] = best_match[1]

        if not metric_operators and len(matched_metrics) == 1:
            global_operator: FilterOperator | None = None
            if any(term in question for term in decline_terms):
                global_operator = "<"
            elif any(term in question for term in growth_terms):
                global_operator = ">"
            if global_operator is not None:
                metric_operators[matched_metrics[0]] = global_operator

        if not metric_operators:
            return []
        return [
            MetricFilterCondition(
                metric_name=metric_name,
                operator=operator,
                value="previous_period",
            )
            for metric_name, operator in metric_operators.items()
        ]

    def extract_result_limit(self, question: str) -> int | None:
        return self.evidence_resolver.extract_result_limit(question)

    def extract_dimension_value_filters(
        self,
        question: str,
        semantic: SemanticConfig,
    ) -> list[FilterCondition]:
        store_dimensions = [
            dimension
            for dimension in semantic.dimensions
            if self._dimension_accepts_store_like_values(dimension, semantic)
        ]
        if not store_dimensions:
            return []

        values = self._extract_store_like_value_candidates(question)
        extracted: list[FilterCondition] = []
        seen: set[tuple[str, str, str]] = set()
        for dimension in store_dimensions:
            aliases = set(self._dimension_alias_terms(dimension, semantic))
            for value in values:
                if self._is_generic_dimension_value_candidate(value, aliases):
                    continue
                signature = (dimension.name, "=", value)
                if signature in seen:
                    continue
                seen.add(signature)
                extracted.append(
                    FilterCondition(
                        dimension_name=dimension.name,
                        operator="=",
                        value=value,
                    )
                )
        return extracted

    def extract_ranking_order(self, question: str, *, intent: IntentType) -> str | None:
        if intent != IntentType.RANKING:
            return None
        lowered = question.casefold()
        if any(keyword.casefold() in lowered for keyword in self.ranking_asc_keywords):
            return "asc"
        if any(keyword.casefold() in lowered for keyword in self.ranking_desc_keywords):
            return "desc"
        return "desc"

    def extract_ranking_window_function(
        self,
        question: str,
        *,
        intent: IntentType,
    ) -> str | None:
        if intent != IntentType.RANKING:
            return None
        lowered = question.casefold()
        if any(keyword.casefold() in lowered for keyword in self.ranking_dense_rank_keywords):
            return "dense_rank"
        if any(keyword.casefold() in lowered for keyword in self.ranking_rank_keywords):
            return "rank"
        return None

    def question_implies_single_rank(self, question: str) -> bool:
        return any(
            keyword in question for keyword in ["最高", "最低", "最大", "最小", "第一", "冠军"]
        )

    def signals_partitioned_ranking(self, question: str) -> bool:
        return any(keyword in question for keyword in self.partition_group_keywords)

    def question_has_explicit_comparison_basis_evidence(self, question: str) -> bool:
        if any(keyword in question for keyword in ("同比", "去年同期", "环比", "上期", "上月")):
            return True
        if any(
            keyword in question
            for keyword in ("上上个月", "上上月", "前一个月", "前两个月", "对比", "相比")
        ):
            return True
        if "比" in question and "占比" not in question:
            return True
        if re.search(r"(之前|过去|前)\s*\d+\s*(天|日|周|月)", question):
            return True
        return bool(
            re.search(
                r"(?:20\d{2}\s*年)?\s*\d{1,2}\s*月.{0,8}?(?:和|与|及|跟|同|比|对比|相比).{0,8}?(?:20\d{2}\s*年)?\s*\d{1,2}\s*月",
                question,
            )
        )

    def extract_partition_dimensions(
        self,
        question: str,
        dimensions: list[str],
        *,
        intent: IntentType,
    ) -> list[str]:
        if intent != IntentType.RANKING:
            return []
        if len(dimensions) < 2:
            return []
        if not self.signals_partitioned_ranking(question):
            return []
        return list(dict.fromkeys(dimensions[:-1]))

    def merge_metric_names(self, base_metrics: list[str], extra_metrics: list[str]) -> list[str]:
        return list(
            dict.fromkeys(
                metric_name
                for metric_name in [*base_metrics, *extra_metrics]
                if isinstance(metric_name, str) and metric_name
            )
        )

    def build_intent_signal_bundle(
        self,
        question: str,
        metrics: list[str],
        dimensions: list[str] | None = None,
    ) -> dict[str, Any]:
        detected_intent, intent_candidate_details = (
            self.intent_detection_policy.detect_with_trace(question)
        )
        resolved_intent = self.resolve_intent(
            question,
            metrics,
            detected_intent,
            dimensions=dimensions,
        )
        if resolved_intent != detected_intent:
            intent_candidate_details.append(
                {
                    "intent": resolved_intent.value,
                    "reason_code": self._intent_resolution_reason_code(
                        question,
                        metrics,
                        detected_intent,
                        dimensions=dimensions,
                    ),
                    "resolution_from": detected_intent.value,
                    "selected": True,
                }
            )
        return {
            "detected_intent": detected_intent,
            "intent": resolved_intent,
            "intent_candidate_details": intent_candidate_details,
        }

    def resolve_intent(
        self,
        question: str,
        metrics: list[str],
        detected_intent: IntentType,
        *,
        dimensions: list[str] | None = None,
    ) -> IntentType:
        if self._signals_single_dimension_multi_metric_contrast(
            question,
            metrics,
            dimensions=dimensions,
        ) and detected_intent in {IntentType.UNKNOWN, IntentType.OVERVIEW}:
            return IntentType.COMPARISON
        if detected_intent != IntentType.UNKNOWN:
            return detected_intent
        if len(metrics) > 1 and any(
            keyword in question for keyword in self.multi_metric_connector_keywords
        ):
            return IntentType.COMPARISON
        return detected_intent

    def _signals_single_dimension_multi_metric_contrast(
        self,
        question: str,
        metrics: list[str],
        *,
        dimensions: list[str] | None,
    ) -> bool:
        if len(metrics) <= 1:
            return False
        if not any(keyword in question for keyword in ["对比", "相比", "对照"]):
            return False
        if detect_comparison_basis(question):
            return False
        return len(dimensions or []) <= 1

    def _intent_resolution_reason_code(
        self,
        question: str,
        metrics: list[str],
        detected_intent: IntentType,
        *,
        dimensions: list[str] | None,
    ) -> str:
        if (
            detected_intent == IntentType.OVERVIEW
            and self._signals_single_dimension_multi_metric_contrast(
                question,
                metrics,
                dimensions=dimensions,
            )
        ):
            return "multi_metric_contrast_without_baseline"
        return "intent_resolution"

    def _build_metric_alias_terms(self, semantic: SemanticConfig) -> dict[str, list[str]]:
        alias_terms: dict[str, list[str]] = {}
        for metric in semantic.metrics:
            terms = [metric.name, metric.display_name or "", *(metric.synonyms or [])]
            business_terms = [
                item.term
                for item in semantic.business_terms
                if item.target_type == "metric"
                and item.target_name == metric.name
                and item.term
            ]
            alias_terms[metric.name] = list(
                dict.fromkeys(
                    term.strip()
                    for term in [*terms, *business_terms]
                    if isinstance(term, str) and term.strip()
                )
            )
        return alias_terms

    def _dimension_alias_terms(self, dimension: Any, semantic: SemanticConfig) -> list[str]:
        terms = [dimension.name, getattr(dimension, "display_name", None) or ""]
        terms.extend(list(getattr(dimension, "synonyms", []) or []))
        business_terms = [
            item.term
            for item in semantic.business_terms
            if item.target_type == "dimension"
            and item.target_name == dimension.name
            and item.term
        ]
        return list(
            dict.fromkeys(
                term.strip()
                for term in [*terms, *business_terms]
                if isinstance(term, str) and term.strip()
            )
        )

    def _dimension_accepts_store_like_values(
        self,
        dimension: Any,
        semantic: SemanticConfig,
    ) -> bool:
        aliases = set(self._dimension_alias_terms(dimension, semantic))
        store_markers = {"门店", "店铺", "店名", "门店名称", "网点", "终端网点"}
        return bool(aliases & store_markers)

    @staticmethod
    def _extract_store_like_value_candidates(question: str) -> list[str]:
        scan_text = re.sub(r"20\d{2}-\d{1,2}-\d{1,2}", " ", question)
        candidates: list[str] = []
        for match in re.finditer(r"[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{0,15}店", scan_text):
            value = match.group(0).strip()
            if value and value not in candidates:
                candidates.append(value)
        return candidates

    @staticmethod
    def _is_generic_dimension_value_candidate(value: str, aliases: set[str]) -> bool:
        normalized = value.strip()
        if not normalized:
            return True
        if normalized in aliases or "门店" in normalized or "店铺" in normalized:
            return True
        generic_prefixes = ("各", "每", "哪个", "哪些", "所有", "全部", "不同")
        return normalized.startswith(generic_prefixes)

    def _normalize_metric_filter_operator(self, raw_operator: Any) -> FilterOperator | None:
        if not isinstance(raw_operator, str):
            return None
        stripped_operator = raw_operator.strip()
        if not stripped_operator:
            return None
        for canonical_operator, aliases in (
            self.evidence_resolver.metric_filter_operator_aliases.items()
        ):
            if stripped_operator in aliases:
                return cast(FilterOperator, canonical_operator)
        return None

    def _normalize_metric_filter_value(self, raw_value: Any) -> Any:
        if isinstance(raw_value, bool) or raw_value is None:
            return None
        if isinstance(raw_value, (int, float)):
            return raw_value
        if not isinstance(raw_value, str):
            return raw_value
        stripped_value = raw_value.strip().replace(",", "")
        if not stripped_value:
            return None
        multiplier = 1.0
        if stripped_value.endswith(("%", "％")):
            stripped_value = stripped_value[:-1]
            multiplier = 0.01
        elif stripped_value.endswith("万"):
            stripped_value = stripped_value[:-1]
            multiplier = 10000.0
        elif stripped_value.endswith("千"):
            stripped_value = stripped_value[:-1]
            multiplier = 1000.0
        elif stripped_value.endswith("亿"):
            stripped_value = stripped_value[:-1]
            multiplier = 100000000.0
        try:
            numeric_value = float(stripped_value) * multiplier
        except ValueError:
            return raw_value.strip()
        if numeric_value.is_integer():
            return int(numeric_value)
        return round(numeric_value, 6)
