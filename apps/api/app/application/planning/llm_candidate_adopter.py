from __future__ import annotations

from typing import Any

from app.application.planning.logical_plan_analysis import PlanningLogicalPlanAnalyzer
from app.domain.planning.llm_logical_plan_materializer import (
    PlanningLLMLogicalPlanMaterializer,
)
from app.domain.planning.llm_logical_step_deriver import PlanningLLMLogicalStepDeriver
from app.domain.planning.llm_plan_step_materializer import PlanningLLMPlanStepMaterializer
from app.domain.planning.plan_step_contract_policy import PlanningStepContractPolicy
from app.models.enums import IntentType
from app.models.query_contracts import (
    LogicalPlan,
    PlanStep,
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningLLMCandidateAdopter:
    """Adopt a validated LLM planning candidate into a QueryPlan."""

    def __init__(
        self,
        *,
        llm_logical_plan_materializer: PlanningLLMLogicalPlanMaterializer,
        llm_logical_step_deriver: PlanningLLMLogicalStepDeriver,
        llm_plan_step_materializer: PlanningLLMPlanStepMaterializer,
        step_contract_policy: PlanningStepContractPolicy,
        logical_plan_analyzer: PlanningLogicalPlanAnalyzer,
    ) -> None:
        self.llm_logical_plan_materializer = llm_logical_plan_materializer
        self.llm_logical_step_deriver = llm_logical_step_deriver
        self.llm_plan_step_materializer = llm_plan_step_materializer
        self.step_contract_policy = step_contract_policy
        self.logical_plan_analyzer = logical_plan_analyzer

    def adopt(
        self,
        *,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        baseline_plan: QueryPlan,
        llm_candidate: dict[str, Any],
        llm_trace: dict[str, Any],
    ) -> QueryPlan:
        llm_notes = self._candidate_notes(llm_candidate)
        baseline_has_substantive_multistep = self._baseline_has_substantive_multistep(
            request, baseline_plan
        )
        candidate_strategy = self._candidate_strategy(
            llm_candidate,
            baseline_plan=baseline_plan,
            baseline_has_substantive_multistep=baseline_has_substantive_multistep,
        )
        llm_logical_plan, logical_plan_errors = self._materialize_llm_logical_plan(
            llm_candidate,
            request=request,
            grounded_context=grounded_context,
            semantic=semantic,
            strategy=candidate_strategy,
            notes=llm_notes,
        )

        materialized_steps, materialize_errors = self.llm_plan_step_materializer.materialize(
            llm_candidate, request, semantic
        )
        step_derivation_errors: list[str] = []
        steps_derived_from_logical_plan = False
        if materialize_errors and llm_logical_plan is not None:
            materialized_steps, step_derivation_errors = self.llm_logical_step_deriver.derive(
                llm_logical_plan,
                request=request,
            )
            if not step_derivation_errors:
                materialize_errors = []
                steps_derived_from_logical_plan = True
        if materialize_errors:
            validation_errors = list(materialize_errors)
            if step_derivation_errors:
                validation_errors.extend(step_derivation_errors)
            baseline_plan.planning_signal_trace.append(
                {
                    "code": "llm_plan_candidate_fallback",
                    "source": "llm_planner",
                    "decision": "fallback",
                    "path": baseline_plan.strategy,
                    "provider": llm_trace.get("provider"),
                    "model": llm_trace.get("model"),
                    "validation_errors": validation_errors,
                    "message": "LLM plan candidate 未通过 step 校验，且无法从 logical_plan 反推出稳定 step，当前回退到 rule-based planning。",
                }
            )
            return baseline_plan

        self._ensure_step_dependency_contracts(materialized_steps)
        strategy = self._selected_strategy(
            llm_candidate,
            materialized_steps=materialized_steps,
            baseline_plan=baseline_plan,
            baseline_has_substantive_multistep=baseline_has_substantive_multistep,
        )
        explanation = (
            f"{baseline_plan.explanation} LLM 规划候选已通过校验，当前优先采用其 step 编排。"
            if baseline_plan.explanation
            else "LLM 规划候选已通过校验，当前优先采用其 step 编排。"
        )
        planning_signal_trace = self._build_selected_trace(
            baseline_plan=baseline_plan,
            llm_candidate=llm_candidate,
            llm_trace=llm_trace,
            materialized_steps=materialized_steps,
            strategy=strategy,
            llm_notes=llm_notes,
            steps_derived_from_logical_plan=steps_derived_from_logical_plan,
        )
        if llm_logical_plan is not None:
            selected_logical_plan = llm_logical_plan
            planning_signal_trace.append(
                {
                    "code": "llm_logical_plan_selected",
                    "source": "llm_planner",
                    "decision": "selected",
                    "path": strategy,
                    "provider": llm_trace.get("provider"),
                    "model": llm_trace.get("model"),
                    "root_node_id": llm_logical_plan.root_node_id,
                    "node_count": len(llm_logical_plan.nodes),
                    "message": "LLM planning candidate 已提供并接管 logical_plan operator-level 结构。",
                }
            )
        else:
            selected_logical_plan = self._build_rule_logical_plan(
                request,
                grounded_context,
                materialized_steps,
                semantic,
                strategy=strategy,
            )
            if logical_plan_errors:
                planning_signal_trace.append(
                    {
                        "code": "llm_logical_plan_fallback",
                        "source": "llm_planner",
                        "decision": "fallback",
                        "path": strategy,
                        "provider": llm_trace.get("provider"),
                        "model": llm_trace.get("model"),
                        "validation_errors": logical_plan_errors,
                        "message": "LLM logical_nodes 未通过校验，当前继续沿用 rule-based logical_plan。",
                    }
                )
        planning_signal_trace.extend(
            self._operator_hint_signals(materialized_steps, strategy=strategy)
        )
        return QueryPlan(
            decomposition_score=baseline_plan.decomposition_score,
            route_score=max(baseline_plan.route_score, int(llm_trace.get("route_score", 0) or 0)),
            strategy=strategy,
            explanation=explanation,
            steps=materialized_steps,
            planning_signal_trace=planning_signal_trace,
            logical_plan=selected_logical_plan,
        )

    @staticmethod
    def _candidate_notes(candidate: dict[str, Any]) -> list[str]:
        return [
            str(item).strip()
            for item in candidate.get("notes", [])
            if isinstance(item, str) and str(item).strip()
        ]

    @staticmethod
    def _baseline_has_substantive_multistep(
        request: StructuredQueryRequest,
        baseline_plan: QueryPlan,
    ) -> bool:
        return any(
            step.step_type in {"comparison", "comparison_rollup"}
            or (
                step.step_type == "drilldown"
                and request.intent_type in {IntentType.REASON, IntentType.ANOMALY}
            )
            for step in baseline_plan.steps
        )

    @staticmethod
    def _candidate_strategy(
        candidate: dict[str, Any],
        *,
        baseline_plan: QueryPlan,
        baseline_has_substantive_multistep: bool,
    ) -> str:
        llm_strategy_raw = str(candidate.get("strategy") or "").strip()
        if llm_strategy_raw == "single_sql" and baseline_has_substantive_multistep:
            return baseline_plan.strategy
        return llm_strategy_raw or baseline_plan.strategy

    @staticmethod
    def _selected_strategy(
        candidate: dict[str, Any],
        *,
        materialized_steps: list[PlanStep],
        baseline_plan: QueryPlan,
        baseline_has_substantive_multistep: bool,
    ) -> str:
        strategy = str(
            candidate.get("strategy")
            or ("single_sql" if len(materialized_steps) == 1 else "multi_step")
        ).strip()
        if strategy not in {"single_sql", "multi_step"}:
            strategy = "single_sql" if len(materialized_steps) == 1 else "multi_step"
        if strategy == "single_sql" and len(materialized_steps) > 1:
            strategy = "multi_step"
        if strategy == "single_sql" and baseline_has_substantive_multistep:
            return baseline_plan.strategy
        return strategy

    def _materialize_llm_logical_plan(
        self,
        candidate: dict[str, Any],
        *,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        strategy: str,
        notes: list[str],
    ) -> tuple[LogicalPlan | None, list[str]]:
        logical_plan, errors = self.llm_logical_plan_materializer.materialize(
            candidate,
            request=request,
            grounded_context=grounded_context,
            semantic=semantic,
            strategy=strategy,
            notes=notes,
        )
        if logical_plan is None:
            return None, errors
        self.logical_plan_analyzer.refresh(
            request=request,
            grounded_context=grounded_context,
            logical_plan=logical_plan,
            semantic=semantic,
        )
        if logical_plan.validation_errors:
            errors.extend(logical_plan.validation_errors)
            return None, errors
        return logical_plan, []

    def _build_rule_logical_plan(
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

    @staticmethod
    def _build_selected_trace(
        *,
        baseline_plan: QueryPlan,
        llm_candidate: dict[str, Any],
        llm_trace: dict[str, Any],
        materialized_steps: list[PlanStep],
        strategy: str,
        llm_notes: list[str],
        steps_derived_from_logical_plan: bool,
    ) -> list[dict[str, Any]]:
        llm_confidence = llm_candidate.get("confidence")
        selected_signal = {
            "code": "llm_plan_candidate_selected",
            "source": "llm_planner",
            "decision": "selected",
            "path": strategy,
            "provider": llm_trace.get("provider"),
            "model": llm_trace.get("model"),
            "step_ids": [step.step_id for step in materialized_steps],
            "llm_confidence": round(float(llm_confidence), 4)
            if isinstance(llm_confidence, (int, float))
            else None,
            "message": "LLM plan candidate 已通过 step 校验，当前由其接管 QueryPlan step 编排。",
        }
        planning_signal_trace = [
            *baseline_plan.planning_signal_trace,
            {
                "code": "llm_plan_candidate_generated",
                "source": "llm_planner",
                "decision": "generated",
                "path": str(llm_candidate.get("strategy") or "").strip() or strategy,
                "provider": llm_trace.get("provider"),
                "model": llm_trace.get("model"),
                "step_count": len(llm_candidate.get("steps", []))
                if isinstance(llm_candidate.get("steps"), list)
                else 0,
                "message": "LLM 已返回 planning candidate，正在进入 validator / materializer。",
            },
            selected_signal,
        ]
        if llm_notes:
            planning_signal_trace.append(
                {
                    "code": "llm_plan_candidate_notes",
                    "source": "llm_planner",
                    "decision": "annotated",
                    "path": strategy,
                    "notes": llm_notes,
                    "message": "LLM planning candidate 附带了额外规划说明。",
                }
            )
        if steps_derived_from_logical_plan:
            planning_signal_trace.append(
                {
                    "code": "llm_plan_steps_derived_from_logical_plan",
                    "source": "llm_planner",
                    "decision": "derived",
                    "path": strategy,
                    "provider": llm_trace.get("provider"),
                    "model": llm_trace.get("model"),
                    "step_ids": [step.step_id for step in materialized_steps],
                    "message": "LLM planning candidate 的 steps 未完全可用，系统已直接从 logical_plan operator graph 反推出 QueryPlan steps。",
                }
            )
        return planning_signal_trace

    def _operator_hint_signals(
        self,
        steps: list[PlanStep],
        *,
        strategy: str,
    ) -> list[dict[str, Any]]:
        signals: list[dict[str, Any]] = []
        for step in steps:
            if not isinstance(step.metadata, dict):
                continue
            hint_summary = self.logical_plan_analyzer.operator_hint_summary(step)
            wrapper_node_chain = hint_summary["wrapper_node_chain"]
            wrapper_node_type = hint_summary["wrapper_node_type"]
            node_type_hint = hint_summary["node_type_hint"]
            post_node_chain = hint_summary["post_node_chain"]
            if not wrapper_node_type and not node_type_hint and not post_node_chain:
                continue
            signals.append(
                {
                    "code": "llm_plan_operator_hint_applied",
                    "source": "llm_planner",
                    "decision": "selected",
                    "path": strategy,
                    "step_id": step.step_id,
                    "wrapper_node_type": wrapper_node_type or None,
                    "wrapper_node_chain": wrapper_node_chain or None,
                    "node_type_hint": node_type_hint or None,
                    "post_node_chain": post_node_chain or None,
                    "message": f"LLM planning candidate 为步骤 {step.step_id} 指定了 operator hint。",
                }
            )
        return signals
