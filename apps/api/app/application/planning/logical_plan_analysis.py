"""Logical plan build/refresh analysis owner for planning workflows."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, cast

from app.models.query_contracts import (
    LogicalPlan,
    PlanStep,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningLogicalPlanAnalyzer:
    """Builds and refreshes logical plan guard/validation analysis."""

    def __init__(
        self,
        *,
        rule_logical_plan_builder: Any,
        guard_builder_provider: Callable[[], Callable[..., list[dict[str, Any]]]],
        logical_plan_validator: Any,
    ) -> None:
        self._rule_logical_plan_builder = rule_logical_plan_builder
        self._guard_builder_provider = guard_builder_provider
        self._logical_plan_validator = logical_plan_validator

    def build(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        steps: list[PlanStep],
        semantic: SemanticConfig,
        *,
        strategy: str,
    ) -> LogicalPlan:
        logical_plan = self._rule_logical_plan_builder.build(
            request,
            grounded_context,
            steps,
            strategy=strategy,
        )
        logical_plan = cast(LogicalPlan, logical_plan)
        self.refresh(request, grounded_context, logical_plan, semantic)
        return logical_plan

    def refresh(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        logical_plan: LogicalPlan | None,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None = None,
    ) -> None:
        if logical_plan is None:
            return
        logical_plan.guard_flags = self.compute_guard_flags(
            request,
            grounded_context,
            logical_plan,
            semantic,
            sql_draft,
        )
        logical_plan.validation_errors = self.validate(
            logical_plan,
            grounded_context=grounded_context,
        )

    def compute_guard_flags(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        logical_plan: LogicalPlan,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None = None,
    ) -> list[dict[str, Any]]:
        guard_builder = self._guard_builder_provider()
        try:
            parameter_count = len(inspect.signature(guard_builder).parameters)
        except (TypeError, ValueError):
            parameter_count = 5
        if parameter_count >= 5:
            return guard_builder(request, grounded_context, logical_plan, semantic, sql_draft)
        if parameter_count >= 4:
            return guard_builder(request, grounded_context, logical_plan, semantic)
        return guard_builder(request, grounded_context, logical_plan)

    def validate(
        self,
        logical_plan: LogicalPlan,
        *,
        grounded_context: dict[str, Any] | None = None,
    ) -> list[str]:
        return cast(
            list[str],
            self._logical_plan_validator.validate(
                logical_plan,
                grounded_context=grounded_context,
            ),
        )

    def operator_hint_summary(self, step: PlanStep) -> dict[str, Any]:
        wrapper_node_chain = self._rule_logical_plan_builder.logical_wrapper_nodes_for_step(
            step
        )
        post_node_chain = self._rule_logical_plan_builder.logical_post_nodes_for_step(step)
        wrapper_node_type = (
            wrapper_node_chain[0]["wrapper_node_type"] if wrapper_node_chain else ""
        )
        node_type_hint = ""
        if isinstance(step.metadata, dict):
            node_type_hint = str(step.metadata.get("node_type_hint") or "").strip()
        return {
            "wrapper_node_type": wrapper_node_type,
            "wrapper_node_chain": wrapper_node_chain,
            "node_type_hint": node_type_hint,
            "post_node_chain": post_node_chain,
        }
