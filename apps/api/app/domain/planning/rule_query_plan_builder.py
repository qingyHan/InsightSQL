from __future__ import annotations

from typing import Any

from app.domain.planning.plan_step_contract_policy import PlanningStepContractPolicy
from app.domain.planning.planning_signal_trace_builder import PlanningSignalTraceBuilder
from app.domain.planning.routing_policy import PlanningRoutingPolicy
from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    PlanStep,
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningRuleQueryPlanBuilder:
    """Build the deterministic rule-based QueryPlan before logical-plan analysis."""

    def __init__(
        self,
        *,
        routing_policy: PlanningRoutingPolicy | None = None,
        step_contract_policy: PlanningStepContractPolicy | None = None,
        planning_signal_trace_builder: PlanningSignalTraceBuilder | None = None,
        understanding_guardrail_policy: PlanningUnderstandingGuardrailPolicy | None = None,
    ) -> None:
        self.understanding_guardrail_policy = (
            understanding_guardrail_policy or PlanningUnderstandingGuardrailPolicy()
        )
        self.routing_policy = routing_policy or PlanningRoutingPolicy(
            self.understanding_guardrail_policy
        )
        self.step_contract_policy = step_contract_policy or PlanningStepContractPolicy()
        self.planning_signal_trace_builder = (
            planning_signal_trace_builder
            or PlanningSignalTraceBuilder(self.understanding_guardrail_policy)
        )

    def build(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
    ) -> QueryPlan:
        decomposition_score = self.routing_policy.decomposition_score(question, request)
        route_score = self.routing_policy.route_score(
            request,
            grounded_context,
            decomposition_score,
        )
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        suppress_comparison_step = (
            self.understanding_guardrail_policy.should_suppress_comparison_step(
                request,
                low_confidence_slots,
            )
        )
        suppress_comparison_rollup = (
            self.understanding_guardrail_policy.should_suppress_comparison_rollup(
                request,
                low_confidence_slots,
            )
        )
        suppress_drilldown_expansion = (
            self.understanding_guardrail_policy.should_suppress_drilldown_expansion(
                request,
                low_confidence_slots,
            )
        )
        suppress_window_ranking = (
            self.understanding_guardrail_policy.should_suppress_window_ranking(
                request,
                low_confidence_slots,
            )
        )
        period_change_filter_in_main = self._has_period_change_metric_filter(request)
        explicit_drilldown_target = self._resolve_explicit_drilldown_target(request, semantic)
        aggregate_target_dimension = self._resolve_aggregate_target_dimension(
            question, request, semantic
        )
        drilldown_stop_dimension = aggregate_target_dimension or explicit_drilldown_target
        steps = [
            PlanStep(
                step_id="main",
                name="主查询",
                goal="返回核心业务结果",
                step_type="main",
                time_range=request.time_range,
            )
        ]

        if (
            request.comparison_basis
            and request.time_range
            and not suppress_comparison_step
            and not period_change_filter_in_main
        ):
            steps.append(
                PlanStep(
                    step_id="comparison",
                    name="对比查询",
                    goal="生成同比或环比基线",
                    step_type="comparison",
                    depends_on=["main"],
                    time_range=request.time_range,
                )
            )
            if (
                self.understanding_guardrail_policy.requires_comparison_rollup(request)
                and not suppress_comparison_rollup
            ):
                steps.append(
                    PlanStep(
                        step_id="comparison_rollup_1",
                        name="变化拆解",
                        goal="对当前结果和对比基线做维度级变化拆解",
                        step_type="comparison_rollup",
                        depends_on=["main", "comparison"],
                        binding_dimensions=request.dimensions[:1],
                        target_dimension=request.dimensions[0] if request.dimensions else None,
                        time_range=request.time_range,
                    )
                )

        should_expand_drilldown = bool(
            request.dimensions
            and not suppress_drilldown_expansion
            and (
                (
                    decomposition_score >= 2
                    and self._has_drilldown_expansion_cue(question, request)
                )
                or explicit_drilldown_target is not None
                or aggregate_target_dimension is not None
            )
        )
        if should_expand_drilldown:
            drilldown_steps = self._build_drilldown_steps(
                request,
                semantic,
                stop_at_dimension=drilldown_stop_dimension,
            )
            steps.extend(drilldown_steps)
            if aggregate_target_dimension:
                aggregate_source_step_id = (
                    drilldown_steps[-1].step_id if drilldown_steps else "main"
                )
                steps.append(
                    PlanStep(
                        step_id="aggregate_1",
                        name="贡献汇总",
                        goal=f"汇总 {aggregate_target_dimension} 对核心指标的贡献占比",
                        step_type="aggregate",
                        depends_on=[aggregate_source_step_id],
                        binding_dimensions=[aggregate_target_dimension],
                        target_dimension=aggregate_target_dimension,
                        time_range=request.time_range,
                    )
                )

        self._ensure_step_dependency_contracts(steps)
        strategy = "single_sql" if len(steps) == 1 else "multi_step"
        explanation = (
            "问题结构较简单，优先保持单 SQL。"
            if strategy == "single_sql"
            else "问题涉及对比或解释型目标，采用多步规划以提高稳定性。"
        )
        planning_signal_trace = self.planning_signal_trace_builder.build(
            request,
            grounded_context,
            decomposition_score=decomposition_score,
            route_score=route_score,
            strategy=strategy,
            low_confidence_slots=low_confidence_slots,
            suppress_comparison_step=suppress_comparison_step,
            suppress_comparison_rollup=suppress_comparison_rollup,
            suppress_drilldown_expansion=suppress_drilldown_expansion,
            suppress_window_ranking=suppress_window_ranking,
            explicit_drilldown_target=explicit_drilldown_target,
            aggregate_target_dimension=aggregate_target_dimension,
            period_change_filter_in_main=period_change_filter_in_main,
        )
        explanation = (
            self.understanding_guardrail_policy.augment_explanation_with_understanding_uncertainty(
                explanation,
                request,
                low_confidence_slots,
                suppress_comparison_step=suppress_comparison_step,
                suppress_comparison_rollup=suppress_comparison_rollup,
                suppress_drilldown_expansion=suppress_drilldown_expansion,
                suppress_window_ranking=suppress_window_ranking,
            )
        )
        return QueryPlan(
            decomposition_score=decomposition_score,
            route_score=route_score,
            strategy=strategy,
            explanation=explanation,
            steps=steps,
            planning_signal_trace=planning_signal_trace,
        )

    def _ensure_step_dependency_contracts(self, steps: list[PlanStep]) -> None:
        for step in steps:
            if not isinstance(step.metadata, dict):
                step.metadata = {}
            if step.depends_on and not step.metadata.get("dependency_contract"):
                step.metadata["dependency_contract"] = (
                    self.step_contract_policy.default_step_dependency_contract(
                        step_type=step.step_type,
                        depends_on=list(step.depends_on),
                        binding_dimensions=list(step.binding_dimensions),
                        target_dimension=step.target_dimension,
                    )
                )

    def _build_drilldown_steps(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        *,
        stop_at_dimension: str | None = None,
    ) -> list[PlanStep]:
        drilldown_chain = self._resolve_drilldown_chain(request, semantic)
        if stop_at_dimension and stop_at_dimension in drilldown_chain:
            stop_index = drilldown_chain.index(stop_at_dimension)
            drilldown_chain = drilldown_chain[: stop_index + 1]
        if len(drilldown_chain) <= 1:
            return []

        steps: list[PlanStep] = []
        ancestor_step_ids = ["main"]
        ancestor_dimensions = [drilldown_chain[0]]
        for index, target_dimension in enumerate(drilldown_chain[1:], start=1):
            steps.append(
                PlanStep(
                    step_id=f"drilldown_{index}",
                    name=f"归因下钻-{index}",
                    goal=f"沿分析链继续按 {target_dimension} 下钻",
                    step_type="drilldown",
                    depends_on=list(ancestor_step_ids),
                    binding_dimensions=list(ancestor_dimensions),
                    target_dimension=target_dimension,
                    time_range=request.time_range,
                )
            )
            ancestor_step_ids.append(f"drilldown_{index}")
            ancestor_dimensions.append(target_dimension)
        return steps

    def _resolve_drilldown_chain(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> list[str]:
        primary_dimension = request.dimensions[0] if request.dimensions else None
        metric_name = request.metrics[0] if request.metrics else None
        if metric_name and primary_dimension:
            for rule in semantic.drilldown_rules:
                if rule.metric_name != metric_name or primary_dimension not in rule.dimensions:
                    continue
                dimension_index = rule.dimensions.index(primary_dimension)
                return rule.dimensions[dimension_index:]

        if not primary_dimension:
            return []

        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        chain = [primary_dimension]
        visited = {primary_dimension}
        current = dimension_map.get(primary_dimension)
        while current and current.drilldown_to:
            next_dimension = next(
                (item for item in current.drilldown_to if item not in visited), None
            )
            if not next_dimension:
                break
            chain.append(next_dimension)
            visited.add(next_dimension)
            current = dimension_map.get(next_dimension)
        return chain

    def _resolve_aggregate_target_dimension(
        self,
        question: str,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> str | None:
        explicit_drilldown_target = self._resolve_explicit_drilldown_target(request, semantic)
        primary_dimension = request.dimensions[0] if request.dimensions else None
        drilldown_chain = self._resolve_drilldown_chain(request, semantic)

        if request.aggregation_mode == "share_of_total":
            if explicit_drilldown_target and explicit_drilldown_target != primary_dimension:
                return explicit_drilldown_target
            if not self._requires_aggregate_rollup(question):
                return None
        if request.evidence_expectation == "strict" and explicit_drilldown_target:
            if explicit_drilldown_target != primary_dimension:
                return explicit_drilldown_target
            if len(drilldown_chain) <= 1:
                return primary_dimension
            return drilldown_chain[1]

        if not self._requires_aggregate_rollup(question):
            return None
        if explicit_drilldown_target and explicit_drilldown_target != primary_dimension:
            return explicit_drilldown_target
        if len(drilldown_chain) <= 1:
            return primary_dimension

        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        lowered_question = question.lower()
        for dimension_name in drilldown_chain[1:]:
            dimension = dimension_map.get(dimension_name)
            synonyms = []
            if dimension:
                synonyms = [dimension.display_name or "", *dimension.synonyms, dimension.column]
            candidates = [dimension_name, *synonyms]
            if any(candidate and candidate.lower() in lowered_question for candidate in candidates):
                return dimension_name
        return drilldown_chain[1]

    @staticmethod
    def _requires_aggregate_rollup(question: str) -> bool:
        return any(keyword in question for keyword in ["贡献", "构成", "汇总", "主要由哪些"])

    def _has_drilldown_expansion_cue(
        self, question: str, request: StructuredQueryRequest
    ) -> bool:
        reasoning_cue = any(
            keyword in question
            for keyword in [
                "原因",
                "为什么",
                "贡献",
                "构成",
                "归因",
                "拖累",
                "继续",
                "再按",
                "展开",
            ]
        )
        if request.intent_type == IntentType.REASON:
            return True
        if request.intent_type == IntentType.ANOMALY:
            if self._has_period_change_metric_filter(request) and not reasoning_cue:
                return False
            return reasoning_cue
        return reasoning_cue

    @staticmethod
    def _has_period_change_metric_filter(request: StructuredQueryRequest) -> bool:
        for item in request.metric_filters:
            value = str(getattr(item, "value", "") or "").strip().lower()
            if value in {
                "previous_period",
                "previous",
                "prior_period",
                "baseline_period",
                "last_period",
                "上期",
                "上一期",
                "上一周期",
                "上个周期",
                "上月",
                "上个月",
            }:
                return True
        return False

    def _resolve_explicit_drilldown_target(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> str | None:
        target_dimension = str(request.drilldown_target or "").strip()
        if not target_dimension or not request.dimensions:
            return None
        if target_dimension in request.dimensions:
            return None
        chain = self._resolve_drilldown_chain(request, semantic)
        if target_dimension in chain:
            return target_dimension
        available_dimensions = {dimension.name for dimension in semantic.dimensions}
        if target_dimension in available_dimensions:
            return target_dimension
        return None
