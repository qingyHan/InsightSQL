"""SQL 编译节点策略测试。

覆盖 wrapper/post node 归一、window post chain、limit 提取和 guardrail payload 准入。"""

from __future__ import annotations

from app.domain.sql.compiler_node_policy import SQLCompilerNodePolicy
from app.models.schemas import LogicalPlanNode


def test_compiler_wrapper_nodes_keep_only_supported_wrappers() -> None:
    policy = SQLCompilerNodePolicy()
    node = LogicalPlanNode(
        node_id="aggregate_main",
        node_type="aggregate",
        metadata={
            "_wrapper_nodes": [
                {"node_id": "cte_main", "node_type": "cte", "metadata": {"step_id": "main"}},
                {"node_id": "bad", "node_type": "join"},
                {"node_type": "subquery"},
            ]
        },
    )

    assert policy.compiler_wrapper_nodes(node) == [
        {"node_id": "cte_main", "node_type": "cte", "metadata": {"step_id": "main"}}
    ]


def test_compiler_post_nodes_normalize_supported_post_nodes() -> None:
    policy = SQLCompilerNodePolicy()
    node = LogicalPlanNode(
        node_id="aggregate_main",
        node_type="aggregate",
        metadata={
            "_post_nodes": [
                {"node_type": "having", "having": []},
                {"node_type": "sort", "order_by": [{"field": "total_revenue"}]},
                {"node_type": "limit", "limit": "10"},
                {
                    "node_type": "window",
                    "partition_by": ["region_name", ""],
                    "order_by": [{"field": "total_revenue", "direction": "DESC"}],
                    "limit": "3",
                    "metadata": {
                        "window_function": "dense_rank",
                        "window_alias": "revenue_rank",
                    },
                },
            ]
        },
    )

    assert policy.compiler_post_nodes(node) == [
        {"node_type": "sort", "order_by": [{"field": "total_revenue"}]},
        {"node_type": "limit", "limit": 10},
        {
            "node_type": "window",
            "order_by": [{"field": "total_revenue", "direction": "DESC"}],
            "partition_by": ["region_name"],
            "window_function": "dense_rank",
            "window_alias": "revenue_rank",
            "limit": 3,
        },
    ]


def test_window_post_chain_payload_returns_last_window_and_trailing_nodes() -> None:
    policy = SQLCompilerNodePolicy()
    chain = [
        {"node_type": "window", "window_alias": "first_rank"},
        {"node_type": "sort"},
        {"node_type": "window", "window_alias": "final_rank"},
        {"node_type": "limit", "limit": 5},
    ]

    window_node, trailing_nodes = policy.window_post_chain_payload(chain)

    assert window_node == {"node_type": "window", "window_alias": "final_rank"}
    assert trailing_nodes == [{"node_type": "limit", "limit": 5}]


def test_post_chain_limit_returns_first_positive_limit() -> None:
    policy = SQLCompilerNodePolicy()

    assert (
        policy.post_chain_limit(
            [
                {"node_type": "limit", "limit": "invalid"},
                {"node_type": "limit", "limit": 0},
                {"node_type": "limit", "limit": "8"},
            ]
        )
        == 8
    )


def test_understanding_guardrail_payload_accepts_dict_only() -> None:
    policy = SQLCompilerNodePolicy()
    node = LogicalPlanNode(
        node_id="window_main",
        node_type="window",
        metadata={"understanding_guardrail": {"code": "low_confidence"}},
    )

    assert policy.understanding_guardrail_payload(node) == {"code": "low_confidence"}
