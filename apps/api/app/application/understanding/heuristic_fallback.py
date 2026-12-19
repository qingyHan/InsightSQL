"""Heuristic fallback arbitration for the understanding application stage."""

from __future__ import annotations

from typing import Any, Literal, cast

from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.scalar_arbitration_service import (
    UnderstandingScalarArbitrationService,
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


class UnderstandingHeuristicFallbackMerger:
    """Merge heuristic projection backstops into an LLM materialized request."""

    def __init__(
        self,
        *,
        evidence_resolver: UnderstandingEvidenceResolver,
        time_resolver: UnderstandingTimeResolver,
        semantic_signal_resolver: UnderstandingSemanticSignalResolver,
        scalar_arbitration_service: UnderstandingScalarArbitrationService,
    ) -> None:
        self.evidence_resolver = evidence_resolver
        self.time_resolver = time_resolver
        self.semantic_signal_resolver = semantic_signal_resolver
        self.scalar_arbitration_service = scalar_arbitration_service

    def apply(
        self,
        heuristic_projection: dict[str, Any] | None,
        llm_request: StructuredQueryRequest,
        *,
        overrides: dict[str, str],
    ) -> StructuredQueryRequest:
        merged = llm_request.model_copy(deep=True)
        heuristic_projection = heuristic_projection or {}

        metrics = list(heuristic_projection.get("metrics", []))
        dimensions = list(heuristic_projection.get("dimensions", []))
        fallback_metrics = list(heuristic_projection.get("fallback_metrics", []))
        fallback_dimensions = list(heuristic_projection.get("fallback_dimensions", []))
        intent_type = heuristic_projection.get("intent_type")
        time_range = heuristic_projection.get("time_range")
        business_object = heuristic_projection.get("business_object")
        comparison_basis = heuristic_projection.get("comparison_basis")
        drilldown_target = heuristic_projection.get("drilldown_target")
        result_limit = heuristic_projection.get("result_limit")
        partition_dimensions = list(heuristic_projection.get("partition_dimensions", []))
        ranking_order = heuristic_projection.get("ranking_order")
        ranking_window_function = heuristic_projection.get("ranking_window_function")
        metric_filters = [
            item.model_copy(deep=True)
            if hasattr(item, "model_copy")
            else MetricFilterCondition(**item)
            for item in heuristic_projection.get("metric_filters", []) or []
        ]
        filters = [
            item.model_copy(deep=True) if hasattr(item, "model_copy") else FilterCondition(**item)
            for item in heuristic_projection.get("filters", []) or []
        ]

        heuristic_metric_backstop = metrics or fallback_metrics
        heuristic_dimension_backstop = dimensions or fallback_dimensions
        heuristic_rank_request = StructuredQueryRequest(
            intent_type=intent_type if isinstance(intent_type, IntentType) else IntentType.UNKNOWN,
            source_question=merged.source_question,
            metrics=list(heuristic_metric_backstop),
            dimensions=list(heuristic_dimension_backstop),
            result_limit=result_limit if isinstance(result_limit, int) else None,
            ranking_order=cast(Literal["asc", "desc"], ranking_order)
            if ranking_order in {"asc", "desc"}
            else None,
            ranking_window_function=cast(
                Literal["row_number", "rank", "dense_rank"], ranking_window_function
            )
            if ranking_window_function in {"row_number", "rank", "dense_rank"}
            else None,
        )

        if not merged.metrics and heuristic_metric_backstop and not overrides.get("metric"):
            merged.metrics = list(heuristic_metric_backstop)
            merged.assumptions.append("LLM 未稳定给出指标，回退到启发式识别结果")
        if (
            not merged.dimensions
            and heuristic_dimension_backstop
            and not overrides.get("dimension")
        ):
            merged.dimensions = list(heuristic_dimension_backstop)
            merged.assumptions.append("LLM 未稳定给出维度，回退到启发式识别结果")
        if (
            merged.intent_type == IntentType.UNKNOWN
            and isinstance(intent_type, IntentType)
            and intent_type != IntentType.UNKNOWN
        ):
            merged.intent_type = intent_type
            merged.assumptions.append("LLM 未稳定给出意图，回退到启发式识别结果")
        if (
            merged.intent_type != IntentType.RANKING
            and isinstance(intent_type, IntentType)
            and self._has_explicit_ranking_evidence(
                merged.source_question or "", heuristic_rank_request
            )
        ):
            merged.intent_type = IntentType.RANKING
            merged.assumptions.append("用户问题存在明确排名证据，保留排名意图作为安全护栏")
        if (
            isinstance(time_range, dict)
            and time_range.get("start")
            and time_range.get("end")
            and not (overrides.get("time_range_start") and overrides.get("time_range_end"))
        ):
            llm_has_time = (
                isinstance(merged.time_range, dict)
                and merged.time_range.get("start")
                and merged.time_range.get("end")
            )
            if self.time_resolver.should_prefer_heuristic_time_range(
                merged.source_question,
                time_range,
                merged.time_range,
                overrides=overrides,
            ):
                merged.time_range = dict(time_range)
                merged.assumptions.append(
                    "用户问题包含确定性时间表达，保留本地时间解析结果。"
                )
            elif not llm_has_time:
                merged.time_range = dict(time_range)
                merged.assumptions.append("LLM 未稳定给出时间范围，回退到启发式识别结果")
        if not merged.business_object and business_object and not overrides.get("business_object"):
            merged.business_object = business_object
            merged.assumptions.append("LLM 未稳定给出业务主体，回退到启发式识别结果")
        if not merged.comparison_basis and comparison_basis:
            merged.comparison_basis = comparison_basis
            merged.assumptions.append("LLM 未稳定给出对比基线，回退到启发式识别结果")
        if not merged.drilldown_target and drilldown_target:
            merged.drilldown_target = drilldown_target
            merged.assumptions.append("LLM 未稳定给出下钻目标，回退到启发式识别结果")
        if not merged.filters and filters:
            merged.filters = [item.model_copy(deep=True) for item in filters]
            merged.assumptions.append("LLM 未稳定给出过滤条件，回退到启发式识别结果")
        if not merged.metric_filters and metric_filters:
            merged.metric_filters = [item.model_copy(deep=True) for item in metric_filters]
            merged.assumptions.append("LLM 未稳定给出指标阈值条件，回退到启发式识别结果")
        merged.metrics = self.semantic_signal_resolver.merge_metric_names(
            merged.metrics, [item.metric_name for item in merged.metric_filters]
        )
        if not merged.partition_dimensions and partition_dimensions:
            merged.partition_dimensions = list(partition_dimensions)
            merged.assumptions.append("LLM 未稳定给出分组排名维度，回退到启发式识别结果")
        if not merged.ranking_order and ranking_order:
            merged.ranking_order = ranking_order
            merged.assumptions.append("LLM 未稳定给出排名方向，回退到启发式识别结果")
        if not merged.ranking_window_function and ranking_window_function:
            merged.ranking_window_function = ranking_window_function
            merged.assumptions.append("LLM 未稳定给出排名并列策略，回退到启发式识别结果")
        aggregation_mode = heuristic_projection.get("aggregation_mode")
        if aggregation_mode == "share_of_total":
            self.stabilize_share_of_total_request(
                merged,
                question_text=merged.source_question,
                heuristic_projection=heuristic_projection,
            )
        elif (
            aggregation_mode == "ranking"
            and self._has_explicit_ranking_evidence(
                merged.source_question or "", heuristic_rank_request
            )
            and merged.aggregation_mode != "ranking"
        ):
            merged.aggregation_mode = "ranking"
            merged.assumptions.append("用户问题存在明确排名证据，保留排名聚合模式。")

        if merged.result_limit is None and result_limit:
            if (
                result_limit == 1
                and merged.intent_type == IntentType.RANKING
                and not self._should_fallback_heuristic_top_one(
                    merged.source_question or "",
                    merged,
                )
            ):
                merged.assumptions.append(
                    "启发式建议 Top1，但问题未显式要求单条结果，本次保留完整全局排序。"
                )
            else:
                merged.result_limit = result_limit
                merged.assumptions.append("LLM 未稳定给出结果数量约束，回退到启发式识别结果")
        merged.assumptions = list(dict.fromkeys(merged.assumptions))
        merged.clarified_slots = list(dict.fromkeys(merged.clarified_slots))
        return merged

    def stabilize_share_of_total_request(
        self,
        request: StructuredQueryRequest,
        *,
        question_text: str | None,
        heuristic_projection: dict[str, Any] | None = None,
    ) -> None:
        if not self.scalar_arbitration_service.question_requests_share_of_total(
            question_text,
            heuristic_projection,
        ):
            return
        if request.aggregation_mode != "share_of_total":
            request.aggregation_mode = "share_of_total"
            self._append_unique_assumption(
                request,
                "用户问题表达为贡献/构成/占比分析，保留占比归因模式。",
            )
        evidence_expectation = (heuristic_projection or {}).get("evidence_expectation")
        if isinstance(evidence_expectation, str) and evidence_expectation:
            request.evidence_expectation = evidence_expectation
        if request.result_limit == 1 and not self._question_explicitly_requests_single_ranking_result(
            question_text or request.source_question or ""
        ):
            request.result_limit = None
            self._append_unique_assumption(
                request,
                "贡献/构成问题需要保留父级内完整明细，已忽略隐式 Top1。",
            )
        if request.ranking_window_function is not None:
            request.ranking_window_function = None
            self._append_unique_assumption(
                request,
                "贡献/构成问题采用占比排序，不使用窗口排名过滤。",
            )
        if request.drilldown_target is not None:
            request.drilldown_target = None
            self._append_unique_assumption(
                request,
                "贡献/构成问题按父级与子级共同输出，不将子级维度降级为下钻目标。",
            )

    def _should_fallback_heuristic_top_one(
        self,
        question_text: str,
        merged: StructuredQueryRequest,
    ) -> bool:
        if merged.partition_dimensions:
            return True
        if merged.metric_filters:
            return True
        if merged.drilldown_target:
            return True
        if self.semantic_signal_resolver.signals_partitioned_ranking(question_text):
            return True
        if self._question_explicitly_requests_single_ranking_result(question_text):
            return True
        return False

    def _has_explicit_ranking_evidence(
        self, question_text: str, request: StructuredQueryRequest
    ) -> bool:
        return self.evidence_resolver.has_explicit_ranking_evidence(question_text, request)

    def _question_explicitly_requests_single_ranking_result(self, question: str) -> bool:
        return self.evidence_resolver.question_explicitly_requests_single_ranking_result(question)

    @staticmethod
    def _append_unique_assumption(request: StructuredQueryRequest, text: str | None) -> None:
        if isinstance(text, str) and text.strip():
            request.assumptions.append(text.strip())
