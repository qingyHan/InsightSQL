"""SQL 派生 step 构建策略测试。

覆盖 share-of-total 和 compare datasets 的派生依赖契约。"""

from __future__ import annotations

from app.domain.sql.derived_step_builder import SQLDerivedStepBuilder
from app.models.schemas import PlanStep, SqlDraftStep, StructuredQueryRequest


def test_derived_step_builder_builds_share_of_total_contract() -> None:
    builder = SQLDerivedStepBuilder()
    request = StructuredQueryRequest(dimensions=["品类"])
    upstream_step = SqlDraftStep(
        step_id="drilldown_1",
        sql="SELECT category_name AS 品类, SUM(amount) AS 营收 FROM sales GROUP BY category_name",
        rationale="upstream",
        derived_spec={"compiled_terminal_node_type": "aggregate"},
    )
    step = PlanStep(
        step_id="aggregate_1",
        name="贡献占比",
        goal="计算贡献占比",
        step_type="aggregate",
        depends_on=["drilldown_1"],
        binding_dimensions=["品类"],
    )

    derived_step = builder.build(
        step,
        request,
        "营收",
        compiled_steps_by_id={"drilldown_1": upstream_step},
    )

    assert derived_step.execution_mode == "derived"
    assert derived_step.sql == "-- derived/share_of_total from drilldown_1 on 品类 using 营收"
    assert derived_step.derived_spec["operation"] == "share_of_total"
    assert derived_step.derived_spec["source_step_id"] == "drilldown_1"
    assert derived_step.derived_spec["compiled_dependency_signature"] == "drilldown_1[source]:品类"
    assert derived_step.derived_spec["compiled_cross_step_input_nodes"] == [
        {
            "node_id": "drilldown_1_source",
            "node_type": "step_output",
            "source_step_id": "drilldown_1",
            "role": "source",
            "binding_dimension": "品类",
        }
    ]
    assert derived_step.derived_spec["compiled_plan_segment"]["operation"] == "share_of_total"
    assert "当前步骤直接消费的跨步骤输入节点" in " ".join(derived_step.risk_summary)


def test_derived_step_builder_builds_compare_datasets_contract() -> None:
    builder = SQLDerivedStepBuilder()
    request = StructuredQueryRequest(dimensions=["门店"])
    step = PlanStep(
        step_id="comparison_rollup_1",
        name="差异拆解",
        goal="对比主查询和基线",
        step_type="comparison_rollup",
        depends_on=["main", "comparison"],
        binding_dimensions=["门店"],
    )

    derived_step = builder.build(step, request, "营收")

    assert derived_step.sql == (
        "-- derived/compare_datasets current=main baseline=comparison dimension=门店 metric=营收"
    )
    assert derived_step.target_fields == ["门店", "营收", "对比基线", "变化值", "变化率", "变化贡献"]
    assert derived_step.derived_spec["operation"] == "compare_datasets"
    assert derived_step.derived_spec["current_step_id"] == "main"
    assert derived_step.derived_spec["baseline_step_id"] == "comparison"
    assert (
        derived_step.derived_spec["compiled_dependency_signature"]
        == "main[current]:门店 -> comparison[baseline]:门店"
    )
