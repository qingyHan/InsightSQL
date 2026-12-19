"""query application 会话诊断与简报服务测试。

覆盖 repair attempts 摘要、低置信 slot、planning suppressed path、approval diagnostics、briefing blocker 和 runtime drift 诊断。
不覆盖前端诊断卡片展示。
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.application.query.session_briefing import SessionBriefingService
from app.application.query.session_diagnostics import SessionDiagnosticsService
from app.models.enums import ApprovalStatus, ExecutionErrorType, QuerySessionStatus, UserRole
from app.models.query_contracts import LogicalPlan, QueryPlan, SqlDraft, SqlDraftStep
from app.models.query_session_schemas import QuerySessionRead
from app.models.result_schemas import ExecutionResult


def _briefing_session(
    *,
    guard_flags: list[dict] | None = None,
    grounded_context: dict | None = None,
) -> QuerySessionRead:
    now = datetime.now(UTC)
    return QuerySessionRead(
        id="briefing-session",
        user_id="demo-admin",
        user_role=UserRole.ADMIN.value,
        datasource_id="demo-datasource",
        raw_question="上个月各门店营收怎么样",
        status=QuerySessionStatus.APPROVAL_PENDING,
        approval_status=ApprovalStatus.PENDING,
        query_plan=QueryPlan(
            logical_plan=LogicalPlan(guard_flags=guard_flags or [])
        ),
        grounded_context=grounded_context or {},
        created_at=now,
        updated_at=now,
    )


def _build_briefing(session: QuerySessionRead):
    return SessionBriefingService(SessionDiagnosticsService()).get_session_briefing(
        session,
        feedback_entries=[],
    )


def test_summarize_repair_attempts_tracks_window_repair_diagnostics() -> None:
    service = SessionDiagnosticsService()

    summary = service.summarize_repair_attempts(
        [
            {
                "attempt_no": 1,
                "strategy": "将窗口排名函数从 dense_rank 降级为 rank，以适配当前执行环境的窗口函数能力",
                "status": "failed",
                "trigger": "runtime",
                "repair_layer": "compiler_fix",
                "window_repair_diagnostics": {
                    "reason_code": "dense_rank_to_rank",
                    "scope": "partitioned",
                    "transition": {"from": "dense_rank", "to": "rank"},
                },
                "ranking_window_function_transition": {"from": "dense_rank", "to": "rank"},
                "window_failure_diagnostics": {
                    "node_kind": "window_function",
                    "scope": "partitioned",
                    "error_type": "syntax_error",
                },
                "draft_generation_sources": ["logical_plan_compiler"],
            },
            {
                "attempt_no": 2,
                "strategy": "将窗口排名函数从 rank 降级为 row_number，以优先恢复排名查询的可执行性",
                "status": "succeeded",
                "trigger": "runtime",
                "repair_layer": "compiler_fix",
                "window_repair_diagnostics": {
                    "reason_code": "rank_to_row_number",
                    "scope": "global",
                    "transition": {"from": "rank", "to": "row_number"},
                },
                "ranking_window_function_transition": {"from": "rank", "to": "row_number"},
                "window_failure_diagnostics": {
                    "node_kind": "partition",
                    "scope": "global",
                    "error_type": "unknown",
                },
                "draft_generation_sources": ["logical_plan_compiler"],
            },
        ]
    )

    assert summary["repair_attempt_count"] == 2
    assert summary["window_repair_reason_counts"] == {
        "dense_rank_to_rank": 1,
        "rank_to_row_number": 1,
    }
    assert summary["top_window_repair_reason"] in {"dense_rank_to_rank", "rank_to_row_number"}
    assert summary["window_failure_node_kind_counts"] == {
        "window_function": 1,
        "partition": 1,
    }
    assert summary["latest_window_repair_reason"] == "rank_to_row_number"
    assert summary["latest_window_repair_reason_label"] == "Rank 降级为 Row Number"
    assert summary["latest_window_repair_scope"] == "global"
    assert summary["latest_window_failure_node_kind"] == "partition"
    assert summary["latest_window_failure_node_kind_label"] == "分组分区节点"
    assert summary["latest_ranking_window_function_transition"] == {"from": "rank", "to": "row_number"}


def test_summarize_repair_attempts_tracks_role_scope_alignment_diagnostics() -> None:
    service = SessionDiagnosticsService()

    summary = service.summarize_repair_attempts(
        [
            {
                "attempt_no": 1,
                "strategy": "检测到角色范围下的主对象漂移，将业务主体回正到可解释主对象 orders；检测到角色范围下的后续 SQL 步骤主对象漂移（comparison -> finance_ledger），按可解释主对象 orders 重新生成审批前草案",
                "status": "succeeded",
                "trigger": "preflight",
                "repair_layer": "compiler_fix",
                "categories": ["role_scope_alignment"],
                "role_scope_alignment_diagnostics": {
                    "alignment_target": "orders",
                    "drift_scopes": ["primary", "step", "derived"],
                    "drifted_step_ids": ["comparison"],
                    "drifted_derived_step_ids": ["comparison_rollup_1"],
                    "remaining_scopes": [],
                    "resolved": True,
                },
                "draft_generation_sources": ["logical_plan_compiler"],
            }
        ]
    )

    assert summary["role_scope_alignment_scope_counts"] == {
        "primary": 1,
        "step": 1,
        "derived": 1,
    }
    assert summary["top_role_scope_alignment_scope"] in {"primary", "step", "derived"}
    assert summary["latest_role_scope_alignment_target"] == "orders"
    assert summary["latest_role_scope_alignment_scopes"] == ["primary", "step", "derived"]
    assert summary["latest_role_scope_alignment_step_ids"] == ["comparison"]
    assert summary["latest_role_scope_alignment_derived_step_ids"] == ["comparison_rollup_1"]
    assert summary["latest_role_scope_alignment_remaining_scopes"] == []
    assert summary["latest_role_scope_alignment_resolved"] is True


def test_build_session_diagnostics_elevates_understanding_low_confidence_slots() -> None:
    service = SessionDiagnosticsService()

    session = SimpleNamespace(
        repair_attempts=[],
        sql_draft=None,
        query_plan={"logical_plan": {"guard_flags": [], "validation_errors": []}},
        grounded_context={
            "understanding_low_confidence_slots": [
                {
                    "slot": "business_object",
                    "score": 0.42,
                    "reasons": ["heuristic_llm_conflict", "grounding_issue"],
                }
            ],
            "planning_risk_flags": [],
        },
        execution_result=None,
    )

    diagnostics = service.build_session_diagnostics(session, {})

    assert diagnostics["understanding_low_confidence_slot_count"] == 1
    assert diagnostics["understanding_critical_low_confidence_slot_count"] == 1
    assert diagnostics["approval_review_required"] is True
    assert diagnostics["approval_attention_level"] == "high"
    assert diagnostics["understanding_low_confidence_slots"][0]["slot"] == "business_object"
    fragments = service.build_approval_review_fragments(diagnostics)
    assert any("业务对象" in fragment for fragment in fragments)


def test_session_briefing_exposes_high_scan_guard_blocker_metrics() -> None:
    briefing = _build_briefing(
        _briefing_session(
            guard_flags=[
                {
                    "code": "high_scan_without_time_range",
                    "severity": "high",
                    "message": "当前 logical_plan 缺少时间范围约束，可能触发高风险的大范围扫描。",
                }
            ]
        )
    )

    assert briefing.metrics["approval_guard_blocker_count"] == 1
    assert briefing.metrics["approval_guard_hard_blocked"] is True
    assert "high_scan_without_time_range" in briefing.metrics["approval_guard_blocker_codes"]
    blocker_keys = {item["key"] for item in briefing.blockers}
    assert "approval_guard_blocked" in blocker_keys


def test_session_briefing_tracks_compiled_plan_segment_as_review_warning() -> None:
    briefing = _build_briefing(
        _briefing_session(
            guard_flags=[
                {
                    "code": "compiled_plan_segment_drift",
                    "severity": "high",
                    "message": "当前最终 SQL 的 plan segment 映射已偏离 logical_plan 规划结果。",
                }
            ]
        )
    )

    assert "compiled_plan_segment_drift" not in briefing.metrics["approval_guard_blocker_codes"]
    assert briefing.metrics["approval_guard_hard_blocked"] is False
    assert briefing.metrics["approval_review_required"] is True
    assert not any(item.get("key") == "approval_guard_blocked" for item in briefing.blockers)


@pytest.mark.parametrize(
    ("guard_code", "expected_fragments"),
    [
        ("user_filter_conflicts_with_role_scope", ("授权身份",)),
        ("role_scope_filter_unenforceable", ("语义映射",)),
        ("role_scope_join_path_unresolved", ("join",)),
        ("role_scope_table_coverage_gap", ("对象范围",)),
        ("role_scope_business_object_unreachable", ("业务对象",)),
    ],
)
def test_session_briefing_maps_role_scope_guard_codes_to_guidance(
    guard_code: str,
    expected_fragments: tuple[str, ...],
) -> None:
    briefing = _build_briefing(
        _briefing_session(
            guard_flags=[
                {
                    "code": guard_code,
                    "severity": "high",
                    "message": f"{guard_code} message",
                }
            ]
        )
    )

    guard_blocker = next(item for item in briefing.blockers if item["key"] == "approval_guard_blocked")
    for fragment in expected_fragments:
        assert fragment.lower() in guard_blocker["description"].lower()


def test_session_briefing_exposes_understanding_low_confidence_risk() -> None:
    briefing = _build_briefing(
        _briefing_session(
            grounded_context={
                "planning_risk_flags": [
                    {
                        "code": "understanding_low_confidence_slot",
                        "severity": "high",
                        "message": "理解阶段槽位 business_object 置信度较低（0.42），当前规划可能受未决歧义影响。",
                        "slot": "business_object",
                        "score": 0.42,
                        "reasons": ["heuristic_llm_conflict", "grounding_issue"],
                    }
                ]
            }
        )
    )

    assert briefing.metrics["understanding_low_confidence_slot_count"] == 1
    assert briefing.metrics["understanding_critical_low_confidence_slot_count"] == 1
    assert briefing.metrics["approval_review_required"] is True
    assert briefing.metrics["approval_attention_level"] == "high"
    understanding_blocker = next(
        item for item in briefing.blockers if item["key"] == "understanding_low_confidence"
    )
    assert "业务对象" in understanding_blocker["description"]
    assert "0.42" in understanding_blocker["description"]
    assert briefing.next_actions[0]["key"] == "approval_checklist"
    assert "业务对象" in briefing.next_actions[0]["reason"]
    assert "低置信" in briefing.next_actions[0]["reason"]
    assert "业务对象" in briefing.memory_summary["next_step_hints"][0]["reason"]


def test_session_briefing_prioritizes_result_quality_review_action() -> None:
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="result-quality-review-session",
        user_id="demo-admin",
        user_role=UserRole.ADMIN.value,
        datasource_id="demo-datasource",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        execution_result=ExecutionResult(status="success"),
        follow_up_context={
            "result_quality": {
                "visualization": {
                    "coverage_status": "needs_review",
                    "chart_count": 1,
                    "non_empty_dataset_count": 1,
                    "chart_result_mismatch_count": 1,
                    "warning_codes": ["chart_dataset_ref_drift", "chart_result_mismatch"],
                },
                "insight": {
                    "coverage_status": "needs_review",
                    "statement_count": 2,
                    "suggestion_count": 1,
                    "non_actionable_suggestion_count": 1,
                    "warning_codes": ["insight_suggestion_without_action"],
                },
            }
        },
        created_at=now,
        updated_at=now,
    )

    briefing = _build_briefing(session)

    assert briefing.next_actions[0]["key"] == "result_quality_review"
    assert briefing.next_actions[0]["target"] == "canvas"
    assert "图表数据集引用漂移" in briefing.next_actions[0]["reason"]
    assert "图表结果不一致" in briefing.next_actions[0]["reason"]
    assert "建议不可行动" in briefing.next_actions[0]["reason"]


def test_session_briefing_prioritizes_sql_generation_provenance_review() -> None:
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="sql-provenance-review-session",
        user_id="demo-admin",
        user_role=UserRole.ADMIN.value,
        datasource_id="demo-datasource",
        raw_question="本周各门店营收",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        sql_draft=SqlDraft(
            steps=[
                SqlDraftStep(
                    step_id="main",
                    sql="SELECT store_name, SUM(amount) AS revenue FROM sales_orders GROUP BY store_name",
                    rationale="按门店聚合营收",
                    target_tables=["sales_orders"],
                    target_fields=["store_name", "amount"],
                )
            ]
        ),
        execution_result=ExecutionResult(status="success"),
        created_at=now,
        updated_at=now,
    )

    briefing = _build_briefing(session)

    assert briefing.next_actions[0]["key"] == "sql_generation_provenance_review"
    assert briefing.next_actions[0]["target"] == "operations"
    assert "SQL 生成证据" in briefing.next_actions[0]["reason"]
    assert "main" in briefing.next_actions[0]["reason"]


def test_build_session_diagnostics_tracks_planning_suppressed_paths() -> None:
    service = SessionDiagnosticsService()

    session = SimpleNamespace(
        repair_attempts=[],
        sql_draft=None,
        query_plan={"logical_plan": {"guard_flags": [], "validation_errors": []}},
        grounded_context={
            "planning_signal_trace": [
                {
                    "code": "window_ranking_path",
                    "decision": "suppressed",
                    "path": "window_ranking",
                    "reason": "understanding_low_confidence",
                },
                {
                    "code": "planning_route_summary",
                    "decision": "multi_step",
                    "path": "multi_step",
                },
            ],
            "planning_risk_flags": [],
        },
        execution_result=None,
    )

    diagnostics = service.build_session_diagnostics(session, {})

    assert diagnostics["planning_signal_count"] == 2
    assert diagnostics["planning_suppressed_signal_count"] == 1
    assert diagnostics["planning_suppressed_paths"] == ["window_ranking"]
    assert diagnostics["approval_review_required"] is True
    fragments = service.build_approval_review_fragments(diagnostics)
    assert any("window_ranking" in fragment for fragment in fragments)


def test_build_session_diagnostics_treats_medium_guard_as_review_not_hard_block() -> None:
    service = SessionDiagnosticsService()

    session = SimpleNamespace(
        repair_attempts=[],
        sql_draft=None,
        query_plan={
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "multi_table_scan_without_focus",
                        "severity": "medium",
                        "message": "多表查询已有可解释关联路径，进入人工关注而非硬阻断。",
                    }
                ],
                "validation_errors": [],
            }
        },
        grounded_context={"planning_risk_flags": []},
        execution_result=None,
    )

    diagnostics = service.build_session_diagnostics(session, {})

    assert diagnostics["approval_guard_blocker_count"] == 0
    assert diagnostics["approval_guard_hard_blocked"] is False
    assert diagnostics["approval_attention_level"] == "medium"


def test_build_approval_diagnostics_tracks_compiled_operator_chains() -> None:
    service = SessionDiagnosticsService()

    diagnostics = service.build_approval_diagnostics_from_steps(
        [
            {
                "step_id": "main",
                "risk_level": "medium",
                "estimated_scan_level": "medium",
                "target_tables": ["sales_orders"],
                "derived_spec": {
                    "compiled_wrapper_chain": [
                        {"node_type": "subquery", "wrapper_name": "main_inner"},
                        {"node_type": "cte", "wrapper_name": "main_outer"},
                    ],
                    "compiled_post_node_chain": [
                        {"node_type": "having"},
                        {"node_type": "window"},
                    ],
                    "compiled_dependency_contract": [
                        {"source_step_id": "main", "role": "current", "binding_dimension": "门店"},
                        {"source_step_id": "comparison", "role": "baseline", "binding_dimension": "门店"},
                    ],
                    "compiled_cross_step_input_nodes": [
                        {"node_id": "aggregate_main", "node_type": "group_by", "source_step_id": "main"},
                        {"node_id": "comparison_limit", "node_type": "limit", "source_step_id": "comparison"},
                    ],
                    "compiled_source_step_graph_signature": (
                        "main[current:门店]=>terminal=aggregate -> "
                        "comparison[baseline:门店]=>terminal=compare | deps=main[baseline]"
                    ),
                },
            }
        ]
    )

    assert diagnostics["approval_compiled_wrapper_chain_step_count"] == 1
    assert diagnostics["approval_compiled_post_chain_step_count"] == 1
    assert diagnostics["approval_compiled_operator_chain_step_count"] == 1
    assert diagnostics["approval_compiled_dependency_chain_step_count"] == 1
    assert diagnostics["approval_compiled_cross_step_input_step_count"] == 1
    assert diagnostics["approval_compiled_source_step_graph_step_count"] == 1
    assert diagnostics["approval_compiled_wrapper_chain_counts"] == {"subquery -> cte": 1}
    assert diagnostics["approval_compiled_post_chain_counts"] == {"having -> window": 1}
    assert diagnostics["approval_compiled_dependency_chain_counts"] == {
        "main[current]:门店 -> comparison[baseline]:门店": 1
    }
    assert diagnostics["approval_compiled_cross_step_input_counts"] == {
        "aggregate_main[group_by@main] -> comparison_limit[limit@comparison]": 1
    }
    assert diagnostics["approval_compiled_source_step_graph_counts"] == {
        "main[current:门店]=>terminal=aggregate -> comparison[baseline:门店]=>terminal=compare | deps=main[baseline]": 1
    }
    assert diagnostics["top_compiled_wrapper_chain"] == "subquery -> cte"
    assert diagnostics["top_compiled_post_chain"] == "having -> window"
    assert diagnostics["top_compiled_dependency_chain"] == "main[current]:门店 -> comparison[baseline]:门店"
    assert diagnostics["top_compiled_cross_step_input"] == "aggregate_main[group_by@main] -> comparison_limit[limit@comparison]"
    assert diagnostics["top_compiled_source_step_graph"] == (
        "main[current:门店]=>terminal=aggregate -> comparison[baseline:门店]=>terminal=compare | deps=main[baseline]"
    )
    fragments = service.build_approval_review_fragments(diagnostics)
    assert any("operator chain" in fragment for fragment in fragments)
    assert any("subquery -> cte" in fragment for fragment in fragments)
    assert any("having -> window" in fragment for fragment in fragments)
    assert any("main[current]:门店 -> comparison[baseline]:门店" in fragment for fragment in fragments)
    assert any("aggregate_main[group_by@main] -> comparison_limit[limit@comparison]" in fragment for fragment in fragments)
    assert any("上游 step graph 合同" in fragment for fragment in fragments)


def test_build_session_diagnostics_flags_runtime_dependency_contract_drift() -> None:
    service = SessionDiagnosticsService()

    session = SimpleNamespace(
        repair_attempts=[],
        sql_draft=None,
        query_plan={"logical_plan": {"guard_flags": [], "validation_errors": []}},
        grounded_context={"planning_risk_flags": []},
        execution_result=ExecutionResult(
            status="failed",
            datasets=[],
            warnings=[],
            error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
            message="运行时依赖合同漂移：步骤 aggregate_1 的跨步骤依赖链与执行规格不一致",
            failed_step_id="aggregate_1",
        ),
    )

    diagnostics = service.build_session_diagnostics(session, {})

    assert diagnostics["failure_error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
    assert diagnostics["runtime_dependency_contract_drift"] is True
    assert diagnostics["runtime_dependency_contract_drift_failed_step_id"] == "aggregate_1"


def test_summarize_repair_attempts_tracks_understanding_guardrail_category() -> None:
    service = SessionDiagnosticsService()

    summary = service.summarize_repair_attempts(
        [
            {
                "attempt_no": 1,
                "strategy": "基于当前结构化请求重新生成一版更保守的 SQL",
                "status": "succeeded",
                "trigger": "preflight",
                "repair_layer": "compiler_fix",
                "draft_generation_sources": ["logical_plan_compiler"],
                "understanding_guardrail_diagnostics": {
                    "codes": ["understanding_low_confidence_window_ranking_suppressed"],
                    "step_ids": ["main"],
                    "suppressed_paths": ["window_ranking"],
                    "guardrail_count": 1,
                },
            }
        ]
    )

    assert summary["repair_category_counts"]["understanding_guardrail"] == 1
    assert summary["top_repair_category"] in {"understanding_guardrail", "conservative_regeneration"}
