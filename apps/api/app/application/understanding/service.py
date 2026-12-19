from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.application.llm.few_shot import FewShotService
from app.application.understanding.finalizer import UnderstandingFinalizer
from app.application.understanding.heuristic_fallback import (
    UnderstandingHeuristicFallbackMerger,
)
from app.application.understanding.heuristic_projection import UnderstandingHeuristicProjector
from app.application.understanding.llm_candidate import (
    UnderstandingLLMCandidateParser,
    UnderstandingLLMCandidateRunner,
)
from app.application.understanding.llm_candidate_materializer import (
    UnderstandingLLMCandidateMaterializer,
)
from app.application.understanding.llm_fusion import UnderstandingLLMFusionService
from app.application.understanding.state import (
    UnderstandingAnalysisState,
)
from app.application.understanding.trace_assembler import UnderstandingTraceAssembler
from app.core.config import get_settings
from app.domain.semantic.evidence_service import SemanticEvidenceService
from app.domain.understanding.arbitration_contract_service import (
    UnderstandingArbitrationContractService,
)
from app.domain.understanding.candidate_grounding_service import (
    UnderstandingCandidateGroundingService,
)
from app.domain.understanding.clarification_policy import (
    UnderstandingClarificationPolicy,
)
from app.domain.understanding.condition_arbitration_service import (
    UnderstandingConditionArbitrationService,
)
from app.domain.understanding.confidence_service import UnderstandingConfidenceService
from app.domain.understanding.decision_service import UnderstandingDecisionService
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.fast_path_policy import UnderstandingFastPathPolicy
from app.domain.understanding.feedback_signal_service import UnderstandingFeedbackSignalService
from app.domain.understanding.intent_detection_policy import UnderstandingIntentDetectionPolicy
from app.domain.understanding.normalizer import UnderstandingNormalizerMixin
from app.domain.understanding.scalar_arbitration_service import (
    UnderstandingScalarArbitrationService,
)
from app.domain.understanding.semantic_arbitration_service import (
    UnderstandingSemanticArbitrationService,
)
from app.domain.understanding.semantic_signal_resolver import (
    UnderstandingSemanticSignalResolver,
)
from app.domain.understanding.slot_arbitration_view_service import (
    UnderstandingSlotArbitrationViewService,
)
from app.domain.understanding.slot_candidate_service import UnderstandingSlotCandidateService
from app.domain.understanding.time_resolver import UnderstandingTimeResolver
from app.domain.understanding.trace_serialization_service import (
    UnderstandingTraceSerializationService,
)
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.infrastructure.llm.runtime import LLMService
from app.models.enums import IntentType
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class UnderstandingService(UnderstandingNormalizerMixin):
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
    time_evidence_patterns = UnderstandingTimeResolver.time_evidence_patterns

    def __init__(self) -> None:
        self.settings = get_settings()
        self.llm_service = LLMService()
        self.llm_candidate_parser = UnderstandingLLMCandidateParser()
        self.llm_candidate_runner = UnderstandingLLMCandidateRunner(self.llm_candidate_parser)
        self.few_shot_service = FewShotService()
        self.data_policy_service = LLMDataPolicyService()
        self.evidence_resolver = UnderstandingEvidenceResolver()
        self.semantic_evidence_service = SemanticEvidenceService()
        self.arbitration_contract_service = UnderstandingArbitrationContractService()
        self.slot_candidate_service = UnderstandingSlotCandidateService(
            self.semantic_evidence_service
        )
        self.decision_service = UnderstandingDecisionService()
        self.time_resolver = UnderstandingTimeResolver()
        self.intent_detection_policy = UnderstandingIntentDetectionPolicy(self.evidence_resolver)
        self.slot_arbitration_view_service = UnderstandingSlotArbitrationViewService()
        self.semantic_signal_resolver = UnderstandingSemanticSignalResolver(
            semantic_evidence_service=self.semantic_evidence_service,
            evidence_resolver=self.evidence_resolver,
            intent_detection_policy=self.intent_detection_policy,
        )
        self.semantic_arbitration_service = UnderstandingSemanticArbitrationService()
        self.scalar_arbitration_service = UnderstandingScalarArbitrationService(
            evidence_resolver=self.evidence_resolver,
            time_resolver=self.time_resolver,
        )
        self.condition_arbitration_service = UnderstandingConditionArbitrationService(
            evidence_resolver=self.evidence_resolver,
        )
        self.clarification_policy = UnderstandingClarificationPolicy(
            slot_arbitration_view_service=self.slot_arbitration_view_service,
            time_resolver=self.time_resolver,
        )
        self.heuristic_projector = UnderstandingHeuristicProjector(
            semantic_evidence_service=self.semantic_evidence_service,
            evidence_resolver=self.evidence_resolver,
            semantic_signal_resolver=self.semantic_signal_resolver,
            intent_detection_policy=self.intent_detection_policy,
            clarification_policy=self.clarification_policy,
        )
        self.heuristic_fallback_merger = UnderstandingHeuristicFallbackMerger(
            evidence_resolver=self.evidence_resolver,
            time_resolver=self.time_resolver,
            semantic_signal_resolver=self.semantic_signal_resolver,
            scalar_arbitration_service=self.scalar_arbitration_service,
        )
        self.llm_candidate_materializer = UnderstandingLLMCandidateMaterializer(
            evidence_resolver=self.evidence_resolver,
            semantic_signal_resolver=self.semantic_signal_resolver,
            semantic_arbitration_service=self.semantic_arbitration_service,
            time_resolver=self.time_resolver,
            clarification_policy=self.clarification_policy,
        )
        self.llm_fusion_service = UnderstandingLLMFusionService(
            arbitration_contract_service=self.arbitration_contract_service,
            semantic_arbitration_service=self.semantic_arbitration_service,
            scalar_arbitration_service=self.scalar_arbitration_service,
            condition_arbitration_service=self.condition_arbitration_service,
            evidence_resolver=self.evidence_resolver,
            semantic_signal_resolver=self.semantic_signal_resolver,
        )
        self.candidate_grounding_service = UnderstandingCandidateGroundingService(
            clarification_policy=self.clarification_policy,
            evidence_resolver=self.evidence_resolver,
            semantic_signal_resolver=self.semantic_signal_resolver,
        )
        self.confidence_service = UnderstandingConfidenceService()
        self.feedback_signal_service = UnderstandingFeedbackSignalService()
        self.fast_path_policy = UnderstandingFastPathPolicy()
        self.trace_serialization_service = UnderstandingTraceSerializationService()
        self.trace_assembler = UnderstandingTraceAssembler(
            trace_serialization_service=self.trace_serialization_service,
            arbitration_contract_service=self.arbitration_contract_service,
            clarification_policy=self.clarification_policy,
            slot_candidate_service=self.slot_candidate_service,
            decision_service=self.decision_service,
            semantic_evidence_service=self.semantic_evidence_service,
        )
        self.finalizer = UnderstandingFinalizer(
            slot_arbitration_view_service=self.slot_arbitration_view_service,
            confidence_service=self.confidence_service,
            clarification_policy=self.clarification_policy,
            trace_serialization_service=self.trace_serialization_service,
            candidate_grounding_service=self.candidate_grounding_service,
        )

    async def analyze(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        overrides: dict[str, str] | None = None,
        parent_request: StructuredQueryRequest | None = None,
        follow_up_context: dict[str, Any] | None = None,
        feedback_signal_builder: Callable[
            [StructuredQueryRequest, list[ClarificationQuestion]], dict[str, Any] | None
        ]
        | None = None,
    ) -> tuple[StructuredQueryRequest, str, list[ClarificationQuestion], dict[str, Any]]:
        state = self._prepare_analysis_state(
            question,
            semantic,
            snapshot,
            overrides=overrides or {},
            parent_request=parent_request,
            follow_up_context=follow_up_context or {},
            feedback_signal_builder=feedback_signal_builder,
        )
        await self._run_llm_understanding(state)
        self.finalizer.finalize(state)
        trace = self._assemble_understanding_trace(state)
        assert state.structured_request is not None
        return state.structured_request, state.summary, state.clarification_questions, trace

    def _prepare_analysis_state(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        overrides: dict[str, str],
        parent_request: StructuredQueryRequest | None,
        follow_up_context: dict[str, Any],
        feedback_signal_builder: Callable[
            [StructuredQueryRequest, list[ClarificationQuestion]], dict[str, Any] | None
        ]
        | None,
    ) -> UnderstandingAnalysisState:
        state = UnderstandingAnalysisState(
            question=question,
            semantic=semantic,
            snapshot=snapshot,
            overrides=overrides,
            parent_request=parent_request,
            follow_up_context=follow_up_context,
        )
        state.context_request = self.heuristic_projector.build_context_request(
            question,
            semantic,
            snapshot,
            overrides=overrides,
            parent_request=parent_request,
            follow_up_context=follow_up_context,
        )
        state.heuristic_signals = self._collect_heuristic_signals(question, semantic)
        state.heuristic_projection = self.heuristic_projector.build_projection_payload(
            question,
            semantic,
            snapshot,
            context_request=state.context_request,
            heuristic_signals=state.heuristic_signals,
        )
        state.heuristic_evidence = self.heuristic_projector.build_evidence(
            question,
            semantic,
            snapshot,
            context_request=state.context_request,
            heuristic_signals=state.heuristic_signals,
            heuristic_projection=state.heuristic_projection,
        )
        state.feedback_signal_trace = (
            self.feedback_signal_service.safe_build_feedback_signal_trace(
                feedback_signal_builder,
                state.context_request,
                [],
            )
        )
        state.signal_effects = self.feedback_signal_service.apply_feedback_signals(
            state.context_request,
            [],
            state.feedback_signal_trace,
        )
        state.llm_seed_request = self.heuristic_projector.build_llm_seed_request(
            question,
            state.context_request,
            heuristic_signals=state.heuristic_signals,
        )
        state.analysis_stage_trace.append(
            {
                "stage": "prepare_context_and_evidence",
                "status": "completed",
            }
        )
        state.structured_request = state.context_request.model_copy(deep=True)
        return state

    async def _run_llm_understanding(self, state: UnderstandingAnalysisState) -> None:
        assert state.llm_seed_request is not None
        assert state.context_request is not None
        if self._should_use_deterministic_share_of_total_fast_path(state):
            self._apply_deterministic_share_of_total_fast_path(state)
            return
        if self._should_use_deterministic_ambiguous_reason_fast_path(state):
            self._apply_deterministic_ambiguous_reason_fast_path(state)
            return
        if self._should_use_deterministic_ranking_display_fast_path(state):
            self._apply_deterministic_ranking_display_fast_path(state)
            return
        state.llm_candidate, state.llm_trace = await self._build_llm_candidate(
            state.question,
            state.semantic,
            state.snapshot,
            state.llm_seed_request,
            state.feedback_signal_trace,
            heuristic_evidence=state.heuristic_evidence,
        )
        state.analysis_stage_trace.append(
            {
                "stage": "build_llm_candidate",
                "status": "completed",
                "llm_candidate_present": bool(state.llm_candidate),
            }
        )
        if not state.llm_candidate:
            state.analysis_stage_trace.append(
                {
                    "stage": "validate_normalize_llm_candidate",
                    "status": "skipped",
                    "reason": "llm_candidate_missing",
                }
            )
            self._ensure_heuristic_projection_state(state)
            assert state.heuristic_fallback_request is not None
            state.analysis_stage_trace.append(
                {
                    "stage": "heuristic_fallback_guardrail",
                    "status": "applied",
                    "reason": "llm_candidate_missing",
                }
            )
            state.structured_request = state.heuristic_fallback_request.model_copy(deep=True)
            state.analysis_stage_trace.append(
                {
                    "stage": "final_arbitration",
                    "status": "completed",
                    "decision_source": "heuristic_fallback",
                }
            )
            return
        state.validated_llm_candidate = self.llm_candidate_materializer.validate(
            state.llm_candidate,
            state.semantic,
            state.snapshot,
        )
        state.llm_materialized_request = self.llm_candidate_materializer.materialize(
            state.llm_seed_request,
            state.validated_llm_candidate,
            overrides=state.overrides,
        )
        state.analysis_stage_trace.append(
            {
                "stage": "validate_normalize_llm_candidate",
                "status": "completed",
                "validated_field_count": len(state.validated_llm_candidate),
            }
        )
        self._ensure_heuristic_projection_state(state)
        state.analysis_stage_trace.append(
            {
                "stage": "heuristic_fallback_guardrail",
                "status": "available",
                "reason": "llm_candidate_validated",
            }
        )
        provisional_slot_arbitration = self.slot_arbitration_view_service.build_views(
            state.heuristic_projection,
            state.llm_materialized_request,
            state.llm_materialized_request,
            state.llm_candidate,
            state.validated_llm_candidate,
            state.overrides,
            [],
        )
        provisional_uncertainty_reasons = self.confidence_service.build_uncertainty_reason_trace(
            state.llm_candidate,
            provisional_slot_arbitration,
        )
        provisional_grounding_issues = self.candidate_grounding_service.build_issues(
            state.llm_candidate,
            state.semantic,
            state.snapshot,
        )
        provisional_slot_confidence = self.confidence_service.build_slot_confidence_map(
            provisional_slot_arbitration,
            provisional_uncertainty_reasons,
            provisional_grounding_issues,
            state.feedback_signal_trace,
        )
        state.feedback_reranked_request, rerank_effects = (
            self.feedback_signal_service.apply_feedback_candidate_rerank(
                state.heuristic_projection,
                state.llm_materialized_request,
                state.feedback_signal_trace,
                slot_confidence=provisional_slot_confidence,
            )
        )
        if rerank_effects:
            state.signal_effects.extend(rerank_effects)
        reranked_slot_arbitration = self.slot_arbitration_view_service.build_views(
            state.heuristic_projection,
            state.feedback_reranked_request,
            state.feedback_reranked_request,
            state.llm_candidate,
            state.validated_llm_candidate,
            state.overrides,
            [],
        )
        reranked_uncertainty_reasons = self.confidence_service.build_uncertainty_reason_trace(
            state.llm_candidate,
            reranked_slot_arbitration,
        )
        reranked_slot_confidence = self.confidence_service.build_slot_confidence_map(
            reranked_slot_arbitration,
            reranked_uncertainty_reasons,
            provisional_grounding_issues,
            state.feedback_signal_trace,
        )
        llm_request = self.llm_fusion_service.merge(
            state.llm_seed_request,
            state.feedback_reranked_request,
            state.semantic,
            state.overrides,
            candidate_confidence=float(state.validated_llm_candidate.get("confidence", 0) or 0),
            slot_confidence=reranked_slot_confidence,
            arbitration_contract_out=state.llm_arbitration_contract,
        )
        state.structured_request = self.heuristic_fallback_merger.apply(
            state.heuristic_projection,
            llm_request,
            overrides=state.overrides,
        )
        state.analysis_stage_trace.append(
            {
                "stage": "final_arbitration",
                "status": "completed",
                "decision_source": "llm_arbitration_with_heuristic_guardrail",
            }
        )

    def _ensure_heuristic_projection_state(self, state: UnderstandingAnalysisState) -> None:
        if state.heuristic_fallback_request is not None:
            return
        assert state.context_request is not None
        if not state.heuristic_projection:
            state.heuristic_projection = self.heuristic_projector.build_projection_payload(
                state.question,
                state.semantic,
                state.snapshot,
                context_request=state.context_request,
                heuristic_signals=state.heuristic_signals,
            )
        state.heuristic_fallback_request = (
            self.heuristic_projector.compose_fallback_request_from_projection(
                state.question,
                state.context_request,
                state.heuristic_projection,
            )
        )

    def _assemble_understanding_trace(self, state: UnderstandingAnalysisState) -> dict[str, Any]:
        return self.trace_assembler.assemble(state)

    def _should_use_deterministic_share_of_total_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> bool:
        return self.fast_path_policy.should_use_share_of_total(
            state.heuristic_projection or {}
        )

    def _apply_deterministic_share_of_total_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> None:
        self._ensure_heuristic_projection_state(state)
        assert state.heuristic_fallback_request is not None
        fast_path_request = state.heuristic_fallback_request.model_copy(deep=True)
        self.heuristic_fallback_merger.stabilize_share_of_total_request(
            fast_path_request,
            question_text=state.question,
            heuristic_projection=state.heuristic_projection,
        )
        state.llm_candidate = {}
        state.validated_llm_candidate = {}
        state.llm_materialized_request = None
        state.feedback_reranked_request = None
        reason = "deterministic_share_of_total_fast_path"
        state.llm_trace = self.fast_path_policy.llm_trace(reason)
        state.analysis_stage_trace.extend(self.fast_path_policy.analysis_stage_trace(reason))
        state.structured_request = fast_path_request

    def _should_use_deterministic_ranking_display_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> bool:
        return self.fast_path_policy.should_use_ranking_display(
            state.question,
            state.heuristic_projection or {},
        )

    def _apply_deterministic_ranking_display_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> None:
        self._ensure_heuristic_projection_state(state)
        assert state.heuristic_fallback_request is not None
        fast_path_request = state.heuristic_fallback_request.model_copy(deep=True)
        state.llm_candidate = {}
        state.validated_llm_candidate = {}
        state.llm_materialized_request = None
        state.feedback_reranked_request = None
        reason = "deterministic_ranking_display_fast_path"
        state.llm_trace = self.fast_path_policy.llm_trace(reason)
        state.analysis_stage_trace.extend(self.fast_path_policy.analysis_stage_trace(reason))
        state.structured_request = fast_path_request

    def _should_use_deterministic_ambiguous_reason_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> bool:
        self._ensure_heuristic_projection_state(state)
        assert state.heuristic_fallback_request is not None
        request = state.heuristic_fallback_request
        return self.fast_path_policy.should_use_ambiguous_reason(
            is_ambiguous_reason_without_dimension=self._question_is_ambiguous_reason_without_dimension(
                state.question, request
            ),
            request=request,
        )

    def _apply_deterministic_ambiguous_reason_fast_path(
        self, state: UnderstandingAnalysisState
    ) -> None:
        self._ensure_heuristic_projection_state(state)
        assert state.heuristic_fallback_request is not None
        fast_path_request = state.heuristic_fallback_request.model_copy(deep=True)
        state.llm_candidate = {}
        state.validated_llm_candidate = {}
        state.llm_materialized_request = None
        state.feedback_reranked_request = None
        reason = "deterministic_ambiguous_reason_fast_path"
        state.llm_trace = self.fast_path_policy.llm_trace(reason)
        state.analysis_stage_trace.extend(self.fast_path_policy.analysis_stage_trace(reason))
        state.structured_request = fast_path_request

    def build_summary(self, request: StructuredQueryRequest) -> str:
        return self.trace_serialization_service.build_summary(request)

    async def _build_llm_candidate(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        structured_request: StructuredQueryRequest,
        feedback_signal_trace: dict[str, Any] | None = None,
        heuristic_evidence: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self.llm_candidate_runner.build(
            question,
            semantic,
            snapshot,
            structured_request,
            feedback_signal_trace,
            heuristic_evidence,
            llm_service=self.llm_service,
            few_shot_service=self.few_shot_service,
            data_policy_service=self.data_policy_service,
            timeout_seconds=float(self.settings.understanding_llm_timeout_seconds or 0.0),
        )

    def _detect_intent_with_trace(self, question: str) -> tuple[IntentType, list[dict[str, Any]]]:
        return self.intent_detection_policy.detect_with_trace(question)

    def _question_signals_intent(self, question: str, intent: IntentType) -> bool:
        return self.intent_detection_policy.question_signals_intent(question, intent)

    def _slot_names_textually_grounded(
        self,
        question: str,
        slot_items: list[Any],
        names: list[str],
        *,
        include_synonyms: bool = False,
    ) -> bool:
        if not question.strip() or not names:
            return False
        by_name = {
            getattr(item, "name", ""): item for item in slot_items if getattr(item, "name", "")
        }
        for name in names:
            item = by_name.get(name)
            if item is None:
                return False
            terms = [item.name, getattr(item, "display_name", None) or ""]
            if include_synonyms:
                terms.extend(list(getattr(item, "synonyms", []) or []))
            if not any(isinstance(term, str) and term and term in question for term in terms):
                return False
        return True

    def _signals_explicit_comparison(self, question: str) -> bool:
        if any(keyword in question for keyword in ["同比", "环比", "对比", "相比", "和", "与"]):
            return True
        return "比" in question and "占比" not in question

    def _question_has_time_evidence(self, question: str | None) -> bool:
        """Detect whether the user actually expressed a temporal constraint.

        This is a validator for LLM slot adoption, not a time parser. The LLM
        still computes the date range; this only prevents unsupported defaults
        such as inventing "last month" because a metric has default_time_column.
        """
        return self.time_resolver.question_has_time_evidence(question)

    def _question_has_deterministic_time_range(self, question: str | None) -> bool:
        return self.time_resolver.question_has_deterministic_time_range(question)

    def _should_prefer_heuristic_time_range(
        self,
        question_text: str | None,
        heuristic_time_range: Any,
        llm_time_range: Any,
        *,
        overrides: dict[str, str],
    ) -> bool:
        return self.time_resolver.should_prefer_heuristic_time_range(
            question_text,
            heuristic_time_range,
            llm_time_range,
            overrides=overrides,
        )

    def _question_is_ambiguous_reason_without_dimension(
        self,
        question_text: str | None,
        request: StructuredQueryRequest,
    ) -> bool:
        return self.semantic_arbitration_service.question_is_ambiguous_reason_without_dimension(
            question_text,
            request,
        )

    def _question_requires_time_clarification(
        self, question: str, request: StructuredQueryRequest
    ) -> bool:
        return self.time_resolver.question_requires_time_clarification(question, request)

    def _request_has_time_context(self, request: StructuredQueryRequest) -> bool:
        return self.time_resolver.request_has_time_context(request)

    def _arbitrate_semantic_name_list(
        self,
        *,
        current_values: list[str],
        llm_values: list[str],
        question_text: str,
        semantic_items: list[Any],
        candidate_confidence: float,
        slot_confidence: float | None = None,
    ) -> tuple[list[str], str | None]:
        return self.semantic_arbitration_service.arbitrate_name_list(
            current_values=current_values,
            llm_values=llm_values,
            question_text=question_text,
            semantic_items=semantic_items,
            candidate_confidence=candidate_confidence,
            slot_confidence=slot_confidence,
        )

    def _append_uncertainty_driven_clarifications(
        self,
        clarification_questions: list[ClarificationQuestion],
        request: StructuredQueryRequest,
        heuristic_projection: dict[str, Any] | None,
        llm_candidate: dict[str, Any],
        *,
        slot_arbitration: dict[str, dict[str, Any]] | None = None,
        slot_confidence: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        if not heuristic_projection or not llm_candidate:
            return
        existing_keys = {item.key for item in clarification_questions}
        slot_confidence = slot_confidence or {}

        metrics_view = (slot_arbitration or {}).get("metrics", {})
        if (
            "metric" not in existing_keys
            and self.slot_arbitration_view_service.slot_view_has_uncertainty_conflict(
                metrics_view
            )
            and float(slot_confidence.get("metrics", {}).get("score", 0.99)) < 0.75
        ):
            clarification_questions.append(
                ClarificationQuestion(
                    key="metric",
                    question="我识别到了可能不同的核心指标，请确认您这次最关注哪一个？",
                    options=self.slot_arbitration_view_service.slot_view_conflict_options(
                        metrics_view
                    ),
                )
            )
            existing_keys.add("metric")

        dimensions_view = (slot_arbitration or {}).get("dimensions", {})
        if (
            "dimension" not in existing_keys
            and self.slot_arbitration_view_service.slot_view_has_uncertainty_conflict(
                dimensions_view
            )
            and float(slot_confidence.get("dimensions", {}).get("score", 0.99)) < 0.5
        ):
            clarification_questions.append(
                ClarificationQuestion(
                    key="dimension",
                    question="我识别到了可能不同的分析维度，请确认这次最主要的分析切面。",
                    options=self.slot_arbitration_view_service.slot_view_conflict_options(
                        dimensions_view
                    ),
                )
            )
            existing_keys.add("dimension")

        business_object_view = (slot_arbitration or {}).get("business_object", {})
        if (
            "business_object" not in existing_keys
            and self.slot_arbitration_view_service.slot_view_has_uncertainty_conflict(
                business_object_view
            )
            and float(slot_confidence.get("business_object", {}).get("score", 0.99)) < 0.5
        ):
            clarification_questions.append(
                ClarificationQuestion(
                    key="business_object",
                    question="我对本次分析应落在哪个业务主体上还有分歧，请确认主要数据对象。",
                    options=self.slot_arbitration_view_service.slot_view_conflict_options(
                        business_object_view
                    ),
                )
            )
