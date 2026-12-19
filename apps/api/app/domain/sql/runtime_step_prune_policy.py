"""Runtime step pruning policy for SQL repair stabilization."""

from __future__ import annotations

from app.models.query_contracts import (
    PlanStep,
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
)


class SQLRuntimeStepPrunePolicy:
    """Prune draft steps whose runtime dependencies cannot be executed reliably."""

    def prune_unstable_runtime_steps(
        self,
        plan: QueryPlan,
        draft: SqlDraft,
    ) -> tuple[QueryPlan, SqlDraft, list[str]]:
        draft_step_map = {step.step_id: step for step in draft.steps}
        available_fields: dict[str, set[str]] = {}
        kept_plan_steps: list[PlanStep] = []
        kept_draft_steps: list[SqlDraftStep] = []
        strategies: list[str] = []

        for plan_step in plan.steps:
            draft_step = draft_step_map.get(plan_step.step_id)
            if draft_step is None:
                continue

            strategy = self.build_runtime_step_prune_strategy(
                plan_step,
                draft_step,
                available_fields,
            )
            if strategy:
                strategies.append(strategy)
                continue

            kept_plan_steps.append(plan_step.model_copy(deep=True))
            kept_draft_steps.append(draft_step.model_copy(deep=True))
            available_fields[plan_step.step_id] = set(draft_step.target_fields)

        if len(kept_draft_steps) == len(draft.steps):
            return plan, draft, []

        stabilized_plan = plan.model_copy(
            update={
                "steps": kept_plan_steps,
                "strategy": "single_sql" if len(kept_plan_steps) <= 1 else "multi_step",
                "explanation": (
                    "审批前静默校验已裁剪不稳定的下钻或派生步骤，当前保留可稳定执行的最小链路。"
                    if len(kept_plan_steps) <= 1
                    else "审批前静默校验已裁剪不稳定步骤，当前保留可稳定执行的多步链路。"
                ),
            }
        )
        stabilized_draft = draft.model_copy(update={"steps": kept_draft_steps})
        return stabilized_plan, stabilized_draft, list(dict.fromkeys(strategies))

    @staticmethod
    def build_runtime_step_prune_strategy(
        plan_step: PlanStep,
        draft_step: SqlDraftStep,
        available_fields: dict[str, set[str]],
    ) -> str | None:
        missing_dependencies = [
            step_id for step_id in (plan_step.depends_on or []) if step_id not in available_fields
        ]
        if missing_dependencies:
            return (
                f"裁剪依赖前置步骤 {','.join(missing_dependencies)} 的后续步骤 {plan_step.step_id}，"
                "保持执行链闭环并避免运行时绑定失效"
            )

        if any("以下过滤条件未找到可用关联路径" in risk for risk in draft_step.risk_summary):
            return (
                f"裁剪存在绑定过滤关联路径风险的步骤 {plan_step.step_id}，避免审批后运行时绑定失稳"
            )

        if plan_step.step_type == "drilldown" and plan_step.target_dimension:
            if plan_step.target_dimension not in draft_step.target_fields:
                return (
                    f"裁剪无法稳定产出目标维度 {plan_step.target_dimension} 的步骤 {plan_step.step_id}，"
                    "避免审批后下钻链路失焦"
                )

        for binding in draft_step.runtime_bindings:
            source_fields = available_fields.get(binding.source_step_id)
            if source_fields is None:
                return (
                    f"裁剪依赖缺失前置步骤 {binding.source_step_id} 的步骤 {plan_step.step_id}，"
                    "避免审批后运行时绑定失败"
                )
            if binding.source_field not in source_fields:
                return (
                    f"裁剪依赖未产出绑定字段 {binding.source_field} 的步骤 {plan_step.step_id}，"
                    "避免审批后运行时绑定失败"
                )
            placeholder = "{{" + f"{binding.source_step_id}.{binding.source_field}" + "}}"
            if placeholder not in draft_step.sql:
                return (
                    f"裁剪缺少绑定占位符 {binding.source_step_id}.{binding.source_field} 的步骤 {plan_step.step_id}，"
                    "避免审批后绑定链断裂"
                )
        return None
