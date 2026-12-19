"""可信观测反馈导出 helper 测试。

覆盖单条反馈内 summary/raw trace/UI context 的证据合并口径。"""

from __future__ import annotations

from evaluation.feedback import trusted_observability_export
from evaluation.feedback.trusted_observability_export import (
    trusted_observability_evidence_type_distribution,
    trusted_observability_missing_evidence_distribution,
    trusted_observability_review_actions,
    trusted_observability_semantic_evidence_count_distribution,
)


def test_trusted_observability_evidence_types_read_raw_trace_without_double_counting() -> None:
    row = {
        "ui_context": {
            "trusted_observability_evidence_type_distribution": {
                "repair_attempts": 1,
                "semantic_context": 1,
            },
        },
        "trace": {
            "trace_events": [
                {"stage": "analysis", "status": "completed"},
                {"stage": "execution", "status": "completed"},
            ],
            "semantic_context": {"matched_metrics": [{"name": "营收"}]},
            "safety_decisions": [{"decision": "allow"}],
            "repair_attempts": [{"success": True}],
            "trusted_observability_summary": {
                "evidence_type_distribution": {
                    "semantic_context": 1,
                    "trace_events": 2,
                },
            },
        },
    }

    assert trusted_observability_evidence_type_distribution(row) == {
        "repair_attempts": 1,
        "safety_decisions": 1,
        "semantic_context": 1,
        "trace_events": 2,
    }


def test_trusted_observability_evidence_types_read_raw_sql_generation_provenance() -> None:
    row = {
        "trace": {
            "sql_draft": {
                "approval_required": True,
                "steps": [
                    {
                        "step_id": "main",
                        "sql": "SELECT store_name, SUM(amount) AS revenue FROM sales_orders GROUP BY store_name",
                        "derived_spec": {
                            "generation_provenance": {
                                "source": "logical_plan_compiler",
                                "owner": "multi_source_sql_compiler",
                                "compiler_mode": "multi_source_metric_cte",
                                "dialect": "sqlite",
                            }
                        },
                    },
                    {
                        "step_id": "detail",
                        "sql": "SELECT * FROM sales_orders",
                        "derived_spec": {},
                    },
                ],
            }
        },
    }

    assert trusted_observability_evidence_type_distribution(row) == {
        "sql_generation_provenance": 1,
    }


def test_trusted_observability_semantic_counts_read_context_without_double_counting() -> None:
    row = {
        "ui_context": {
            "trusted_observability_semantic_evidence_counts": {
                "semantic_matched_dimension_count": 1,
                "semantic_matched_metric_count": 2,
                "semantic_time_rule_count": 1,
            },
        },
        "trace": {
            "semantic_context": {
                "matched_metrics": [{"name": "营收"}, {"name": "毛利"}],
                "matched_dimensions": [{"name": "门店"}],
                "matched_terms": [{"name": "动销"}],
            },
            "trusted_observability_summary": {
                "semantic_matched_dimension_count": 1,
                "semantic_matched_metric_count": 2,
            },
        },
    }

    assert trusted_observability_semantic_evidence_count_distribution(row) == {
        "semantic_matched_dimension_count": 1,
        "semantic_matched_metric_count": 2,
        "semantic_matched_term_count": 1,
        "semantic_time_rule_count": 1,
    }


def test_trusted_observability_evidence_types_infer_semantic_context_from_summary_counts() -> None:
    row = {
        "trace": {
            "trusted_observability_summary": {
                "semantic_version": "semantic:demo-ds:42",
                "semantic_matched_metric_count": 2,
                "semantic_matched_dimension_count": 1,
                "semantic_time_rule_count": 1,
            },
        },
    }

    assert trusted_observability_evidence_type_distribution(row) == {
        "semantic_context": 1,
    }
    assert trusted_observability_missing_evidence_distribution(row) == {
        "repair_attempts": 1,
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }


def test_trusted_observability_missing_evidence_reads_summary_and_ui_context() -> None:
    row = {
        "ui_context": {
            "trusted_observability_missing_evidence_distribution": {
                "safety_decisions": 1,
                "sql_generation_provenance": 1,
            },
        },
        "trace": {
            "trace_events": [{"stage": "understanding", "status": "succeeded"}],
            "semantic_context": {"matched_metrics": [{"name": "营收"}]},
            "safety_decisions": [],
            "repair_attempts": [],
            "trusted_observability_summary": {
                "evidence_type_distribution": {
                    "trace_events": 1,
                    "semantic_context": 1,
                },
                "missing_evidence_distribution": {
                    "sql_generation_provenance": 1,
                },
            },
        },
    }

    assert trusted_observability_missing_evidence_distribution(row) == {
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }


def test_trusted_observability_review_actions_use_shared_governance_labels() -> None:
    row = {
        "trace": {
            "trusted_observability_summary": {
                "missing_evidence_distribution": {
                    "trace_events": 1,
                    "safety_decisions": 2,
                },
            },
        },
    }

    actions = trusted_observability_review_actions(row)

    assert actions[:2] == [
        {
            "key": "fill_trace_events",
            "evidence_type": "trace_events",
            "label": "补齐 Trace 事件",
            "reason": "样本缺少阶段轨迹，无法判断失败或阻断发生在哪个问数阶段。",
            "count": 1,
        },
        {
            "key": "fill_safety_decisions",
            "evidence_type": "safety_decisions",
            "label": "补齐安全决策",
            "reason": "样本缺少安全网关决策，无法说明只读、权限或敏感字段判断。",
            "count": 2,
        },
    ]
    assert "补齐执行轨迹" not in {str(action.get("label")) for action in actions}


def test_trusted_observability_trace_failure_samples_merge_trace_summary_and_ui_context() -> None:
    row = {
        "ui_context": {
            "trusted_observability_trace_failure_samples": [
                "trace-execution / SQL 执行 / failed / SQL 执行失败 / SQLITE_ERROR / runtime_binding_drift",
                "trace-ui-only / insight / blocked / UI 已记录洞察证据不足",
            ],
        },
        "trace": {
            "trace_events": [
                {
                    "trace_id": "trace-execution",
                    "stage": "execution",
                    "status": "failed",
                    "message": "SQL 执行失败",
                    "error": {"error_type": "SQLITE_ERROR"},
                    "risk_flags": [{"code": "runtime_binding_drift"}],
                },
                {
                    "trace_id": "trace-planning",
                    "stage": "planning",
                    "status": "blocked",
                    "user_summary": "缺少时间范围",
                    "technical_detail": {"error_type": "CLARIFICATION_REQUIRED"},
                },
                {
                    "trace_id": "trace-grounding",
                    "stage": "grounding",
                    "status": "succeeded",
                },
            ],
            "trusted_observability_summary": {
                "trace_failed_event_samples": [
                    {
                        "trace_id": "trace-insight",
                        "stage": "insight",
                        "status": "blocked",
                        "message": "洞察证据不足",
                        "error_type": "INSIGHT_EVIDENCE_MISSING",
                        "risk_flags": ["insight_evidence_ref_drift"],
                    }
                ]
            },
        },
    }

    extractor = getattr(
        trusted_observability_export,
        "trusted_observability_trace_failure_samples",
        None,
    )
    assert callable(extractor)
    assert extractor(row) == [
        "trace-execution / SQL 执行 / failed / SQL 执行失败 / SQLITE_ERROR / runtime_binding_drift",
        "trace-planning / 查询规划 / blocked / 缺少时间范围 / CLARIFICATION_REQUIRED",
        "trace-insight / 洞察生成 / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING / insight_evidence_ref_drift",
        "trace-ui-only / 洞察生成 / blocked / UI 已记录洞察证据不足",
    ]
