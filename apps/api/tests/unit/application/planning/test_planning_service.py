"""planning application 规划服务测试。

覆盖 schema grounding、query plan 构建、LLM/rule selector、guard flag 和 logical plan validation。
职责边界：验证 PlanningService 作为 application owner 如何编排语义快照、规则规划、LLM 候选和 logical plan 分析。
不覆盖 SQL 编译器最终 SQL 生成细节。
"""

import asyncio
import json
from typing import Any

from app.application.planning.service import PlanningService
from app.domain.planning.plan_contract import PlanContractService
from app.models.enums import IntentType
from app.models.schemas import (
    LogicalPlan,
    LogicalPlanNode,
    MetricFilterCondition,
    PlanStep,
    QueryPlan,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


class _FakePlanningLLMService:
    def __init__(self, candidate: dict[str, Any] | None = None) -> None:
        self.candidate = candidate or {}
        self.calls = 0

    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        self.calls += 1
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "planning-test-model", "provider": "local"})(),
            1,
            type("ProviderResponse", (), {"content": json.dumps(self.candidate, ensure_ascii=False)})(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "planning-test-model",
            "attempts": 1,
            "prompt_tokens": 40,
            "completion_tokens": 20,
            "total_tokens": 60,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-planning-llm",
        }


def build_snapshot() -> dict:
    return {
        "tables": [
            {
                "name": "sales_orders",
                "columns": [
                    {"name": "order_id", "type": "INTEGER", "nullable": False, "default": None},
                    {"name": "order_date", "type": "DATE", "nullable": False, "default": None},
                    {"name": "order_amount", "type": "DECIMAL", "nullable": False, "default": None},
                    {"name": "gross_profit", "type": "DECIMAL", "nullable": False, "default": None},
                    {"name": "category_name", "type": "VARCHAR", "nullable": True, "default": None},
                    {"name": "store_id", "type": "INTEGER", "nullable": False, "default": None},
                    {"name": "customer_id", "type": "INTEGER", "nullable": False, "default": None},
                    {"name": "channel_name", "type": "VARCHAR", "nullable": True, "default": None},
                ],
                "foreign_keys": [
                    {
                        "constrained_columns": ["store_id"],
                        "referred_table": "dim_stores",
                        "referred_columns": ["store_id"],
                    },
                    {
                        "constrained_columns": ["customer_id"],
                        "referred_table": "dim_customers",
                        "referred_columns": ["customer_id"],
                    },
                ],
            },
            {
                "name": "dim_stores",
                "columns": [
                    {"name": "store_id", "type": "INTEGER", "nullable": False, "default": None},
                    {"name": "store_name", "type": "VARCHAR", "nullable": False, "default": None},
                    {"name": "region_name", "type": "VARCHAR", "nullable": True, "default": None},
                    {"name": "city_name", "type": "VARCHAR", "nullable": True, "default": None},
                ],
                "foreign_keys": [],
            },
            {
                "name": "dim_customers",
                "columns": [
                    {"name": "customer_id", "type": "INTEGER", "nullable": False, "default": None},
                    {"name": "customer_level", "type": "VARCHAR", "nullable": False, "default": None},
                    {"name": "customer_phone", "type": "VARCHAR", "nullable": True, "default": None},
                    {"name": "signup_date", "type": "DATE", "nullable": True, "default": None},
                ],
                "foreign_keys": [],
            },
        ]
    }


def build_semantic() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            {
                "name": "营收",
                "expression": "SUM(order_amount)",
                "source_table": "sales_orders",
                "display_name": "营收",
                "synonyms": ["销售额", "gmv"],
                "default_time_column": "order_date",
            },
            {
                "name": "毛利",
                "expression": "SUM(gross_profit)",
                "source_table": "sales_orders",
                "display_name": "毛利",
                "synonyms": ["利润"],
                "default_time_column": "order_date",
            },
            {
                "name": "订单数",
                "expression": "COUNT(order_id)",
                "source_table": "sales_orders",
                "display_name": "订单数",
                "synonyms": ["订单量"],
                "default_time_column": "order_date",
            },
        ],
        dimensions=[
            {
                "name": "门店",
                "source_table": "dim_stores",
                "column": "store_name",
                "display_name": "门店",
                "synonyms": ["店铺"],
                "drilldown_to": ["区域"],
            },
            {
                "name": "客户等级",
                "source_table": "dim_customers",
                "column": "customer_level",
                "display_name": "客户等级",
                "synonyms": ["会员等级"],
                "drilldown_to": [],
            },
            {
                "name": "品类",
                "source_table": "sales_orders",
                "column": "category_name",
                "display_name": "品类",
                "synonyms": ["类目"],
                "drilldown_to": ["渠道"],
            },
            {
                "name": "渠道",
                "source_table": "sales_orders",
                "column": "channel_name",
                "display_name": "渠道",
                "synonyms": ["来源渠道"],
                "drilldown_to": [],
            },
        ],
        drilldown_rules=[
            {
                "metric_name": "营收",
                "dimensions": ["门店", "品类", "渠道"],
                "description": "先看门店，再看品类，最后看渠道",
            }
        ],
        default_entity_table="sales_orders",
    )


def test_ground_schema_prioritizes_required_tables_and_fields() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    context = service.ground_schema("上个月各门店营收怎么样", request, build_snapshot(), semantic)

    assert context["candidate_tables"][0]["name"] == "sales_orders"
    table_names = [table["name"] for table in context["candidate_tables"]]
    assert "dim_stores" in table_names
    candidate_fields = {(item["table"], item["field"]) for item in context["candidate_fields"]}
    assert ("sales_orders", "order_amount") in candidate_fields
    assert ("sales_orders", "order_date") in candidate_fields
    assert ("dim_stores", "store_name") in candidate_fields
    assert "sales_orders" in context["required_tables"]
    assert context["grounding_candidates"]
    assert any(item["table"] == "sales_orders" for item in context["grounding_candidates"])
    assert any(
        item["from_table"] == "dim_stores" and item["to_table"] == "sales_orders"
        for item in context["join_path_candidates"]
    )
    assert context["token_stats"]["estimated_tokens"] <= context["token_stats"]["budget"]
    assert context["token_stats"]["required_tables_preserved"] is True
    evidence = context["grounding_evidence"]
    assert evidence["version"] == "0.1"
    assert evidence["summary"]["total_count"] >= 4
    metric_evidence = {
        item["name"]: item for item in evidence["by_scope"]["metric"]
    }
    assert metric_evidence["营收"]["status"] == "grounded"
    assert metric_evidence["营收"]["table"] == "sales_orders"
    dimension_evidence = {
        item["name"]: item for item in evidence["by_scope"]["dimension"]
    }
    assert dimension_evidence["门店"]["status"] == "grounded"
    assert evidence["by_scope"]["time"][0]["status"] == "grounded"


def test_ground_schema_expands_related_tables_and_respects_token_budget() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )

    context = service.ground_schema(
        "上个月门店营收下滑的原因是什么，继续看客户等级",
        request,
        build_snapshot(),
        semantic,
        token_budget=120,
    )

    assert context["candidate_tables"]
    assert context["candidate_tables"][0]["name"] == "sales_orders"
    assert context["token_stats"]["trimmed"] is True
    assert context["token_stats"]["estimated_tokens"] <= 120
    assert context["token_stats"]["required_tables_preserved"] is True
    total_columns = sum(len(table["columns"]) for table in context["candidate_tables"])
    assert total_columns < 15


def test_ground_schema_force_preserves_required_tables_when_budget_is_too_small() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    context = service.ground_schema(
        "上个月各门店营收为什么有差异，继续看客户等级",
        request,
        build_snapshot(),
        semantic,
        token_budget=1,
    )

    table_names = {table["name"] for table in context["candidate_tables"]}
    assert {"sales_orders", "dim_stores", "dim_customers"}.issubset(table_names)
    assert context["token_stats"]["required_tables_preserved"] is True
    assert context["token_stats"]["budget_overflow_for_required"] is True
    assert set(context["token_stats"]["forced_required_tables"]) == {"sales_orders", "dim_stores", "dim_customers"}


def test_ground_schema_preserves_role_scope_tables_and_fields() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )

    context = service.ground_schema(
        "最近30天各门店营收怎么样",
        request,
        build_snapshot(),
        semantic,
        token_budget=120,
    )

    assert "dim_customers" in context["required_tables"]
    assert "customer_level" in context["required_fields"].get("dim_customers", [])
    candidate_fields = {(item["table"], item["field"]) for item in context["candidate_fields"]}
    assert ("dim_customers", "customer_level") in candidate_fields


def test_ground_schema_preserves_explicit_drilldown_target_tables_and_fields() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    context = service.ground_schema(
        "最近30天各门店营收怎么样",
        request,
        build_snapshot(),
        semantic,
        token_budget=120,
    )

    assert "sales_orders" in context["required_tables"]
    assert "category_name" in context["required_fields"].get("sales_orders", [])
    candidate_fields = {(item["table"], item["field"]) for item in context["candidate_fields"]}
    assert ("sales_orders", "category_name") in candidate_fields


def test_ground_schema_does_not_guess_unrelated_tables_when_request_is_already_grounded() -> None:
    service = PlanningService()
    semantic = build_semantic()
    snapshot = build_snapshot()
    snapshot["tables"].append(
        {
            "name": "marketing_campaigns",
            "columns": [
                {"name": "campaign_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "campaign_name", "type": "VARCHAR", "nullable": False, "default": None},
                {"name": "campaign_budget", "type": "DECIMAL", "nullable": True, "default": None},
            ],
            "foreign_keys": [],
        }
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )

    context = service.ground_schema(
        "上个月各门店营收怎么样，顺便看看 campaign_name 这个词会不会把表猜偏",
        request,
        snapshot,
        semantic,
        token_budget=200,
    )

    table_names = [table["name"] for table in context["candidate_tables"]]
    assert "marketing_campaigns" not in table_names
    assert all(item["table"] != "marketing_campaigns" for item in context["grounding_candidates"])


def test_ground_schema_keeps_lexical_bootstrap_when_request_has_no_structured_anchor() -> None:
    service = PlanningService()
    semantic = build_semantic()
    snapshot = build_snapshot()
    snapshot["tables"].append(
        {
            "name": "marketing_campaigns",
            "columns": [
                {"name": "campaign_id", "type": "INTEGER", "nullable": False, "default": None},
                {"name": "campaign_name", "type": "VARCHAR", "nullable": False, "default": None},
                {"name": "campaign_budget", "type": "DECIMAL", "nullable": True, "default": None},
            ],
            "foreign_keys": [],
        }
    )
    request = StructuredQueryRequest(intent_type=IntentType.UNKNOWN)

    context = service.ground_schema(
        "campaign_name 相关的活动预算情况怎么样",
        request,
        snapshot,
        semantic,
        token_budget=1000,
    )

    table_names = [table["name"] for table in context["candidate_tables"]]
    assert "marketing_campaigns" in table_names
    candidate_fields = {(item["table"], item["field"]) for item in context["candidate_fields"]}
    assert ("marketing_campaigns", "campaign_name") in candidate_fields


def test_build_query_plan_uses_updated_route_score_rules() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
        requires_clarification=True,
    )
    grounded_context = {
        "candidate_tables": [
            {"name": f"table_{index}", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}
            for index in range(6)
        ]
    }

    plan = service.build_query_plan("上个月为什么营收和毛利同时下滑，需要进一步拆解原因", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert plan.decomposition_score >= 2
    assert plan.route_score >= 4
    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id is not None
    assert any(node.node_type == "compare" for node in plan.logical_plan.nodes)


def test_build_query_plan_expands_multi_level_drilldown_chain() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收为什么有差异", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "drilldown_2"]
    assert plan.steps[1].target_dimension == "品类"
    assert plan.steps[1].binding_dimensions == ["门店"]
    assert plan.steps[2].target_dimension == "渠道"
    assert plan.steps[2].depends_on == ["main", "drilldown_1"]
    assert plan.steps[2].binding_dimensions == ["门店", "品类"]
    assert plan.logical_plan is not None
    assert [node.node_type for node in plan.logical_plan.nodes[:3]] == ["scan", "filter", "aggregate"]
    assert any(node.node_type == "group_by" for node in plan.logical_plan.nodes)


def test_build_query_plan_adds_aggregate_step_for_contribution_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收差异主要由哪些品类贡献", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    assert plan.steps[-1].step_type == "aggregate"
    assert plan.steps[-1].target_dimension == "品类"
    assert plan.steps[-1].depends_on == ["drilldown_1"]
    assert plan.logical_plan is not None
    assert plan.logical_plan.nodes[-1].metadata["step_id"] == "aggregate_1"


def test_build_query_plan_adds_aggregate_step_for_share_of_total_mode_without_keyword_cues() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        aggregation_mode="share_of_total",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收怎么样", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    assert plan.steps[1].target_dimension == "品类"
    assert plan.steps[-1].step_type == "aggregate"
    assert plan.steps[-1].target_dimension == "品类"


def test_build_query_plan_async_skips_llm_for_deterministic_share_of_total() -> None:
    llm_service = _FakePlanningLLMService(
        {
            "strategy": "single_sql",
            "steps": [
                {
                    "step_id": "main",
                    "name": "主查询",
                    "goal": "错误降级为单 SQL",
                    "step_type": "main",
                    "depends_on": [],
                }
            ],
            "confidence": 0.99,
        }
    )
    service = PlanningService(llm_service=llm_service)
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["毛利"],
        dimensions=["门店"],
        drilldown_target="品类",
        aggregation_mode="share_of_total",
        time_range={"start": "2026-04-09", "end": "2026-05-09"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}
        ]
    }

    plan = asyncio.run(
        service.build_query_plan_async(
            "最近30天各门店毛利构成里哪些品类贡献最大",
            request,
            grounded_context,
            build_semantic(),
        )
    )

    assert llm_service.calls == 0
    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    assert plan.steps[-1].step_type == "aggregate"
    assert any(
        signal.get("code") == "deterministic_share_of_total_fast_path"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_async_skips_llm_for_deterministic_comparison_reason() -> None:
    llm_service = _FakePlanningLLMService({"strategy": "single_sql", "steps": []})
    service = PlanningService(llm_service=llm_service)
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["毛利"],
        dimensions=[],
        time_range={"start": "2026-04-01", "end": "2026-05-01"},
        comparison_basis="period_over_period",
        aggregation_mode="comparison",
        evidence_expectation="strict",
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}
        ]
    }

    plan = asyncio.run(
        service.build_query_plan_async(
            "利润为什么下降了？",
            request,
            grounded_context,
            build_semantic(),
        )
    )

    assert llm_service.calls == 0
    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "comparison"]
    assert any(
        signal.get("code") == "deterministic_comparison_reason_fast_path"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_async_skips_llm_for_deterministic_ranking_display() -> None:
    llm_service = _FakePlanningLLMService({"strategy": "multi_step", "steps": []})
    service = PlanningService(llm_service=llm_service)
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
        ranking_order="desc",
        aggregation_mode="ranking",
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {
                "name": "inventory_snapshots",
                "columns": [],
                "foreign_keys": [],
                "score": 0.9,
                "reasons": [],
            },
        ]
    }

    plan = asyncio.run(
        service.build_query_plan_async(
            "各门店按营收排名并显示对应库存量",
            request,
            grounded_context,
            build_semantic(),
        )
    )

    assert llm_service.calls == 0
    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert any(
        signal.get("code") == "deterministic_ranking_display_fast_path"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_keeps_direct_share_filter_as_single_sql() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        metric_filters=[{"metric_name": "营收", "operator": ">", "value": 0.3}],
        aggregation_mode="share_of_total",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("各门店上个月营收占比超过30%的有哪些？", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert any(
        signal.get("code") == "structured_share_of_total" and signal.get("decision") == "compile_in_sql"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_does_not_drilldown_when_target_dimension_already_selected() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "品类"],
        drilldown_target="品类",
        ranking_order="desc",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月营收最高的门店的品类分布是什么？", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]


def test_build_query_plan_adds_aggregate_step_for_strict_evidence_expectation_without_keyword_cues() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        evidence_expectation="strict",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收为什么有差异", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    assert plan.steps[1].target_dimension == "品类"
    assert plan.steps[-1].step_type == "aggregate"
    assert plan.steps[-1].target_dimension == "品类"


def test_build_query_plan_raises_decomposition_and_route_from_structured_ir_without_keywords() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        aggregation_mode="share_of_total",
        evidence_expectation="strict",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收怎么样", request, grounded_context, build_semantic())

    assert plan.decomposition_score >= 3
    assert plan.route_score >= 3
    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    assert any(
        signal.get("code") == "structured_share_of_total" and signal.get("decision") == "expand"
        for signal in plan.planning_signal_trace
    )
    assert any(
        signal.get("code") == "strict_evidence_expectation" and signal.get("decision") == "expand"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_keeps_simple_anomaly_question_as_single_sql() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月门店营收异常在哪？", request, grounded_context, build_semantic())

    assert plan.decomposition_score == 1
    assert plan.strategy == "single_sql"
    assert plan.logical_plan is not None
    assert plan.logical_plan.strategy == "single_sql"


def test_build_query_plan_compiles_period_change_filter_in_main_sql() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.ANOMALY,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        comparison_basis="period_over_period",
        metric_filters=[MetricFilterCondition(metric_name="营收", operator="<", value="previous_period")],
        aggregation_mode="comparison",
        evidence_expectation="strict",
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月哪个门店营收下滑最明显？", request, grounded_context, build_semantic())

    assert [step.step_id for step in plan.steps] == ["main"]
    assert plan.strategy == "single_sql"
    assert any(node.node_type == "having" for node in plan.logical_plan.nodes)
    assert any(
        signal.get("code") == "structured_comparison_basis" and signal.get("decision") == "compile_in_sql"
        for signal in plan.planning_signal_trace
    )


def test_build_query_plan_adds_comparison_rollup_for_dimension_comparison() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "comparison", "comparison_rollup_1"]
    assert plan.steps[-1].step_type == "comparison_rollup"
    assert plan.steps[-1].depends_on == ["main", "comparison"]
    assert plan.steps[-1].target_dimension == "门店"
    assert plan.logical_plan is not None
    assert any(node.metadata.get("step_id") == "comparison_rollup_1" for node in plan.logical_plan.nodes)


def test_build_query_plan_honors_explicit_drilldown_target_without_reasoning_keywords() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收怎么样", request, grounded_context, build_semantic())

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1"]
    assert plan.steps[-1].step_type == "drilldown"
    assert plan.steps[-1].target_dimension == "品类"
    assert plan.steps[-1].depends_on == ["main"]


def test_build_query_plan_async_accepts_valid_llm_plan_candidate() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "drilldown_1",
                        "name": "品类下钻",
                        "goal": "继续按品类拆解门店营收",
                        "step_type": "drilldown",
                        "depends_on": ["main"],
                        "binding_dimensions": ["门店"],
                        "target_dimension": "品类",
                    },
                ],
                "notes": ["测试 LLM planning candidate"],
                "confidence": 0.86,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.strategy == "multi_step"
    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1"]
    assert any(item.get("code") == "llm_plan_candidate_selected" for item in plan.planning_signal_trace)
    assert plan.logical_plan is not None
    assert any(node.metadata.get("step_id") == "drilldown_1" for node in plan.logical_plan.nodes)


def test_build_logical_plan_returns_rule_based_logical_plan() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        drilldown_target="品类",
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    logical_plan = service.build_logical_plan("上个月各门店营收怎么样", request, grounded_context, build_semantic())

    assert logical_plan is not None
    assert logical_plan.root_node_id is not None
    assert any(node.node_type == "scan" for node in logical_plan.nodes)


def test_build_logical_plan_async_accepts_llm_wrapper_nodes() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": ["门店"],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单表",
                        "inputs": [],
                        "source_tables": ["sales_orders"],
                        "metrics": [],
                        "dimensions": [],
                        "group_by": [],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                        },
                    },
                    {
                        "node_id": "main_cte",
                        "node_type": "cte",
                        "description": "主查询 wrapper",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                        },
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "aggregate",
                        "description": "聚合营收结果",
                        "inputs": ["main_cte"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                        },
                    },
                ],
                "root_node_id": "aggregate_main",
                "notes": ["测试 LLM logical plan 中的 cte wrapper"],
                "confidence": 0.85,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    logical_plan = asyncio.run(service.build_logical_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert logical_plan is not None
    assert logical_plan.root_node_id == "aggregate_main"
    assert any(node.node_id == "main_cte" and node.node_type == "cte" for node in logical_plan.nodes)


def test_build_planning_risk_flags_skip_unsupported_node_type_for_wrapper_nodes() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "required_fields": {"sales_orders": ["order_id"]},
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=[],
                    dimensions=[],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_cte",
                    node_type="cte",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=[],
                    dimensions=[],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["main_cte"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    risk_codes = {
        item["code"] for item in service.build_planning_risk_flags(request, grounded_context, plan)
    }
    assert "unsupported_logical_node_type" not in risk_codes


def test_build_query_plan_async_accepts_llm_operator_hints_for_wrapper_nodes() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "drilldown_1",
                        "name": "品类下钻",
                        "goal": "继续按品类拆解门店营收",
                        "step_type": "drilldown",
                        "depends_on": ["main"],
                        "binding_dimensions": ["门店"],
                        "target_dimension": "品类",
                        "metadata": {
                            "wrapper_node_type": "cte",
                            "wrapper_name": "drilldown_categories",
                            "node_type_hint": "group_by",
                        },
                    },
                ],
                "confidence": 0.83,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    wrapper_node = next(node for node in plan.logical_plan.nodes if node.node_id == "drilldown_1_cte")
    assert wrapper_node.node_type == "cte"
    assert wrapper_node.metadata["cte_name"] == "drilldown_categories"
    terminal_node = next(node for node in plan.logical_plan.nodes if node.node_id == "drilldown_1_node")
    assert terminal_node.inputs == ["drilldown_1_cte"]
    assert terminal_node.metadata["wrapper_node_type"] == "cte"
    assert terminal_node.metadata["node_type_hint"] == "group_by"


def test_build_query_plan_attaches_dependency_contract_to_cross_step_plan() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        drilldown_target="品类",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = service.build_query_plan("上个月各门店营收差异主要由哪些品类贡献", request, grounded_context, build_semantic())

    assert [step.step_id for step in plan.steps] == ["main", "drilldown_1", "aggregate_1"]
    drilldown_contract = plan.steps[1].metadata["dependency_contract"]
    aggregate_contract = plan.steps[2].metadata["dependency_contract"]
    assert drilldown_contract == [
        {
            "source_step_id": "main",
            "role": "focus",
            "binding_dimension": "门店",
            "description": "main 为 drilldown 提供聚焦条件",
        }
    ]
    assert aggregate_contract == [
        {
            "source_step_id": "drilldown_1",
            "role": "source",
            "binding_dimension": "品类",
            "description": "drilldown_1 为 aggregate 提供聚合来源",
        }
    ]
    assert plan.logical_plan is not None
    drilldown_node = next(node for node in plan.logical_plan.nodes if node.metadata.get("step_id") == "drilldown_1")
    aggregate_node = next(node for node in plan.logical_plan.nodes if node.metadata.get("step_id") == "aggregate_1")
    assert drilldown_node.metadata["dependency_contract"] == drilldown_contract
    assert aggregate_node.metadata["dependency_contract"] == aggregate_contract


def test_build_query_plan_async_accepts_main_step_operator_hints_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "wrapper_node_type": "subquery",
                            "wrapper_name": "main_summary",
                            "node_type_hint": "group_by",
                        },
                    }
                ],
                "confidence": 0.84,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    wrapper_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_subquery")
    assert wrapper_node.node_type == "subquery"
    assert wrapper_node.metadata["subquery_alias"] == "main_summary"
    terminal_node = next(node for node in plan.logical_plan.nodes if node.node_id == "aggregate_main")
    assert terminal_node.inputs == ["main_subquery"]
    assert terminal_node.node_type == "group_by"
    assert terminal_node.metadata["wrapper_node_type"] == "subquery"
    assert terminal_node.metadata["node_type_hint"] == "group_by"


def test_build_query_plan_async_accepts_llm_dependency_contract_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "drilldown_1",
                        "name": "品类下钻",
                        "goal": "继续按品类拆解门店营收",
                        "step_type": "drilldown",
                        "depends_on": ["main"],
                        "binding_dimensions": ["门店"],
                        "target_dimension": "品类",
                        "metadata": {
                            "dependency_contract": [
                                {
                                    "source_step_id": "main",
                                    "role": "focus",
                                    "binding_dimension": "门店",
                                    "description": "根据主查询首行门店继续下钻",
                                }
                            ]
                        },
                    },
                ],
                "confidence": 0.82,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    drilldown_node = next(node for node in plan.logical_plan.nodes if node.node_id == "drilldown_1_node")
    assert drilldown_node.metadata["dependency_contract"] == [
        {
            "source_step_id": "main",
            "role": "focus",
            "binding_dimension": "门店",
            "description": "根据主查询首行门店继续下钻",
        }
    ]


def test_build_query_plan_async_preserves_main_wrapper_hints_through_limit_path() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回客户等级营收排名",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "wrapper_node_type": "cte",
                            "wrapper_name": "main_rank_base",
                            "node_type_hint": "group_by",
                        },
                    }
                ],
                "confidence": 0.85,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        result_limit=3,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月客户等级营收前3名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    wrapper_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_cte")
    assert wrapper_node.node_type == "cte"
    assert wrapper_node.metadata["cte_name"] == "main_rank_base"
    aggregate_node = next(node for node in plan.logical_plan.nodes if node.node_id == "aggregate_main")
    assert aggregate_node.inputs == ["main_cte"]
    assert aggregate_node.node_type == "group_by"
    limit_node = next(node for node in plan.logical_plan.nodes if node.node_id == "limit_main")
    assert limit_node.node_type == "limit"
    assert plan.logical_plan.root_node_id == "limit_main"


def test_build_query_plan_async_accepts_main_step_wrapper_chain_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回客户等级营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "wrapper_node_chain": [
                                {"wrapper_node_type": "subquery", "wrapper_name": "main_inner"},
                                {"wrapper_node_type": "cte", "wrapper_name": "main_outer"},
                            ],
                            "node_type_hint": "group_by",
                        },
                    }
                ],
                "confidence": 0.86,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        result_limit=3,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月客户等级营收前3名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    inner_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_subquery_1")
    outer_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_cte_2")
    aggregate_node = next(node for node in plan.logical_plan.nodes if node.node_id == "aggregate_main")
    limit_node = next(node for node in plan.logical_plan.nodes if node.node_id == "limit_main")
    assert inner_wrapper.node_type == "subquery"
    assert inner_wrapper.metadata["subquery_alias"] == "main_inner"
    assert outer_wrapper.node_type == "cte"
    assert outer_wrapper.inputs == ["main_subquery_1"]
    assert outer_wrapper.metadata["cte_name"] == "main_outer"
    assert aggregate_node.inputs == ["main_cte_2"]
    assert aggregate_node.node_type == "group_by"
    assert aggregate_node.metadata["wrapper_node_chain"][0]["wrapper_node_type"] == "subquery"
    assert aggregate_node.metadata["wrapper_node_chain"][1]["wrapper_node_type"] == "cte"
    assert limit_node.node_type == "limit"


def test_build_query_plan_async_accepts_main_step_post_node_chain_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收前5名",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "node_type_hint": "group_by",
                            "post_node_chain": [
                                {"node_type": "sort", "order_by": [{"field": "营收", "direction": "DESC"}]},
                                {"node_type": "limit", "limit": 5},
                            ],
                        },
                    }
                ],
                "confidence": 0.87,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收前5名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    sort_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_sort_1")
    limit_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_limit_2")
    assert sort_node.node_type == "sort"
    assert sort_node.order_by == [{"field": "营收", "direction": "DESC"}]
    assert limit_node.node_type == "limit"
    assert limit_node.limit == 5
    assert plan.logical_plan.root_node_id == "main_limit_2"


def test_build_query_plan_async_accepts_main_complex_operator_chain_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回客户等级营收前3名",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "wrapper_node_chain": [
                                {"wrapper_node_type": "subquery", "wrapper_name": "main_inner"},
                                {"wrapper_node_type": "cte", "wrapper_name": "main_outer"},
                            ],
                            "node_type_hint": "group_by",
                            "post_node_chain": [
                                {
                                    "node_type": "having",
                                    "having": [{"metric_name": "营收", "operator": ">", "value": 1000}],
                                },
                                {
                                    "node_type": "window",
                                    "partition_by": ["客户等级"],
                                    "order_by": [{"field": "营收", "direction": "DESC"}],
                                    "limit": 3,
                                    "window_function": "dense_rank",
                                    "window_alias": "__rank",
                                },
                            ],
                        },
                    }
                ],
                "confidence": 0.9,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月客户等级营收前3名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    inner_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_subquery_1")
    outer_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_cte_2")
    having_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_having_1")
    window_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_window_2")
    assert inner_wrapper.node_type == "subquery"
    assert outer_wrapper.node_type == "cte"
    assert having_node.node_type == "having"
    assert having_node.having == [{"metric_name": "营收", "operator": ">", "value": 1000}]
    assert window_node.node_type == "window"
    assert window_node.partition_by == ["客户等级"]
    assert window_node.order_by == [{"field": "营收", "direction": "DESC"}]
    assert window_node.limit == 3
    assert window_node.metadata["window_function"] == "dense_rank"
    assert plan.logical_plan.root_node_id == "main_window_2"


def test_build_query_plan_async_accepts_main_nested_complex_operator_chain_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回客户等级营收前4名",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "wrapper_node_chain": [
                                {"wrapper_node_type": "subquery", "wrapper_name": "main_inner"},
                                {"wrapper_node_type": "cte", "wrapper_name": "main_outer"},
                            ],
                            "node_type_hint": "group_by",
                            "post_node_chain": [
                                {
                                    "node_type": "having",
                                    "having": [{"metric_name": "营收", "operator": ">", "value": 1000}],
                                },
                                {
                                    "node_type": "window",
                                    "partition_by": ["客户等级"],
                                    "order_by": [{"field": "营收", "direction": "DESC"}],
                                    "limit": 2,
                                    "window_function": "dense_rank",
                                    "window_alias": "__rank",
                                },
                                {
                                    "node_type": "sort",
                                    "order_by": [{"field": "营收", "direction": "DESC"}],
                                },
                                {"node_type": "limit", "limit": 4},
                            ],
                        },
                    }
                ],
                "confidence": 0.91,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月客户等级营收前4名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    inner_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_subquery_1")
    outer_wrapper = next(node for node in plan.logical_plan.nodes if node.node_id == "main_cte_2")
    having_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_having_1")
    window_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_window_2")
    sort_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_sort_3")
    limit_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_limit_4")
    assert inner_wrapper.node_type == "subquery"
    assert outer_wrapper.node_type == "cte"
    assert having_node.node_type == "having"
    assert window_node.node_type == "window"
    assert sort_node.node_type == "sort"
    assert sort_node.order_by == [{"field": "营收", "direction": "DESC"}]
    assert limit_node.node_type == "limit"
    assert limit_node.limit == 4
    assert plan.logical_plan.root_node_id == "main_limit_4"


def test_build_query_plan_async_accepts_llm_logical_nodes_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收前3名",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "main_subquery",
                        "node_type": "subquery",
                        "description": "主查询内层包装",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                            "subquery_alias": "main_summary",
                        },
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "门店营收聚合",
                        "inputs": ["main_subquery"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                            "wrapper_node_type": "subquery",
                            "node_type_hint": "group_by",
                        },
                    },
                    {
                        "node_id": "main_limit",
                        "node_type": "limit",
                        "description": "只保留前三条",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "limit": 3,
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "main_limit",
                "confidence": 0.9,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        result_limit=3,
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收前3名", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id == "main_limit"
    assert [node.node_id for node in plan.logical_plan.nodes] == [
        "scan_main",
        "main_subquery",
        "aggregate_main",
        "main_limit",
    ]
    subquery_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_subquery")
    aggregate_node = next(node for node in plan.logical_plan.nodes if node.node_id == "aggregate_main")
    limit_node = next(node for node in plan.logical_plan.nodes if node.node_id == "main_limit")
    assert subquery_node.node_type == "subquery"
    assert subquery_node.metadata["subquery_alias"] == "main_summary"
    assert aggregate_node.inputs == ["main_subquery"]
    assert aggregate_node.node_type == "group_by"
    assert limit_node.limit == 3
    assert any(item.get("code") == "llm_logical_plan_selected" for item in plan.planning_signal_trace)


def test_build_query_plan_async_derives_main_step_from_llm_logical_plan_when_steps_missing() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "门店营收聚合",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.81,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert [step.step_id for step in plan.steps] == ["main"]
    assert plan.steps[0].step_type == "main"
    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id == "aggregate_main"
    assert any(item.get("code") == "llm_plan_steps_derived_from_logical_plan" for item in plan.planning_signal_trace)
    assert any(item.get("code") == "llm_logical_plan_selected" for item in plan.planning_signal_trace)


def test_build_query_plan_async_derives_multistep_plan_from_llm_logical_plan_when_steps_missing() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "comparison_node",
                        "node_type": "compare",
                        "description": "生成对比基线",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "comparison_basis": "period_over_period",
                        "metadata": {
                            "step_id": "comparison",
                            "step_type": "comparison",
                            "dependency_contract": [
                                {
                                    "source_step_id": "main",
                                    "role": "baseline",
                                    "description": "基于主查询生成对比基线",
                                }
                            ],
                        },
                    },
                ],
                "root_node_id": "comparison_node",
                "confidence": 0.79,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert [step.step_id for step in plan.steps] == ["main", "comparison"]
    comparison_step = next(step for step in plan.steps if step.step_id == "comparison")
    assert comparison_step.step_type == "comparison"
    assert comparison_step.depends_on == ["main"]
    assert comparison_step.metadata["dependency_contract"] == [
        {
            "source_step_id": "main",
            "role": "baseline",
            "description": "基于主查询生成对比基线",
        }
    ]
    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id == "comparison_node"
    assert any(item.get("code") == "llm_plan_steps_derived_from_logical_plan" for item in plan.planning_signal_trace)


def test_build_query_plan_async_falls_back_when_llm_logical_nodes_are_invalid() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "坏的 logical node",
                        "inputs": ["missing_scan"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    }
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.43,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(node.node_id == "scan_main" for node in plan.logical_plan.nodes)
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)
    assert not any(node.node_id == "missing_scan" for node in plan.logical_plan.nodes)


def test_build_query_plan_async_falls_back_when_llm_compare_logical_node_missing_comparison_basis() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison",
                        "name": "对比查询",
                        "goal": "生成环比基线",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "comparison_node",
                        "node_type": "compare",
                        "description": "生成对比基线",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "metadata": {
                            "step_id": "comparison",
                            "step_type": "comparison",
                            "dependency_contract": [
                                {
                                    "source_step_id": "main",
                                    "role": "baseline",
                                    "description": "基于主查询生成对比基线",
                                }
                            ],
                        },
                    },
                ],
                "root_node_id": "comparison_node",
                "confidence": 0.76,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(item.get("code") == "llm_plan_candidate_fallback" for item in plan.planning_signal_trace)
    fallback_signal = next(item for item in plan.planning_signal_trace if item.get("code") == "llm_plan_candidate_fallback")
    assert any("comparison_basis" in error for error in fallback_signal.get("validation_errors", []))


def test_build_query_plan_async_uses_step_comparison_basis_for_compare_logical_node() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison",
                        "name": "对比查询",
                        "goal": "生成环比基线",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "comparison_basis": "period_over_period",
                    },
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "comparison_node",
                        "node_type": "compare",
                        "description": "生成对比基线",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "metadata": {
                            "step_id": "comparison",
                            "step_type": "comparison",
                            "dependency_contract": [
                                {
                                    "source_step_id": "main",
                                    "role": "baseline",
                                    "description": "基于主查询生成对比基线",
                                }
                            ],
                        },
                    },
                ],
                "root_node_id": "comparison_node",
                "confidence": 0.76,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id == "comparison_node"
    assert any(item.get("code") == "llm_logical_plan_selected" for item in plan.planning_signal_trace)
    assert not any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)


def test_build_query_plan_async_accepts_llm_multistep_logical_nodes_into_logical_plan() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison",
                        "name": "对比查询",
                        "goal": "生成环比基线",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison_rollup_1",
                        "name": "变化拆解",
                        "goal": "对当前值和基线做变化拆解",
                        "step_type": "comparison_rollup",
                        "depends_on": ["main", "comparison"],
                        "binding_dimensions": ["门店"],
                        "target_dimension": "门店",
                    },
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "comparison_node",
                        "node_type": "compare",
                        "description": "生成对比基线",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "comparison_basis": "period_over_period",
                        "metadata": {
                            "step_id": "comparison",
                            "step_type": "comparison",
                            "dependency_contract": [
                                {
                                    "source_step_id": "main",
                                    "role": "baseline",
                                    "description": "基于主查询生成对比基线",
                                }
                            ],
                        },
                    },
                    {
                        "node_id": "comparison_rollup_node",
                        "node_type": "aggregate",
                        "description": "变化拆解逻辑节点",
                        "inputs": ["aggregate_main", "comparison_node"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "comparison_rollup_1",
                            "step_type": "comparison_rollup",
                            "dependency_contract": [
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
                        },
                    },
                ],
                "root_node_id": "comparison_rollup_node",
                "confidence": 0.91,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert plan.strategy == "multi_step"
    assert plan.logical_plan is not None
    assert plan.logical_plan.root_node_id == "comparison_rollup_node"
    assert [node.node_id for node in plan.logical_plan.nodes] == [
        "scan_main",
        "aggregate_main",
        "comparison_node",
        "comparison_rollup_node",
    ]
    comparison_node = next(node for node in plan.logical_plan.nodes if node.node_id == "comparison_node")
    rollup_node = next(node for node in plan.logical_plan.nodes if node.node_id == "comparison_rollup_node")
    assert comparison_node.node_type == "compare"
    assert rollup_node.metadata["dependency_contract"][0]["role"] == "current"
    assert rollup_node.metadata["dependency_contract"][1]["role"] == "baseline"
    assert any(item.get("code") == "llm_logical_plan_selected" for item in plan.planning_signal_trace)


def test_build_query_plan_async_falls_back_when_llm_logical_nodes_do_not_cover_required_steps() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison",
                        "name": "对比查询",
                        "goal": "生成环比基线",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "comparison_basis": "period_over_period",
                    },
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.38,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(node.node_id == "comparison_node" for node in plan.logical_plan.nodes)
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)


def test_build_query_plan_async_falls_back_when_llm_logical_nodes_have_multiple_step_terminals() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收概况",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "aggregate_main_a",
                        "node_type": "group_by",
                        "description": "门店营收聚合 A",
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main_b",
                        "node_type": "group_by",
                        "description": "门店营收聚合 B",
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main_a",
                "confidence": 0.88,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(node.node_id == "scan_main" for node in plan.logical_plan.nodes)
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)
    fallback_signal = next(item for item in plan.planning_signal_trace if item.get("code") == "llm_logical_plan_fallback")
    assert any("多个终态节点" in error for error in fallback_signal.get("validation_errors", []))


def test_build_query_plan_async_falls_back_when_llm_logical_join_node_lacks_join_path_metadata() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "scan_store",
                        "node_type": "scan",
                        "description": "扫描门店维度",
                        "source_tables": ["dim_stores"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "join_main",
                        "node_type": "join",
                        "description": "跨表关联",
                        "inputs": ["scan_main", "scan_store"],
                        "source_tables": ["sales_orders", "dim_stores"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "按门店聚合",
                        "inputs": ["join_main"],
                        "source_tables": ["sales_orders", "dim_stores"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.8,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores"],
        "join_path_candidates": [
            {
                "from_table": "sales_orders",
                "to_table": "dim_stores",
                "path": ["sales_orders", "dim_stores"],
            },
        ],
    }

    plan = asyncio.run(service.build_query_plan_async("各门店营收是多少", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)
    fallback_signal = next(item for item in plan.planning_signal_trace if item.get("code") == "llm_logical_plan_fallback")
    assert fallback_signal.get("validation_errors")
    assert any("join" in error for item in plan.planning_signal_trace if item.get("code") == "llm_logical_plan_fallback" and "validation_errors" in item for error in item["validation_errors"])


def test_build_query_plan_async_falls_back_when_llm_logical_join_path_cannot_cover_source_tables() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "scan_store",
                        "node_type": "scan",
                        "description": "扫描门店维度",
                        "source_tables": ["dim_stores"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "scan_customer",
                        "node_type": "scan",
                        "description": "扫描客户维度",
                        "source_tables": ["dim_customers"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "join_main",
                        "node_type": "join",
                        "description": "跨表关联",
                        "inputs": ["scan_main", "scan_store", "scan_customer"],
                        "source_tables": ["sales_orders", "dim_stores", "dim_customers"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                            "join_path_candidates": [
                                {
                                    "from_table": "sales_orders",
                                    "to_table": "dim_stores",
                                    "path": ["sales_orders", "dim_stores"],
                                }
                            ],
                        },
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "按门店聚合",
                        "inputs": ["join_main"],
                        "source_tables": ["sales_orders", "dim_stores", "dim_customers"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.8,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores", "dim_customers"],
    }

    plan = asyncio.run(service.build_query_plan_async("各门店和客户等级营收是多少", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)
    fallback_signal = next(item for item in plan.planning_signal_trace if item.get("code") == "llm_logical_plan_fallback")
    assert any("source_tables" in error or "join_path" in error for error in fallback_signal.get("validation_errors", []))


def test_build_query_plan_async_accepts_llm_logical_join_node_with_valid_join_path_metadata() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "scan_store",
                        "node_type": "scan",
                        "description": "扫描门店维度",
                        "source_tables": ["dim_stores"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "join_main",
                        "node_type": "join",
                        "description": "跨表关联",
                        "inputs": ["scan_main", "scan_store"],
                        "source_tables": ["sales_orders", "dim_stores"],
                        "metadata": {
                            "step_id": "main",
                            "step_type": "main",
                            "join_path_candidates": [
                                {
                                    "from_table": "sales_orders",
                                    "to_table": "dim_stores",
                                    "path": ["sales_orders", "dim_stores"],
                                }
                            ],
                        },
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "按门店聚合",
                        "inputs": ["join_main"],
                        "source_tables": ["sales_orders", "dim_stores"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.8,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores"],
        "join_path_candidates": [
            {
                "from_table": "sales_orders",
                "to_table": "dim_stores",
                "path": ["sales_orders", "dim_stores"],
            },
        ],
    }

    plan = asyncio.run(service.build_query_plan_async("各门店营收是多少", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(item.get("code") == "llm_logical_plan_selected" for item in plan.planning_signal_trace)
    assert any(item.node_type == "join" for item in plan.logical_plan.nodes for item in [item] if item.node_id == "join_main")


def test_build_query_plan_async_falls_back_when_llm_logical_nodes_cross_step_input_is_not_declared_dependency() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    },
                    {
                        "step_id": "comparison_rollup_1",
                        "name": "变化拆解",
                        "goal": "生成变化拆解",
                        "step_type": "comparison_rollup",
                        "depends_on": [],
                        "binding_dimensions": ["门店"],
                        "target_dimension": "门店",
                    },
                ],
                "logical_nodes": [
                    {
                        "node_id": "scan_main",
                        "node_type": "scan",
                        "description": "扫描销售订单",
                        "source_tables": ["sales_orders"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "当前期门店营收",
                        "inputs": ["scan_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    },
                    {
                        "node_id": "comparison_rollup_node",
                        "node_type": "aggregate",
                        "description": "非法跨 step 输入",
                        "inputs": ["aggregate_main"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {
                            "step_id": "comparison_rollup_1",
                            "step_type": "comparison_rollup",
                            "dependency_contract": [],
                        },
                    },
                ],
                "root_node_id": "comparison_rollup_node",
                "confidence": 0.81,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic()))

    assert plan.logical_plan is not None
    assert any(item.get("code") == "llm_logical_plan_fallback" for item in plan.planning_signal_trace)
    fallback_signal = next(item for item in plan.planning_signal_trace if item.get("code") == "llm_logical_plan_fallback")
    assert any("未声明在 step.depends_on" in error for error in fallback_signal.get("validation_errors", []))


def test_build_query_plan_async_falls_back_when_post_node_chain_is_invalid() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "坏的后置算子链",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                        "metadata": {
                            "post_node_chain": [
                                {
                                    "node_type": "having",
                                    "having": [{"metric_name": "不存在指标", "operator": ">", "value": 1000}],
                                },
                                {
                                    "node_type": "window",
                                    "partition_by": ["不存在维度"],
                                    "order_by": [{"field": "不存在指标", "direction": "DESC"}],
                                    "limit": 3,
                                },
                                {"node_type": "limit", "limit": 2},
                            ],
                        },
                    }
                ],
                "confidence": 0.31,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert any(item.get("code") == "llm_plan_candidate_fallback" for item in plan.planning_signal_trace)


def test_build_query_plan_async_falls_back_when_llm_plan_candidate_is_invalid() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "comparison",
                        "name": "坏步骤",
                        "goal": "缺 main 的无效计划",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                    }
                ],
                "confidence": 0.42,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert any(item.get("code") == "llm_plan_candidate_fallback" for item in plan.planning_signal_trace)


def test_build_query_plan_suppresses_drilldown_when_understanding_slots_are_low_confidence() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "understanding_low_confidence_slots": [
            {"slot": "dimensions", "score": 0.41, "reasons": ["heuristic_llm_conflict"]},
            {"slot": "business_object", "score": 0.44, "reasons": ["grounding_issue"]},
        ],
    }

    plan = service.build_query_plan("上个月各门店营收为什么有差异", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert "自动下钻" in plan.explanation
    assert "维度" in plan.explanation or "业务对象" in plan.explanation


def test_build_query_plan_suppresses_comparison_when_comparison_slots_are_low_confidence() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "understanding_low_confidence_slots": [
            {"slot": "comparison_basis", "score": 0.38, "reasons": ["clarification_slot_frequency"]},
        ],
    }

    plan = service.build_query_plan("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert [step.step_id for step in plan.steps] == ["main"]
    assert "对比基线" in plan.explanation
    assert any(
        signal.get("code") == "structured_comparison_basis" and signal.get("decision") == "suppressed"
        for signal in plan.planning_signal_trace
    )


def test_build_planning_risk_flags_includes_suppressed_planning_signals() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "understanding_low_confidence_slots": [
            {"slot": "comparison_basis", "score": 0.38, "reasons": ["clarification_slot_frequency"]},
        ],
    }

    plan = service.build_query_plan("上个月各门店营收环比变化怎么样", request, grounded_context, build_semantic())
    flags = service.build_planning_risk_flags(request, grounded_context, plan)

    assert any(flag.get("code") == "planning_signal_suppressed_path" for flag in flags)
    assert any(
        flag.get("code") == "planning_signal_suppressed_path" and flag.get("path") == "comparison"
        for flag in flags
    )


def test_build_planning_risk_flags_includes_llm_plan_candidate_fallback() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "multi_step",
                "steps": [
                    {
                        "step_id": "comparison",
                        "name": "坏步骤",
                        "goal": "缺 main 的无效计划",
                        "step_type": "comparison",
                        "depends_on": ["main"],
                        "binding_dimensions": [],
                    }
                ],
                "confidence": 0.42,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)

    assert any(
        flag.get("code") == "llm_plan_candidate_fallback" and flag.get("decision") == "fallback"
        for flag in risk_flags
    )
    fallback_flag = next(
        flag for flag in risk_flags if flag.get("code") == "llm_plan_candidate_fallback"
    )
    assert fallback_flag["path"] == "single_sql"
    assert "回退" in str(fallback_flag.get("message", ""))


def test_build_planning_risk_flags_includes_llm_logical_plan_fallback() -> None:
    service = PlanningService(
        llm_service=_FakePlanningLLMService(
            {
                "strategy": "single_sql",
                "steps": [
                    {
                        "step_id": "main",
                        "name": "主查询",
                        "goal": "返回门店营收",
                        "step_type": "main",
                        "depends_on": [],
                        "binding_dimensions": [],
                        "target_dimension": None,
                    }
                ],
                "logical_nodes": [
                    {
                        "node_id": "aggregate_main",
                        "node_type": "group_by",
                        "description": "坏的 logical node",
                        "inputs": ["missing_scan"],
                        "source_tables": ["sales_orders"],
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "group_by": ["门店"],
                        "metadata": {"step_id": "main", "step_type": "main"},
                    }
                ],
                "root_node_id": "aggregate_main",
                "confidence": 0.43,
            }
        )
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
    }

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)

    assert any(
        flag.get("code") == "llm_logical_plan_fallback" and flag.get("decision") == "fallback"
        for flag in risk_flags
    )
    fallback_flag = next(flag for flag in risk_flags if flag.get("code") == "llm_logical_plan_fallback")
    assert fallback_flag["path"] == "single_sql"
    assert fallback_flag["validation_errors"]


def test_build_planning_risk_flags_includes_llm_plan_candidate_skipped_when_llm_failed() -> None:
    class _BrokenPlanningLLMService:
        async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
            raise RuntimeError("planning down")

    service = PlanningService(llm_service=_BrokenPlanningLLMService())
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = asyncio.run(service.build_query_plan_async("上个月各门店营收怎么样", request, grounded_context, build_semantic()))
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)

    assert any(
        flag.get("code") == "llm_plan_candidate_skipped" and flag.get("decision") == "fallback"
        for flag in risk_flags
    )
    skipped_flag = next(flag for flag in risk_flags if flag.get("code") == "llm_plan_candidate_skipped")
    assert skipped_flag["path"] == plan.strategy
    assert "未形成可用的 LLM plan candidate" in str(skipped_flag.get("message", ""))


def test_build_query_plan_suppresses_window_ranking_when_ranking_slots_are_low_confidence() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["渠道", "门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        partition_dimensions=["渠道"],
        result_limit=1,
        ranking_order="desc",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "understanding_low_confidence_slots": [
            {"slot": "partition_dimensions", "score": 0.43, "reasons": ["heuristic_llm_conflict"]},
            {"slot": "business_object", "score": 0.46, "reasons": ["grounding_issue"]},
        ],
    }

    plan = service.build_query_plan("上个月每个渠道营收最高的门店是哪家", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    assert all(node.node_type != "window" for node in plan.logical_plan.nodes)
    assert all(node.node_type != "limit" for node in plan.logical_plan.nodes)
    assert "窗口排名" in plan.explanation
    assert any("窗口排名" in note for note in plan.logical_plan.notes)
    assert any(
        flag["code"] == "understanding_low_confidence_window_ranking_suppressed"
        for flag in plan.logical_plan.guard_flags
    )


def test_build_query_plan_adds_sort_node_for_ranking_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月各门店营收排名如何", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert plan.logical_plan is not None
    sort_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "sort"]
    assert sort_nodes
    assert sort_nodes[-1].metadata["step_id"] == "main"
    assert sort_nodes[-1].order_by == [{"field": "营收", "direction": "desc"}]
    assert plan.logical_plan.root_node_id == sort_nodes[-1].node_id


def test_build_query_plan_adds_having_node_for_metric_threshold_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        metric_filters=[{"metric_name": "营收", "operator": ">", "value": 20000}],
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月营收超过20000的门店有哪些", request, grounded_context, build_semantic())

    assert plan.strategy == "single_sql"
    assert plan.logical_plan is not None
    having_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "having"]
    sort_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "sort"]
    assert having_nodes
    assert having_nodes[-1].metadata["step_id"] == "main"
    assert having_nodes[-1].having == [{"metric_name": "营收", "operator": ">", "value": 20000}]
    assert sort_nodes
    assert sort_nodes[-1].inputs == [having_nodes[-1].node_id]
    assert plan.logical_plan.root_node_id == sort_nodes[-1].node_id


def test_build_query_plan_adds_limit_node_for_top_n_ranking_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        result_limit=2,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月营收前2名的门店有哪些", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    sort_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "sort"]
    limit_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "limit"]
    assert sort_nodes
    assert limit_nodes
    assert limit_nodes[-1].limit == 2
    assert limit_nodes[-1].inputs == [sort_nodes[-1].node_id]
    assert plan.logical_plan.root_node_id == limit_nodes[-1].node_id


def test_build_query_plan_adds_window_node_for_partitioned_top_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["渠道", "门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        partition_dimensions=["渠道"],
        ranking_order="desc",
        result_limit=1,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月每个渠道营收最高的门店是哪家", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    window_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "window"]
    limit_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "limit"]
    assert window_nodes
    assert not limit_nodes
    assert window_nodes[-1].partition_by == ["渠道"]
    assert window_nodes[-1].order_by == [{"field": "营收", "direction": "desc"}]
    assert window_nodes[-1].limit == 1
    assert plan.logical_plan.root_node_id == window_nodes[-1].node_id


def test_build_query_plan_adds_window_node_for_partitioned_bottom_n_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["渠道", "门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        partition_dimensions=["渠道"],
        ranking_order="asc",
        result_limit=2,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月每个渠道营收倒数2名的门店有哪些", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    window_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "window"]
    limit_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "limit"]
    assert window_nodes
    assert not limit_nodes
    assert window_nodes[-1].partition_by == ["渠道"]
    assert window_nodes[-1].order_by == [{"field": "营收", "direction": "asc"}]
    assert window_nodes[-1].limit == 2
    assert plan.logical_plan.root_node_id == window_nodes[-1].node_id


def test_build_query_plan_adds_rank_window_node_for_partitioned_ties_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["渠道", "门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        partition_dimensions=["渠道"],
        ranking_order="desc",
        ranking_window_function="rank",
        result_limit=1,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月每个渠道营收前1名含并列的门店有哪些", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    window_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "window"]
    assert window_nodes
    assert window_nodes[-1].partition_by == ["渠道"]
    assert window_nodes[-1].order_by == [{"field": "营收", "direction": "desc"}]
    assert window_nodes[-1].metadata["window_function"] == "rank"
    assert plan.logical_plan.root_node_id == window_nodes[-1].node_id


def test_build_query_plan_uses_window_for_global_ties_question() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        ranking_order="desc",
        ranking_window_function="rank",
        result_limit=1,
    )
    grounded_context = {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]}

    plan = service.build_query_plan("上个月营收前1名含并列的门店有哪些", request, grounded_context, build_semantic())

    assert plan.logical_plan is not None
    window_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "window"]
    limit_nodes = [node for node in plan.logical_plan.nodes if node.node_type == "limit"]
    assert window_nodes
    assert not limit_nodes
    assert window_nodes[-1].partition_by == []
    assert window_nodes[-1].metadata["window_function"] == "rank"


def test_build_planning_risk_flags_surfaces_grounding_and_join_risks() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        requires_clarification=True,
    )
    grounded_context = {
        "required_tables": ["sales_orders", "dim_stores", "dim_customers"],
        "join_path_candidates": [],
        "token_stats": {
            "trimmed": True,
            "required_tables_preserved": False,
            "budget_overflow_for_required": True,
        },
    }
    plan = service.build_query_plan(
        "上个月各门店营收为什么有差异，继续看客户等级",
        request,
        {"candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}]},
        build_semantic(),
    )

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}

    assert "grounding_trimmed" in risk_codes
    assert "required_table_budget_overflow" in risk_codes
    assert "required_tables_missing" in risk_codes
    assert "join_path_unresolved" in risk_codes
    assert "request_requires_clarification" in risk_codes


def test_build_planning_risk_flags_includes_compiler_fallback_reason() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )
    query_plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="cte_main",
            nodes=[
                LogicalPlanNode(
                    node_id="cte_main",
                    node_type="cte",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                )
            ],
            compiler_supported=False,
            fallback_reason="unsupported_node_types",
            downgraded_nodes=[{"node_id": "cte_main", "node_type": "cte", "reason": "unsupported_node_type"}],
        ),
    )

    risk_flags = service.build_planning_risk_flags(request, {}, query_plan)
    risk_codes = {item["code"] for item in risk_flags}

    assert "compiler_fallback" in risk_codes
    assert "compiler_downgraded_nodes" in risk_codes
    detail_flag = next(item for item in risk_flags if item["code"] == "compiler_downgraded_node_detail")
    assert detail_flag["node_id"] == "cte_main"
    assert detail_flag["node_type"] == "cte"
    assert detail_flag["message"] == "节点 cte_main（cte），所属步骤 main 使用了 compiler 尚不支持的 node_type，系统已回退到确定性模板链。"


def test_build_planning_risk_flags_locates_step_node_missing_to_specific_step() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )
    query_plan = QueryPlan(
        strategy="multi_step",
        logical_plan=LogicalPlan(
            strategy="multi_step",
            root_node_id="main_compare",
            nodes=[
                LogicalPlanNode(
                    node_id="main_compare",
                    node_type="compare",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                )
            ],
            compiler_supported=False,
            fallback_reason="step_node_missing",
            downgraded_nodes=[{"step_id": "comparison", "reason": "step_node_missing"}],
        ),
    )

    risk_flags = service.build_planning_risk_flags(request, {}, query_plan)

    detail_flag = next(item for item in risk_flags if item["code"] == "compiler_downgraded_node_detail")
    assert detail_flag["step_id"] == "comparison"
    assert detail_flag["reason"] == "step_node_missing"
    assert detail_flag["severity"] == "high"
    assert detail_flag["message"] == "步骤 comparison 在 logical_plan 中缺少可编译的终态节点，系统已回退到确定性模板链。"


def test_build_planning_risk_flags_includes_understanding_low_confidence_slots() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "understanding_low_confidence_slots": [
            {
                "slot": "business_object",
                "score": 0.61,
                "reasons": ["feedback_signal_penalty", "grounding_issue"],
            }
        ],
    }
    plan = service.build_query_plan("最近30天各门店营收怎么样", request, grounded_context, build_semantic())

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)

    assert any(
        item["code"] == "understanding_low_confidence_slot"
        and item["slot"] == "business_object"
        and item["score"] == 0.61
        for item in risk_flags
    )


def test_build_query_plan_adds_high_scan_guard_when_time_range_missing() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
    )
    grounded_context = service.ground_schema(
        "各门店营收怎么样",
        request,
        build_snapshot(),
        build_semantic(),
    )

    plan = service.build_query_plan(
        "各门店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "high_scan_without_time_range" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "high_scan_without_time_range" in risk_codes


def test_build_query_plan_marks_window_partition_validation_issue_when_partition_not_projected() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        partition_dimensions=["渠道"],
        ranking_order="desc",
        result_limit=1,
    )
    grounded_context = service.ground_schema(
        "每个渠道营收最高的门店是哪家",
        request,
        build_snapshot(),
        build_semantic(),
    )

    plan = service.build_query_plan(
        "每个渠道营收最高的门店是哪家",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    assert any("PARTITION BY 字段 渠道" in item for item in plan.logical_plan.validation_errors)
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "window_partition_not_projected" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_validation_pending" in risk_codes
    assert "window_partition_not_projected" in risk_codes


def test_refresh_logical_plan_analysis_detects_logical_plan_cycle() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="scan_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    assert any("循环依赖" in item for item in plan.logical_plan.validation_errors)


def test_refresh_logical_plan_analysis_detects_disconnected_logical_nodes() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    inputs=[],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_scan",
                    node_type="scan",
                    inputs=[],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    assert any("断链" in item for item in plan.logical_plan.validation_errors)


def test_build_planning_risk_flags_maps_logical_plan_cycle_validation_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="scan_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("循环依赖" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_cycle" in risk_codes


def test_build_planning_risk_flags_maps_disconnected_logical_node_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    inputs=[],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_scan",
                    node_type="scan",
                    inputs=[],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("断链" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_disconnected_node" in risk_codes


def test_build_planning_risk_flags_maps_duplicate_logical_node_id_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="dup_node_1",
            nodes=[
                LogicalPlanNode(
                    node_id="dup_node_1",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="dup_node_1",
                    node_type="aggregate",
                    inputs=["dup_node_1"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("重复节点 ID" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_duplicate_node_id" in risk_codes


def test_build_planning_risk_flags_maps_missing_step_id_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="scan_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={},
                )
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("缺少 metadata.step_id" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_missing_step_id" in risk_codes


def test_build_planning_risk_flags_maps_unsupported_node_type_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="custom_node",
            nodes=[
                LogicalPlanNode.model_construct(
                    node_id="custom_node",
                    node_type="custom_op",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("不支持的 node_type" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_unsupported_node_type" in risk_codes


def test_build_planning_risk_flags_maps_multiple_terminal_node_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="main_scan_a",
            nodes=[
                LogicalPlanNode(
                    node_id="main_scan_a",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_scan_b",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("多个终态节点" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_multiple_terminal_nodes" in risk_codes


def test_build_planning_risk_flags_maps_root_node_id_invalid_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="missing_root",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("root_node_id 未命中" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_root_node_invalid" in risk_codes


def test_build_planning_risk_flags_maps_missing_input_node_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("依赖了不存在的输入节点" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_missing_input_node" in risk_codes


def test_build_planning_risk_flags_maps_window_order_by_missing_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="window_node",
            nodes=[
                LogicalPlanNode(
                    node_id="window_node",
                    node_type="window",
                    inputs=[],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    partition_by=["门店"],
                    order_by=[],
                    limit=3,
                    metadata={"step_id": "main"},
                )
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("缺少 ORDER BY 配置" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_window_order_by_missing" in risk_codes


def test_build_planning_risk_flags_maps_window_partition_dimension_not_projected_error() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        partition_dimensions=["未知维度"],
        ranking_order="desc",
        ranking_window_function="rank",
        result_limit=3,
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="window_node",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="group_by",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="window_node",
                    node_type="window",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    partition_by=["未知维度"],
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    limit=3,
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("未出现在维度或分组列中" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_window_partition_dimension_not_projected" in risk_codes


def test_build_planning_risk_flags_maps_cross_step_input_dependency_contract_missing() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="comparison_node",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="group_by",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_node",
                    node_type="compare",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    dependency_contract=[
                        {
                            "source_step_id": "main",
                            "role": "source",
                            "binding_dimension": "门店",
                        }
                    ],
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("metadata 未声明 dependency_contract" in item or "跨步骤输入" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_cross_step_input_contract_missing" in risk_codes


def test_build_planning_risk_flags_maps_cross_step_input_dependency_contract_mismatch() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="comparison_node",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="scan_aux",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metadata={"step_id": "aux"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="group_by",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_node",
                    node_type="compare",
                    inputs=["aggregate_main", "scan_aux"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={
                        "step_id": "comparison",
                        "dependency_contract": [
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
                    },
                ),
            ],
        ),
    )

    service.refresh_logical_plan_analysis(request, grounded_context, plan, build_semantic())
    assert plan.logical_plan is not None
    assert any("未声明在 dependency_contract 中的上游步骤" in item for item in plan.logical_plan.validation_errors)

    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "logical_plan_cross_step_input_not_in_contract" in risk_codes
def test_build_query_plan_adds_join_path_guard_for_multitable_plan_without_candidates() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores", "dim_customers"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各门店和客户等级营收情况",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "join_path_missing_for_multitable_plan" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "join_path_missing_for_multitable_plan" in risk_codes


def test_build_query_plan_adds_multitable_scan_guard_without_focus_constraints() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores", "dim_customers"],
        "join_path_candidates": [{"from_table": "dim_stores", "to_table": "sales_orders"}],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "各门店和客户等级营收情况",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "multi_table_scan_without_focus" in guard_codes
    assert "high_scan_without_time_range" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "multi_table_scan_without_focus" in risk_codes
    assert "high_scan_without_time_range" in risk_codes


def test_build_query_plan_adds_raw_business_object_guard_for_metric_query() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="raw_sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "raw_business_object_for_metric_query" in guard_codes
    assert "business_object_outside_grounding_scope" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "raw_business_object_for_metric_query" in risk_codes
    assert "business_object_outside_grounding_scope" in risk_codes


def test_build_query_plan_adds_denied_sensitive_field_guard_for_requested_dimension() -> None:
    service = PlanningService()
    semantic = build_semantic().model_copy(
        deep=True,
        update={
            "sensitive_fields": [
                {"table": "dim_customers", "field": "customer_level", "access": "deny"},
            ]
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = service.ground_schema(
        "最近30天按客户等级看营收",
        request,
        build_snapshot(),
        semantic,
    )

    plan = service.build_query_plan(
        "最近30天按客户等级看营收",
        request,
        grounded_context,
        semantic,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "denied_sensitive_field_access" in guard_codes
    sensitive_evidence = grounded_context["grounding_evidence"]["by_scope"]["sensitive_field"]
    assert sensitive_evidence == [
        {
            "scope": "sensitive_field",
            "name": "dim_customers.customer_level",
            "status": "deny",
            "source": "semantic_policy",
            "table": "dim_customers",
            "fields": ["customer_level"],
            "reasons": ["命中敏感字段策略：deny"],
        }
    ]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "denied_sensitive_field_access" in risk_codes


def test_build_grounding_evidence_merges_role_scope_trace() -> None:
    service = PlanningService()
    semantic = build_semantic()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "VIP"}],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = service.ground_schema(
        "最近30天营收",
        request,
        build_snapshot(),
        semantic,
    )

    refreshed = service.build_grounding_evidence(
        "最近30天营收",
        request,
        semantic,
        grounded_context,
        role_scope_trace=[
            {
                "role": "analyst",
                "applied_filters": [
                    {"dimension_name": "客户等级", "operator": "=", "value": "VIP"}
                ],
                "skipped_filters": [
                    {
                        "dimension_name": "未知范围",
                        "operator": "=",
                        "value": "x",
                        "reason": "dimension_not_found",
                    }
                ],
            }
        ],
    )

    role_scope_items = refreshed["by_scope"]["role_scope"]
    assert role_scope_items[0]["status"] == "applied"
    assert role_scope_items[0]["name"] == "客户等级"
    assert role_scope_items[1]["status"] == "skipped"
    assert refreshed["summary"]["role_scope_applied_filter_count"] == 1
    assert refreshed["summary"]["role_scope_skipped_filter_count"] == 1


def test_build_query_plan_adds_masked_sensitive_field_guard_for_requested_dimension() -> None:
    service = PlanningService()
    semantic = build_semantic().model_copy(
        deep=True,
        update={
            "sensitive_fields": [
                {"table": "dim_customers", "field": "customer_level", "access": "mask"},
            ]
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = service.ground_schema(
        "最近30天按客户等级看营收",
        request,
        build_snapshot(),
        semantic,
    )

    plan = service.build_query_plan(
        "最近30天按客户等级看营收",
        request,
        grounded_context,
        semantic,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "masked_sensitive_field_access" in guard_codes
    assert "denied_sensitive_field_access" not in guard_codes


def test_build_query_plan_adds_scope_conflict_guard_for_explicit_user_filter() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        filters=[{"dimension_name": "门店", "operator": "=", "value": "海淀店"}],
        scoped_filters=[{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
    )
    grounded_context = service.ground_schema(
        "最近30天海淀店营收怎么样",
        request,
        build_snapshot(),
        build_semantic(),
    )

    plan = service.build_query_plan(
        "最近30天海淀店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "user_filter_conflicts_with_role_scope" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "user_filter_conflicts_with_role_scope" in risk_codes


def test_build_query_plan_skips_scope_conflict_guard_when_user_filter_matches_scope() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        filters=[{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
        scoped_filters=[{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
    )
    grounded_context = service.ground_schema(
        "最近30天朝阳店营收怎么样",
        request,
        build_snapshot(),
        build_semantic(),
    )

    plan = service.build_query_plan(
        "最近30天朝阳店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "user_filter_conflicts_with_role_scope" not in guard_codes


def test_build_query_plan_adds_unenforceable_role_scope_guard_when_scope_dimension_not_grounded() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_stores", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_stores"],
        "join_path_candidates": [{"from_table": "dim_stores", "to_table": "sales_orders"}],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各门店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_filter_unenforceable" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_filter_unenforceable" in risk_codes


def test_build_query_plan_adds_role_scope_policy_dimension_not_found_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = service.ground_schema(
        "最近30天各门店营收怎么样",
        request,
        build_snapshot(),
        build_semantic(),
    )
    grounded_context["role_scope_trace"] = [
        {
            "role": "analyst",
            "user_ids": [],
            "description": "错误策略示例",
            "applied_filters": [],
            "skipped_filters": [
                {"dimension_name": "区域", "operator": "=", "value": "华北", "reason": "dimension_not_found"}
            ],
        }
    ]

    plan = service.build_query_plan(
        "最近30天各门店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_policy_dimension_not_found" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_policy_dimension_not_found" in risk_codes


def test_build_query_plan_adds_role_scope_join_path_guard_when_scope_join_is_missing() -> None:
    service = PlanningService()
    semantic = build_semantic().model_copy(
        deep=True,
        update={
            "dimensions": [
                *build_semantic().dimensions,
                SemanticDimensionDefinition(
                    name="区域",
                    source_table="dim_regions",
                    column="region_name",
                    display_name="区域",
                    synonyms=["大区"],
                    drilldown_to=[],
                ),
            ]
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "区域", "operator": "=", "value": "华北"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_regions", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_regions"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各门店营收怎么样",
        request,
        grounded_context,
        semantic,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_join_path_unresolved" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_join_path_unresolved" in risk_codes


def test_build_query_plan_adds_role_scope_table_coverage_gap_guard() -> None:
    service = PlanningService()
    semantic = build_semantic().model_copy(
        deep=True,
        update={
            "dimensions": [
                *build_semantic().dimensions,
                SemanticDimensionDefinition(
                    name="财务主体",
                    source_table="finance_ledger",
                    column="entity_name",
                    display_name="财务主体",
                    synonyms=["主体"],
                    drilldown_to=[],
                ),
            ]
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["财务主体"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_customers", "finance_ledger"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各财务主体营收怎么样",
        request,
        grounded_context,
        semantic,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_table_coverage_gap" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_table_coverage_gap" in risk_codes


def test_refresh_logical_plan_analysis_adds_sql_target_table_gap_guard() -> None:
    service = PlanningService()
    semantic = build_semantic().model_copy(
        deep=True,
        update={
            "dimensions": [
                *build_semantic().dimensions,
                SemanticDimensionDefinition(
                    name="财务主体",
                    source_table="finance_ledger",
                    column="entity_name",
                    display_name="财务主体",
                    synonyms=["主体"],
                    drilldown_to=[],
                ),
            ]
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_customers"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各门店营收怎么样",
        request,
        grounded_context,
        semantic,
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                target_tables=["sales_orders", "dim_customers", "finance_ledger"],
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        semantic,
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_table_coverage_gap" not in guard_codes
    assert "role_scope_sql_target_table_gap" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_sql_target_table_gap" in risk_codes


def test_refresh_logical_plan_analysis_adds_primary_target_table_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_customers"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders", "finance_ledger"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天各门店营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                target_tables=["finance_ledger", "sales_orders", "dim_customers"],
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_sql_target_table_gap" not in guard_codes
    assert "role_scope_primary_target_table_drift" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_primary_target_table_drift" in risk_codes


def test_refresh_logical_plan_analysis_adds_step_target_table_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_customers"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders", "finance_ledger"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收环比变化怎么样",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                target_tables=["sales_orders", "dim_customers"],
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 2",
                rationale="test",
                target_tables=["finance_ledger", "sales_orders", "dim_customers"],
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_sql_target_table_gap" not in guard_codes
    assert "role_scope_primary_target_table_drift" not in guard_codes
    assert "role_scope_step_target_table_drift" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_step_target_table_drift" in risk_codes


def test_refresh_logical_plan_analysis_adds_derived_source_step_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "dim_customers"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders", "finance_ledger"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收环比变化怎么样",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders", "dim_customers"],
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 2",
                rationale="test",
                execution_mode="sql",
                target_tables=["finance_ledger", "sales_orders", "dim_customers"],
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="-- derived",
                rationale="test",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_step_target_table_drift" in guard_codes
    assert "role_scope_derived_source_step_drift" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_derived_source_step_drift" in risk_codes


def test_refresh_logical_plan_analysis_adds_compiled_dependency_contract_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        drilldown_target="品类",
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收差异主要由哪些品类贡献",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={},
            ),
            SqlDraftStep(
                step_id="drilldown_1",
                sql="SELECT 2",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "main[focus]:门店",
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_main",
                            "node_type": "aggregate",
                            "source_step_id": "main",
                        }
                    ],
                    "compiled_terminal_node_type": "group_by",
                    "compiled_step_graph_signature": (
                        "terminal=group_by | deps=main[focus]:门店 | "
                        "xstep=aggregate_main[aggregate@main]"
                    ),
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="-- derived",
                rationale="test",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "drilldown_1",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_dependency_signature": "main[source]:品类",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_dependency_contract_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_dependency_contract_drift")
    assert "aggregate_1" in guard_flag["message"]
    assert "drilldown_1[source]:品类" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_dependency_contract_drift" in risk_codes


def test_refresh_logical_plan_analysis_adds_compiled_cross_step_input_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        comparison_basis="period_over_period",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="主查询", goal="返回门店营收", step_type="main", time_range=request.time_range),
            PlanStep(
                step_id="comparison",
                name="对比查询",
                goal="生成环比基线",
                step_type="comparison",
                depends_on=["main"],
                time_range=request.time_range,
            ),
        ],
        logical_plan=LogicalPlan(
            strategy="multi_step",
            root_node_id="comparison_node",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="group_by",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    time_range=request.time_range,
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_node",
                    node_type="compare",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    comparison_basis="period_over_period",
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                derived_spec={
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "scan_main",
                            "node_type": "scan",
                            "source_step_id": "main",
                        }
                    ]
                },
            ),
        ],
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_cross_step_input_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_cross_step_input_drift")
    assert "comparison" in guard_flag["message"]
    assert "aggregate_main[group_by@main]" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_cross_step_input_drift" in risk_codes


def test_refresh_logical_plan_analysis_accepts_matching_derived_step_graph_contracts() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        evidence_expectation="strict",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收差异主要由哪些品类贡献",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={},
            ),
            SqlDraftStep(
                step_id="drilldown_1",
                sql="SELECT 2",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "main[focus]:门店",
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_main",
                            "node_type": "aggregate",
                            "source_step_id": "main",
                        }
                    ],
                    "compiled_terminal_node_type": "group_by",
                    "compiled_step_graph_signature": (
                        "terminal=group_by | deps=main[focus]:门店 | "
                        "xstep=aggregate_main[aggregate@main]"
                    ),
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="-- derived",
                rationale="test",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "drilldown_1",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_dependency_signature": "drilldown_1[source]:品类",
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "drilldown_1_source",
                            "node_type": "step_output",
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_source_step_graph_contracts": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                            "step_graph_signature": (
                                "terminal=group_by | deps=main[focus]:门店 | "
                                "xstep=aggregate_main[aggregate@main]"
                            ),
                        }
                    ],
                    "compiled_source_step_graph_signature": (
                        "drilldown_1[source:品类]=>terminal=group_by | "
                        "deps=main[focus]:门店 | xstep=aggregate_main[aggregate@main]"
                    ),
                    "compiled_terminal_node_type": "aggregate",
                    "compiled_step_graph_signature": "terminal=aggregate | deps=drilldown_1[source]:品类 | xstep=drilldown_1_source[step_output@drilldown_1]",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_dependency_contract_drift" not in guard_codes
    assert "compiled_source_step_graph_drift" not in guard_codes
    assert "compiled_step_graph_drift" not in guard_codes


def test_refresh_logical_plan_analysis_adds_compiled_source_step_graph_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        evidence_expectation="strict",
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收差异主要由哪些品类贡献",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={},
            ),
            SqlDraftStep(
                step_id="drilldown_1",
                sql="SELECT 2",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "main[focus]:门店",
                    "compiled_step_graph_signature": "deps=main[focus]:门店",
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="-- derived",
                rationale="test",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "drilldown_1",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_dependency_signature": "drilldown_1[source]:品类",
                    "compiled_source_step_graph_contracts": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                            "step_graph_signature": "deps=wrong_main[focus]:门店",
                        }
                    ],
                    "compiled_source_step_graph_signature": "drilldown_1[source:品类]=>deps=wrong_main[focus]:门店",
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "drilldown_1_source",
                            "node_type": "step_output",
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_terminal_node_type": "aggregate",
                    "compiled_step_graph_signature": "terminal=aggregate | deps=drilldown_1[source]:品类 | xstep=drilldown_1_source[step_output@drilldown_1]",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_source_step_graph_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_source_step_graph_drift")
    assert "aggregate_1" in guard_flag["message"]
    assert "drilldown_1[source:品类]=>deps=main[focus]:门店" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_source_step_graph_drift" in risk_codes


def test_logical_plan_cross_step_input_signature_disambiguates_duplicate_source_step_roles_by_binding_dimension() -> None:
    contract_service = PlanContractService()
    logical_plan = LogicalPlan(
        root_node_id="aggregate_1",
        nodes=[
            LogicalPlanNode(
                node_id="scan_main",
                node_type="scan",
                source_tables=["sales_orders"],
                metrics=["营收"],
                dimensions=["门店"],
                metadata={"step_id": "main", "step_type": "main"},
            ),
            LogicalPlanNode(
                node_id="drilldown_1",
                node_type="group_by",
                inputs=["scan_main"],
                source_tables=["sales_orders"],
                metrics=["营收"],
                dimensions=["品类", "渠道"],
                group_by=["品类", "渠道"],
                metadata={
                    "step_id": "drilldown_1",
                    "step_type": "drilldown",
                    "dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                },
            ),
            LogicalPlanNode(
                node_id="aggregate_1",
                node_type="aggregate",
                inputs=["drilldown_1"],
                source_tables=["sales_orders"],
                metrics=["营收"],
                dimensions=["品类", "渠道"],
                metadata={
                    "step_id": "aggregate_1",
                    "step_type": "aggregate",
                    "dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        },
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "渠道",
                        },
                    ],
                },
            ),
        ],
    )

    assert contract_service._logical_plan_cross_step_input_signatures(logical_plan)[
        "aggregate_1"
    ] == (
        "drilldown_1_source_品类[step_output@drilldown_1] -> drilldown_1_source_渠道[step_output@drilldown_1]"
    )


def test_refresh_logical_plan_analysis_adds_compiled_wrapper_chain_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="main_limit",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_subquery_1",
                    node_type="subquery",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main", "subquery_alias": "main_inner"},
                ),
                LogicalPlanNode(
                    node_id="main_cte_2",
                    node_type="cte",
                    inputs=["main_subquery_1"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main", "cte_name": "main_outer"},
                ),
                LogicalPlanNode(
                    node_id="main_limit",
                    node_type="limit",
                    inputs=["main_cte_2"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    limit=5,
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "compiled_wrapper_chain": [
                        {"node_type": "cte", "wrapper_name": "main_outer"},
                    ]
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_wrapper_chain_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_wrapper_chain_drift")
    assert "main" in guard_flag["message"]
    assert "subquery -> cte" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_wrapper_chain_drift" in risk_codes


def test_refresh_logical_plan_analysis_allows_window_materialization_cte() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="sales_orders",
        metrics=["营收", "库存量"],
        dimensions=["门店"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "inventory_snapshots", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["sales_orders", "inventory_snapshots"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收与库存排名", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="main_window",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_sales",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="join_inventory",
                    node_type="join",
                    inputs=["scan_sales"],
                    source_tables=["sales_orders", "inventory_snapshots"],
                    metrics=["营收", "库存量"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["join_inventory"],
                    source_tables=["sales_orders", "inventory_snapshots"],
                    metrics=["营收", "库存量"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_window",
                    node_type="window",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders", "inventory_snapshots"],
                    metrics=["营收", "库存量"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="WITH __metric_sources AS (...) SELECT * FROM __ranked ORDER BY 营收排名",
                rationale="logical_plan compiler",
                execution_mode="sql",
                target_tables=["sales_orders", "inventory_snapshots"],
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "sort",
                    "compiled_wrapper_chain": [
                        {"node_type": "cte", "wrapper_name": "__metric_sources"},
                        {"node_type": "subquery", "wrapper_name": "__ranked"},
                    ],
                    "compiled_post_node_chain": [
                        {"node_type": "window", "function": "RANK"},
                        {"node_type": "sort", "field": "营收排名"},
                    ],
                    "compiled_step_graph_signature": (
                        "terminal=sort | wrapper=cte -> subquery | post=window -> sort"
                    ),
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_wrapper_chain_drift" not in guard_codes
    assert "compiled_post_node_chain_drift" not in guard_codes
    assert "compiled_step_graph_drift" not in guard_codes


def test_refresh_logical_plan_analysis_adds_compiled_post_node_chain_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="main_limit",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="group_by",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_sort_1",
                    node_type="sort",
                    inputs=["aggregate_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    order_by=[{"field": "营收", "direction": "DESC"}],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="main_limit",
                    node_type="limit",
                    inputs=["main_sort_1"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    limit=5,
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "compiled_post_node_chain": [
                        {"node_type": "limit", "limit": 5},
                    ]
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_post_node_chain_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_post_node_chain_drift")
    assert "main" in guard_flag["message"]
    assert "sort -> limit" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_post_node_chain_drift" in risk_codes


def test_refresh_logical_plan_analysis_does_not_compare_post_chain_for_template_fallback() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="vw_service_ticket_enriched",
        metrics=["投诉工单数"],
        dimensions=["门店"],
        time_range={"start": "2026-03-14", "end": "2026-04-14"},
    )
    grounded_context = {
        "candidate_tables": [
            {
                "name": "vw_service_ticket_enriched",
                "columns": [
                    {"name": "ticket_date"},
                    {"name": "store_name"},
                    {"name": "is_complaint"},
                ],
                "foreign_keys": [],
                "score": 1,
                "reasons": [],
            }
        ],
        "required_tables": ["vw_service_ticket_enriched"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    semantic = SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="投诉工单数",
                expression="SUM(CASE WHEN is_complaint IN (1, '1', 'true', 'True') THEN 1 ELSE 0 END)",
                source_table="vw_service_ticket_enriched",
                default_time_column="ticket_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
            )
        ],
    )
    plan = QueryPlan(
        strategy="single_sql",
        steps=[
            PlanStep(
                step_id="main",
                name="主查询",
                goal="返回投诉工单数最高的门店",
                step_type="main",
                time_range=request.time_range,
            )
        ],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="sort_main",
            compiler_supported=False,
            fallback_reason="logical_plan_validation_failed",
            validation_errors=["logical node join_main 为 join，但未提供可解释的 join_path 元数据。"],
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["vw_service_ticket_enriched"],
                    metrics=["投诉工单数"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="sort_main",
                    node_type="sort",
                    inputs=["aggregate_main"],
                    source_tables=["vw_service_ticket_enriched"],
                    metrics=["投诉工单数"],
                    dimensions=["门店"],
                    order_by=[{"field": "投诉工单数", "direction": "desc"}],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name AS 门店, SUM(CASE WHEN is_complaint IN (1, '1', 'true', 'True') THEN 1 ELSE 0 END) AS 投诉工单数 FROM vw_service_ticket_enriched GROUP BY store_name ORDER BY 投诉工单数 DESC",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["vw_service_ticket_enriched"],
                derived_spec={"source": "template_generation"},
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        semantic,
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_post_node_chain_drift" not in guard_codes


def test_refresh_logical_plan_analysis_does_not_compare_cross_step_contract_for_template_fallback() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        evidence_expectation="strict",
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}
        ],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收差异主要由哪些品类贡献",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={"source": "template_generation"},
            ),
            SqlDraftStep(
                step_id="drilldown_1",
                sql="SELECT 2",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "template_generation",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "main[focus]:门店",
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="SELECT 3",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "template_generation",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_dependency_signature": "drilldown_1[source]:品类",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_cross_step_input_drift" not in guard_codes
    assert "compiled_step_graph_drift" not in guard_codes


def test_refresh_logical_plan_analysis_does_not_compare_source_step_graph_for_template_fallback() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        aggregation_mode="share_of_total",
        evidence_expectation="strict",
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}
        ],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "上个月各门店营收差异主要由哪些品类贡献",
        request,
        grounded_context,
        build_semantic(),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={"source": "template_generation"},
            ),
            SqlDraftStep(
                step_id="drilldown_1",
                sql="SELECT 2",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "template_generation",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "focus",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "main[focus]:门店",
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="SELECT 3",
                rationale="template fallback",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "template_generation",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                    "compiled_dependency_signature": "drilldown_1[source]:品类",
                },
            ),
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_source_step_graph_drift" not in guard_codes
    assert "compiled_step_graph_drift" not in guard_codes


def test_refresh_logical_plan_analysis_adds_compiled_step_graph_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收概况", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "group_by",
                    "compiled_step_graph_signature": "terminal=group_by",
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_step_graph_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_step_graph_drift")
    assert "terminal=aggregate" in guard_flag["message"]
    assert "terminal=group_by" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_step_graph_drift" in risk_codes


def test_refresh_logical_plan_analysis_adds_compiled_plan_segment_drift_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收概况", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="test",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_step_graph_signature": "terminal=aggregate",
                    "compiled_plan_segment": {
                        "segment_kind": "logical_sql_step",
                        "step_id": "main",
                        "terminal_node_id": "aggregate_main",
                        "terminal_node_type": "aggregate",
                        "segment_node_ids": ["scan_main", "wrong_aggregate_main"],
                        "segment_signature": "main | aggregate | segment=scan_main -> wrong_aggregate_main",
                    },
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_plan_segment_drift" in guard_codes
    guard_flag = next(item for item in plan.logical_plan.guard_flags if item["code"] == "compiled_plan_segment_drift")
    assert "main | aggregate | segment=scan_main -> aggregate_main" in guard_flag["message"]
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "compiled_plan_segment_drift" in risk_codes


def test_refresh_logical_plan_analysis_ignores_step_graph_drift_for_template_sql_steps() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收概况", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={"step_id": "main"},
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name AS 门店, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY store_name LIMIT 200",
                rationale="template",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={"source": "template_generator"},
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_step_graph_drift" not in guard_codes


def test_refresh_logical_plan_analysis_prefers_granular_operator_drift_over_step_graph_drift() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = {
        "candidate_tables": [{"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []}],
        "required_tables": ["sales_orders"],
        "join_path_candidates": [],
        "token_stats": {},
    }
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="返回门店营收概况", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="aggregate_main",
            nodes=[
                LogicalPlanNode(
                    node_id="scan_main",
                    node_type="scan",
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    inputs=["scan_main"],
                    source_tables=["sales_orders"],
                    metrics=["营收"],
                    dimensions=["门店"],
                    group_by=["门店"],
                    metadata={
                        "step_id": "main",
                        "dependency_contract": [
                            {
                                "source_step_id": "seed_step",
                                "role": "source",
                                "binding_dimension": "门店",
                            }
                        ],
                    },
                ),
            ],
        ),
    )
    sql_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name AS 门店, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY store_name LIMIT 200",
                rationale="logical_plan compiler",
                execution_mode="sql",
                target_tables=["sales_orders"],
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "aggregate",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "wrong_step",
                            "role": "source",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_dependency_signature": "wrong_step[source]:门店",
                    "compiled_step_graph_signature": "terminal=aggregate | deps=wrong_step[source]:门店",
                },
            )
        ]
    )

    service.refresh_logical_plan_analysis(
        request,
        grounded_context,
        plan,
        build_semantic(),
        sql_draft,
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "compiled_dependency_contract_drift" in guard_codes
    assert "compiled_step_graph_drift" not in guard_codes


def test_build_query_plan_adds_role_scope_business_object_guard() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="finance_ledger",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "客户等级", "operator": "=", "value": "会员"}],
    )
    grounded_context = {
        "candidate_tables": [
            {"name": "finance_ledger", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "sales_orders", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
            {"name": "dim_customers", "columns": [], "foreign_keys": [], "score": 1, "reasons": []},
        ],
        "required_tables": ["finance_ledger", "sales_orders", "dim_customers"],
        "join_path_candidates": [
            {
                "from_table": "dim_customers",
                "to_table": "sales_orders",
                "path": ["dim_customers", "sales_orders"],
            }
        ],
        "token_stats": {},
    }

    plan = service.build_query_plan(
        "最近30天营收怎么样",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    guard_codes = {item["code"] for item in plan.logical_plan.guard_flags}
    assert "role_scope_business_object_unreachable" in guard_codes
    risk_flags = service.build_planning_risk_flags(request, grounded_context, plan)
    risk_codes = {item["code"] for item in risk_flags}
    assert "role_scope_business_object_unreachable" in risk_codes


def test_build_query_plan_logical_plan_contains_join_node_for_multi_table_request() -> None:
    service = PlanningService()
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店", "客户等级"],
        time_range={"start": "2026-02-01", "end": "2026-03-01"},
    )
    grounded_context = service.ground_schema(
        "上个月各门店和客户等级的营收情况",
        request,
        build_snapshot(),
        build_semantic(),
    )

    plan = service.build_query_plan(
        "上个月各门店和客户等级的营收情况",
        request,
        grounded_context,
        build_semantic(),
    )

    assert plan.logical_plan is not None
    assert any(node.node_type == "join" for node in plan.logical_plan.nodes)
    assert any(node.node_type == "filter" for node in plan.logical_plan.nodes)
    assert plan.logical_plan.nodes[0].node_type == "scan"
