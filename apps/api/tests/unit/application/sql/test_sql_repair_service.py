"""SQLRepairService 修复策略测试。

覆盖 7 类修复策略的应用层编排契约、repair artifact 分类和 runtime repair 输入输出。
职责边界：验证 SQLRepairService 如何协调策略 policy、taxonomy 和 role scope 修复能力。
不覆盖 SQL compiler 的完整生成质量或真实数据库执行正确性。
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.application.sql.repair_service import SQLRepairService
from app.domain.sql.repair_strategy_policy import SQLRepairStrategyPolicy
from app.domain.sql.repair_taxonomy_service import SQLRepairTaxonomyService
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.models.enums import ExecutionErrorType, IntentType
from app.models.schemas import (
    ExecutionResult,
    LogicalPlan,
    LogicalPlanNode,
    PlanStep,
    QueryPlan,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


@pytest.fixture
def service():
    return SQLRepairService()


@pytest.fixture
def sample_semantic():
    return SemanticConfig(
        default_entity_table="orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
                synonyms=["营收", "收入"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="orders",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="category",
                display_name="品类",
                column="category",
                source_table="products",
                synonyms=["分类"],
            ),
        ],
    )


@pytest.fixture
def sample_request():
    return StructuredQueryRequest(
        source_question="各门店营收",
        intent_type="overview",
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
    )


def test_sql_repair_taxonomy_classifies_failure_family_and_outcome() -> None:
    taxonomy = SQLRepairTaxonomyService()

    payload = taxonomy.build_attempt_taxonomy(
        attempt={
            "status": "failed",
            "trigger": "runtime",
            "categories": ["missing_column"],
            "changed_artifacts": ["semantic", "draft"],
        },
        error_type=ExecutionErrorType.OBJECT_NOT_FOUND,
        message='no such column: "order_amunt" near line 12',
    )

    assert payload["failure"]["family"] == "schema_reference"
    assert payload["failure"]["error_type"] == "OBJECT_NOT_FOUND"
    assert payload["failure"]["message_signature"]
    assert payload["repair"]["primary_category"] == "missing_column"
    assert payload["repair"]["layer"] == "semantic_fix"
    assert payload["outcome"]["needs_user_input"] is True
    assert payload["outcome"]["retryable"] is True


def test_sql_repair_taxonomy_uses_repair_category_when_error_type_missing() -> None:
    taxonomy = SQLRepairTaxonomyService()

    payload = taxonomy.build_attempt_taxonomy(
        attempt={
            "status": "succeeded",
            "trigger": "preflight",
            "categories": ["missing_column"],
            "changed_artifacts": ["semantic"],
        },
        error_type=None,
        message="metric expression referenced order_amunt",
    )

    assert payload["failure"]["family"] == "schema_reference"
    assert payload["failure"]["error_type"] is None
    assert payload["repair"]["primary_category"] == "missing_column"
    assert payload["outcome"]["retryable"] is True


def test_build_attempt_payload_attaches_repair_taxonomy(service) -> None:
    repaired_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name FROM sales_orders",
                rationale="修复后 SQL",
            )
        ]
    )

    payload = service.attempt_payload_assembler.build_attempt_payload(
        attempt_no=1,
        strategy="将维度 store_name 的字段从 store_id 映射为 store_name",
        status="succeeded",
        reason="no such column: store_id",
        error_type=ExecutionErrorType.OBJECT_NOT_FOUND,
        message="no such column: store_id",
        failed_sql="SELECT store_id FROM sales_orders",
        draft=repaired_draft,
    )

    assert payload["repair_taxonomy"]["version"] == "0.1"
    assert payload["repair_taxonomy"]["failure"]["family"] == "schema_reference"
    assert payload["repair_taxonomy"]["repair"]["categories"] == ["missing_column"]
    assert payload["repair_taxonomy"]["outcome"]["resolved"] is True
    assert payload["category"] == "missing_column"
    assert payload["before_sql"] == "SELECT store_id FROM sales_orders"
    assert payload["after_sql"] == "SELECT store_name FROM sales_orders"
    assert payload["success"] is True
    assert payload["hint"] == "将维度 store_name 的字段从 store_id 映射为 store_name"
    assert payload["confidence"] == 0.8
    assert payload["error_source"] == "schema_reference"


def test_build_attempt_payload_infers_error_source_from_missing_column_category(service) -> None:
    payload = service.attempt_payload_assembler.build_attempt_payload(
        attempt_no=1,
        strategy="将指标表达式 order_amunt 映射为 order_amount",
        status="succeeded",
        trigger="preflight",
        reason="metric expression referenced order_amunt",
    )

    assert payload["repair_taxonomy"]["failure"]["family"] == "schema_reference"
    assert payload["category"] == "missing_column"
    assert payload["error_source"] == "schema_reference"


@pytest.fixture
def sample_grounded_context():
    return {
        "candidate_tables": [
            {
                "name": "orders",
                "columns": [
                    {"name": "id"},
                    {"name": "store_name"},
                    {"name": "amount"},
                    {"name": "order_date"},
                ],
                "foreign_keys": [],
            },
            {
                "name": "products",
                "columns": [
                    {"name": "id"},
                    {"name": "category"},
                    {"name": "product_name"},
                ],
                "foreign_keys": [
                    {
                        "referred_table": "orders",
                        "constrained_columns": ["order_id"],
                        "referred_columns": ["id"],
                    }
                ],
            },
        ]
    }


class TestExpandTimeRange:
    """测试时间窗口扩展算法（线性，非指数）。"""

    def test_first_attempt_moderate_expansion(self):
        time_range = {"start": "2026-01-01", "end": "2026-02-01"}
        result = SQLRepairStrategyPolicy().expand_time_range(time_range, 1)
        new_start = date.fromisoformat(result["start"])
        original_start = date(2026, 1, 1)
        days_expanded = (original_start - new_start).days
        # 线性扩展：31 * 0.5 * 1 + 7 = 22.5 → 22 天
        assert 15 <= days_expanded <= 30

    def test_expansion_capped_at_180(self):
        time_range = {"start": "2025-01-01", "end": "2026-01-01"}
        result = SQLRepairStrategyPolicy().expand_time_range(time_range, 4)
        new_start = date.fromisoformat(result["start"])
        original_start = date(2025, 1, 1)
        days_expanded = (original_start - new_start).days
        assert days_expanded <= 180

    def test_end_date_unchanged(self):
        time_range = {"start": "2026-01-01", "end": "2026-02-01"}
        result = SQLRepairStrategyPolicy().expand_time_range(time_range, 1)
        assert result["end"] == "2026-02-01"

    def test_iso_datetime_is_tolerated(self):
        time_range = {"start": "2026-01-01T12:00:00", "end": "2026-02-01T00:00:00+08:00"}
        result = SQLRepairStrategyPolicy().expand_time_range(time_range, 1)
        assert result["end"] == "2026-02-01T00:00:00+08:00"
        assert date.fromisoformat(result["start"]) < date(2026, 1, 1)

    def test_invalid_date_tokens_fall_back_without_crashing(self):
        time_range = {"start": "2026/01/01 10:00:00", "end": "not-a-date"}
        assert SQLRepairStrategyPolicy().expand_time_range(time_range, 1) == time_range


def test_empty_result_time_expand_uses_initial_window_as_attempt_baseline(
    service,
    monkeypatch,
    sample_grounded_context,
    sample_semantic,
) -> None:
    baseline_request = StructuredQueryRequest(
        source_question="上个月哪个渠道退款金额最高？",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        ranking_order="desc",
    )
    current_request = baseline_request.model_copy(deep=True)
    current_request.time_range = {"start": "2026-02-07", "end": "2026-04-01"}
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.EMPTY_RESULT,
        message="query success but empty",
    )
    monkeypatch.setattr(
        service.strategy_application,
        "prune_empty_tables_for_empty_result",
        lambda datasource, request, semantic, grounded_context: [],
    )

    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        current_request,
        sample_semantic,
        sample_grounded_context,
        failure,
        2,
        baseline_request=baseline_request,
    )

    assert repaired_request.time_range == {"start": "2026-01-22", "end": "2026-04-01"}
    assert "扩大时间窗口" in strategy


class TestMaxAttemptsByErrorType:
    """测试动态重试次数。"""

    def test_syntax_error_gets_2(self, service):
        assert service.MAX_ATTEMPTS_BY_ERROR_TYPE[ExecutionErrorType.SYNTAX_ERROR] == 2

    def test_empty_result_gets_4(self, service):
        assert service.MAX_ATTEMPTS_BY_ERROR_TYPE[ExecutionErrorType.EMPTY_RESULT] == 4

    def test_permission_denied_gets_1(self, service):
        assert service.MAX_ATTEMPTS_BY_ERROR_TYPE[ExecutionErrorType.PERMISSION_DENIED] == 1

    def test_timeout_gets_1(self, service):
        assert service.MAX_ATTEMPTS_BY_ERROR_TYPE[ExecutionErrorType.TIMEOUT] == 1


class TestClassifyStrategyCategories:
    """测试修复策略分类。"""

    def test_join_path_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories("将业务主体切换到更适合关联维度的事实表 products")
        assert "join_path" in categories

    def test_missing_column_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories("将维度 store_name 的字段从 store_id 映射为 store_name")
        assert "missing_column" in categories

    def test_time_range_expand_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories("扩大时间窗口以缓解空结果问题")
        assert "time_range_expand" in categories

    def test_conservative_regeneration(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories("基于当前结构化请求重新生成一版更保守的 SQL")
        assert "conservative_regeneration" in categories

    def test_window_ranking_fallback_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories(
            "将窗口排名函数从 dense_rank 降级为 rank，以适配当前执行环境的窗口函数能力"
        )
        assert "window_ranking_fallback" in categories

    def test_window_partition_alignment_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories(
            "补齐窗口分组字段 channel_name 到查询维度列表，以恢复分组排名的可执行性"
        )
        assert "window_partition_alignment" in categories

    def test_window_order_alignment_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories(
            "按当前窗口排序意图补齐窗口排序方向为 DESC，以优先恢复排名查询的可执行性"
        )
        assert "window_order_alignment" in categories

    def test_role_scope_alignment_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories(
            "检测到角色范围下的主对象漂移，将业务主体回正到可解释主对象 orders"
        )
        assert "role_scope_alignment" in categories

    def test_operator_chain_category(self, service):
        categories = service.repair_artifact_service.classify_strategy_categories(
            "按当前 logical_plan 回正 wrapper / post operator chain，并重新生成一版更保守的 SQL"
        )
        assert "operator_chain" in categories

    def test_empty_strategy(self, service):
        assert service.repair_artifact_service.classify_strategy_categories("") == []
        assert service.repair_artifact_service.classify_strategy_categories(None) == []


class TestDraftSignature:
    """测试草案签名（用于去重）。"""

    def test_identical_drafts_same_signature(self, service):
        step = SqlDraftStep(
            step_id="main",
            sql="SELECT 1",
            rationale="test",
            execution_mode="sql",
            risk_summary=[],
            target_tables=["t"],
            target_fields=["f"],
            risk_level="low",
            estimated_scan_level="low",
            sensitive_fields=[],
            runtime_bindings=[],
        )
        draft = SqlDraft(approval_required=True, steps=[step])
        assert service.repair_artifact_service.draft_signature(
            draft
        ) == service.repair_artifact_service.draft_signature(draft)

    def test_repair_state_signature_ignores_assumption_noise(self, service, sample_semantic):
        request = StructuredQueryRequest(
            metrics=["total_revenue"],
            dimensions=["store_name"],
            assumptions=["自动修复策略: A"],
        )
        same_request = request.model_copy(deep=True)
        same_request.assumptions = ["自动修复策略: B", "另一次修复备注"]

        assert service.repair_artifact_service.repair_state_signature(
            request, sample_semantic
        ) == service.repair_artifact_service.repair_state_signature(
            same_request, sample_semantic
        )


def test_build_repair_artifact_summary_marks_plan_fix(service, sample_request, sample_semantic) -> None:
    original_plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main"),
            PlanStep(
                step_id="drilldown_1",
                name="下钻",
                goal="继续分析",
                step_type="drilldown",
                depends_on=["main"],
            ),
        ],
    )
    repaired_plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main")],
    )
    original_draft = SqlDraft(
        approval_required=True,
        steps=[SqlDraftStep(step_id="main", sql="SELECT 1", rationale="baseline")],
    )
    repaired_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 2",
                rationale="compiled",
                derived_spec={"source": "logical_plan_compiler"},
            )
        ],
    )

    artifact_summary = service.repair_artifact_service.build_repair_artifact_summary(
        original_request=sample_request,
        repaired_request=sample_request.model_copy(deep=True),
        original_semantic=sample_semantic,
        repaired_semantic=sample_semantic.model_copy(deep=True),
        original_plan=original_plan,
        repaired_plan=repaired_plan,
        original_draft=original_draft,
        repaired_draft=repaired_draft,
    )

    assert artifact_summary["repair_layer"] == "plan_fix"
    assert artifact_summary["plan_changed"] is True
    assert "plan" in artifact_summary["changed_artifacts"]
    assert artifact_summary["draft_generation_sources"] == ["logical_plan_compiler"]


def test_build_repair_artifact_summary_records_window_function_transition(service, sample_semantic) -> None:
    original_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        result_limit=2,
        ranking_window_function="dense_rank",
    )
    repaired_request = original_request.model_copy(deep=True)
    repaired_request.ranking_window_function = "rank"
    plan = QueryPlan(strategy="single_sql", steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main")])

    artifact_summary = service.repair_artifact_service.build_repair_artifact_summary(
        original_request=original_request,
        repaired_request=repaired_request,
        original_semantic=sample_semantic,
        repaired_semantic=sample_semantic.model_copy(deep=True),
        original_plan=plan,
        repaired_plan=plan.model_copy(deep=True),
        original_draft=None,
        repaired_draft=None,
    )

    assert artifact_summary["ranking_window_function_transition"] == {"from": "dense_rank", "to": "rank"}
    assert artifact_summary["window_repair_diagnostics"] == {
        "reason_code": "dense_rank_to_rank",
        "scope": "global",
        "transition": {"from": "dense_rank", "to": "rank"},
    }
    assert "request" in artifact_summary["changed_artifacts"]


def test_default_strategy_sequence_prefers_operator_chain_for_operator_drift(sample_request) -> None:
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
        message="执行前检测到当前 SQL 草案与 logical_plan 的 operator/dependency 合同已漂移：当前最终 SQL 的 wrapper operator chain 已偏离 logical_plan 规划结果。",
    )

    categories = SQLRepairStrategyPolicy().default_strategy_category_sequence(
        failure, sample_request
    )

    assert categories[0] == "operator_chain"
    assert "conservative_regeneration" in categories


def test_build_repair_artifact_summary_records_role_scope_alignment_diagnostics(service) -> None:
    semantic = SemanticConfig(
        default_entity_table="staging_ledger",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
                synonyms=["营收"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="orders",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="customer_level",
                display_name="客户等级",
                column="customer_level",
                source_table="customers",
                synonyms=["会员等级"],
            ),
        ],
    )
    original_request = StructuredQueryRequest(
        source_question="最近30天各门店营收环比变化怎么样",
        intent_type=IntentType.COMPARISON,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "customer_level", "operator": "=", "value": "会员"}],
    )
    repaired_request = original_request.model_copy(deep=True)
    repaired_semantic = semantic.model_copy(deep=True)
    repaired_semantic.default_entity_table = "orders"
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main"),
            PlanStep(step_id="comparison", name="对比", goal="环比对比", step_type="comparison", depends_on=["main"]),
            PlanStep(step_id="comparison_rollup_1", name="汇总", goal="对比汇总", step_type="comparison_rollup", depends_on=["main", "comparison"]),
        ],
    )
    original_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="drifted main",
                execution_mode="sql",
                target_tables=["finance_ledger", "orders", "customers"],
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 2",
                rationale="drifted comparison",
                execution_mode="sql",
                target_tables=["finance_ledger", "orders"],
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="-- derived/compare_datasets current=main baseline=comparison",
                rationale="derived drifted comparison",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                },
            ),
        ],
    )
    repaired_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 3",
                rationale="realigned main",
                execution_mode="sql",
                target_tables=["orders", "customers"],
                derived_spec={"source": "logical_plan_compiler"},
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT 4",
                rationale="realigned comparison",
                execution_mode="sql",
                target_tables=["orders", "customers"],
                derived_spec={"source": "logical_plan_compiler"},
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="-- derived/compare_datasets current=main baseline=comparison",
                rationale="derived repaired",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                },
            ),
        ],
    )
    grounded_context = {
        "join_path_candidates": [
            {
                "from_table": "customers",
                "to_table": "orders",
                "path": ["customers", "orders", "finance_ledger"],
            }
        ]
    }

    alignment_diagnostics = SQLRoleScopeRepairPolicy().build_role_scope_alignment_diagnostics(
        original_request=original_request,
        repaired_request=repaired_request,
        original_semantic=semantic,
        repaired_semantic=repaired_semantic,
        original_draft=original_draft,
        repaired_draft=repaired_draft,
        grounded_context=grounded_context,
    )

    artifact_summary = service.repair_artifact_service.build_repair_artifact_summary(
        original_request=original_request,
        repaired_request=repaired_request,
        original_semantic=semantic,
        repaired_semantic=repaired_semantic,
        original_plan=plan,
        repaired_plan=plan.model_copy(deep=True),
        original_draft=original_draft,
        repaired_draft=repaired_draft,
        role_scope_alignment_diagnostics=alignment_diagnostics,
    )

    assert alignment_diagnostics is not None
    assert alignment_diagnostics["alignment_target"] == "orders"
    assert set(alignment_diagnostics["drift_scopes"]) == {"primary", "step", "derived"}
    assert alignment_diagnostics["drifted_step_ids"] == ["comparison"]
    assert alignment_diagnostics["drifted_derived_step_ids"] == ["comparison_rollup_1"]
    assert alignment_diagnostics["repaired_step_ids"] == ["comparison"]
    assert alignment_diagnostics["repaired_derived_step_ids"] == ["comparison_rollup_1"]
    assert alignment_diagnostics["resolved"] is True
    assert artifact_summary["role_scope_alignment_diagnostics"]["alignment_target"] == "orders"
    assert artifact_summary["role_scope_alignment_diagnostics"]["resolved"] is True


def test_build_repair_artifact_summary_records_understanding_guardrail_diagnostics(service, sample_request, sample_semantic) -> None:
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main")],
    )
    original_draft = SqlDraft(
        approval_required=True,
        steps=[SqlDraftStep(step_id="main", sql="SELECT 1", rationale="baseline")],
    )
    repaired_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 2",
                rationale="compiled with guardrail",
                risk_summary=["理解阶段的分组排名槽位仍低置信，当前已保守抑制窗口排名 compiler 主链。"],
                derived_spec={
                    "source": "logical_plan_compiler",
                    "planning_guardrail": {
                        "code": "understanding_low_confidence_window_ranking_suppressed",
                        "message": "理解阶段的分组排名槽位仍低置信，当前已保守抑制窗口排名 compiler 主链。",
                        "low_confidence_slots": ["分组维度（0.43）", "业务对象（0.46）"],
                        "suppressed_path": "window_ranking",
                    },
                },
            )
        ],
    )

    artifact_summary = service.repair_artifact_service.build_repair_artifact_summary(
        original_request=sample_request,
        repaired_request=sample_request.model_copy(deep=True),
        original_semantic=sample_semantic,
        repaired_semantic=sample_semantic.model_copy(deep=True),
        original_plan=plan,
        repaired_plan=plan.model_copy(deep=True),
        original_draft=original_draft,
        repaired_draft=repaired_draft,
    )

    assert artifact_summary["understanding_guardrail_diagnostics"]["codes"] == [
        "understanding_low_confidence_window_ranking_suppressed"
    ]
    assert artifact_summary["understanding_guardrail_diagnostics"]["step_ids"] == ["main"]
    assert artifact_summary["understanding_guardrail_diagnostics"]["suppressed_paths"] == ["window_ranking"]
    assert artifact_summary["understanding_guardrail_diagnostics"]["guardrail_count"] == 1
    assert artifact_summary["draft_generation_sources"] == ["logical_plan_compiler"]


def test_default_strategy_sequence_prioritizes_window_fallback_for_tie_aware_ranking() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        result_limit=2,
        ranking_window_function="dense_rank",
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near DENSE_RANK syntax error")

    sequence = SQLRepairStrategyPolicy().default_strategy_category_sequence(failure, request)

    assert sequence[0] == "window_ranking_fallback"
    assert "conservative_regeneration" in sequence


def test_default_strategy_sequence_includes_understanding_guardrail_before_conservative_regeneration() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.UNKNOWN, message="unexpected runtime failure")

    sequence = SQLRepairStrategyPolicy().default_strategy_category_sequence(
        failure,
        request,
        active_understanding_guardrails=[
            {
                "code": "understanding_low_confidence_window_ranking_suppressed",
                "step_id": "main",
                "suppressed_path": "window_ranking",
                "low_confidence_slots": ["dimensions", "business_object"],
            }
        ],
    )

    assert "understanding_guardrail" in sequence
    assert sequence.index("understanding_guardrail") < sequence.index("conservative_regeneration")


def test_classify_attempt_categories_includes_understanding_guardrail(service) -> None:
    categories = service.repair_artifact_service.classify_attempt_categories(
        {
            "strategy": "基于当前结构化请求重新生成一版更保守的 SQL",
            "understanding_guardrail_diagnostics": {
                "codes": ["understanding_low_confidence_window_ranking_suppressed"],
                "step_ids": ["main"],
                "suppressed_paths": ["window_ranking"],
            },
        }
    )

    assert "conservative_regeneration" in categories
    assert "understanding_guardrail" in categories


def test_default_strategy_sequence_does_not_prioritize_window_fallback_for_partition_failure() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["channel_name", "store_name"],
        partition_dimensions=["channel_name"],
        result_limit=1,
        ranking_window_function="dense_rank",
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near PARTITION BY syntax error")

    sequence = SQLRepairStrategyPolicy().default_strategy_category_sequence(failure, request)

    assert sequence[0] == "window_partition_alignment"
    assert "window_ranking_fallback" not in sequence
    assert "conservative_regeneration" in sequence


def test_default_strategy_sequence_prioritizes_window_order_alignment_for_order_failure() -> None:
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["channel_name", "store_name"],
        partition_dimensions=["channel_name"],
        result_limit=1,
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near ORDER BY syntax error")

    sequence = SQLRepairStrategyPolicy().default_strategy_category_sequence(failure, request)

    assert sequence[0] == "window_order_alignment"
    assert "window_ranking_fallback" not in sequence
    assert "conservative_regeneration" in sequence


def test_apply_strategy_relaxes_dense_rank_to_rank_for_window_failure(service, sample_grounded_context, sample_semantic) -> None:
    request = StructuredQueryRequest(
        source_question="上个月营收按密集排名前2名的门店有哪些",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        result_limit=2,
        ranking_window_function="dense_rank",
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near DENSE_RANK syntax error")

    repaired_request, repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        sample_grounded_context,
        failure,
        1,
    )

    assert repaired_request.ranking_window_function == "rank"
    assert repaired_semantic.metrics[0] is not sample_semantic.metrics[0]
    assert "dense_rank" in strategy
    assert "rank" in strategy
    assert "window_ranking_fallback" in service.repair_artifact_service.classify_strategy_categories(strategy)


def test_apply_strategy_relaxes_rank_to_row_number_for_window_failure(service, sample_grounded_context, sample_semantic) -> None:
    request = StructuredQueryRequest(
        source_question="上个月每个渠道营收前1名含并列的门店有哪些",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        partition_dimensions=["channel_name"],
        result_limit=1,
        ranking_window_function="rank",
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.UNKNOWN, message="window function failed")

    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        sample_grounded_context,
        failure,
        1,
    )

    assert repaired_request.ranking_window_function == "row_number"
    assert "row_number" in strategy
    assert "window_ranking_fallback" in service.repair_artifact_service.classify_strategy_categories(strategy)


def test_empty_result_does_not_expand_explicit_period_comparison(
    service,
    monkeypatch,
    sample_grounded_context,
    sample_semantic,
) -> None:
    request = StructuredQueryRequest(
        source_question="上个月各渠道订单数和上上个月比哪个增长了？",
        intent_type=IntentType.COMPARISON,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-03-01", "end": "2026-04-01"},
        comparison_basis="period_over_period",
        metric_filters=[
            {
                "metric_name": "total_revenue",
                "operator": ">",
                "value": "previous_period",
            }
        ],
    )
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.EMPTY_RESULT,
        message="query success but empty",
    )

    sequence = SQLRepairStrategyPolicy().default_strategy_category_sequence(failure, request)
    monkeypatch.setattr(
        service.strategy_application,
        "prune_empty_tables_for_empty_result",
        lambda datasource, request, semantic, grounded_context: [],
    )
    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        sample_grounded_context,
        failure,
        1,
    )

    assert "time_range_expand" not in sequence
    assert repaired_request.time_range == {"start": "2026-03-01", "end": "2026-04-01"}
    assert "扩大时间窗口" not in strategy


def test_apply_strategy_aligns_partition_dimensions_before_regeneration(service, sample_grounded_context, sample_semantic) -> None:
    request = StructuredQueryRequest(
        source_question="上个月每个渠道营收前1名的门店有哪些",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        partition_dimensions=["channel_name"],
        result_limit=1,
        ranking_window_function="dense_rank",
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near PARTITION BY syntax error")

    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        sample_grounded_context,
        failure,
        1,
    )

    assert repaired_request.dimensions == ["channel_name", "store_name"]
    assert repaired_request.ranking_window_function == "dense_rank"
    assert "窗口分组字段" in strategy
    assert "window_partition_alignment" in service.repair_artifact_service.classify_strategy_categories(strategy)
    assert "window_ranking_fallback" not in service.repair_artifact_service.classify_strategy_categories(strategy)


def test_apply_strategy_aligns_window_order_before_regeneration(service, sample_grounded_context, sample_semantic) -> None:
    request = StructuredQueryRequest(
        source_question="上个月每个渠道营收排名前1名的门店有哪些",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["channel_name", "store_name"],
        partition_dimensions=["channel_name"],
        result_limit=1,
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.UNKNOWN, message="near ORDER BY syntax error")

    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        sample_grounded_context,
        failure,
        1,
    )

    assert repaired_request.ranking_order == "desc"
    assert "窗口排序方向" in strategy
    assert "window_order_alignment" in service.repair_artifact_service.classify_strategy_categories(strategy)
    assert "window_ranking_fallback" not in service.repair_artifact_service.classify_strategy_categories(strategy)


def test_apply_strategy_prefers_understanding_guardrail_regeneration_when_guardrail_is_active(
    service,
    sample_grounded_context,
    sample_semantic,
) -> None:
    request = StructuredQueryRequest(
        source_question="按门店看营收",
        intent_type=IntentType.OVERVIEW,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.UNKNOWN, message="runtime failed")
    grounded_context = {
        **sample_grounded_context,
        "_active_understanding_guardrails": [
            {
                "code": "understanding_low_confidence_window_ranking_suppressed",
                "step_id": "main",
                "suppressed_path": "window_ranking",
                "low_confidence_slots": ["dimensions", "business_object"],
            }
        ],
    }

    repaired_request, _repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        sample_semantic,
        grounded_context,
        failure,
        1,
    )

    assert repaired_request.business_object == "orders"
    assert "理解低置信护栏" in strategy
    assert "window_ranking" in strategy
    assert "低置信槽位" in strategy
    categories = service.repair_artifact_service.classify_strategy_categories(strategy)
    assert "understanding_guardrail" in categories
    assert "conservative_regeneration" in categories


def test_attempt_repair_window_fallback_overrides_stale_plan_window_metadata(
    service,
    sample_semantic,
    sample_grounded_context,
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    request = StructuredQueryRequest(
        source_question="上个月营收按密集排名前2名的门店有哪些",
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
        result_limit=2,
        ranking_window_function="dense_rank",
    )
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main", time_range=request.time_range)],
        logical_plan=LogicalPlan(
            strategy="single_sql",
            root_node_id="window_main",
            nodes=[
                LogicalPlanNode(
                    node_id="aggregate_main",
                    node_type="aggregate",
                    source_tables=["orders"],
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    time_range=request.time_range,
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="window_main",
                    node_type="window",
                    inputs=["aggregate_main"],
                    source_tables=["orders"],
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    order_by=[{"field": "total_revenue", "direction": "DESC"}],
                    limit=2,
                    metadata={"step_id": "main", "window_alias": "__rank", "window_function": "dense_rank"},
                ),
            ],
        ),
    )
    current_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 门店, 总营收 FROM ranked_main",
                rationale="baseline",
                derived_spec={"source": "logical_plan_compiler"},
            )
        ],
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR, message="near DENSE_RANK syntax error")

    monkeypatch.setattr(
        service.baseline_preparer,
        "prepare",
        lambda *args, **kwargs: (request, plan, sample_semantic, current_draft, [], False, False),
    )
    monkeypatch.setattr(
        service.runtime_loop,
        "execute_repaired_draft",
        lambda *args, **kwargs: ExecutionResult(status="success", datasets=[], elapsed_ms=10, warnings=[]),
    )

    repaired_draft, repaired_result, attempts = service.attempt_repair(
        datasource=SimpleNamespace(db_type="sqlite"),
        semantic=sample_semantic,
        request=request,
        plan=plan,
        grounded_context=sample_grounded_context,
        current_draft=current_draft,
        failure=failure,
        row_limit=50,
        max_attempts=1,
    )

    assert repaired_draft is not None
    assert repaired_result is not None
    assert "RANK() OVER" in repaired_draft.steps[0].sql
    assert "DENSE_RANK()" not in repaired_draft.steps[0].sql
    assert attempts[0]["ranking_window_function_transition"] == {"from": "dense_rank", "to": "rank"}
    assert attempts[0]["window_repair_diagnostics"] == {
        "reason_code": "dense_rank_to_rank",
        "scope": "global",
        "transition": {"from": "dense_rank", "to": "rank"},
    }
    assert attempts[0]["window_failure_diagnostics"]["node_kind"] == "window_function"
    assert "window_ranking_fallback" in attempts[0]["categories"]


def test_attempt_repair_records_compiler_fix_metadata(service, sample_request, sample_semantic, sample_grounded_context, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    original_draft = SqlDraft(
        approval_required=True,
        steps=[SqlDraftStep(step_id="main", sql="SELECT store_name, SUM(amount) FROM orders GROUP BY store_name", rationale="baseline")],
    )
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main", time_range=sample_request.time_range)],
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.EMPTY_RESULT, message="query success but empty")

    monkeypatch.setattr(
        service.baseline_preparer,
        "prepare",
        lambda *args, **kwargs: (sample_request, plan, sample_semantic, original_draft, [], False, False),
    )

    def fake_apply_strategy(  # type: ignore[no-untyped-def]
        datasource,
        current_request,
        current_semantic,
        grounded_context,
        current_failure,
        attempt_no,
        repository_recall=None,
        baseline_request=None,
    ):
        repaired_request = current_request.model_copy(deep=True)
        repaired_request.time_range = {"start": "2025-12-01", "end": "2026-03-01"}
        repaired_semantic = service.baseline_preparer.clone_semantic_for_repair(current_semantic)
        return repaired_request, repaired_semantic, "扩大时间窗口以缓解空结果问题"

    compiled_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name AS 门店, SUM(amount) AS 总营收 FROM orders GROUP BY store_name",
                rationale="compiled",
                derived_spec={"source": "logical_plan_compiler"},
            )
        ],
    )

    monkeypatch.setattr(service.strategy_application, "apply", fake_apply_strategy)
    monkeypatch.setattr(service.sql_generator, "generate", lambda *args, **kwargs: compiled_draft)
    monkeypatch.setattr(
        service.runtime_loop,
        "execute_repaired_draft",
        lambda *args, **kwargs: ExecutionResult(status="success", datasets=[], elapsed_ms=10, warnings=[]),
    )

    repaired_draft, repaired_result, attempts = service.attempt_repair(
        datasource=SimpleNamespace(db_type="sqlite"),
        semantic=sample_semantic,
        request=sample_request,
        plan=plan,
        grounded_context=sample_grounded_context,
        current_draft=original_draft,
        failure=failure,
        row_limit=50,
        max_attempts=1,
    )

    assert repaired_draft is not None
    assert repaired_result is not None
    assert len(attempts) == 1
    assert attempts[0]["repair_layer"] == "compiler_fix"
    assert attempts[0]["draft_generation_sources"] == ["logical_plan_compiler"]
    assert attempts[0]["compiler_used"] is True
    assert "request" in attempts[0]["changed_artifacts"]
    assert "draft" in attempts[0]["changed_artifacts"]


def test_attempt_repair_prefers_step_patch_for_role_scope_alignment(service, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    semantic = SemanticConfig(
        default_entity_table="staging_ledger",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
                synonyms=["营收"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="orders",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="customer_level",
                display_name="客户等级",
                column="customer_level",
                source_table="customers",
                synonyms=["会员等级"],
            ),
        ],
    )
    request = StructuredQueryRequest(
        source_question="最近30天各门店营收环比变化怎么样",
        intent_type=IntentType.COMPARISON,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "customer_level", "operator": "=", "value": "会员"}],
    )
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main", time_range=request.time_range),
            PlanStep(step_id="comparison", name="对比", goal="环比对比", step_type="comparison", depends_on=["main"], time_range=request.time_range),
            PlanStep(step_id="comparison_rollup_1", name="对比汇总", goal="汇总差异", step_type="comparison_rollup", depends_on=["main", "comparison"]),
        ],
        logical_plan=LogicalPlan(
            root_node_id="comparison_node",
            nodes=[
                LogicalPlanNode(
                    node_id="main_node",
                    node_type="aggregate",
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_node",
                    node_type="compare",
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    comparison_basis="period_over_period",
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )
    grounded_context = {
        "candidate_tables": [
            {
                "name": "orders",
                "columns": [{"name": "store_name"}, {"name": "amount"}, {"name": "order_date"}],
                "foreign_keys": [],
            },
            {
                "name": "customers",
                "columns": [{"name": "customer_level"}],
                "foreign_keys": [],
            },
            {
                "name": "finance_ledger",
                "columns": [{"name": "entity_name"}],
                "foreign_keys": [],
            },
        ],
        "join_path_candidates": [
            {
                "from_table": "customers",
                "to_table": "orders",
                "path": ["customers", "orders", "finance_ledger"],
            }
        ],
    }
    drifted_draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT main",
                rationale="baseline main",
                execution_mode="sql",
                target_tables=["orders", "customers"],
                derived_spec={"source": "logical_plan_compiler", "node_id": "main_node"},
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT comparison",
                rationale="drifted comparison",
                execution_mode="sql",
                target_tables=["finance_ledger", "orders", "customers"],
                derived_spec={"source": "logical_plan_compiler", "node_id": "comparison_node"},
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="-- derived/compare_datasets current=main baseline=comparison dimension=store_name metric=total_revenue",
                rationale="derived rollup",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                    "dimension_field": "store_name",
                    "metric_field": "total_revenue",
                },
            ),
        ],
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.UNREASONABLE_RESULT, message="scope target drift")

    monkeypatch.setattr(
        service.baseline_preparer,
        "prepare",
        lambda *args, **kwargs: (request, plan, semantic, drifted_draft, [], False, False),
    )

    def fake_apply_strategy(  # type: ignore[no-untyped-def]
        datasource,
        current_request,
        current_semantic,
        grounded_context,
        current_failure,
        attempt_no,
        repository_recall=None,
        baseline_request=None,
    ):
        repaired_request = current_request.model_copy(deep=True)
        repaired_semantic = service.baseline_preparer.clone_semantic_for_repair(current_semantic)
        repaired_semantic.default_entity_table = "orders"
        return (
            repaired_request,
            repaired_semantic,
            "检测到角色范围下的后续 SQL 步骤主对象漂移（comparison -> finance_ledger），按可解释主对象 orders 重新生成审批前草案",
        )

    monkeypatch.setattr(service.strategy_application, "apply", fake_apply_strategy)
    monkeypatch.setattr(
        service.sql_generator,
        "generate",
        lambda *args, **kwargs: pytest.fail("runtime role_scope step patch should avoid full draft regeneration"),
    )

    def fake_compile_logical_sql_step(  # type: ignore[no-untyped-def]
        repaired_request,
        step,
        logical_node,
        grounded,
        repaired_semantic,
        row_limit,
        compiled_steps_by_id=None,
    ):
        return SqlDraftStep(
            step_id=step.step_id,
            sql=f"SELECT patched_{step.step_id}",
            rationale=f"patched {step.step_id}",
            execution_mode="sql",
            target_tables=["orders", "customers"],
            target_fields=["store_name", "total_revenue"],
            derived_spec={"source": "logical_plan_compiler", "node_id": logical_node.node_id},
        )

    monkeypatch.setattr(
        service.step_patch_service.logical_step_compiler,
        "compile",
        fake_compile_logical_sql_step,
    )
    monkeypatch.setattr(
        service.runtime_loop,
        "execute_repaired_draft",
        lambda *args, **kwargs: ExecutionResult(status="success", datasets=[], elapsed_ms=10, warnings=[]),
    )

    repaired_draft, repaired_result, attempts = service.attempt_repair(
        datasource=SimpleNamespace(db_type="sqlite"),
        semantic=semantic,
        request=request,
        plan=plan,
        grounded_context=grounded_context,
        current_draft=drifted_draft,
        failure=failure,
        row_limit=50,
        max_attempts=1,
    )

    assert repaired_draft is not None
    assert repaired_result is not None
    assert len(attempts) == 1
    assert attempts[0]["status"] == "succeeded"
    assert "仅重编译受影响的 SQL/派生步骤" in attempts[0]["strategy"]
    assert "role_scope_alignment" in attempts[0]["categories"]
    assert attempts[0]["role_scope_alignment_diagnostics"]["resolved"] is True
    comparison_step = next(step for step in repaired_draft.steps if step.step_id == "comparison")
    assert comparison_step.sql == "SELECT patched_comparison"
    derived_step = next(step for step in repaired_draft.steps if step.step_id == "comparison_rollup_1")
    assert derived_step.execution_mode == "derived"
    assert derived_step.derived_spec["baseline_step_id"] == "comparison"


def test_apply_strategy_does_not_mutate_original_semantic_config(service) -> None:
    semantic = SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amunt)",
                source_table="sales_orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
            )
        ],
    )
    request = StructuredQueryRequest(metrics=["营收"], dimensions=["门店"])
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.OBJECT_NOT_FOUND, message="no such column: order_amunt")
    grounded_context = {
        "candidate_tables": [
            {
                "name": "sales_orders",
                "columns": [
                    {"name": "order_amount"},
                    {"name": "order_date"},
                    {"name": "store_name"},
                ],
                "foreign_keys": [],
            }
        ]
    }

    repaired_request, repaired_semantic, _strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        semantic,
        grounded_context,
        failure,
        1,
    )

    assert repaired_request is not request
    assert repaired_semantic.metrics[0] is not semantic.metrics[0]
    assert repaired_semantic.metrics[0].expression == "SUM(order_amount)"
    assert semantic.metrics[0].expression == "SUM(order_amunt)"


def test_apply_strategy_prunes_empty_dimension_table_before_time_expand(service, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    semantic = SemanticConfig(
        default_entity_table="sales_orders",
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_stores",
                column="store_name",
            )
        ],
    )
    request = StructuredQueryRequest(
        business_object="sales_orders",
        metrics=["营收"],
        dimensions=["门店"],
        time_range={"start": "2026-02-01", "end": "2026-02-07"},
    )
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.EMPTY_RESULT, message="query success but empty")
    grounded_context = {
        "candidate_tables": [
            {
                "name": "sales_orders",
                "columns": [{"name": "store_name"}, {"name": "order_amount"}, {"name": "order_date"}],
                "foreign_keys": [],
            },
            {
                "name": "dim_stores",
                "columns": [{"name": "store_name"}],
                "foreign_keys": [],
            },
        ]
    }

    monkeypatch.setattr(
        service.table_presence_probe,
        "table_has_rows",
        lambda datasource, table_name: table_name == "sales_orders",
    )

    repaired_request, repaired_semantic, strategy = service.strategy_application.apply(
        SimpleNamespace(db_type="sqlite"),
        request,
        semantic,
        grounded_context,
        failure,
        1,
    )

    assert repaired_request.time_range == {"start": "2026-02-01", "end": "2026-02-07"}
    assert repaired_semantic.dimensions[0].source_table == "sales_orders"
    assert "来源表为空" in strategy
    assert "扩大时间窗口" not in strategy
    assert "empty_table_pruning" in service.repair_artifact_service.classify_strategy_categories(strategy)


def test_empty_result_pruning_switches_empty_business_object_to_non_empty_metric_table(service, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    semantic = SemanticConfig(
        default_entity_table="staging_orders",
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[],
    )
    request = StructuredQueryRequest(
        business_object="staging_orders",
        metrics=["营收"],
        dimensions=[],
    )
    grounded_context = {
        "candidate_tables": [
            {
                "name": "staging_orders",
                "columns": [{"name": "order_amount"}],
                "foreign_keys": [],
            },
            {
                "name": "sales_orders",
                "columns": [{"name": "order_amount"}],
                "foreign_keys": [],
            },
        ]
    }

    monkeypatch.setattr(
        service.table_presence_probe,
        "table_has_rows",
        lambda datasource, table_name: table_name == "sales_orders",
    )

    strategies = service.strategy_application.prune_empty_tables_for_empty_result(
        SimpleNamespace(db_type="sqlite"),
        request,
        semantic,
        grounded_context,
    )

    assert request.business_object == "sales_orders"
    assert semantic.default_entity_table == "sales_orders"
    assert strategies


def test_prepare_repair_baseline_realigns_role_scope_target_drift_before_approval(service, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    semantic = SemanticConfig(
        default_entity_table="staging_ledger",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
                synonyms=["营收"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="orders",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="customer_level",
                display_name="客户等级",
                column="customer_level",
                source_table="customers",
                synonyms=["会员等级"],
            ),
        ],
    )
    request = StructuredQueryRequest(
        source_question="最近30天各门店营收怎么样",
        intent_type=IntentType.OVERVIEW,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "customer_level", "operator": "=", "value": "会员"}],
    )
    plan = QueryPlan(
        strategy="single_sql",
        steps=[PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main", time_range=request.time_range)],
    )
    grounded_context = {
        "candidate_tables": [
            {
                "name": "orders",
                "columns": [{"name": "store_name"}, {"name": "amount"}, {"name": "order_date"}],
                "foreign_keys": [],
            },
            {
                "name": "customers",
                "columns": [{"name": "customer_level"}],
                "foreign_keys": [],
            },
            {
                "name": "finance_ledger",
                "columns": [{"name": "entity_name"}],
                "foreign_keys": [],
            },
        ],
        "join_path_candidates": [
            {
                "from_table": "customers",
                "to_table": "orders",
                "path": ["customers", "orders", "finance_ledger"],
            }
        ],
    }
    current_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="drifted",
                execution_mode="sql",
                target_tables=["finance_ledger", "orders", "customers"],
            )
        ]
    )

    def fake_generate(repaired_request, repaired_plan, grounded, repaired_semantic, row_limit):  # type: ignore[no-untyped-def]
        assert repaired_request.business_object == "orders"
        assert repaired_semantic.default_entity_table == "orders"
        return SqlDraft(
            steps=[
                SqlDraftStep(
                    step_id="main",
                    sql="SELECT 2",
                    rationale="realigned",
                    execution_mode="sql",
                    target_tables=["orders", "customers"],
                )
            ]
        )

    monkeypatch.setattr(service.sql_generator, "generate", fake_generate)

    repaired_request, _repaired_plan, repaired_semantic, repaired_draft, strategies, draft_changed, _plan_changed = (
        service.baseline_preparer.prepare(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=100,
        )
    )

    assert repaired_request.business_object == "orders"
    assert repaired_semantic.default_entity_table == "orders"
    assert repaired_draft.steps[0].target_tables[0] == "orders"
    assert draft_changed is True
    assert any("角色范围" in strategy for strategy in strategies)
    assert "role_scope_alignment" in service.repair_artifact_service.classify_strategy_categories("；".join(strategies))
    assert any("主对象" in item or "默认实体表回正" in item for item in strategies)


def test_prepare_repair_baseline_prefers_step_patch_for_role_scope_step_and_derived_drift(service, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    semantic = SemanticConfig(
        default_entity_table="orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
                synonyms=["营收"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="store_name",
                display_name="门店",
                column="store_name",
                source_table="orders",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="customer_level",
                display_name="客户等级",
                column="customer_level",
                source_table="customers",
                synonyms=["会员等级"],
            ),
        ],
    )
    request = StructuredQueryRequest(
        source_question="最近30天各门店营收环比变化怎么样",
        intent_type=IntentType.COMPARISON,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-03-01"},
        scoped_filters=[{"dimension_name": "customer_level", "operator": "=", "value": "会员"}],
    )
    plan = QueryPlan(
        strategy="multi_step",
        steps=[
            PlanStep(step_id="main", name="主查询", goal="主结果", step_type="main", time_range=request.time_range),
            PlanStep(step_id="comparison", name="对比", goal="环比对比", step_type="comparison", depends_on=["main"], time_range=request.time_range),
            PlanStep(step_id="comparison_rollup_1", name="对比汇总", goal="汇总差异", step_type="comparison_rollup", depends_on=["main", "comparison"]),
        ],
        logical_plan=LogicalPlan(
            root_node_id="comparison_node",
            nodes=[
                LogicalPlanNode(
                    node_id="main_node",
                    node_type="aggregate",
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    metadata={"step_id": "main"},
                ),
                LogicalPlanNode(
                    node_id="comparison_node",
                    node_type="compare",
                    metrics=["total_revenue"],
                    dimensions=["store_name"],
                    group_by=["store_name"],
                    comparison_basis="period_over_period",
                    metadata={"step_id": "comparison"},
                ),
            ],
        ),
    )
    grounded_context = {
        "join_path_candidates": [
            {
                "from_table": "customers",
                "to_table": "orders",
                "path": ["customers", "orders", "finance_ledger"],
            }
        ],
        "candidate_tables": [
            {
                "name": "orders",
                "columns": [{"name": "store_name"}, {"name": "amount"}, {"name": "order_date"}],
                "foreign_keys": [],
            },
            {
                "name": "customers",
                "columns": [{"name": "customer_level"}],
                "foreign_keys": [],
            },
            {
                "name": "finance_ledger",
                "columns": [{"name": "entity_name"}],
                "foreign_keys": [],
            },
        ],
    }
    current_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT main",
                rationale="baseline main",
                execution_mode="sql",
                target_tables=["orders", "customers"],
                derived_spec={"source": "logical_plan_compiler", "node_id": "main_node"},
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT comparison",
                rationale="drifted comparison",
                execution_mode="sql",
                target_tables=["finance_ledger", "orders", "customers"],
                derived_spec={"source": "logical_plan_compiler", "node_id": "comparison_node"},
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="-- derived/compare_datasets current=main baseline=comparison dimension=store_name metric=total_revenue",
                rationale="derived rollup",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                    "dimension_field": "store_name",
                    "metric_field": "total_revenue",
                },
            ),
        ]
    )

    monkeypatch.setattr(
        service.sql_generator,
        "generate",
        lambda *args, **kwargs: pytest.fail("role_scope step patch should avoid full draft regeneration"),
    )

    def fake_compile_logical_sql_step(  # type: ignore[no-untyped-def]
        repaired_request,
        step,
        logical_node,
        grounded,
        repaired_semantic,
        row_limit,
        compiled_steps_by_id=None,
    ):
        return SqlDraftStep(
            step_id=step.step_id,
            sql=f"SELECT patched_{step.step_id}",
            rationale=f"patched {step.step_id}",
            execution_mode="sql",
            target_tables=["orders", "customers"],
            target_fields=["store_name", "total_revenue"],
            derived_spec={"source": "logical_plan_compiler", "node_id": logical_node.node_id},
        )

    monkeypatch.setattr(
        service.step_patch_service.logical_step_compiler,
        "compile",
        fake_compile_logical_sql_step,
    )

    repaired_request, repaired_plan, repaired_semantic, repaired_draft, strategies, draft_changed, plan_changed = (
        service.baseline_preparer.prepare(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=100,
        )
    )

    assert repaired_request.business_object == "orders"
    assert repaired_semantic.default_entity_table == "orders"
    assert plan_changed is False
    assert draft_changed is True
    assert any("仅重编译受影响的 SQL/派生步骤" in item for item in strategies)
    comparison_step = next(step for step in repaired_draft.steps if step.step_id == "comparison")
    assert comparison_step.sql == "SELECT patched_comparison"
    assert comparison_step.target_tables[0] == "orders"
    derived_step = next(step for step in repaired_draft.steps if step.step_id == "comparison_rollup_1")
    assert derived_step.execution_mode == "derived"
    assert derived_step.derived_spec["baseline_step_id"] == "comparison"
    assert repaired_plan.steps[-1].step_id == "comparison_rollup_1"


def test_attempt_repair_skips_duplicate_semantic_states_before_regenerating(service, sample_semantic, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    request = StructuredQueryRequest(metrics=["total_revenue"], dimensions=["store_name"])
    draft = SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name, SUM(amount) FROM orders GROUP BY store_name",
                rationale="test",
            )
        ],
    )
    plan = QueryPlan(strategy="single_sql", steps=[])
    failure = ExecutionResult(status="failed", error_type=ExecutionErrorType.OBJECT_NOT_FOUND, message="no such column: amunt")
    grounded_context = {
        "candidate_tables": [
            {
                "name": "orders",
                "columns": [{"name": "store_name"}, {"name": "amount"}],
                "foreign_keys": [],
            }
        ]
    }

    monkeypatch.setattr(
        service.baseline_preparer,
        "prepare",
        lambda *args, **kwargs: (request, plan, sample_semantic, draft, [], False, False),
    )

    call_counter = {"generate": 0}

    def fake_apply_strategy(  # type: ignore[no-untyped-def]
        datasource,
        current_request,
        current_semantic,
        grounded_context,
        current_failure,
        attempt_no,
        repository_recall=None,
        baseline_request=None,
    ):
        repaired_request = current_request.model_copy(deep=True)
        repaired_request.assumptions = [*current_request.assumptions, f"自动修复策略: 第 {attempt_no} 次"]
        repaired_semantic = service.baseline_preparer.clone_semantic_for_repair(current_semantic)
        if attempt_no == 1:
            repaired_request.filters = [
                {"dimension_name": "store_name", "operator": "=", "value": "朝阳店"}
            ]
        return repaired_request, repaired_semantic, "保持语义不变，仅重试"

    def fake_generate(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_counter["generate"] += 1
        return draft

    def fake_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise HTTPException(
            status_code=400,
            detail=ExecutionResult(
                status="failed",
                datasets=[],
                error_type=ExecutionErrorType.UNKNOWN,
                message="仍然失败",
            ).model_dump(mode="json"),
        )

    monkeypatch.setattr(service.strategy_application, "apply", fake_apply_strategy)
    monkeypatch.setattr(service.sql_generator, "generate", fake_generate)
    monkeypatch.setattr(service.runtime_loop, "execute_repaired_draft", fake_execute)

    repaired_draft, repaired_result, attempts = service.attempt_repair(
        datasource=None,  # type: ignore[arg-type]
        semantic=sample_semantic,
        request=request,
        plan=plan,
        grounded_context=grounded_context,
        current_draft=draft,
        failure=failure,
        row_limit=50,
        max_attempts=2,
    )

    assert repaired_draft is None
    assert repaired_result is None
    assert call_counter["generate"] == 1
    assert len(attempts) == 2
    assert attempts[-1]["status"] == "skipped"
    assert "没有产生新的可执行变化" in attempts[-1]["reason"]
