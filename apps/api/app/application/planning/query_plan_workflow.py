"""Query plan workflow owner for planning application service."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.application.planning.async_plan_selector import PlanningAsyncPlanSelector
from app.application.planning.llm_candidate import PlanningLLMCandidateRunner
from app.application.planning.logical_plan_analysis import PlanningLogicalPlanAnalyzer
from app.domain.planning.rule_query_plan_builder import PlanningRuleQueryPlanBuilder
from app.infrastructure.llm.runtime import LLMService
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningQueryPlanWorkflow:
    """Builds rule query plans and coordinates async LLM planning selection."""

    def __init__(
        self,
        *,
        rule_query_plan_builder: PlanningRuleQueryPlanBuilder,
        logical_plan_analyzer: PlanningLogicalPlanAnalyzer,
        async_plan_selector: PlanningAsyncPlanSelector,
        llm_candidate_runner: PlanningLLMCandidateRunner,
        llm_service_provider: Callable[[], LLMService],
        timeout_seconds_provider: Callable[[], float],
    ) -> None:
        self._rule_query_plan_builder = rule_query_plan_builder
        self._logical_plan_analyzer = logical_plan_analyzer
        self._async_plan_selector = async_plan_selector
        self._llm_candidate_runner = llm_candidate_runner
        self._llm_service_provider = llm_service_provider
        self._timeout_seconds_provider = timeout_seconds_provider

    def build_query_plan(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> QueryPlan:
        query_plan = self._rule_query_plan_builder.build(
            question,
            request,
            grounded_context,
            semantic,
        )
        logical_plan = self._logical_plan_analyzer.build(
            request,
            grounded_context,
            query_plan.steps,
            semantic,
            strategy=query_plan.strategy,
        )
        return query_plan.model_copy(update={"logical_plan": logical_plan})

    async def build_query_plan_async(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> QueryPlan:
        baseline_plan = self.build_query_plan(question, request, grounded_context, semantic)
        return await self._async_plan_selector.select(
            question=question,
            request=request,
            grounded_context=grounded_context,
            semantic=semantic,
            baseline_plan=baseline_plan,
            llm_service=self._llm_service_provider(),
            timeout_seconds=self._timeout_seconds(),
        )

    async def build_llm_candidate_async(
        self,
        *,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        baseline_plan: QueryPlan,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        return await self._llm_candidate_runner.build(
            question,
            request,
            grounded_context,
            semantic,
            baseline_plan,
            llm_service=self._llm_service_provider(),
            timeout_seconds=self._timeout_seconds(),
        )

    def _timeout_seconds(self) -> float:
        return float(self._timeout_seconds_provider() or 0.0)
