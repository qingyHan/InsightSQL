from __future__ import annotations

import logging
from typing import Any

from app.application.planning.async_plan_selector import PlanningAsyncPlanSelector
from app.application.planning.llm_candidate import (  # noqa: E402
    PlanningLLMCandidateParser,
    PlanningLLMCandidateRunner,
)
from app.application.planning.llm_candidate_adopter import (  # noqa: E402
    PlanningLLMCandidateAdopter,
)
from app.application.planning.logical_plan_analysis import (  # noqa: E402
    PlanningLogicalPlanAnalyzer,
)
from app.application.planning.query_plan_workflow import (  # noqa: E402
    PlanningQueryPlanWorkflow,
)
from app.core.config import get_settings  # noqa: E402
from app.domain.planning.compiler_risk_policy import PlanningCompilerRiskPolicy  # noqa: E402
from app.domain.planning.llm_candidate_normalizer import (  # noqa: E402
    PlanningLLMCandidateNormalizer,
)
from app.domain.planning.llm_logical_plan_materializer import (  # noqa: E402
    PlanningLLMLogicalPlanMaterializer,
)
from app.domain.planning.llm_logical_step_deriver import (  # noqa: E402
    PlanningLLMLogicalStepDeriver,
)
from app.domain.planning.llm_plan_step_materializer import (  # noqa: E402
    PlanningLLMPlanStepMaterializer,
)
from app.domain.planning.logical_plan_guard_flag_builder import (
    LogicalPlanGuardFlagBuilder,  # noqa: E402
    LogicalPlanGuardFlagDependencies,  # noqa: E402
)
from app.domain.planning.logical_plan_join_validator import (  # noqa: E402
    PlanningLogicalPlanJoinValidator,
)
from app.domain.planning.logical_plan_validator import (  # noqa: E402
    LogicalPlanValidator,
    LogicalPlanValidatorDependencies,
)
from app.domain.planning.plan_contract import (  # noqa: E402
    PlanContractService,  # noqa: E402 - environment setup required before project imports
)
from app.domain.planning.plan_step_contract_policy import PlanningStepContractPolicy  # noqa: E402
from app.domain.planning.planning_signal_trace_builder import (  # noqa: E402
    PlanningSignalTraceBuilder,
)
from app.domain.planning.risk_flag_builder import PlanningRiskFlagBuilder  # noqa: E402
from app.domain.planning.routing_policy import PlanningRoutingPolicy  # noqa: E402
from app.domain.planning.rule_logical_plan_builder import (  # noqa: E402
    PlanningRuleLogicalPlanBuilder,
)
from app.domain.planning.rule_query_plan_builder import (  # noqa: E402
    PlanningRuleQueryPlanBuilder,
)
from app.domain.planning.understanding_guardrail_policy import (  # noqa: E402
    PlanningUnderstandingGuardrailPolicy,
)
from app.domain.semantic.grounding_service import (  # noqa: E402
    GroundingService,  # noqa: E402 - environment setup required before project imports
)
from app.domain.semantic.join_path_policy import JoinPathPolicy  # noqa: E402
from app.infrastructure.llm.runtime import (  # noqa: E402
    LLMService,  # noqa: E402 - environment setup required before project imports
)
from app.models.query_contracts import (
    LogicalPlan,
    PlanStep,
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

logger = logging.getLogger(__name__)


class PlanningService:
    _COMPILER_SUPPORTED_NODE_TYPES = {
        "scan",
        "join",
        "filter",
        "aggregate",
        "group_by",
        "having",
        "compare",
        "sort",
        "limit",
        "window",
        "cte",
        "subquery",
    }
    _ALLOWED_LLM_LOGICAL_NODE_TYPES = _COMPILER_SUPPORTED_NODE_TYPES | {"cte", "subquery"}

    def __init__(self, *, llm_service: LLMService | None = None) -> None:
        self.settings = get_settings()
        self.llm_service = llm_service or LLMService()
        self._grounding_service = GroundingService()
        self.join_path_policy = JoinPathPolicy()
        self.llm_candidate_normalizer = PlanningLLMCandidateNormalizer(self.join_path_policy)
        self.plan_step_contract_policy = PlanningStepContractPolicy()
        self.plan_contract_service = PlanContractService(
            dependency_contract_normalizer=(
                self.llm_candidate_normalizer.normalize_dependency_contract
            )
        )
        self.llm_candidate_parser = PlanningLLMCandidateParser(self.llm_candidate_normalizer)
        self.llm_candidate_runner = PlanningLLMCandidateRunner(self.llm_candidate_parser)
        self.logical_plan_join_validator = PlanningLogicalPlanJoinValidator(self.join_path_policy)
        self.llm_logical_plan_materializer = PlanningLLMLogicalPlanMaterializer(
            self.llm_candidate_normalizer,
            self.join_path_policy,
            join_validator=self.logical_plan_join_validator,
        )
        self.llm_logical_step_deriver = PlanningLLMLogicalStepDeriver(
            self.llm_candidate_normalizer
        )
        self.llm_plan_step_materializer = PlanningLLMPlanStepMaterializer(
            self.llm_candidate_normalizer,
            self.plan_step_contract_policy,
        )
        self.understanding_guardrail_policy = PlanningUnderstandingGuardrailPolicy()
        self.rule_logical_plan_builder = PlanningRuleLogicalPlanBuilder(
            normalizer=self.llm_candidate_normalizer,
            step_contract_policy=self.plan_step_contract_policy,
            understanding_guardrail_policy=self.understanding_guardrail_policy,
        )
        self.planning_signal_trace_builder = PlanningSignalTraceBuilder(
            self.understanding_guardrail_policy
        )
        self.routing_policy = PlanningRoutingPolicy(self.understanding_guardrail_policy)
        self.rule_query_plan_builder = PlanningRuleQueryPlanBuilder(
            routing_policy=self.routing_policy,
            step_contract_policy=self.plan_step_contract_policy,
            planning_signal_trace_builder=self.planning_signal_trace_builder,
            understanding_guardrail_policy=self.understanding_guardrail_policy,
        )
        self.compiler_risk_policy = PlanningCompilerRiskPolicy()
        self.risk_flag_builder = PlanningRiskFlagBuilder(self.compiler_risk_policy)
        self.logical_plan_validator = LogicalPlanValidator(
            dependencies=self._build_logical_plan_validator_dependencies()
        )
        self.logical_plan_guard_flag_builder = LogicalPlanGuardFlagBuilder(
            dependencies=self._build_logical_plan_guard_flag_dependencies(),
            understanding_guardrail_policy=self.understanding_guardrail_policy,
        )
        self.logical_plan_analyzer = PlanningLogicalPlanAnalyzer(
            rule_logical_plan_builder=self.rule_logical_plan_builder,
            guard_builder_provider=lambda: self._build_logical_plan_guard_flags,
            logical_plan_validator=self.logical_plan_validator,
        )
        self.llm_candidate_adopter = PlanningLLMCandidateAdopter(
            llm_logical_plan_materializer=self.llm_logical_plan_materializer,
            llm_logical_step_deriver=self.llm_logical_step_deriver,
            llm_plan_step_materializer=self.llm_plan_step_materializer,
            step_contract_policy=self.plan_step_contract_policy,
            logical_plan_analyzer=self.logical_plan_analyzer,
        )
        self.async_plan_selector = PlanningAsyncPlanSelector(
            routing_policy=self.routing_policy,
            llm_candidate_runner=self.llm_candidate_runner,
            llm_candidate_adopter=self.llm_candidate_adopter,
        )
        self.query_plan_workflow = PlanningQueryPlanWorkflow(
            rule_query_plan_builder=self.rule_query_plan_builder,
            logical_plan_analyzer=self.logical_plan_analyzer,
            async_plan_selector=self.async_plan_selector,
            llm_candidate_runner=self.llm_candidate_runner,
            llm_service_provider=lambda: self.llm_service,
            timeout_seconds_provider=lambda: float(
                self.settings.planning_llm_timeout_seconds or 0.0
            ),
        )

    def _build_logical_plan_validator_dependencies(self) -> LogicalPlanValidatorDependencies:
        return LogicalPlanValidatorDependencies(
            allowed_node_types=set(self._ALLOWED_LLM_LOGICAL_NODE_TYPES),
            join_validator=self.logical_plan_join_validator,
        )

    def _build_logical_plan_guard_flag_dependencies(self) -> LogicalPlanGuardFlagDependencies:
        return LogicalPlanGuardFlagDependencies.from_contract_service(
            self.plan_contract_service,
            compiler_supported_node_types=set(self._COMPILER_SUPPORTED_NODE_TYPES),
        )

    def ground_schema(
        self,
        question: str,
        request: StructuredQueryRequest,
        snapshot: dict[str, Any],
        semantic: SemanticConfig,
        *,
        token_budget: int = 8192,
    ) -> dict[str, Any]:
        return self._grounding_service.ground_schema(
            question,
            request,
            snapshot,
            semantic,
            token_budget=token_budget,
        )

    def build_grounding_evidence(
        self,
        question: str,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        *,
        role_scope_trace: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return self._grounding_service.build_grounding_evidence(
            question,
            request,
            semantic,
            grounded_context,
            role_scope_trace=role_scope_trace,
        )

    def build_query_plan(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> QueryPlan:
        return self.query_plan_workflow.build_query_plan(
            question,
            request,
            grounded_context,
            semantic,
        )

    def build_logical_plan(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> LogicalPlan | None:
        """返回与 QueryPlan 对齐的 logical plan，供同步流程复用。"""
        query_plan = self.build_query_plan(question, request, grounded_context, semantic)
        return query_plan.logical_plan

    async def build_query_plan_async(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> QueryPlan:
        return await self.query_plan_workflow.build_query_plan_async(
            question,
            request,
            grounded_context,
            semantic,
        )

    async def build_logical_plan_async(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> LogicalPlan | None:
        """异步返回计划后的 logical plan（用于纯 operator-level 场景）。"""
        query_plan = await self.build_query_plan_async(
            question, request, grounded_context, semantic
        )
        if query_plan.logical_plan is not None:
            return query_plan.logical_plan
        return self._build_logical_plan(
            request,
            grounded_context,
            query_plan.steps,
            semantic,
            strategy=query_plan.strategy,
        )

    def build_planning_risk_flags(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        query_plan: QueryPlan,
    ) -> list[dict[str, Any]]:
        return self.risk_flag_builder.build(request, grounded_context, query_plan)

    def refresh_logical_plan_analysis(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        query_plan: QueryPlan,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None = None,
    ) -> None:
        self.logical_plan_analyzer.refresh(
            request,
            grounded_context,
            query_plan.logical_plan,
            semantic,
            sql_draft,
        )

    def _build_logical_plan(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        steps: list[PlanStep],
        semantic: SemanticConfig,
        *,
        strategy: str,
    ) -> LogicalPlan:
        return self.logical_plan_analyzer.build(
            request,
            grounded_context,
            steps,
            semantic,
            strategy=strategy,
        )

    def _compute_logical_plan_guard_flags(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        logical_plan: LogicalPlan,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None = None,
    ) -> list[dict[str, Any]]:
        return self.logical_plan_analyzer.compute_guard_flags(
            request,
            grounded_context,
            logical_plan,
            semantic,
            sql_draft,
        )

    def _build_logical_plan_guard_flags(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        logical_plan: LogicalPlan,
        semantic: SemanticConfig | None = None,
        sql_draft: SqlDraft | None = None,
    ) -> list[dict[str, Any]]:
        return self.logical_plan_guard_flag_builder.build(
            request,
            grounded_context,
            logical_plan,
            semantic=semantic,
            sql_draft=sql_draft,
        )

    def _validate_logical_plan(
        self,
        logical_plan: LogicalPlan,
        grounded_context: dict[str, Any] | None = None,
    ) -> list[str]:
        return self.logical_plan_analyzer.validate(
            logical_plan,
            grounded_context=grounded_context,
        )

    def collect_execution_feedback(
        self,
        session_id: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        original_plan: QueryPlan,
        repair_attempts: list[dict[str, Any]],
        final_draft: Any,
        final_result: Any,
    ) -> None:
        """接收调度器/执行层反馈，将由执行修复或最终验证推导出的正确逻辑结构保存到长期经验库中。"""
        if not repair_attempts or final_result.status != "success":
            return

        # 提取关键策略漂移
        last_strategy = repair_attempts[-1].get("strategy")
        if last_strategy and original_plan.strategy != last_strategy:
            logger.info(
                f"Execution feedback collected (Session {session_id}): "
                f"Planning strategy drift logged: {original_plan.strategy} -> {last_strategy}"
            )
            # 在实际业务中，这里会把 (request.intent_type, original_plan.strategy, last_strategy)
            # 的特征向量写入向量库，供后续 build_query_plan 时在 Few-shot Retrieval 阶段进行对齐
            # 当前演示阶段通过打印日志和规划轨迹接入
            if getattr(original_plan, "planning_signal_trace", None) is not None:
                original_plan.planning_signal_trace.append(
                    {
                        "code": "execution_feedback_drift_recorded",
                        "source": "execution_feedback",
                        "decision": "drift_learned",
                        "path": last_strategy,
                        "message": f"成功学习执行层修正式反馈策略：{original_plan.strategy} 修正为 {last_strategy}",
                    }
                )
