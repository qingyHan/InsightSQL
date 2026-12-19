"""SQL runtime step 裁剪策略测试。

覆盖稳定链保留、缺失依赖、binding 字段不可用和非聚焦 drilldown step 删除。"""

from __future__ import annotations

from app.domain.sql.runtime_step_prune_policy import SQLRuntimeStepPrunePolicy
from app.models.schemas import PlanStep, QueryPlan, RuntimeBinding, SqlDraft, SqlDraftStep


def _sql_step(step_id: str, *, fields: list[str], sql: str | None = None) -> SqlDraftStep:
    return SqlDraftStep(
        step_id=step_id,
        sql=sql or f"SELECT {', '.join(fields) or '1'}",
        rationale="test",
        target_fields=fields,
    )


def test_prune_policy_keeps_stable_runtime_chain() -> None:
    policy = SQLRuntimeStepPrunePolicy()
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="main", goal="query", step_type="query"),
            PlanStep(
                step_id="drill",
                name="drill",
                goal="drill",
                step_type="drilldown",
                depends_on=["main"],
                target_dimension="store_name",
            ),
        ],
    )
    draft = SqlDraft(
        steps=[
            _sql_step("main", fields=["store_id", "revenue"]),
            SqlDraftStep(
                step_id="drill",
                sql="SELECT store_name FROM stores WHERE store_id = {{main.store_id}}",
                rationale="test",
                target_fields=["store_name"],
                runtime_bindings=[
                    RuntimeBinding(
                        source_step_id="main",
                        source_field="store_id",
                        target_dimension_name="store_name",
                    )
                ],
            ),
        ]
    )

    stabilized_plan, stabilized_draft, strategies = policy.prune_unstable_runtime_steps(
        plan, draft
    )

    assert stabilized_plan is plan
    assert stabilized_draft is draft
    assert strategies == []


def test_prune_policy_drops_step_with_missing_dependency() -> None:
    policy = SQLRuntimeStepPrunePolicy()
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="main", goal="query", step_type="query"),
            PlanStep(
                step_id="drill",
                name="drill",
                goal="drill",
                step_type="drilldown",
                depends_on=["missing"],
                target_dimension="store_name",
            ),
        ],
    )
    draft = SqlDraft(
        steps=[
            _sql_step("main", fields=["store_id", "revenue"]),
            _sql_step("drill", fields=["store_name"]),
        ]
    )

    stabilized_plan, stabilized_draft, strategies = policy.prune_unstable_runtime_steps(
        plan, draft
    )

    assert [step.step_id for step in stabilized_plan.steps] == ["main"]
    assert [step.step_id for step in stabilized_draft.steps] == ["main"]
    assert stabilized_plan.strategy == "single_sql"
    assert "missing" in strategies[0]


def test_prune_policy_drops_step_when_binding_field_is_not_available() -> None:
    policy = SQLRuntimeStepPrunePolicy()
    plan = QueryPlan(
        steps=[
            PlanStep(step_id="main", name="main", goal="query", step_type="query"),
            PlanStep(
                step_id="followup",
                name="followup",
                goal="followup",
                step_type="query",
                depends_on=["main"],
            ),
        ]
    )
    draft = SqlDraft(
        steps=[
            _sql_step("main", fields=["revenue"]),
            SqlDraftStep(
                step_id="followup",
                sql="SELECT * FROM stores WHERE store_id = {{main.store_id}}",
                rationale="test",
                target_fields=["store_name"],
                runtime_bindings=[
                    RuntimeBinding(
                        source_step_id="main",
                        source_field="store_id",
                        target_dimension_name="store_name",
                    )
                ],
            ),
        ]
    )

    _plan, stabilized_draft, strategies = policy.prune_unstable_runtime_steps(plan, draft)

    assert [step.step_id for step in stabilized_draft.steps] == ["main"]
    assert "未产出绑定字段 store_id" in strategies[0]


def test_prune_policy_drops_unfocused_drilldown_step() -> None:
    policy = SQLRuntimeStepPrunePolicy()
    plan = QueryPlan(
        steps=[
            PlanStep(step_id="main", name="main", goal="query", step_type="query"),
            PlanStep(
                step_id="drill",
                name="drill",
                goal="drill",
                step_type="drilldown",
                depends_on=["main"],
                target_dimension="store_name",
            ),
        ]
    )
    draft = SqlDraft(
        steps=[
            _sql_step("main", fields=["store_id"]),
            _sql_step("drill", fields=["category_name"]),
        ]
    )

    _plan, stabilized_draft, strategies = policy.prune_unstable_runtime_steps(plan, draft)

    assert [step.step_id for step in stabilized_draft.steps] == ["main"]
    assert "目标维度 store_name" in strategies[0]
