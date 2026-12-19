"""LLM 候选计划归一化测试。

覆盖 candidate payload 清洗、join path metadata 保留和非法字段隔离。"""

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer


def test_planning_llm_candidate_normalizer_sanitizes_candidate_payload() -> None:
    normalizer = PlanningLLMCandidateNormalizer()
    candidate = {
        "strategy": " MULTI_STEP ",
        "root_node_id": " root ",
        "notes": "not-a-list",
        "steps": [
            {
                "step_id": " main ",
                "name": " 主查询 ",
                "step_type": " aggregate ",
                "depends_on": [" base ", "", 123],
                "binding_dimensions": [" 门店 ", None],
                "target_dimension": " 品类 ",
                "comparison_basis": " previous_period ",
                "metadata": {
                    "wrapper_node_chain": [
                        {"wrapper_node_type": " CTE ", "wrapper_name": " top_stores "},
                        {"wrapper_node_type": "bad"},
                    ],
                    "dependency_contract": [
                        {
                            "source_step_id": "base",
                            "role": " SOURCE ",
                            "binding_dimension": "门店",
                        },
                        {"source_step_id": "bad", "role": "invalid"},
                    ],
                    "post_node_chain": [
                        {
                            "node_type": "sort",
                            "order_by": [{"field": "营收", "direction": "bad"}],
                        },
                        {"node_type": "limit", "limit": "3"},
                    ],
                },
            }
        ],
        "logical_nodes": [
            {
                "node_id": " n1 ",
                "node_type": " WINDOW ",
                "inputs": ["scan_orders", ""],
                "source_tables": ["sales_orders"],
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "partition_by": ["门店"],
                "limit": "5",
                "order_by": [{"field": "营收", "direction": "asc"}],
                "metadata": {"window_function": "dense_rank", "window_alias": "rank_no"},
                "filters": [{"field": "门店", "operator": "=", "value": "海淀店"}],
            },
            {"node_id": "bad", "node_type": "unknown"},
        ],
    }

    normalized = normalizer.normalize_candidate(candidate)

    assert normalized["strategy"] == "multi_step"
    assert normalized["root_node_id"] == "root"
    assert normalized["notes"] == []
    step = normalized["steps"][0]
    assert step["step_id"] == "main"
    assert step["depends_on"] == ["base"]
    assert step["binding_dimensions"] == ["门店"]
    assert step["target_dimension"] == "品类"
    assert step["comparison_basis"] == "previous_period"
    assert step["metadata"]["wrapper_node_type"] == "cte"
    assert step["metadata"]["dependency_contract"] == [
        {"source_step_id": "base", "role": "source", "binding_dimension": "门店"}
    ]
    assert step["metadata"]["post_node_chain"] == [
        {"node_type": "sort", "order_by": [{"field": "营收", "direction": "DESC"}]},
        {"node_type": "limit", "limit": 3},
    ]

    logical_nodes = normalized["logical_nodes"]
    assert len(logical_nodes) == 1
    node = logical_nodes[0]
    assert node["node_id"] == "n1"
    assert node["node_type"] == "window"
    assert node["filters"] == [{"dimension_name": "门店", "operator": "=", "value": "海淀店"}]
    assert node["order_by"] == [{"field": "营收", "direction": "ASC"}]
    assert node["metadata"]["window_function"] == "dense_rank"
    assert node["metadata"]["window_alias"] == "rank_no"


def test_planning_llm_candidate_normalizer_keeps_join_path_metadata() -> None:
    normalizer = PlanningLLMCandidateNormalizer()

    metadata = normalizer.normalize_logical_node_metadata(
        {
            "node_type_hint": "aggregate",
            "wrapper_node_type": "bad",
            "join_path": {"from_table": "sales_orders", "to_table": "stores"},
            "join_path_table_set": [" sales_orders ", "stores", "stores"],
        }
    )

    assert metadata["node_type_hint"] == "aggregate"
    assert "wrapper_node_type" not in metadata
    assert metadata["join_path"] == [{"from_table": "sales_orders", "to_table": "stores"}]
    assert metadata["join_path_table_set"] == ["sales_orders", "stores"]
