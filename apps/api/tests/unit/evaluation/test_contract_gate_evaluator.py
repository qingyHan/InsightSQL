"""Contract gate evaluator 测试。

覆盖 reference SQL 期望推断、依赖契约、cross-step 契约和 plan segment 签名。"""

from __future__ import annotations

from evaluation.metrics.contract_gates import ContractGateEvaluator


def test_contract_gate_evaluator_infers_expected_structure_from_reference_sql() -> None:
    evaluator = ContractGateEvaluator()

    item = {
        "reference_sql": """
        WITH ranked AS (
            SELECT store_id, SUM(order_amount) AS revenue,
                   ROW_NUMBER() OVER (ORDER BY SUM(order_amount) DESC) AS rn
            FROM sales_orders
            JOIN stores ON sales_orders.store_id = stores.id
            GROUP BY store_id
            HAVING SUM(order_amount) > 1000
        )
        SELECT * FROM ranked ORDER BY revenue DESC LIMIT 10
        """,
    }

    assert {"cte", "join", "aggregate", "having", "window", "sort", "limit"}.issubset(
        set(evaluator.expected_plan_node_types(item))
    )
    assert evaluator.expected_join_path_tables(item) == ["sales_orders", "stores"]
    assert evaluator.expected_wrapper_chain_signatures(item) == ["cte"]
    assert evaluator.expected_post_node_chain_signatures(item) == [
        "having -> window -> sort -> limit"
    ]


def test_contract_gate_evaluator_evaluates_dependency_and_cross_step_contracts() -> None:
    evaluator = ContractGateEvaluator()

    sql_draft = {
        "steps": [
            {
                "derived_spec": {
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "current",
                            "binding_dimension": "门店",
                        },
                        {
                            "source_step_id": "comparison",
                            "role": "baseline",
                            "binding_dimension": "门店",
                        },
                    ],
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_main",
                            "node_type": "group_by",
                            "source_step_id": "main",
                        }
                    ],
                }
            }
        ]
    }

    matched, detail = evaluator.evaluate_dependency_contract_match(
        ["main[current]:门店 -> comparison[baseline]:门店"],
        sql_draft,
    )
    assert matched is True
    assert detail["missing_dependency_contract_signatures"] == []

    matched, detail = evaluator.evaluate_cross_step_input_match(
        ["aggregate_main[group_by@main]"],
        sql_draft,
    )
    assert matched is True
    assert detail["missing_cross_step_input_signatures"] == []


def test_contract_gate_evaluator_normalizes_wrapper_and_post_chains() -> None:
    evaluator = ContractGateEvaluator()

    wrapper_matched, wrapper_detail = evaluator.evaluate_wrapper_chain_match(
        ["materialized_wrapper"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_wrapper_chain": [
                            {"node_type": "cte"},
                            {"node_type": "subquery"},
                        ]
                    }
                }
            ]
        },
    )
    assert wrapper_matched is True
    assert "materialized_wrapper" in wrapper_detail[
        "observed_wrapper_chain_equivalent_signatures"
    ]

    post_matched, post_detail = evaluator.evaluate_post_node_chain_match(
        ["having -> sort"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_post_node_chain": [
                            {"node_type": "having"},
                            {"node_type": "sort"},
                            {"node_type": "limit"},
                        ]
                    }
                }
            ]
        },
    )
    assert post_matched is True
    assert post_detail["missing_post_node_chain_signatures"] == []


def test_contract_gate_evaluator_builds_plan_segment_signature() -> None:
    evaluator = ContractGateEvaluator()

    matched, detail = evaluator.evaluate_plan_segment_match(
        ["main | aggregate | segment=scan_sales -> group_sales | post=having_sales | sources=main"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_plan_segment": {
                            "step_id": "main",
                            "terminal_node_type": "aggregate",
                            "segment_node_ids": ["scan_sales", "group_sales"],
                            "post_node_ids": ["having_sales"],
                            "source_step_ids": ["main"],
                        }
                    }
                }
            ]
        },
    )

    assert matched is True
    assert detail["missing_plan_segment_signatures"] == []
