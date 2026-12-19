"""semantic application bootstrap 服务测试。

覆盖轻量 starter config 对 lexical hints 的裁剪和业务规则保留。
不覆盖完整语义模型 CRUD API。
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from app.application.semantic.bootstrap_service import SemanticBootstrapService
from app.models.schemas import (
    BusinessTermDefinition,
    DrilldownRuleDefinition,
    RolePolicyDefinition,
    RoleScopeFilterDefinition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SemanticSuggestionRead,
    SensitiveFieldDefinition,
    TimeRuleDefinition,
)


def _build_semantic_config() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                display_name="营收",
                synonyms=["销售额", "GMV"],
                default_time_column="order_date",
                priority=200,
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
                display_name="门店",
                synonyms=["店铺"],
                drilldown_to=["一级品类"],
            )
        ],
        business_terms=[
            BusinessTermDefinition(term="销售额", target_type="metric", target_name="营收"),
            BusinessTermDefinition(term="店铺", target_type="dimension", target_name="门店"),
        ],
        time_rules=[TimeRuleDefinition(phrase="最近30天", mode="recent_days", value=30)],
        sensitive_fields=[
            SensitiveFieldDefinition(
                table="sales_orders",
                field="customer_phone",
                access="deny",
            )
        ],
        drilldown_rules=[
            DrilldownRuleDefinition(
                metric_name="营收",
                dimensions=["门店"],
                description="默认按门店下钻",
            )
        ],
        role_policies=[
            RolePolicyDefinition(
                role="business_user",
                user_ids=["biz-user"],
                description="仅看朝阳店",
                filters=[
                    RoleScopeFilterDefinition(
                        dimension_name="门店",
                        operator="=",
                        value="朝阳店",
                    )
                ],
            )
        ],
        default_entity_table="sales_orders",
    )


def test_build_lightweight_starter_config_strips_lexical_hints_but_preserves_business_rules() -> None:
    service = SemanticBootstrapService()
    config = _build_semantic_config()

    lightweight = service._build_lightweight_starter_config(config)

    assert config.metrics[0].synonyms == ["销售额", "GMV"]
    assert config.dimensions[0].synonyms == ["店铺"]
    assert len(config.business_terms) == 2

    assert lightweight.metrics[0].synonyms == []
    assert lightweight.dimensions[0].synonyms == []
    assert lightweight.business_terms == []
    assert lightweight.metrics[0].expression == "SUM(order_amount)"
    assert lightweight.metrics[0].default_time_column == "order_date"
    assert lightweight.dimensions[0].drilldown_to == ["一级品类"]
    assert lightweight.time_rules[0].phrase == "最近30天"
    assert lightweight.sensitive_fields[0].table == "sales_orders"
    assert lightweight.sensitive_fields[0].field == "customer_phone"
    assert lightweight.drilldown_rules[0].metric_name == "营收"
    assert lightweight.role_policies[0].filters[0].value == "朝阳店"
    assert lightweight.default_entity_table == "sales_orders"


def test_semantic_bootstrap_build_returns_lightweight_starter_summary() -> None:
    service = SemanticBootstrapService()
    config = _build_semantic_config()
    suggestion = SemanticSuggestionRead(
        datasource_id="ds_demo",
        snapshot_version=1,
        generated_at=datetime.now(UTC),
        suggested_config=config,
        metric_suggestions=[],
        dimension_suggestions=[],
        notes=[],
        profile_summary={},
    )

    service.datasource_service.latest_snapshot = lambda db, datasource_id: SimpleNamespace(  # type: ignore[method-assign]
        version=1,
        snapshot_json={"tables": []},
    )
    service.profile_service.build_profile = lambda db, datasource_id: SimpleNamespace(table_profiles=[])  # type: ignore[method-assign]
    service.suggestion_service.build = lambda db, datasource_id: suggestion  # type: ignore[method-assign]

    result = service.build(db=object(), datasource_id="ds_demo")

    assert result.lightweight_starter_config.metrics[0].synonyms == []
    assert result.lightweight_starter_config.dimensions[0].synonyms == []
    assert result.lightweight_starter_config.business_terms == []
    assert result.lightweight_starter_config.metrics[0].expression == "SUM(order_amount)"
    assert result.lightweight_starter_config.role_policies[0].filters[0].value == "朝阳店"
    assert result.readiness_summary["lightweight_ready_for_first_query"] is True
    assert result.readiness_summary["lightweight_business_term_count"] == 0
    assert result.readiness_summary["lightweight_synonym_count"] == 0
    assert result.lightweight_readiness_summary["ready_for_first_query"] is True
    assert result.lightweight_readiness_summary["drilldown_rule_count"] == 1
    assert result.lightweight_readiness_summary["role_policy_count"] == 1
    assert any(action.key == "validate_lightweight_starter" for action in result.recommended_actions)
    assert any("lightweight starter config" in note for note in result.notes)
