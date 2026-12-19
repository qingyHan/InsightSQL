"""SQL 编译契约模型测试。

覆盖依赖契约优先级、source step graph 排除 wrapper CTE 和 segment 签名稳定性。"""

from __future__ import annotations

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.models.schemas import LogicalPlanNode, PlanStep, SqlDraftStep


def test_compiled_dependency_contract_prefers_step_metadata_contract() -> None:
    service = SQLCompilerContractService()
    step = PlanStep(
        step_id="rollup",
        name="rollup",
        goal="roll up",
        step_type="comparison_rollup",
        depends_on=["main", "baseline"],
        metadata={
            "dependency_contract": [
                {
                    "source_step_id": "main",
                    "role": "current",
                    "binding_dimension": "门店",
                    "description": "current rows",
                }
            ]
        },
    )

    contract = service.compiled_dependency_contract(
        LogicalPlanNode(node_id="n1", node_type="aggregate"),
        step,
    )

    assert contract == [
        {
            "source_step_id": "main",
            "role": "current",
            "binding_dimension": "门店",
            "description": "current rows",
        }
    ]


def test_compiled_source_step_graph_contracts_excludes_internal_wrapper_ctes() -> None:
    service = SQLCompilerContractService()
    source_step = SqlDraftStep(
        step_id="main",
        sql="SELECT 1",
        rationale="compiled source",
        derived_spec={
            "compiled_terminal_node_type": "aggregate",
            "compiled_wrapper_chain": [
                {"node_type": "cte", "wrapper_name": "__metric_average"},
                {"node_type": "subquery", "wrapper_name": "business_view"},
            ],
            "compiled_post_node_chain": [{"node_type": "sort"}],
        },
    )

    contracts = service.compiled_source_step_graph_contracts(
        [{"source_step_id": "main", "role": "source"}],
        {"main": source_step},
    )

    assert contracts == [
        {
            "source_step_id": "main",
            "role": "source",
            "step_graph_signature": "terminal=aggregate | wrapper=subquery | post=sort",
        }
    ]


def test_compiled_plan_segment_payload_builds_stable_signature() -> None:
    service = SQLCompilerContractService()
    step = PlanStep(step_id="aggregate_1", name="agg", goal="agg", step_type="aggregate")

    payload = service.compiled_plan_segment_payload(
        step=step,
        logical_node=None,
        compiled_terminal_node_type="aggregate",
        compiled_dependency_contract=[{"source_step_id": "main", "role": "source"}],
        compiled_cross_step_input_nodes=[
            {"node_id": "main_source", "source_step_id": "main", "node_type": "step_output"}
        ],
        operation="share_of_total",
    )

    assert payload["segment_signature"] == (
        "aggregate_1 | share_of_total | segment=aggregate_1 | "
        "xstep=main_source | sources=main"
    )
