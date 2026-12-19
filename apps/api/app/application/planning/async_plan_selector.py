from __future__ import annotations

from typing import Any

from app.application.planning.llm_candidate import PlanningLLMCandidateRunner
from app.application.planning.llm_candidate_adopter import PlanningLLMCandidateAdopter
from app.domain.planning.routing_policy import PlanningRoutingPolicy
from app.infrastructure.llm.runtime import LLMService
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningAsyncPlanSelector:
    """Select between rule-based planning and validated LLM planning candidates."""

    def __init__(
        self,
        *,
        routing_policy: PlanningRoutingPolicy,
        llm_candidate_runner: PlanningLLMCandidateRunner,
        llm_candidate_adopter: PlanningLLMCandidateAdopter,
    ) -> None:
        self.routing_policy = routing_policy
        self.llm_candidate_runner = llm_candidate_runner
        self.llm_candidate_adopter = llm_candidate_adopter

    async def select(
        self,
        *,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        baseline_plan: QueryPlan,
        llm_service: LLMService,
        timeout_seconds: float,
    ) -> QueryPlan:
        if self._apply_deterministic_fast_path(request, grounded_context, baseline_plan):
            return baseline_plan

        llm_candidate, llm_trace = await self.llm_candidate_runner.build(
            question,
            request,
            grounded_context,
            semantic,
            baseline_plan,
            llm_service=llm_service,
            timeout_seconds=timeout_seconds,
        )
        if not llm_candidate:
            baseline_plan.planning_signal_trace.append(
                {
                    "code": "llm_plan_candidate_skipped",
                    "source": "llm_planner",
                    "decision": "fallback",
                    "path": baseline_plan.strategy,
                    "provider": llm_trace.get("provider"),
                    "model": llm_trace.get("model"),
                    "reason": llm_trace.get("reason"),
                    "message": "当前未形成可用的 LLM plan candidate，继续沿用 rule-based planning 结果。",
                }
            )
            return baseline_plan

        return self.llm_candidate_adopter.adopt(
            request=request,
            grounded_context=grounded_context,
            semantic=semantic,
            baseline_plan=baseline_plan,
            llm_candidate=llm_candidate,
            llm_trace=llm_trace,
        )

    def _apply_deterministic_fast_path(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        baseline_plan: QueryPlan,
    ) -> bool:
        signal = self._deterministic_fast_path_signal(request, grounded_context, baseline_plan)
        if signal is None:
            return False
        baseline_plan.planning_signal_trace.append(signal)
        return True

    def _deterministic_fast_path_signal(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        baseline_plan: QueryPlan,
    ) -> dict[str, Any] | None:
        if self.routing_policy.should_use_deterministic_share_of_total_plan_fast_path(
            request, grounded_context, baseline_plan
        ):
            return self._fast_path_signal(
                code="deterministic_share_of_total_fast_path",
                path=baseline_plan.strategy,
                model="deterministic-share-of-total",
                message="高置信份额/贡献分析已由结构化 IR 与规则规划完整覆盖，跳过远程 LLM planning。",
            )
        if self.routing_policy.should_use_deterministic_comparison_reason_plan_fast_path(
            request, grounded_context, baseline_plan
        ):
            return self._fast_path_signal(
                code="deterministic_comparison_reason_fast_path",
                path=baseline_plan.strategy,
                model="deterministic-comparison-reason",
                message="高置信变化归因请求已由结构化 comparison IR 与规则规划完整覆盖，跳过远程 LLM planning。",
            )
        if self.routing_policy.should_use_deterministic_ranking_display_plan_fast_path(
            request, grounded_context, baseline_plan
        ):
            return self._fast_path_signal(
                code="deterministic_ranking_display_fast_path",
                path=baseline_plan.strategy,
                model="deterministic-ranking-display",
                message="高置信多指标排名展示已由结构化 ranking IR 与规则规划完整覆盖，跳过远程 LLM planning。",
            )
        return None

    @staticmethod
    def _fast_path_signal(
        *,
        code: str,
        path: str,
        model: str,
        message: str,
    ) -> dict[str, Any]:
        return {
            "code": code,
            "source": "rule_based_planner",
            "decision": "selected",
            "path": path,
            "provider": "heuristic_fast_path",
            "model": model,
            "message": message,
        }
