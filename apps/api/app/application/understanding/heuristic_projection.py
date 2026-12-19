"""Heuristic projection builders for the understanding application stage."""

from __future__ import annotations

import re
from typing import Any

from app.domain.semantic.evidence_service import SemanticEvidenceService
from app.domain.understanding.clarification_policy import UnderstandingClarificationPolicy
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.intent_detection_policy import UnderstandingIntentDetectionPolicy
from app.domain.understanding.normalizer import UnderstandingNormalizerMixin
from app.domain.understanding.semantic_signal_resolver import (
    UnderstandingSemanticSignalResolver,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    FilterCondition,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.time_parser import parse_time_range


class UnderstandingHeuristicProjector(UnderstandingNormalizerMixin):
    """Build deterministic context, projection, evidence, and fallback requests."""

    continuation_keywords = ["继续", "展开", "进一步", "再看", "追问", "下钻"]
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
    metric_filter_operator_aliases = UnderstandingEvidenceResolver.metric_filter_operator_aliases
    metric_filter_value_pattern = UnderstandingEvidenceResolver.metric_filter_value_pattern
    result_limit_patterns = UnderstandingEvidenceResolver.result_limit_patterns
    explicit_single_result_patterns = UnderstandingEvidenceResolver.explicit_single_result_patterns
    ranking_desc_keywords = ["最高", "最大", "最多", "top", "Top", "TOP", "前", "排名靠前", "第一"]
    ranking_asc_keywords = ["最低", "最小", "最少", "倒数", "后", "靠后"]
    partition_group_keywords = ["每个", "每家", "各", "各个", "分别按", "按各"]
    ranking_rank_keywords = ["含并列", "并列", "并列第一", "并列第"]
    ranking_dense_rank_keywords = ["密集排名", "不跳名次", "连续名次"]

    def __init__(
        self,
        *,
        semantic_evidence_service: SemanticEvidenceService,
        evidence_resolver: UnderstandingEvidenceResolver,
        semantic_signal_resolver: UnderstandingSemanticSignalResolver,
        intent_detection_policy: UnderstandingIntentDetectionPolicy,
        clarification_policy: UnderstandingClarificationPolicy,
    ) -> None:
        self.semantic_evidence_service = semantic_evidence_service
        self.evidence_resolver = evidence_resolver
        self.semantic_signal_resolver = semantic_signal_resolver
        self.intent_detection_policy = intent_detection_policy
        self.clarification_policy = clarification_policy

    def build_context_request(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        overrides: dict[str, str],
        parent_request: StructuredQueryRequest | None,
        follow_up_context: dict[str, Any],
    ) -> StructuredQueryRequest:
        seed_intent = IntentType.UNKNOWN
        if parent_request is not None and self._is_continuation(question):
            seed_intent = parent_request.intent_type

        drilldown_target = follow_up_context.get("target_dimension")
        if not isinstance(drilldown_target, str) or not drilldown_target:
            drilldown_target = None

        context_request = StructuredQueryRequest(
            source_question=question,
            intent_type=seed_intent,
            business_object=None,
            metrics=[],
            dimensions=[],
            time_range=None,
            filters=[],
            metric_filters=[],
            result_limit=None,
            partition_dimensions=[],
            ranking_order=None,
            ranking_window_function=None,
            comparison_basis=parent_request.comparison_basis
            if parent_request is not None
            else None,
            drilldown_target=drilldown_target,
            aggregation_mode=self._derive_aggregation_mode(
                question,
                seed_intent,
                parent_request.comparison_basis if parent_request is not None else None,
            ),
            evidence_expectation=self._derive_evidence_expectation(seed_intent),
            clarified_slots=self._derive_clarified_slots(overrides),
            assumptions=[],
            confidence=0.0,
        )
        assumptions: list[str] = []

        if parent_request is not None:
            if self._is_continuation(question) and parent_request.metrics:
                context_request.metrics = list(parent_request.metrics)
                assumptions.append("追问沿用上一次会话的核心指标")
            if self._is_continuation(question) and parent_request.dimensions:
                context_request.dimensions = list(parent_request.dimensions)
                assumptions.append("追问默认继承上一次会话的分析维度")
            if (
                follow_up_context.get("inherit_time_range", True)
                and parent_request.time_range
                and not (overrides.get("time_range_start") and overrides.get("time_range_end"))
            ):
                context_request.time_range = dict(parent_request.time_range)
                assumptions.append("追问沿用上一次会话的时间范围")
            if follow_up_context.get("focus_dimension") and follow_up_context.get("focus_value"):
                context_request.filters = [
                    FilterCondition(
                        dimension_name=follow_up_context["focus_dimension"],
                        operator="=",
                        value=follow_up_context["focus_value"],
                    )
                ]
                assumptions.append(
                    f"追问聚焦 {follow_up_context['focus_dimension']}={follow_up_context['focus_value']}"
                )
            if parent_request.business_object and not overrides.get("business_object"):
                context_request.business_object = parent_request.business_object
                assumptions.append("追问沿用上一次会话的数据主体")

        if overrides.get("metric"):
            context_request.metrics = [overrides["metric"]]
        if overrides.get("dimension"):
            context_request.dimensions = [overrides["dimension"]]
        if overrides.get("time_range"):
            parsed_override_time_range = parse_time_range(
                overrides["time_range"], time_rules=semantic.time_rules
            )
            if parsed_override_time_range is not None:
                context_request.time_range = parsed_override_time_range
        if overrides.get("time_range_start") and overrides.get("time_range_end"):
            context_request.time_range = {
                "start": overrides["time_range_start"],
                "end": overrides["time_range_end"],
            }
        business_object_options = self._business_object_options(semantic, snapshot)
        if overrides.get("business_object"):
            context_request.business_object = (
                overrides["business_object"]
                if overrides["business_object"] in business_object_options
                else None
            )

        context_request.assumptions = assumptions
        return context_request

    def build_projection_payload(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        context_request: StructuredQueryRequest,
        heuristic_signals: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        heuristic_signals = heuristic_signals or self._collect_heuristic_signals(question, semantic)
        metrics = list(heuristic_signals.get("metrics", []))
        dimensions = list(heuristic_signals.get("dimensions", []))
        fallback_metrics = (
            metrics
            or list(heuristic_signals.get("metric_synonym_hints", []))
            or list(heuristic_signals.get("metric_business_term_hints", []))
        )
        fallback_dimensions = (
            dimensions
            or list(heuristic_signals.get("dimension_synonym_hints", []))
            or list(heuristic_signals.get("dimension_business_term_hints", []))
        )
        metric_filters = [
            item.model_copy(deep=True) for item in heuristic_signals.get("metric_filters", [])
        ]
        filters = [
            item.model_copy(deep=True) if hasattr(item, "model_copy") else FilterCondition(**item)
            for item in heuristic_signals.get("filters", [])
        ]
        result_limit = heuristic_signals.get("result_limit")
        intent = heuristic_signals.get("intent", IntentType.UNKNOWN)
        ranking_order = heuristic_signals.get("ranking_order")
        ranking_window_function = heuristic_signals.get("ranking_window_function")
        partition_dimensions = list(heuristic_signals.get("partition_dimensions", []))
        if (
            result_limit is None
            and intent == IntentType.RANKING
            and partition_dimensions
            and self._question_implies_single_rank(question)
        ):
            result_limit = 1
        time_range = heuristic_signals.get("time_range")
        comparison_basis = heuristic_signals.get("comparison_basis")
        drilldown_target = context_request.drilldown_target
        assumptions: list[str] = []

        if (
            not drilldown_target
            and len(dimensions) >= 2
            and self._question_mentions_parent_limited_breakdown(
                question,
                parent_dimension=dimensions[0],
            )
        ):
            drilldown_target = dimensions[0]
            if result_limit is None:
                result_limit = 1
            assumptions.append(
                f"用户希望先定位{drilldown_target}的极值对象，再查看更细维度分布。"
            )

        if drilldown_target:
            available_dimensions = {dimension.name for dimension in semantic.dimensions}
            if (
                drilldown_target in available_dimensions
                and dimensions != [drilldown_target]
                and not re.search(r"(?:分布|构成|明细|拆分)", question)
            ):
                dimensions = [drilldown_target]
                fallback_dimensions = [drilldown_target]
                assumptions.append(f"追问按预设规则下钻到 {drilldown_target}")

        filter_dimensions = [
            item.dimension_name
            for item in filters
            if isinstance(item.dimension_name, str) and item.dimension_name
        ]
        if intent == IntentType.REASON and filter_dimensions and not dimensions:
            dimensions = list(dict.fromkeys(filter_dimensions))
            fallback_dimensions = list(dict.fromkeys([*fallback_dimensions, *dimensions]))
            assumptions.append("原因分析聚焦到显式实体过滤维度")

        business_object = (
            self._choose_business_object(fallback_metrics, semantic, snapshot)
            if fallback_metrics
            else None
        )
        if (
            result_limit == 1
            and intent == IntentType.RANKING
            and not partition_dimensions
            and not metric_filters
            and not drilldown_target
            and not self._signals_partitioned_ranking(question)
            and not self._question_explicitly_requests_single_ranking_result(question)
        ):
            result_limit = None
            assumptions.append("启发式建议 Top1，但问题未显式要求单条结果，本次保留完整全局排序。")
        return {
            "intent_type": intent,
            "business_object": business_object,
            "metrics": metrics,
            "dimensions": dimensions,
            "fallback_metrics": fallback_metrics,
            "fallback_dimensions": fallback_dimensions,
            "time_range": time_range,
            "filters": filters,
            "metric_filters": metric_filters,
            "result_limit": result_limit,
            "partition_dimensions": partition_dimensions,
            "ranking_order": ranking_order,
            "ranking_window_function": ranking_window_function,
            "comparison_basis": comparison_basis,
            "drilldown_target": drilldown_target,
            "aggregation_mode": self._derive_aggregation_mode(question, intent, comparison_basis),
            "evidence_expectation": self._derive_evidence_expectation(intent),
            "assumptions": assumptions,
        }

    def compose_fallback_request_from_projection(
        self,
        question: str,
        context_request: StructuredQueryRequest,
        heuristic_projection: dict[str, Any],
    ) -> StructuredQueryRequest:
        fallback_request = context_request.model_copy(deep=True)

        metrics = heuristic_projection.get("metrics") or []
        dimensions = heuristic_projection.get("dimensions") or []
        fallback_metrics = heuristic_projection.get("fallback_metrics") or []
        fallback_dimensions = heuristic_projection.get("fallback_dimensions") or []
        intent_type = heuristic_projection.get("intent_type")
        time_range = heuristic_projection.get("time_range")
        business_object = heuristic_projection.get("business_object")
        comparison_basis = heuristic_projection.get("comparison_basis")
        drilldown_target = heuristic_projection.get("drilldown_target")
        filters = heuristic_projection.get("filters") or []
        metric_filters = heuristic_projection.get("metric_filters") or []
        result_limit = heuristic_projection.get("result_limit")
        partition_dimensions = heuristic_projection.get("partition_dimensions") or []
        ranking_order = heuristic_projection.get("ranking_order")
        ranking_window_function = heuristic_projection.get("ranking_window_function")
        assumptions = heuristic_projection.get("assumptions") or []

        if metrics:
            fallback_request.metrics = list(metrics)
        elif fallback_metrics and not fallback_request.metrics:
            fallback_request.metrics = list(fallback_metrics)
        if dimensions:
            fallback_request.dimensions = list(dimensions)
        elif fallback_dimensions:
            fallback_request.dimensions = list(fallback_dimensions)
        if isinstance(intent_type, IntentType) and intent_type != IntentType.UNKNOWN:
            fallback_request.intent_type = intent_type
        if isinstance(time_range, dict):
            fallback_request.time_range = dict(time_range)
        if isinstance(business_object, str) and business_object:
            fallback_request.business_object = business_object
        if isinstance(comparison_basis, str) and comparison_basis:
            fallback_request.comparison_basis = comparison_basis
        if isinstance(drilldown_target, str) and drilldown_target:
            fallback_request.drilldown_target = drilldown_target
        if filters:
            fallback_request.filters = [
                item.model_copy(deep=True) if hasattr(item, "model_copy") else FilterCondition(**item)
                for item in filters
            ]
        if metric_filters:
            fallback_request.metric_filters = [
                item.model_copy(deep=True) for item in metric_filters
            ]
        if result_limit is not None:
            fallback_request.result_limit = result_limit
        if partition_dimensions:
            fallback_request.partition_dimensions = list(partition_dimensions)
        if isinstance(ranking_order, str) and ranking_order:
            fallback_request.ranking_order = ranking_order  # type: ignore[assignment]
        if isinstance(ranking_window_function, str) and ranking_window_function:
            fallback_request.ranking_window_function = ranking_window_function  # type: ignore[assignment]

        fallback_request.metrics = self._merge_metric_names(
            fallback_request.metrics,
            [item.metric_name for item in fallback_request.metric_filters],
        )
        fallback_request.assumptions = list(
            dict.fromkeys([*context_request.assumptions, *assumptions])
        )
        fallback_request.clarified_slots = list(dict.fromkeys(context_request.clarified_slots))
        fallback_request.aggregation_mode = self._derive_aggregation_mode(
            question,
            fallback_request.intent_type,
            fallback_request.comparison_basis,
        )
        fallback_request.evidence_expectation = self._derive_evidence_expectation(
            fallback_request.intent_type
        )
        return fallback_request

    def build_llm_seed_request(
        self,
        question: str,
        context_request: StructuredQueryRequest,
        *,
        heuristic_signals: dict[str, Any] | None = None,
    ) -> StructuredQueryRequest:
        seed_request = context_request.model_copy(deep=True)
        heuristic_signals = heuristic_signals or {}
        heuristic_comparison_basis = heuristic_signals.get("comparison_basis")

        if heuristic_comparison_basis and self._signals_explicit_comparison(question):
            seed_request.comparison_basis = heuristic_comparison_basis
            seed_request.aggregation_mode = self._derive_aggregation_mode(
                question,
                seed_request.intent_type,
                seed_request.comparison_basis,
            )

        return seed_request

    def build_evidence(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        context_request: StructuredQueryRequest,
        heuristic_signals: dict[str, Any] | None = None,
        heuristic_projection: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        heuristic_signals = heuristic_signals or self._collect_heuristic_signals(question, semantic)
        projection = heuristic_projection or self.build_projection_payload(
            question,
            semantic,
            snapshot,
            context_request=context_request,
            heuristic_signals=heuristic_signals,
        )
        metric_match_trace = heuristic_signals.get("metric_match_trace")
        if not isinstance(metric_match_trace, list):
            metric_match_trace = self._semantic_match_trace(
                question,
                semantic.metrics,
                source_type="metric",
                business_term_map=self._build_business_term_trace_map(
                    semantic,
                    target_type="metric",
                    allowed_names={metric.name for metric in semantic.metrics},
                ),
            )
        dimension_match_trace = heuristic_signals.get("dimension_match_trace")
        if not isinstance(dimension_match_trace, list):
            dimension_match_trace = self._semantic_match_trace(
                question,
                semantic.dimensions,
                source_type="dimension",
                business_term_map=self._build_business_term_trace_map(
                    semantic,
                    target_type="dimension",
                    allowed_names={dimension.name for dimension in semantic.dimensions},
                ),
            )
        return {
            "metric_matches": metric_match_trace,
            "dimension_matches": dimension_match_trace,
            "metric_candidates": list(heuristic_signals.get("metrics", [])),
            "metric_candidate_source": heuristic_signals.get("metric_candidate_source"),
            "metric_synonym_hints": list(heuristic_signals.get("metric_synonym_hints", [])),
            "metric_business_term_hints": list(
                heuristic_signals.get("metric_business_term_hints", [])
            ),
            "dimension_candidates": list(heuristic_signals.get("dimensions", [])),
            "dimension_candidate_source": heuristic_signals.get("dimension_candidate_source"),
            "dimension_synonym_hints": list(heuristic_signals.get("dimension_synonym_hints", [])),
            "dimension_business_term_hints": list(
                heuristic_signals.get("dimension_business_term_hints", [])
            ),
            "intent_candidate_details": list(heuristic_signals.get("intent_candidate_details", [])),
            "intent_detected_candidate": (
                heuristic_signals["detected_intent"].value
                if isinstance(heuristic_signals.get("detected_intent"), IntentType)
                else None
            ),
            "intent_candidate": projection["intent_type"].value,
            "time_range_candidate_raw": heuristic_signals.get("time_range"),
            "time_range_candidate": projection["time_range"],
            "comparison_basis_candidate": projection["comparison_basis"],
            "business_object_candidate": projection["business_object"],
            "filters_candidate": [
                item.model_dump(mode="json") for item in projection.get("filters", [])
            ],
            "filters_candidate_raw": [
                item.model_dump(mode="json") for item in heuristic_signals.get("filters", [])
            ],
            "metric_filters_candidate": [
                item.model_dump(mode="json") for item in projection["metric_filters"]
            ],
            "metric_filters_candidate_raw": [
                item.model_dump(mode="json") for item in heuristic_signals.get("metric_filters", [])
            ],
            "result_limit_candidate_raw": heuristic_signals.get("result_limit"),
            "result_limit_candidate": projection["result_limit"],
            "partition_dimensions_candidate_raw": list(
                heuristic_signals.get("partition_dimensions", [])
            ),
            "partition_dimensions_candidate": list(projection["partition_dimensions"]),
            "ranking_order_candidate_raw": heuristic_signals.get("ranking_order"),
            "ranking_order_candidate": projection["ranking_order"],
            "ranking_window_function_candidate_raw": heuristic_signals.get(
                "ranking_window_function"
            ),
            "ranking_window_function_candidate": projection["ranking_window_function"],
        }

    def _build_business_term_trace_map(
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

    def _semantic_match_trace(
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

    def _resolve_semantic_candidates_from_trace(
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

    def _detect_intent_with_trace(self, question: str) -> tuple[IntentType, list[dict[str, Any]]]:
        return self.intent_detection_policy.detect_with_trace(question)

    def _question_signals_intent(self, question: str, intent: IntentType) -> bool:
        return self.intent_detection_policy.question_signals_intent(question, intent)

    def _signals_explicit_comparison(self, question: str) -> bool:
        if any(keyword in question for keyword in ["同比", "环比", "对比", "相比", "和", "与"]):
            return True
        return "比" in question and "占比" not in question

    def _question_explicitly_requests_single_ranking_result(self, question: str) -> bool:
        return self.evidence_resolver.question_explicitly_requests_single_ranking_result(question)

    def _question_mentions_parent_limited_breakdown(
        self,
        question_text: str,
        *,
        parent_dimension: str,
    ) -> bool:
        normalized_question = question_text.strip()
        if not re.search(r"(?:分布|构成|明细|拆分|下钻|展开)", normalized_question):
            return False
        parent_terms = list(
            dict.fromkeys(
                term
                for term in [
                    parent_dimension,
                    parent_dimension.replace("一级", ""),
                    parent_dimension.replace("二级", ""),
                ]
                if term
            )
        )
        superlative_pattern = r"(?:最高|最低|最多|最少|最大|最小)"
        return any(
            re.search(
                rf"{superlative_pattern}.{{0,6}}?{re.escape(parent_term)}",
                normalized_question,
            )
            for parent_term in parent_terms
        )
