"""语义 join path 策略测试。

覆盖 payload 归一、表集合、metadata evidence、连通性和 join graph edge 合并。"""

from __future__ import annotations

from app.domain.semantic.join_path_policy import JoinPathPolicy


def test_join_path_policy_normalizes_payload_and_table_set() -> None:
    policy = JoinPathPolicy()

    assert policy.normalize_payload({"from_table": "stores", "to_table": "sales"}) == [
        {"from_table": "stores", "to_table": "sales"}
    ]
    assert policy.normalize_payload([{"from_table": "a"}, "bad", {"to_table": "b"}]) == [
        {"from_table": "a"},
        {"to_table": "b"},
    ]
    assert policy.normalize_table_set(["sales", "stores", "sales", ""]) == [
        "sales",
        "stores",
    ]


def test_join_path_policy_collects_evidence_from_metadata() -> None:
    policy = JoinPathPolicy()

    evidence = policy.collect_evidence(
        {
            "join_path": {"from_table": "stores", "to_table": "sales"},
            "join_path_candidates": [{"path": ["sales", "items"]}],
            "join_path_table_set": ["stores", "sales", "items"],
        }
    )

    assert {"stores", "sales"} in evidence
    assert {"sales", "items"} in evidence
    assert {"stores", "sales", "items"} in evidence


def test_join_path_policy_detects_connected_and_disconnected_tables() -> None:
    policy = JoinPathPolicy()
    evidence = [
        {"stores", "sales"},
        {"sales", "items"},
    ]

    assert policy.tables_connected(["stores", "items"], evidence)
    assert not policy.tables_connected(["stores", "inventory"], evidence)


def test_join_path_policy_path_sets_include_from_to_and_path_nodes() -> None:
    policy = JoinPathPolicy()

    assert policy.path_sets(
        [
            {
                "from_table": "stores",
                "to_table": "sales",
                "path": ["stores", "regions", "sales"],
            }
        ]
    ) == [{"stores", "regions", "sales"}]
    assert policy.table_set([{"from_table": "stores", "to_table": "sales"}]) == {
        "stores",
        "sales",
    }


def test_join_path_policy_normalizes_payload_to_bidirectional_edges() -> None:
    policy = JoinPathPolicy()

    edges = policy.normalize_payload_to_edges(
        [
            {
                "from_table": "stores",
                "to_table": "sales",
                "from_columns": ["store_id"],
                "to_columns": ["store_id"],
            }
        ],
        {},
    )

    assert edges == [
        {
            "from_table": "stores",
            "to_table": "sales",
            "from_columns": ["store_id"],
            "to_columns": ["store_id"],
        },
        {
            "from_table": "sales",
            "to_table": "stores",
            "from_columns": ["store_id"],
            "to_columns": ["store_id"],
        },
    ]


def test_join_path_policy_resolves_path_edges_from_join_graph() -> None:
    policy = JoinPathPolicy()
    join_graph = {
        "stores": [
            {
                "from_table": "stores",
                "to_table": "regions",
                "from_columns": ["region_id"],
                "to_columns": ["region_id"],
            }
        ],
        "regions": [
            {
                "from_table": "regions",
                "to_table": "sales",
                "from_columns": ["region_id"],
                "to_columns": ["region_id"],
            }
        ],
    }

    edges = policy.normalize_payload_to_edges(
        [{"path": ["stores", "regions", "sales"]}],
        join_graph,
    )

    assert {
        (edge["from_table"], edge["to_table"])
        for edge in edges
    } == {
        ("stores", "regions"),
        ("regions", "stores"),
        ("regions", "sales"),
        ("sales", "regions"),
    }


def test_join_path_policy_merges_join_graph_without_duplicate_edges() -> None:
    policy = JoinPathPolicy()
    join_graph = {
        "stores": [
            {
                "from_table": "stores",
                "to_table": "sales",
                "from_columns": ["store_id"],
                "to_columns": ["store_id"],
            }
        ]
    }

    merged_graph = policy.merge_join_graph(
        join_graph,
        [
            {
                "from_table": "stores",
                "to_table": "sales",
                "from_columns": ["store_id"],
                "to_columns": ["store_id"],
            },
            {
                "from_table": "stores",
                "to_table": "regions",
                "from_columns": ["region_id"],
                "to_columns": ["region_id"],
            },
        ],
    )

    assert len(merged_graph["stores"]) == 2
    assert merged_graph["regions"] == [
        {
            "from_table": "regions",
            "to_table": "stores",
            "from_columns": ["region_id"],
            "to_columns": ["region_id"],
        }
    ]
