from __future__ import annotations

import re
from typing import Any, Literal

from app.domain.understanding.arbitration_specs import build_scalar_slot_arbitration_specs
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.time_resolver import UnderstandingTimeResolver
from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)

TimeRangeRejectionReason = Literal["existing_time_range", "missing_evidence"]
ShareOfTotalRejectionReason = Literal["ranking_truncation", "non_share_aggregation"]
ImplicitTopOneRejectionReason = Literal["implicit_global_top_one"]
RankingAggregationRejectionReason = Literal["aggregation_downgrade"]


class UnderstandingScalarArbitrationService:
    """Apply scalar slot adoption rules for LLM arbitration."""

    ranking_desc_keywords = ("最高", "最大", "最多", "top", "Top", "TOP", "前", "排名靠前", "第一")
    ranking_asc_keywords = ("最低", "最小", "最少", "倒数", "后", "靠后")

    def __init__(
        self,
        *,
        evidence_resolver: UnderstandingEvidenceResolver | None = None,
        time_resolver: UnderstandingTimeResolver | None = None,
    ) -> None:
        self.evidence_resolver = evidence_resolver or UnderstandingEvidenceResolver()
        self.time_resolver = time_resolver or UnderstandingTimeResolver()

    def apply(
        self,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        question_text: str,
        overrides: dict[str, str],
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        signals_partitioned_ranking: bool,
        explicitly_requests_single_ranking_result: bool,
        rejection_events: list[dict[str, Any]] | None = None,
    ) -> None:
        for spec in build_scalar_slot_arbitration_specs(overrides):
            attr_name = spec.attr_name
            if attr_name == "time_range" and self.slot_has_value(
                getattr(llm_request, attr_name)
            ):
                time_rejection_reason = self.time_range_rejection_reason(
                    merged,
                    llm_time_range_allowed=self.time_resolver.llm_time_range_allowed(
                        merged,
                        question_text=question_text,
                        overrides=overrides,
                    ),
                )
                if time_rejection_reason == "existing_time_range":
                    self.append_rejection_event(
                        rejection_events,
                        slot="time_range",
                        reason="existing_time_range",
                        message="启发式已给出完整时间范围，已忽略 LLM 时间范围。",
                    )
                    continue
                if time_rejection_reason == "missing_evidence":
                    message = "LLM 给出的时间范围缺少用户问题或上下文证据，已忽略。"
                    self.append_rejection_event(
                        rejection_events,
                        slot="time_range",
                        reason="missing_time_evidence",
                        message=message,
                    )
                    self.append_unique_assumption(merged, message)
                    continue

            share_rejection_reason = self.share_of_total_rejection_reason(
                attr_name,
                merged,
                llm_request,
                question_requests_share_of_total=self.question_requests_share_of_total(
                    question_text
                ),
            )
            if share_rejection_reason == "ranking_truncation":
                message = "贡献/构成问题需要保留父级内完整明细，已忽略 LLM 的排名截断槽位。"
                self.append_rejection_event(
                    rejection_events,
                    slot=attr_name,
                    reason="share_of_total_ranking_truncation",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue
            if share_rejection_reason == "non_share_aggregation":
                message = "用户问题表达为贡献/构成/占比分析，已忽略 LLM 的非占比聚合模式。"
                self.append_rejection_event(
                    rejection_events,
                    slot=attr_name,
                    reason="share_of_total_non_share_aggregation",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue

            if attr_name == "result_limit" and self.implicit_top_one_rejection_reason(
                merged,
                llm_request,
                signals_partitioned_ranking=signals_partitioned_ranking,
                requests_parent_limited_breakdown=self.question_requests_parent_limited_breakdown(
                    question_text,
                    merged,
                    llm_request,
                ),
                explicitly_requests_single_ranking_result=(
                    explicitly_requests_single_ranking_result
                ),
            ):
                message = "LLM 建议返回 Top1，但问题未显式要求单条结果，本次保留完整全局排序。"
                self.append_rejection_event(
                    rejection_events,
                    slot=attr_name,
                    reason="implicit_global_top_one",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue

            ranking_aggregation_rejection_reason = self.ranking_aggregation_rejection_reason(
                attr_name,
                merged,
                llm_request,
                has_explicit_ranking_evidence=(
                    self.evidence_resolver.has_explicit_ranking_evidence(
                        question_text,
                        merged,
                    )
                ),
            )
            if ranking_aggregation_rejection_reason == "aggregation_downgrade":
                message = "用户问题存在明确排名证据，LLM 给出的聚合模式降级已忽略。"
                self.append_rejection_event(
                    rejection_events,
                    slot=attr_name,
                    reason="ranking_aggregation_downgrade",
                    message=message,
                )
                self.append_unique_assumption(merged, message)
                continue

            self.adopt_llm_slot(
                merged,
                llm_request,
                attr_name,
                assumption_text=spec.assumption_text,
                override_present=spec.override_present,
                slot_confidence=self._slot_confidence_score(slot_confidence, spec.slot_name),
            )

    def adopt_llm_slot(
        self,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        attr_name: str,
        *,
        assumption_text: str | None = None,
        override_present: bool = False,
        slot_confidence: float | None = None,
    ) -> bool:
        if override_present:
            return False
        llm_value = getattr(llm_request, attr_name)
        if not self.slot_has_value(llm_value):
            return False

        current_value = getattr(merged, attr_name)
        confidence_score = 0.99 if slot_confidence is None else float(slot_confidence)
        if self.slot_has_value(current_value):
            if confidence_score < 0.72:
                return False
        elif confidence_score < 0.55:
            return False

        next_value = self._clone_slot_value(llm_value)
        if current_value == next_value:
            return False

        setattr(merged, attr_name, next_value)
        self.append_unique_assumption(merged, assumption_text)
        return True

    @staticmethod
    def time_range_rejection_reason(
        request: StructuredQueryRequest,
        *,
        llm_time_range_allowed: bool,
    ) -> TimeRangeRejectionReason | None:
        current_time_range = request.time_range
        if (
            isinstance(current_time_range, dict)
            and current_time_range.get("start")
            and current_time_range.get("end")
        ):
            return "existing_time_range"
        if not llm_time_range_allowed:
            return "missing_evidence"
        return None

    def question_requests_share_of_total(
        self,
        question_text: str | None,
        heuristic_projection: dict[str, Any] | None = None,
    ) -> bool:
        if (heuristic_projection or {}).get("aggregation_mode") == "share_of_total":
            return True
        normalized_question = (question_text or "").strip()
        return bool(
            normalized_question and re.search(r"(?:贡献|构成|占比|归因|驱动)", normalized_question)
        )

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

    def share_of_total_rejection_reason(
        self,
        attr_name: str,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        question_requests_share_of_total: bool,
    ) -> ShareOfTotalRejectionReason | None:
        if not question_requests_share_of_total:
            return None
        if attr_name in {"result_limit", "ranking_window_function", "drilldown_target"}:
            if self.slot_has_value(getattr(llm_request, attr_name)):
                return "ranking_truncation"
            return None
        if (
            attr_name == "aggregation_mode"
            and merged.aggregation_mode == "share_of_total"
            and llm_request.aggregation_mode != "share_of_total"
        ):
            return "non_share_aggregation"
        return None

    @staticmethod
    def implicit_top_one_rejection_reason(
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        signals_partitioned_ranking: bool,
        requests_parent_limited_breakdown: bool,
        explicitly_requests_single_ranking_result: bool,
    ) -> ImplicitTopOneRejectionReason | None:
        if llm_request.result_limit != 1:
            return None
        if (
            merged.intent_type != IntentType.RANKING
            and llm_request.intent_type != IntentType.RANKING
        ):
            return None
        if merged.partition_dimensions or llm_request.partition_dimensions:
            return None
        if signals_partitioned_ranking:
            return None
        if requests_parent_limited_breakdown:
            return None
        if explicitly_requests_single_ranking_result:
            return None
        return "implicit_global_top_one"

    @staticmethod
    def ranking_aggregation_rejection_reason(
        attr_name: str,
        merged: StructuredQueryRequest,
        llm_request: StructuredQueryRequest,
        *,
        has_explicit_ranking_evidence: bool,
    ) -> RankingAggregationRejectionReason | None:
        if attr_name != "aggregation_mode":
            return None
        if not has_explicit_ranking_evidence:
            return None
        if merged.aggregation_mode != "ranking":
            return None
        if llm_request.aggregation_mode in {"aggregate", "auto"}:
            return "aggregation_downgrade"
        return None

    @staticmethod
    def slot_has_value(value: Any) -> bool:
        if value in (None, "", [], {}, ()):
            return False
        return True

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

    @staticmethod
    def _clone_slot_value(value: Any) -> Any:
        if isinstance(value, dict):
            return dict(value)
        if isinstance(value, list):
            return list(value)
        return value
