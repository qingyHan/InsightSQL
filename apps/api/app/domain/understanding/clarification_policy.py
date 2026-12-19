from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.domain.understanding.slot_arbitration_view_service import (
    UnderstandingSlotArbitrationViewService,
)
from app.domain.understanding.time_resolver import UnderstandingTimeResolver
from app.models.enums import IntentType
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingClarificationPolicy:
    """Build clarification reasons and questions from slot arbitration state."""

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

    def __init__(
        self,
        *,
        slot_arbitration_view_service: UnderstandingSlotArbitrationViewService | None = None,
        time_resolver: UnderstandingTimeResolver | None = None,
    ) -> None:
        self.slot_arbitration_view_service = (
            slot_arbitration_view_service or UnderstandingSlotArbitrationViewService()
        )
        self.time_resolver = time_resolver or UnderstandingTimeResolver()

    def build_clarification_reason_trace(
        self,
        request: StructuredQueryRequest,
        clarification_questions: list[ClarificationQuestion],
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        question: str | None = None,
        heuristic_projection: dict[str, Any] | None = None,
        llm_candidate: dict[str, Any] | None = None,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        uncertainty_reasons: list[dict[str, Any]] | None = None,
        grounding_issues: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        reasons = self.build_structured_clarification_reasons(
            request,
            semantic,
            snapshot,
            question=question,
            heuristic_projection=heuristic_projection,
            llm_candidate=llm_candidate,
            slot_arbitration=slot_arbitration,
            slot_confidence=slot_confidence,
            uncertainty_reasons=uncertainty_reasons,
            grounding_issues=grounding_issues,
        )
        if not clarification_questions:
            return reasons
        allowed_keys = {item.key for item in clarification_questions}
        return [item for item in reasons if str(item.get("slot") or "") in allowed_keys]

    def build_structured_clarification_reasons(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        question: str | None = None,
        heuristic_projection: dict[str, Any] | None = None,
        llm_candidate: dict[str, Any] | None = None,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
        uncertainty_reasons: list[dict[str, Any]] | None = None,
        grounding_issues: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        _ = heuristic_projection
        _ = llm_candidate
        slot_arbitration = slot_arbitration or {}
        slot_confidence = slot_confidence or {}
        grounding_issues = grounding_issues or []
        uncertainty_reason_by_slot: dict[str, dict[str, Any]] = {}
        for item in uncertainty_reasons or []:
            if not isinstance(item, dict):
                continue
            slot = item.get("slot")
            if isinstance(slot, str) and slot and slot not in {"global"}:
                uncertainty_reason_by_slot[slot] = item

        grounding_issue_codes_by_slot: dict[str, list[str]] = defaultdict(list)
        for item in grounding_issues:
            if not isinstance(item, dict):
                continue
            slot_name = str(item.get("slot") or "")
            issue_code = str(item.get("issue_code") or "")
            if slot_name and issue_code:
                grounding_issue_codes_by_slot[slot_name].append(issue_code)

        reason_trace: list[dict[str, Any]] = []
        existing_keys: set[str] = set()

        def add_reason(
            slot_key: str,
            reason_code: str,
            prompt: str,
            options: list[str],
            *,
            arbitration_slot: str | None = None,
        ) -> None:
            if slot_key in existing_keys:
                return
            normalized_slot = arbitration_slot or self.clarification_slot_name(slot_key)
            arbitration_view = slot_arbitration.get(normalized_slot, {})
            confidence_payload = slot_confidence.get(normalized_slot, {})
            reason_trace.append(
                {
                    "slot": slot_key,
                    "reason_code": reason_code,
                    "question": prompt,
                    "options": list(options),
                    "decision_source": arbitration_view.get("decision_source"),
                    "resolution_code": arbitration_view.get("resolution_code"),
                    "heuristic_value": arbitration_view.get("heuristic_value"),
                    "llm_materialized_value": arbitration_view.get("llm_materialized_value"),
                    "final_value": arbitration_view.get("final_value"),
                    "confidence": confidence_payload.get("score"),
                    "confidence_reasons": list(confidence_payload.get("reasons", []))
                    if isinstance(confidence_payload, dict)
                    else [],
                    "grounding_issue_codes": list(
                        grounding_issue_codes_by_slot.get(normalized_slot, [])
                    ),
                }
            )
            existing_keys.add(slot_key)

        if len(request.metrics) > 1 and not self.supports_multi_metric_request(
            question or "", request
        ):
            add_reason(
                "metric",
                "multi_metric_conflict",
                "我识别到了多个指标，请确认您这次最关注哪一个？",
                list(request.metrics),
                arbitration_slot="metrics",
            )
        elif (
            len(request.metrics) == 1
            and question
            and semantic.metrics
            and "metric" not in set(request.clarified_slots or [])
        ):
            selected_metric = request.metrics[0]
            metric_map = {m.name: m for m in semantic.metrics}
            selected_def = metric_map.get(selected_metric)
            if selected_def and hasattr(selected_def, "synonyms"):
                for synonym in selected_def.synonyms or []:
                    if synonym not in (question or ""):
                        continue
                    selected_names = {
                        selected_metric,
                        str(getattr(selected_def, "display_name", "") or ""),
                    }
                    if any(
                        name and name in (question or "") and synonym in name
                        for name in selected_names
                    ):
                        continue
                    for other_metric in semantic.metrics:
                        if other_metric.name == selected_metric:
                            continue
                        if synonym in other_metric.name or other_metric.name in synonym:
                            if self._default_metric_resolution_covers_synonym_ambiguity(
                                request,
                                question,
                                selected_metric=selected_def,
                                other_metric=other_metric,
                                synonym=synonym,
                            ):
                                continue
                            add_reason(
                                "metric",
                                "synonym_ambiguity",
                                f'"{synonym}"可能对应多个指标，请确认您这次最关注哪一个？',
                                [selected_metric, other_metric.name],
                                arbitration_slot="metrics",
                            )
                            break
        elif not request.metrics and semantic.metrics:
            metrics_view = slot_arbitration.get("metrics", {})
            metric_issue_codes = grounding_issue_codes_by_slot.get("metrics", [])
            has_metric_candidate = self.slot_arbitration_view_service.slot_has_value(
                metrics_view.get("heuristic_value")
            ) or self.slot_arbitration_view_service.slot_has_value(metrics_view.get("llm_materialized_value"))
            metric_score = float(slot_confidence.get("metrics", {}).get("score", 0.99))
            if (
                metric_issue_codes
                or metrics_view.get("resolution_code") == "clarification_pending"
                or metric_score < 0.5
                or not has_metric_candidate
            ):
                add_reason(
                    "metric",
                    "metric_missing_no_candidate"
                    if not has_metric_candidate
                    else (
                        metric_issue_codes[0]
                        if metric_issue_codes
                        else "metric_missing_low_confidence"
                    ),
                    "当前问题没有稳定收敛到核心指标，请选择您希望分析的核心指标。",
                    [metric.name for metric in semantic.metrics[:5]],
                    arbitration_slot="metrics",
                )

        if request.time_range is None:
            metric_map = {m.name: m for m in semantic.metrics}
            has_time_column = any(
                getattr(metric_map.get(m), "default_time_column", None)
                for m in request.metrics
                if m in metric_map
            )
            if has_time_column:
                time_view = slot_arbitration.get("time_range", {})
                time_issue_codes = grounding_issue_codes_by_slot.get("time_range", [])
                has_time_candidate = self.slot_arbitration_view_service.slot_has_value(
                    time_view.get("heuristic_value")
                ) or self.slot_arbitration_view_service.slot_has_value(time_view.get("llm_materialized_value"))
                time_score = float(slot_confidence.get("time_range", {}).get("score", 0.99))
                should_require_time_context = self.time_resolver.question_requires_time_clarification(
                    question or "", request
                )
                if should_require_time_context or (
                    has_time_candidate
                    and (
                        time_issue_codes
                        or time_view.get("resolution_code") == "clarification_pending"
                        or time_score < 0.5
                    )
                ):
                    add_reason(
                        "time_range",
                        time_issue_codes[0]
                        if time_issue_codes
                        else (
                            "time_required_for_change_analysis"
                            if should_require_time_context
                            else "time_ambiguous_or_missing"
                        ),
                        "当前时间范围还不够明确，请补充要查看的时间段。",
                        ["最近7天", "最近30天", "上个月", "本月", "今年"],
                        arbitration_slot="time_range",
                    )

        if request.business_object is None:
            business_object_view = slot_arbitration.get("business_object", {})
            business_object_issue_codes = grounding_issue_codes_by_slot.get("business_object", [])
            has_business_object_candidate = self.slot_arbitration_view_service.slot_has_value(
                business_object_view.get("heuristic_value")
            ) or self.slot_arbitration_view_service.slot_has_value(business_object_view.get("llm_materialized_value"))
            business_object_score = float(
                slot_confidence.get("business_object", {}).get("score", 0.99)
            )
            if (
                business_object_issue_codes
                or business_object_view.get("resolution_code") == "clarification_pending"
                or business_object_score < 0.5
                or not has_business_object_candidate
            ):
                add_reason(
                    "business_object",
                    business_object_issue_codes[0]
                    if business_object_issue_codes
                    else "business_object_not_grounded",
                    "我还不能确定本次分析的核心业务对象，请确认主要数据主体。",
                    self.business_object_options(semantic, snapshot)[:5],
                    arbitration_slot="business_object",
                )

        if len(request.dimensions) > 1:
            dimension_tables = set()
            dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
            for dim_name in request.dimensions:
                dim = dimension_map.get(dim_name)
                if dim:
                    dimension_tables.add(dim.source_table)
            if len(dimension_tables) > 1:
                join_relations = semantic.join_relations
                joined_tables = set()
                for rel in join_relations:
                    if isinstance(rel, dict):
                        joined_tables.add(rel.get("from_table", ""))
                        joined_tables.add(rel.get("to_table", ""))
                    else:
                        joined_tables.add(rel.from_table)
                        joined_tables.add(rel.to_table)
                cross_tables_covered = dimension_tables <= joined_tables
                if not cross_tables_covered:
                    add_reason(
                        "dimension",
                        "cross_table_dimension_conflict",
                        "当前选择的分析维度来自不同数据表，可能存在关联冲突，请确认最主要的分析维度。",
                        request.dimensions[:5],
                        arbitration_slot="dimensions",
                    )

        for slot_key, arbitration_slot in (
            ("metric", "metrics"),
            ("dimension", "dimensions"),
            ("business_object", "business_object"),
        ):
            arbitration_view = slot_arbitration.get(arbitration_slot, {})
            score = float(slot_confidence.get(arbitration_slot, {}).get("score", 0.99))
            if (
                slot_key not in existing_keys
                and self.slot_arbitration_view_service.slot_view_has_uncertainty_conflict(arbitration_view)
                and score < 0.5
            ):
                uncertainty_reason = uncertainty_reason_by_slot.get(arbitration_slot)
                prompt = {
                    "metric": "我识别到了可能不同的核心指标，请确认您这次最关注哪一个？",
                    "dimension": "我识别到了可能不同的分析维度，请确认这次最主要的分析切面。",
                    "business_object": "我对本次分析应落在哪个业务主体上还有分歧，请确认主要数据对象。",
                }[slot_key]
                add_reason(
                    slot_key,
                    str((uncertainty_reason or {}).get("reason_code") or "heuristic_llm_conflict"),
                    prompt,
                    self.slot_arbitration_view_service.slot_view_conflict_options(arbitration_view),
                    arbitration_slot=arbitration_slot,
                )
        return reason_trace

    def supports_multi_metric_request(
        self,
        question: str,
        request: StructuredQueryRequest,
    ) -> bool:
        if len(request.metrics) <= 1 or len(request.metrics) > 3:
            return False
        if request.intent_type not in {
            IntentType.OVERVIEW,
            IntentType.COMPARISON,
            IntentType.TREND,
            IntentType.RANKING,
            IntentType.ANOMALY,
        }:
            return False
        return any(keyword in question for keyword in self.multi_metric_connector_keywords)

    def _default_metric_resolution_covers_synonym_ambiguity(
        self,
        request: StructuredQueryRequest,
        question: str,
        *,
        selected_metric: Any,
        other_metric: Any,
        synonym: str,
    ) -> bool:
        if not request.time_range:
            return False
        if not (request.filters or request.dimensions):
            return False
        if self._metric_explicitly_mentioned(question, other_metric):
            return False
        selected_priority = self._metric_priority(selected_metric)
        other_priority = self._metric_priority(other_metric)
        if selected_priority > other_priority:
            return False
        description = str(getattr(selected_metric, "description", "") or "")
        if synonym not in description:
            return False
        return "默认" in description and "优先" in description

    @staticmethod
    def _metric_priority(metric: Any) -> int:
        try:
            return int(getattr(metric, "priority", 100))
        except (TypeError, ValueError):
            return 100

    @staticmethod
    def _metric_explicitly_mentioned(question: str, metric: Any) -> bool:
        terms = [
            getattr(metric, "name", ""),
            getattr(metric, "display_name", "") or "",
            *list(getattr(metric, "synonyms", []) or []),
        ]
        return any(isinstance(term, str) and term and term in question for term in terms)

    def business_object_options(
        self,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
    ) -> list[str]:
        options: list[str] = []
        if semantic.default_entity_table:
            options.append(semantic.default_entity_table)
        options.extend(metric.source_table for metric in semantic.metrics if metric.source_table)
        deduped = list(dict.fromkeys(item for item in options if item))
        if deduped:
            return deduped
        return [table.get("name", "") for table in snapshot.get("tables", []) if table.get("name")]

    def clarification_questions_from_reasons(
        self,
        reasons: list[dict[str, Any]],
    ) -> list[ClarificationQuestion]:
        questions: list[ClarificationQuestion] = []
        for item in reasons:
            slot = item.get("slot")
            prompt = item.get("question")
            options = item.get("options")
            if (
                not isinstance(slot, str)
                or not isinstance(prompt, str)
                or not isinstance(options, list)
            ):
                continue
            questions.append(
                ClarificationQuestion(
                    key=slot,
                    question=prompt,
                    options=[str(option) for option in options],
                )
            )
        return questions

    def clarification_slot_name(self, slot_key: str) -> str:
        if slot_key == "metric":
            return "metrics"
        if slot_key == "dimension":
            return "dimensions"
        return slot_key
