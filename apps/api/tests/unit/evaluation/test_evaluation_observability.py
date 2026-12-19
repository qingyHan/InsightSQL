"""评测观测性汇总测试。

覆盖 grounding evidence、repair taxonomy 和 grounding repair case 统计合并。"""

from evaluation.metrics import observability as observability_metrics
from evaluation.metrics.observability import (
    summarize_grounding_evidence_context,
    summarize_grounding_repair_cases,
    summarize_repair_taxonomy_attempts,
    summarize_trusted_query_observability_contract,
)


def test_summarize_grounding_evidence_context_extracts_counts() -> None:
    summary = summarize_grounding_evidence_context(
        {
            "grounding_evidence": {
                "summary": {
                    "total_count": 4,
                    "scope_counts": {"metric": 2, "dimension": 1},
                    "status_counts": {"matched": 3, "trimmed": 1},
                    "sensitive_field_count": 1,
                    "role_scope_applied_filter_count": 2,
                    "join_path_count": 1,
                    "trimmed": True,
                }
            }
        }
    )

    assert summary["observed"] is True
    assert summary["evidence_count"] == 4
    assert summary["scope_counts"] == {"metric": 2, "dimension": 1}
    assert summary["sensitive_field_count"] == 1
    assert summary["role_scope_applied_filter_count"] == 2
    assert summary["trimmed"] is True


def test_summarize_repair_taxonomy_attempts_extracts_categories() -> None:
    summary = summarize_repair_taxonomy_attempts(
        [
            {
                "repair_taxonomy": {
                    "failure": {"family": "dependency_contract_drift"},
                    "repair": {
                        "layer": "sql_generation",
                        "categories": ["runtime_binding", "operator_chain"],
                    },
                    "outcome": {"retryable": True, "needs_user_input": False},
                }
            }
        ]
    )

    assert summary["observed"] is True
    assert summary["attempt_count"] == 1
    assert summary["failure_family_counts"] == {"dependency_contract_drift": 1}
    assert summary["category_counts"] == {"operator_chain": 1, "runtime_binding": 1}
    assert summary["layer_counts"] == {"sql_generation": 1}
    assert summary["retryable_count"] == 1


def test_summarize_grounding_repair_cases_merges_suite_counts() -> None:
    summary = summarize_grounding_repair_cases(
        [
            {
                "semantic_context_observed": True,
                "semantic_matched_metric_count": 2,
                "semantic_metric_definition_complete_count": 1,
                "semantic_metric_permission_context_count": 1,
                "semantic_metric_constrained_count": 1,
                "semantic_revision_observed": True,
                "semantic_governance_signal_count": 1,
                "semantic_governance_signal_type_counts": {"schema_warning": 1},
                "semantic_metric_definition_missing_field_counts": {
                    "default_time_column": 1
                },
                "grounding_evidence_observed": True,
                "grounding_evidence_count": 3,
                "grounding_evidence_scope_counts": {"metric": 2},
                "grounding_evidence_status_counts": {"matched": 3},
                "grounding_sensitive_field_count": 1,
                "grounding_role_scope_applied_filter_count": 2,
                "grounding_evidence_trimmed": True,
                "repair_taxonomy_observed": True,
                "repair_taxonomy_attempt_count": 1,
                "repair_taxonomy_failure_family_counts": {"runtime": 1},
                "repair_taxonomy_category_counts": {"operator_chain": 1},
                "repair_taxonomy_layer_counts": {"sql_generation": 1},
                "repair_taxonomy_retryable_count": 1,
            },
            {
                "semantic_context_observed": False,
                "semantic_matched_metric_count": 0,
                "semantic_metric_definition_complete_count": 0,
                "grounding_evidence_observed": False,
                "grounding_evidence_count": 1,
                "repair_taxonomy_observed": False,
                "repair_taxonomy_attempt_count": 0,
            },
        ]
    )

    assert summary["semantic_context_observed_case_count"] == 1
    assert summary["semantic_context_observed_case_rate"] == 0.5
    assert summary["semantic_metric_definition_complete_count"] == 1
    assert summary["semantic_metric_definition_coverage"] == 0.5
    assert summary["semantic_metric_definition_missing_field_counts"] == {
        "default_time_column": 1
    }
    assert summary["semantic_metric_permission_context_count"] == 1
    assert summary["semantic_metric_permission_context_coverage"] == 0.5
    assert summary["semantic_metric_constrained_count"] == 1
    assert summary["semantic_revision_observed_case_count"] == 1
    assert summary["semantic_revision_observed_case_rate"] == 0.5
    assert summary["semantic_governance_signal_count"] == 1
    assert summary["semantic_governance_signal_type_counts"] == {"schema_warning": 1}
    assert summary["grounding_evidence_observed_case_count"] == 1
    assert summary["avg_grounding_evidence_count"] == 2.0
    assert summary["grounding_evidence_scope_counts"] == {"metric": 2}
    assert summary["grounding_sensitive_field_case_count"] == 1
    assert summary["repair_taxonomy_attempt_count"] == 1
    assert summary["repair_taxonomy_category_counts"] == {"operator_chain": 1}


def test_summarize_trusted_query_observability_contract_extracts_key_fields() -> None:
    summary = summarize_trusted_query_observability_contract(
        trace_events=[
            {
                "trace_id": "trace-1",
                "stage": "grounding",
                "status": "succeeded",
                "risk_flags": [{"code": "schema_drift"}],
            },
            {
                "trace_id": "trace-2",
                "stage": "execution",
                "status": "failed",
                "message": "SQL execution failed",
                "error_type": "SQLITE_ERROR",
                "risk_flags": [{"code": "runtime_binding_drift"}],
            },
        ],
        semantic_context={
            "semantic_version": "semantic:demo-datasource:3",
            "semantic_revision": {
                "semantic_version": "semantic:demo-datasource:3",
                "datasource_id": "demo-datasource",
                "revision_number": 3,
                "is_versioned": True,
            },
            "governance_signals": [
                {
                    "type": "schema_warning",
                    "severity": "medium",
                    "message": "orders.legacy_region missing",
                    "action": "review_semantic_model",
                }
            ],
            "matched_metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(amount)",
                    "source_table": "orders",
                    "default_time_column": "order_date",
                    "permission_constraints": {
                        "sensitive_fields": [
                            {
                                "table": "orders",
                                "field": "customer_phone",
                                "access": "deny",
                            }
                        ],
                        "role_policies": [{"role": "analyst"}],
                    },
                },
                {
                    "name": "客单价",
                    "expression": "SUM(amount) / COUNT(DISTINCT order_id)",
                    "source_table": "orders",
                },
            ],
            "matched_dimensions": [{"name": "区域"}],
            "sensitive_fields": [{"field": "customer_phone"}],
            "role_policies": [{"role": "analyst"}],
            "schema_warnings": ["orders.legacy_region missing"],
        },
        safety_decisions=[
            {
                "decision": "block",
                "policy": "sensitive_field",
                "reason": "查询命中了敏感字段 customer_phone，默认不允许访问",
                "risk_level": "high",
                "visible_to_user": True,
                "blocked_fields": [
                    {"table": "orders", "field": "customer_phone", "access": "deny"}
                ],
                "remediation": "请移除敏感字段后重试。",
            },
            {
                "decision": "block",
                "policy": "readonly_query",
                "reason": "仅允许 SELECT / CTE 查询，检测到高风险语句",
                "risk_level": "critical",
                "visible_to_user": True,
            }
        ],
        repair_attempts=[
            {
                "category": "schema_reference",
                "success": True,
                "error_source": "schema_reference",
                "hint": "column_similarity",
                "confidence": 0.8,
            },
            {
                "category": "operator_chain",
                "success": False,
            }
        ],
        sql_generation_provenance_summary={
            "observed": True,
            "observed_step_count": 2,
            "step_count": 2,
            "missing_step_count": 0,
        },
    )

    assert summary["trace_event_observed"] is True
    assert summary["trace_event_count"] == 2
    assert summary["evidence_type_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 2,
        "semantic_context": 1,
        "sql_generation_provenance": 2,
        "trace_events": 2,
    }
    assert summary["missing_evidence_distribution"] == {}
    assert summary["trace_stage_counts"] == {"execution": 1, "grounding": 1}
    assert summary["trace_failed_stage_count"] == 1
    assert summary["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert summary["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-2",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]
    assert summary["trace_risk_flag_count"] == 2
    assert summary["semantic_context_observed"] is True
    assert summary["semantic_version"] == "semantic:demo-datasource:3"
    assert summary["semantic_revision_observed"] is True
    assert summary["semantic_revision_number"] == 3
    assert summary["semantic_governance_signal_count"] == 1
    assert summary["semantic_governance_signal_type_counts"] == {"schema_warning": 1}
    assert summary["semantic_matched_metric_count"] == 2
    assert summary["semantic_metric_definition_complete_count"] == 1
    assert summary["semantic_metric_definition_coverage"] == 0.5
    assert summary["semantic_metric_definition_missing_field_counts"] == {
        "default_time_column": 1
    }
    assert summary["semantic_metric_permission_context_count"] == 1
    assert summary["semantic_metric_permission_context_coverage"] == 0.5
    assert summary["semantic_metric_constrained_count"] == 1
    assert summary["semantic_metric_definition_samples"] == [
        {
            "name": "营收",
            "expression": "SUM(amount)",
            "source_table": "orders",
            "default_time_column": "order_date",
        }
    ]
    assert summary["semantic_schema_warning_count"] == 1
    assert summary["safety_decision_block_count"] == 2
    assert summary["safety_policy_counts"] == {
        "readonly_query": 1,
        "sensitive_field": 1,
    }
    assert summary["safety_block_explanation_required_count"] == 2
    assert summary["safety_block_explanation_complete_count"] == 1
    assert summary["safety_block_explanation_coverage"] == 0.5
    assert summary["safety_block_explanation_missing_field_counts"] == {
        "blocked_evidence": 1,
        "remediation": 1,
    }
    assert summary["normalized_repair_success_count"] == 1
    assert summary["normalized_repair_category_counts"] == {
        "operator_chain": 1,
        "schema_reference": 1,
    }
    assert summary["repair_attempt_contract_required_count"] == 2
    assert summary["repair_attempt_contract_complete_count"] == 1
    assert summary["repair_attempt_contract_coverage"] == 0.5
    assert summary["repair_attempt_contract_missing_field_counts"] == {
        "confidence": 1,
        "error_source": 1,
        "hint": 1,
    }


def test_summarize_trusted_query_observability_contract_counts_blocked_trace_as_failure() -> None:
    summary = summarize_trusted_query_observability_contract(
        trace_events=[
            {
                "trace_id": "trace-planning",
                "stage": "planning",
                "status": "blocked",
                "message": "缺少时间范围",
            }
        ],
        semantic_context={},
        safety_decisions=[],
        repair_attempts=[],
        sql_generation_provenance_summary={"observed_step_count": 0},
    )

    assert summary["trace_failed_stage_count"] == 1
    assert summary["trace_failed_stage_counts"] == {"planning": 1}
    assert summary["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-planning",
            "stage": "planning",
            "status": "blocked",
            "message": "缺少时间范围",
            "failure_stage": "planning",
        }
    ]


def test_summarize_trusted_query_observability_contract_tracks_missing_sql_provenance() -> None:
    summary = summarize_trusted_query_observability_contract(
        trace_events=[],
        semantic_context={},
        safety_decisions=[],
        repair_attempts=[],
        sql_generation_provenance_summary={
            "observed": False,
            "observed_step_count": 0,
            "step_count": 1,
            "missing_step_count": 1,
        },
    )

    assert summary["evidence_type_distribution"] == {}
    assert summary["missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }


def test_summarize_trusted_query_observability_cases_merges_suite_counts() -> None:
    summary = observability_metrics.summarize_trusted_query_observability_cases(
        [
            {
                "trace_event_observed": True,
                "trace_event_count": 2,
                "trace_failed_stage_count": 1,
                "trace_failed_stage_counts": {"sql_execution": 1},
                "trace_failed_event_samples": [
                    {
                        "trace_id": "trace-2",
                        "stage": "execution",
                        "failure_stage": "sql_execution",
                        "status": "failed",
                        "message": "SQL execution failed",
                        "error_type": "SQLITE_ERROR",
                        "risk_flags": ["runtime_binding_drift"],
                    }
                ],
                "trace_risk_flag_count": 1,
                "trace_stage_counts": {"grounding": 1, "execution": 1},
                "trace_status_counts": {"succeeded": 1, "failed": 1},
                "safety_decision_observed": True,
                "safety_decision_count": 1,
                "safety_decision_block_count": 1,
                "safety_visible_block_count": 1,
                "safety_block_explanation_required_count": 2,
                "safety_block_explanation_complete_count": 1,
                "safety_block_explanation_missing_field_counts": {"remediation": 1},
                "safety_policy_counts": {"sensitive_field": 1},
                "safety_risk_level_counts": {"high": 1},
                "normalized_repair_attempt_count": 2,
                "normalized_repair_success_count": 1,
                "normalized_repair_category_counts": {"schema_reference": 2},
                "normalized_repair_error_source_counts": {"schema_reference": 2},
                "repair_attempt_contract_required_count": 2,
                "repair_attempt_contract_complete_count": 1,
                "repair_attempt_contract_missing_field_counts": {"error_source": 1},
                "evidence_type_distribution": {
                    "repair_attempts": 2,
                    "safety_decisions": 1,
                    "semantic_context": 1,
                    "sql_generation_provenance": 2,
                    "trace_events": 2,
                },
                "missing_evidence_distribution": {},
            },
            {
                "trace_event_observed": False,
                "trace_event_count": 0,
                "safety_decision_observed": False,
                "normalized_repair_attempt_count": 0,
                "repair_attempt_contract_required_count": 0,
                "repair_attempt_contract_complete_count": 0,
                "evidence_type_distribution": {},
                "missing_evidence_distribution": {
                    "safety_decisions": 1,
                    "semantic_context": 1,
                    "sql_generation_provenance": 1,
                    "trace_events": 1,
                },
            },
        ]
    )

    assert summary["trace_event_observed_case_count"] == 1
    assert summary["trace_event_observed_case_rate"] == 0.5
    assert summary["trace_event_count"] == 2
    assert summary["trace_failed_stage_count"] == 1
    assert summary["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert summary["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-2",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]
    assert summary["trace_risk_flag_count"] == 1
    assert summary["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 2,
        "trace_events": 2,
    }
    assert summary["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }
    assert summary["trace_stage_counts"] == {"execution": 1, "grounding": 1}
    assert summary["trace_status_counts"] == {"failed": 1, "succeeded": 1}
    assert summary["safety_decision_observed_case_count"] == 1
    assert summary["safety_decision_observed_case_rate"] == 0.5
    assert summary["safety_decision_block_count"] == 1
    assert summary["safety_visible_block_count"] == 1
    assert summary["safety_block_explanation_required_count"] == 2
    assert summary["safety_block_explanation_complete_count"] == 1
    assert summary["safety_block_explanation_coverage"] == 0.5
    assert summary["safety_block_explanation_missing_field_counts"] == {"remediation": 1}
    assert summary["safety_policy_counts"] == {"sensitive_field": 1}
    assert summary["safety_risk_level_counts"] == {"high": 1}
    assert summary["normalized_repair_attempt_count"] == 2
    assert summary["normalized_repair_success_count"] == 1
    assert summary["normalized_repair_category_counts"] == {"schema_reference": 2}
    assert summary["repair_attempt_contract_required_count"] == 2
    assert summary["repair_attempt_contract_complete_count"] == 1
    assert summary["repair_attempt_contract_coverage"] == 0.5
    assert summary["repair_attempt_contract_missing_field_counts"] == {"error_source": 1}
