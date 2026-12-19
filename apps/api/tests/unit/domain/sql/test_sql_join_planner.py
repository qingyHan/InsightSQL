"""SQL join 规划策略测试。

覆盖 left/inner join 选择、join path edge 合并和不可达表跳过。"""

from types import SimpleNamespace

from app.domain.sql.join_planner import SQLJoinPlanner


def _dimension(source_table: str, column: str) -> SimpleNamespace:
    return SimpleNamespace(source_table=source_table, column=column)


def test_sql_join_planner_builds_left_join_for_referenced_dimension_table() -> None:
    planner = SQLJoinPlanner()
    dimension_map = {
        "门店": _dimension("stores", "store_name"),
        "品类": _dimension("sales_orders", "category_name"),
    }
    join_graph = {
        "sales_orders": [
            {
                "from_table": "sales_orders",
                "to_table": "stores",
                "from_columns": ["store_id"],
                "to_columns": ["id"],
            }
        ]
    }

    alias_map, join_clauses = planner.prepare_joins(
        "sales_orders",
        ["门店", "品类"],
        dimension_map,
        join_graph,
    )

    assert alias_map == {"sales_orders": "t0", "stores": "t1"}
    assert join_clauses == ["LEFT JOIN stores t1 ON t0.store_id = t1.id"]


def test_sql_join_planner_uses_inner_join_for_scope_dimension_table() -> None:
    planner = SQLJoinPlanner()
    dimension_map = {"区域": _dimension("regions", "region_name")}
    join_graph = {
        "sales_orders": [
            {
                "from_table": "sales_orders",
                "to_table": "stores",
                "from_columns": ["store_id"],
                "to_columns": ["id"],
            }
        ],
        "stores": [
            {
                "from_table": "stores",
                "to_table": "regions",
                "from_columns": ["region_id"],
                "to_columns": ["id"],
            }
        ],
    }

    alias_map, join_clauses = planner.prepare_joins(
        "sales_orders",
        ["区域"],
        dimension_map,
        join_graph,
        scope_dimension_names={"区域"},
    )

    assert alias_map == {"sales_orders": "t0", "stores": "t1", "regions": "t2"}
    assert join_clauses == [
        "LEFT JOIN stores t1 ON t0.store_id = t1.id",
        "INNER JOIN regions t2 ON t1.region_id = t2.id",
    ]


def test_sql_join_planner_merges_join_path_edges_for_mandatory_table() -> None:
    planner = SQLJoinPlanner()
    dimension_map = {}
    join_graph: dict[str, list[dict[str, object]]] = {}
    join_paths = [
        {
            "from_table": "sales_orders",
            "to_table": "customers",
            "from_columns": ["customer_id"],
            "to_columns": ["id"],
        }
    ]

    alias_map, join_clauses = planner.prepare_joins(
        "sales_orders",
        [],
        dimension_map,
        join_graph,
        mandatory_tables=["customers"],
        join_paths=join_paths,
    )

    assert alias_map == {"sales_orders": "t0", "customers": "t1"}
    assert join_clauses == ["LEFT JOIN customers t1 ON t0.customer_id = t1.id"]


def test_sql_join_planner_skips_unreachable_join_table() -> None:
    planner = SQLJoinPlanner()
    dimension_map = {"区域": _dimension("regions", "region_name")}

    alias_map, join_clauses = planner.prepare_joins(
        "sales_orders",
        ["区域"],
        dimension_map,
        {},
    )

    assert alias_map == {"sales_orders": "t0"}
    assert join_clauses == []
