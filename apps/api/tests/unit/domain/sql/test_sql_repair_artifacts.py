"""SQL 修复产物领域服务测试。

覆盖 compiler fix、guardrail、attempt metadata 分类和 window failure context 识别。"""

from __future__ import annotations

from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.enums import ExecutionErrorType, IntentType
from app.models.schemas import (
    ExecutionResult,
    QueryPlan,
    SemanticConfig,
    SemanticMetricDefinition,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


def test_repair_artifact_summary_detects_compiler_fix_and_guardrail() -> None:
    service = SQLRepairArtifactService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
    )
    semantic = SemanticConfig(
        default_entity_table="orders",
        metrics=[
            SemanticMetricDefinition(
                name="total_revenue",
                display_name="总营收",
                expression="SUM(amount)",
                source_table="orders",
                default_time_column="order_date",
            )
        ],
        dimensions=[],
    )
    plan = QueryPlan(strategy="single_sql")
    repaired_draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT 1",
                rationale="compiled",
                derived_spec={
                    "source": "logical_plan_compiler",
                    "planning_guardrail": {
                        "code": "understanding_low_confidence_window_ranking_suppressed",
                        "suppressed_path": "window_ranking",
                        "low_confidence_slots": ["dimensions"],
                    },
                },
            )
        ]
    )

    summary = service.build_repair_artifact_summary(
        original_request=request,
        repaired_request=request.model_copy(deep=True),
        original_semantic=semantic,
        repaired_semantic=semantic.model_copy(deep=True),
        original_plan=plan,
        repaired_plan=plan.model_copy(deep=True),
        original_draft=SqlDraft(steps=[]),
        repaired_draft=repaired_draft,
    )

    assert summary["repair_layer"] == "compiler_fix"
    assert summary["draft_generation_sources"] == ["logical_plan_compiler"]
    assert summary["understanding_guardrail_diagnostics"]["suppressed_paths"] == [
        "window_ranking"
    ]


def test_repair_artifact_service_classifies_attempt_metadata() -> None:
    service = SQLRepairArtifactService()
    attempt = {
        "strategy": "基于当前结构化请求重新生成一版更保守的 SQL",
        "changed_artifacts": ["draft"],
        "window_repair_diagnostics": {"reason_code": "dense_rank_to_rank", "scope": "global"},
        "role_scope_alignment_diagnostics": {
            "alignment_target": "orders",
            "drift_scopes": ["primary", "step"],
            "resolved": True,
        },
        "understanding_guardrail_diagnostics": {
            "codes": ["understanding_low_confidence_window_ranking_suppressed"]
        },
    }

    assert service.classify_attempt_categories(attempt) == [
        "conservative_regeneration",
        "understanding_guardrail",
    ]
    assert service.classify_attempt_layer(attempt) == "sql_text_fix"
    assert service.classify_attempt_window_reason(attempt) == "dense_rank_to_rank"
    assert service.classify_attempt_role_scope_alignment_scopes(attempt) == ["primary", "step"]
    assert service.classify_attempt_role_scope_alignment_resolved(attempt) is True


def test_window_failure_context_recognizes_partition_failure() -> None:
    service = SQLRepairArtifactService()
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.SYNTAX_ERROR,
        message="near PARTITION BY syntax error",
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        metrics=["total_revenue"],
        dimensions=["store_name"],
        partition_dimensions=["channel_name"],
        ranking_window_function="dense_rank",
    )

    context = service.detect_window_failure_context(failure, request)

    assert context == {
        "node_kind": "partition",
        "scope": "partitioned",
        "error_type": "SYNTAX_ERROR",
        "message_excerpt": "near PARTITION BY syntax error",
    }
