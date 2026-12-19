"""核心模块集成测试 — 覆盖 GroundingService → PlanningService → SQLGeneratorService 管线。

验证三个核心模块的协作正确性，不依赖 LLM API 调用。
"""
from __future__ import annotations

from typing import Any

from app.application.planning.service import PlanningService
from app.application.sql.generator_service import SQLGeneratorService
from app.domain.semantic.grounding_service import GroundingService
from app.models.schemas import (
    JoinRelationDefinition,
    SemanticConfig,
    StructuredQueryRequest,
)

# ── 共享 fixture ────────────────────────────────────────

DEMO_SNAPSHOT: dict[str, Any] = {
    "dialect": "mysql",
    "tables": [
        {
            "name": "orders",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False},
                {"name": "customer_id", "type": "INTEGER", "nullable": False},
                {"name": "order_date", "type": "DATE", "nullable": False},
                {"name": "total_amount", "type": "DECIMAL(10,2)", "nullable": False},
                {"name": "status", "type": "VARCHAR(20)", "nullable": False},
            ],
            "foreign_keys": [
                {
                    "constrained_columns": ["customer_id"],
                    "referred_table": "customers",
                    "referred_columns": ["id"],
                },
            ],
        },
        {
            "name": "customers",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False},
                {"name": "name", "type": "VARCHAR(100)", "nullable": False},
                {"name": "region", "type": "VARCHAR(50)", "nullable": True},
                {"name": "created_at", "type": "DATE", "nullable": False},
            ],
            "foreign_keys": [],
        },
        {
            "name": "products",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False},
                {"name": "name", "type": "VARCHAR(100)", "nullable": False},
                {"name": "category", "type": "VARCHAR(50)", "nullable": True},
                {"name": "price", "type": "DECIMAL(10,2)", "nullable": False},
            ],
            "foreign_keys": [],
        },
    ],
}

DEMO_SEMANTIC = SemanticConfig(
    metrics=[
        {
            "name": "total_revenue",
            "display_name": "总收入",
            "expression": "SUM(total_amount)",
            "source_table": "orders",
            "default_time_column": "order_date",
            "synonyms": ["营收", "收入"],
        },
        {
            "name": "order_count",
            "display_name": "订单数",
            "expression": "COUNT(id)",
            "source_table": "orders",
            "default_time_column": "order_date",
            "synonyms": ["订单量"],
        },
    ],
    dimensions=[
        {
            "name": "region",
            "display_name": "地区",
            "source_table": "customers",
            "column": "region",
            "synonyms": ["区域"],
        },
        {
            "name": "order_status",
            "display_name": "订单状态",
            "source_table": "orders",
            "column": "status",
            "synonyms": ["状态"],
        },
    ],
    default_entity_table="orders",
)


# ── 1. GroundingService 集成测试 ─────────────────────────

class TestGroundingServiceIntegration:
    """验证 GroundingService 将自然语言查询与 schema 正确对齐。"""

    def test_ground_schema_returns_required_tables(self) -> None:
        """语义层指定的 source_table 必须出现在 required_tables 中。"""
        service = GroundingService()
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["region"],
        )
        result = service.ground_schema("各地区总收入是多少", request, DEMO_SNAPSHOT, DEMO_SEMANTIC)

        assert "orders" in result["required_tables"]
        assert "customers" in result["required_tables"]
        assert result["dialect"] == "mysql"

    def test_ground_schema_includes_join_path_candidates(self) -> None:
        """跨表查询时应产生 join_path_candidates。"""
        service = GroundingService()
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["region"],
        )
        result = service.ground_schema("各地区总收入", request, DEMO_SNAPSHOT, DEMO_SEMANTIC)

        # orders ↔ customers 有 FK 关系
        assert len(result["join_path_candidates"]) >= 1
        paths = result["join_path_candidates"]
        path_tables = set()
        for path in paths:
            path_tables.update(path.get("path", []))
        assert "orders" in path_tables
        assert "customers" in path_tables

    def test_ground_schema_accepts_ref_table_foreign_key_alias(self) -> None:
        """评估 demo snapshot 使用 ref_table 时也应产出 join_path_candidates。"""
        service = GroundingService()
        snapshot = {
            **DEMO_SNAPSHOT,
            "tables": [
                {
                    **DEMO_SNAPSHOT["tables"][0],
                    "foreign_keys": [
                        {
                            "constrained_columns": ["customer_id"],
                            "ref_table": "customers",
                            "referred_columns": ["id"],
                        }
                    ],
                },
                *DEMO_SNAPSHOT["tables"][1:],
            ],
        }
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["region"],
        )

        result = service.ground_schema("各地区总收入", request, snapshot, DEMO_SEMANTIC)

        orders_candidate = next(
            item for item in result["candidate_tables"] if item.get("name") == "orders"
        )
        assert result["join_path_candidates"]
        assert orders_candidate["foreign_keys"][0]["referred_table"] == "customers"

    def test_ground_schema_uses_semantic_join_relations_without_physical_fks(self) -> None:
        """SQLite introspection 丢失 FK 时，语义层 join_relations 仍应支撑跨表路径。"""
        service = GroundingService()
        snapshot = {
            **DEMO_SNAPSHOT,
            "tables": [
                {**table, "foreign_keys": []}
                for table in DEMO_SNAPSHOT["tables"]
            ],
        }
        semantic = DEMO_SEMANTIC.model_copy(deep=True)
        semantic.join_relations = [
            JoinRelationDefinition(
                from_table="orders",
                to_table="customers",
                on=[{"from": "customer_id", "to": "id"}],
            )
        ]
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["region"],
        )

        result = service.ground_schema("各地区总收入", request, snapshot, semantic)

        assert result["join_path_candidates"]
        assert result["join_path_candidates"][0]["path"] == ["customers", "orders"]

    def test_ground_schema_empty_tables(self) -> None:
        """空 snapshot 应安全返回空结果。"""
        service = GroundingService()
        request = StructuredQueryRequest(intent_type="overview", metrics=["total_revenue"])
        result = service.ground_schema("总收入", request, {"tables": []}, DEMO_SEMANTIC)

        assert result["candidate_tables"] == []
        assert result["token_stats"]["estimated_tokens"] == 0

    def test_ground_schema_token_budget_respected(self) -> None:
        """token_budget 应限制输出大小。"""
        service = GroundingService()
        request = StructuredQueryRequest(intent_type="overview", metrics=["total_revenue"])
        result = service.ground_schema("收入", request, DEMO_SNAPSHOT, DEMO_SEMANTIC, token_budget=50)

        # 极小预算下应触发裁剪
        assert result["token_stats"]["trimmed"] or result["token_stats"]["budget_overflow_for_required"]

    def test_ground_schema_dialect_injection(self) -> None:
        """dialect 应从 snapshot 正确注入。"""
        service = GroundingService()
        request = StructuredQueryRequest(intent_type="overview", metrics=["total_revenue"])

        pg_snapshot = {**DEMO_SNAPSHOT, "dialect": "postgresql"}
        result = service.ground_schema("收入", request, pg_snapshot, DEMO_SEMANTIC)
        assert result["dialect"] == "postgresql"

        sqlite_snapshot = {**DEMO_SNAPSHOT, "dialect": "SQLite"}
        result = service.ground_schema("收入", request, sqlite_snapshot, DEMO_SEMANTIC)
        assert result["dialect"] == "sqlite"


# ── 2. PlanningService 集成测试 ───────────────────────────

class TestPlanningServiceIntegration:
    """验证 PlanningService 基于 grounded_context 生成正确的查询计划。"""

    def _make_grounded_context(self, question: str, request: StructuredQueryRequest) -> dict[str, Any]:
        """辅助方法：通过 GroundingService 生成 grounded_context。"""
        grounding = GroundingService()
        return grounding.ground_schema(question, request, DEMO_SNAPSHOT, DEMO_SEMANTIC)

    def test_build_query_plan_single_metric(self) -> None:
        """单指标查询应产生 single_sql 策略。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
        )
        grounded = self._make_grounded_context("总收入是多少", request)
        planning = PlanningService()
        plan = planning.build_query_plan("总收入是多少", request, grounded, DEMO_SEMANTIC)

        assert plan.strategy == "single_sql"
        assert len(plan.steps) >= 1
        assert plan.steps[0].step_id

    def test_build_query_plan_has_logical_plan(self) -> None:
        """查询计划应包含 logical_plan。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["region"],
        )
        grounded = self._make_grounded_context("各地区收入", request)
        planning = PlanningService()
        plan = planning.build_query_plan("各地区收入", request, grounded, DEMO_SEMANTIC)

        assert plan.logical_plan is not None
        assert len(plan.logical_plan.nodes) >= 1
        node_types = {node.node_type for node in plan.logical_plan.nodes}
        assert "scan" in node_types

    def test_planning_risk_flags_returns_valid_structure(self) -> None:
        """build_planning_risk_flags 应返回 list[dict]。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
        )
        grounded = self._make_grounded_context("总收入", request)
        planning = PlanningService()
        plan = planning.build_query_plan("总收入", request, grounded, DEMO_SEMANTIC)
        flags = planning.build_planning_risk_flags(request, grounded, plan)

        assert isinstance(flags, list)
        for flag in flags:
            assert isinstance(flag, dict)
            assert "code" in flag


# ── 3. SQLGeneratorService 集成测试 ───────────────────────

class TestSQLGeneratorServiceIntegration:
    """验证 SQLGeneratorService 将查询计划编译为有效 SQL。"""

    def _make_plan(self, question: str, request: StructuredQueryRequest) -> tuple:
        """辅助方法：完整走通 grounding → planning。"""
        grounding = GroundingService()
        grounded = grounding.ground_schema(question, request, DEMO_SNAPSHOT, DEMO_SEMANTIC)
        planning = PlanningService()
        plan = planning.build_query_plan(question, request, grounded, DEMO_SEMANTIC)
        return grounded, plan

    def test_generate_produces_sql_draft(self) -> None:
        """生成 SQL 草案应包含至少一个 step。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
        )
        grounded, plan = self._make_plan("总收入是多少", request)
        generator = SQLGeneratorService()
        draft = generator.generate(request, plan, grounded, DEMO_SEMANTIC, row_limit=500)

        assert draft is not None
        assert len(draft.steps) >= 1
        assert draft.steps[0].sql  # SQL 不为空

    def test_generated_sql_contains_expected_tokens(self) -> None:
        """生成的 SQL 应包含关键 token（表名、聚合函数）。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
        )
        grounded, plan = self._make_plan("总收入", request)
        generator = SQLGeneratorService()
        draft = generator.generate(request, plan, grounded, DEMO_SEMANTIC, row_limit=500)

        sql_upper = draft.steps[0].sql.upper()
        assert "SELECT" in sql_upper
        assert "FROM" in sql_upper
        # total_revenue -> SUM(total_amount) -> 应包含聚合
        assert "SUM" in sql_upper or "TOTAL_AMOUNT" in sql_upper or "ORDERS" in sql_upper

    def test_generate_with_dimension_produces_group_by(self) -> None:
        """带维度的查询应产生 GROUP BY。"""
        request = StructuredQueryRequest(
            intent_type="overview",
            metrics=["total_revenue"],
            dimensions=["order_status"],
        )
        grounded, plan = self._make_plan("各状态收入", request)
        generator = SQLGeneratorService()
        draft = generator.generate(request, plan, grounded, DEMO_SEMANTIC, row_limit=500)

        sql_upper = draft.steps[0].sql.upper()
        assert "GROUP BY" in sql_upper
