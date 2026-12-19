from __future__ import annotations

from typing import Any

from app.application.query.session_diagnostics import SessionDiagnosticsService
from app.query_runtime.failure_attribution import (
    is_failed_trace_status,
    normalize_failure_stage,
)

_SESSION_DIAGNOSTICS = SessionDiagnosticsService()
_TRACE_FAILED_EVENT_SAMPLE_LIMIT = 5
_TRACE_FAILED_EVENT_SUITE_SAMPLE_LIMIT = 10


def summarize_grounding_evidence_context(grounded_context: dict[str, Any]) -> dict[str, Any]:
    evidence_payload = (
        grounded_context.get("grounding_evidence", {})
        if isinstance(grounded_context, dict)
        else {}
    )
    summary = evidence_payload.get("summary", {}) if isinstance(evidence_payload, dict) else {}
    if not isinstance(summary, dict):
        summary = {}
    return {
        "observed": bool(evidence_payload),
        "evidence_count": _safe_int(summary.get("total_count")),
        "scope_counts": _int_counter_dict(summary.get("scope_counts")),
        "status_counts": _int_counter_dict(summary.get("status_counts")),
        "sensitive_field_count": _safe_int(summary.get("sensitive_field_count")),
        "role_scope_applied_filter_count": _safe_int(
            summary.get("role_scope_applied_filter_count")
        ),
        "role_scope_skipped_filter_count": _safe_int(
            summary.get("role_scope_skipped_filter_count")
        ),
        "join_path_count": _safe_int(summary.get("join_path_count")),
        "trimmed": bool(summary.get("trimmed", False)),
        "required_tables_preserved": bool(summary.get("required_tables_preserved", True)),
    }


def summarize_repair_taxonomy_attempts(repair_attempts: list[dict[str, Any]]) -> dict[str, Any]:
    family_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    layer_counts: dict[str, int] = {}
    observed_count = 0
    retryable_count = 0
    needs_user_input_count = 0
    for attempt in repair_attempts:
        if not isinstance(attempt, dict):
            continue
        taxonomy = attempt.get("repair_taxonomy")
        if not isinstance(taxonomy, dict):
            continue
        observed_count += 1
        failure = taxonomy.get("failure", {})
        repair = taxonomy.get("repair", {})
        outcome = taxonomy.get("outcome", {})
        if isinstance(failure, dict):
            _increment_counter(family_counts, failure.get("family"))
        if isinstance(repair, dict):
            _increment_counter(layer_counts, repair.get("layer"))
            for category in repair.get("categories", []) or []:
                _increment_counter(category_counts, category)
        if isinstance(outcome, dict):
            retryable_count += 1 if outcome.get("retryable") else 0
            needs_user_input_count += 1 if outcome.get("needs_user_input") else 0
    return {
        "observed": observed_count > 0,
        "attempt_count": observed_count,
        "failure_family_counts": family_counts,
        "category_counts": category_counts,
        "layer_counts": layer_counts,
        "retryable_count": retryable_count,
        "needs_user_input_count": needs_user_input_count,
    }


def summarize_trusted_query_observability_contract(
    *,
    trace_events: list[dict[str, Any]],
    semantic_context: dict[str, Any],
    safety_decisions: list[dict[str, Any]],
    repair_attempts: list[dict[str, Any]],
    sql_generation_provenance_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize the stage 1.5 trusted-query observability contract for eval reports."""

    matched_metrics = _list_payload(semantic_context.get("matched_metrics"))
    metric_definition_summary = summarize_semantic_metric_definitions(matched_metrics)
    metric_permission_summary = summarize_semantic_metric_permissions(matched_metrics)
    semantic_revision_payload = semantic_context.get("semantic_revision")
    semantic_revision = (
        semantic_revision_payload if isinstance(semantic_revision_payload, dict) else {}
    )
    governance_signals = _list_payload(semantic_context.get("governance_signals"))
    governance_signal_type_counts: dict[str, int] = {}
    for signal in governance_signals:
        if isinstance(signal, dict):
            _increment_counter(governance_signal_type_counts, signal.get("type"))

    trace_stage_counts: dict[str, int] = {}
    trace_status_counts: dict[str, int] = {}
    trace_failed_stage_counts: dict[str, int] = {}
    trace_failed_event_samples: list[dict[str, Any]] = []
    trace_failed_stage_count = 0
    trace_risk_flag_count = 0
    for event in trace_events:
        if not isinstance(event, dict):
            continue
        stage = event.get("stage")
        status = event.get("status")
        _increment_counter(trace_stage_counts, stage)
        _increment_counter(trace_status_counts, status)
        if is_failed_trace_status(status):
            trace_failed_stage_count += 1
            _increment_counter(trace_failed_stage_counts, normalize_failure_stage(stage))
            if len(trace_failed_event_samples) < _TRACE_FAILED_EVENT_SAMPLE_LIMIT:
                trace_failed_event_samples.append(_build_trace_failed_event_sample(event))
        risk_flags = event.get("risk_flags")
        trace_risk_flag_count += len(risk_flags) if isinstance(risk_flags, list) else 0

    safety_policy_counts: dict[str, int] = {}
    safety_risk_level_counts: dict[str, int] = {}
    safety_explanation_missing_field_counts: dict[str, int] = {}
    safety_block_count = 0
    safety_visible_block_count = 0
    safety_explanation_complete_count = 0
    for decision in safety_decisions:
        if not isinstance(decision, dict):
            continue
        is_block = decision.get("decision") == "block"
        safety_block_count += 1 if is_block else 0
        safety_visible_block_count += 1 if is_block and decision.get("visible_to_user") else 0
        if is_block:
            missing_fields = _missing_safety_block_explanation_fields(decision)
            if missing_fields:
                for field in missing_fields:
                    _increment_counter(safety_explanation_missing_field_counts, field)
            else:
                safety_explanation_complete_count += 1
        _increment_counter(safety_policy_counts, decision.get("policy"))
        _increment_counter(safety_risk_level_counts, decision.get("risk_level"))

    repair_category_counts: dict[str, int] = {}
    repair_error_source_counts: dict[str, int] = {}
    repair_contract_missing_field_counts: dict[str, int] = {}
    repair_success_count = 0
    repair_contract_complete_count = 0
    for attempt in repair_attempts:
        if not isinstance(attempt, dict):
            continue
        repair_success_count += 1 if attempt.get("success") is True else 0
        _increment_counter(repair_category_counts, attempt.get("category"))
        _increment_counter(repair_error_source_counts, attempt.get("error_source"))
        missing_fields = _missing_repair_attempt_contract_fields(attempt)
        if missing_fields:
            for field in missing_fields:
                _increment_counter(repair_contract_missing_field_counts, field)
        else:
            repair_contract_complete_count += 1

    evidence_type_distribution: dict[str, int] = {}
    if trace_events:
        evidence_type_distribution["trace_events"] = len(trace_events)
    if semantic_context:
        evidence_type_distribution["semantic_context"] = 1
    if safety_decisions:
        evidence_type_distribution["safety_decisions"] = len(safety_decisions)
    if repair_attempts:
        evidence_type_distribution["repair_attempts"] = len(repair_attempts)
    if sql_generation_provenance_summary is not None:
        sql_provenance_observed_step_count = _safe_int(
            sql_generation_provenance_summary.get("observed_step_count")
        )
        if sql_provenance_observed_step_count > 0:
            evidence_type_distribution["sql_generation_provenance"] = (
                sql_provenance_observed_step_count
            )

    missing_evidence_distribution: dict[str, int] = {}
    if not trace_events:
        missing_evidence_distribution["trace_events"] = 1
    if not semantic_context:
        missing_evidence_distribution["semantic_context"] = 1
    if not safety_decisions:
        missing_evidence_distribution["safety_decisions"] = 1
    if (
        sql_generation_provenance_summary is not None
        and evidence_type_distribution.get("sql_generation_provenance", 0) <= 0
    ):
        missing_evidence_distribution["sql_generation_provenance"] = 1

    return {
        "trace_event_observed": bool(trace_events),
        "trace_event_count": len(trace_events),
        "evidence_type_distribution": dict(sorted(evidence_type_distribution.items())),
        "missing_evidence_distribution": dict(
            sorted(missing_evidence_distribution.items())
        ),
        "trace_stage_counts": dict(sorted(trace_stage_counts.items())),
        "trace_status_counts": dict(sorted(trace_status_counts.items())),
        "trace_failed_stage_count": trace_failed_stage_count,
        "trace_failed_stage_counts": dict(sorted(trace_failed_stage_counts.items())),
        "trace_failed_event_samples": trace_failed_event_samples,
        "trace_risk_flag_count": trace_risk_flag_count,
        "semantic_context_observed": bool(semantic_context),
        "semantic_version": str(semantic_context.get("semantic_version") or "unversioned")
        if semantic_context
        else "unversioned",
        "semantic_revision_observed": bool(semantic_revision.get("is_versioned")),
        "semantic_revision_number": _safe_int(semantic_revision.get("revision_number"))
        if semantic_revision.get("revision_number") is not None
        else None,
        "semantic_governance_signal_count": len(governance_signals),
        "semantic_governance_signal_type_counts": dict(
            sorted(governance_signal_type_counts.items())
        ),
        "semantic_matched_metric_count": len(matched_metrics),
        "semantic_metric_definition_complete_count": metric_definition_summary[
            "complete_count"
        ],
        "semantic_metric_definition_coverage": metric_definition_summary["coverage"],
        "semantic_metric_definition_missing_field_counts": metric_definition_summary[
            "missing_field_counts"
        ],
        "semantic_metric_definition_samples": metric_definition_summary["samples"],
        "semantic_metric_permission_context_count": metric_permission_summary[
            "context_count"
        ],
        "semantic_metric_permission_context_coverage": metric_permission_summary[
            "coverage"
        ],
        "semantic_metric_constrained_count": metric_permission_summary["constrained_count"],
        "semantic_matched_dimension_count": len(
            _list_payload(semantic_context.get("matched_dimensions"))
        ),
        "semantic_sensitive_field_count": len(
            _list_payload(semantic_context.get("sensitive_fields"))
        ),
        "semantic_role_policy_count": len(_list_payload(semantic_context.get("role_policies"))),
        "semantic_schema_warning_count": len(
            _list_payload(semantic_context.get("schema_warnings"))
        ),
        "safety_decision_observed": bool(safety_decisions),
        "safety_decision_count": len(safety_decisions),
        "safety_decision_block_count": safety_block_count,
        "safety_visible_block_count": safety_visible_block_count,
        "safety_block_explanation_required_count": safety_block_count,
        "safety_block_explanation_complete_count": safety_explanation_complete_count,
        "safety_block_explanation_coverage": (
            round(safety_explanation_complete_count / safety_block_count, 4)
            if safety_block_count
            else 1.0
        ),
        "safety_block_explanation_missing_field_counts": dict(
            sorted(safety_explanation_missing_field_counts.items())
        ),
        "safety_policy_counts": dict(sorted(safety_policy_counts.items())),
        "safety_risk_level_counts": dict(sorted(safety_risk_level_counts.items())),
        "normalized_repair_attempt_count": len(repair_attempts),
        "normalized_repair_success_count": repair_success_count,
        "normalized_repair_category_counts": dict(sorted(repair_category_counts.items())),
        "normalized_repair_error_source_counts": dict(
            sorted(repair_error_source_counts.items())
        ),
        "repair_attempt_contract_required_count": len(repair_attempts),
        "repair_attempt_contract_complete_count": repair_contract_complete_count,
        "repair_attempt_contract_coverage": (
            round(repair_contract_complete_count / len(repair_attempts), 4)
            if repair_attempts
            else 1.0
        ),
        "repair_attempt_contract_missing_field_counts": dict(
            sorted(repair_contract_missing_field_counts.items())
        ),
    }


def summarize_trusted_query_observability_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    total = max(1, len(cases))
    trace_event_observed = _count(cases, "trace_event_observed")
    safety_decision_observed = _count(cases, "safety_decision_observed")
    safety_explanation_required_count = sum_case_int(
        cases, "safety_block_explanation_required_count"
    )
    safety_explanation_complete_count = sum_case_int(
        cases, "safety_block_explanation_complete_count"
    )
    repair_contract_required_count = sum_case_int(
        cases, "repair_attempt_contract_required_count"
    )
    repair_contract_complete_count = sum_case_int(
        cases, "repair_attempt_contract_complete_count"
    )
    return {
        "trace_event_observed_case_count": trace_event_observed,
        "trace_event_observed_case_rate": round(trace_event_observed / total, 4),
        "trace_event_count": sum_case_int(cases, "trace_event_count"),
        "trace_failed_stage_count": sum_case_int(cases, "trace_failed_stage_count"),
        "trace_failed_stage_counts": merge_failure_stage_counter_case_key(
            cases, "trace_failed_stage_counts"
        ),
        "trace_failed_event_samples": merge_trace_failed_event_sample_case_key(
            cases,
            "trace_failed_event_samples",
            limit=_TRACE_FAILED_EVENT_SUITE_SAMPLE_LIMIT,
        ),
        "trace_risk_flag_count": sum_case_int(cases, "trace_risk_flag_count"),
        "trusted_observability_evidence_type_distribution": merge_counter_case_key(
            cases, "evidence_type_distribution"
        ),
        "trusted_observability_missing_evidence_distribution": merge_counter_case_key(
            cases, "missing_evidence_distribution"
        ),
        "trace_stage_counts": merge_counter_case_key(cases, "trace_stage_counts"),
        "trace_status_counts": merge_counter_case_key(cases, "trace_status_counts"),
        "safety_decision_observed_case_count": safety_decision_observed,
        "safety_decision_observed_case_rate": round(safety_decision_observed / total, 4),
        "safety_decision_count": sum_case_int(cases, "safety_decision_count"),
        "safety_decision_block_count": sum_case_int(cases, "safety_decision_block_count"),
        "safety_visible_block_count": sum_case_int(cases, "safety_visible_block_count"),
        "safety_block_explanation_required_count": safety_explanation_required_count,
        "safety_block_explanation_complete_count": safety_explanation_complete_count,
        "safety_block_explanation_coverage": (
            round(safety_explanation_complete_count / safety_explanation_required_count, 4)
            if safety_explanation_required_count
            else 1.0
        ),
        "safety_block_explanation_missing_field_counts": merge_counter_case_key(
            cases, "safety_block_explanation_missing_field_counts"
        ),
        "safety_policy_counts": merge_counter_case_key(cases, "safety_policy_counts"),
        "safety_risk_level_counts": merge_counter_case_key(
            cases, "safety_risk_level_counts"
        ),
        "normalized_repair_attempt_count": sum_case_int(
            cases, "normalized_repair_attempt_count"
        ),
        "normalized_repair_success_count": sum_case_int(
            cases, "normalized_repair_success_count"
        ),
        "normalized_repair_category_counts": merge_counter_case_key(
            cases, "normalized_repair_category_counts"
        ),
        "normalized_repair_error_source_counts": merge_counter_case_key(
            cases, "normalized_repair_error_source_counts"
        ),
        "repair_attempt_contract_required_count": repair_contract_required_count,
        "repair_attempt_contract_complete_count": repair_contract_complete_count,
        "repair_attempt_contract_coverage": (
            round(repair_contract_complete_count / repair_contract_required_count, 4)
            if repair_contract_required_count
            else 1.0
        ),
        "repair_attempt_contract_missing_field_counts": merge_counter_case_key(
            cases, "repair_attempt_contract_missing_field_counts"
        ),
    }


def _missing_safety_block_explanation_fields(decision: dict[str, Any]) -> list[str]:
    missing_fields: list[str] = []
    for field in ("reason", "policy", "risk_level", "remediation"):
        if not str(decision.get(field) or "").strip():
            missing_fields.append(field)

    policy = str(decision.get("policy") or "").strip()
    if policy in {"sensitive_field", "field_whitelist"}:
        if not _list_payload(decision.get("blocked_fields")):
            missing_fields.append("blocked_evidence")
    elif policy == "readonly_query":
        if not str(decision.get("blocked_statement") or "").strip():
            missing_fields.append("blocked_evidence")
    elif not _has_generic_safety_block_evidence(decision):
        missing_fields.append("blocked_evidence")

    return missing_fields


def _has_generic_safety_block_evidence(decision: dict[str, Any]) -> bool:
    if _list_payload(decision.get("blocked_fields")):
        return True
    for field in ("blocked_statement", "blocked_tables", "evidence", "details"):
        value = decision.get(field)
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, (dict, list)) and value:
            return True
    return False


def _missing_repair_attempt_contract_fields(attempt: dict[str, Any]) -> list[str]:
    missing_fields: list[str] = []
    for field in ("category", "error_source", "hint"):
        if not str(attempt.get(field) or "").strip():
            missing_fields.append(field)

    if not isinstance(attempt.get("success"), bool):
        missing_fields.append("success")
    confidence = attempt.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, int | float):
        missing_fields.append("confidence")
    return missing_fields


def summarize_semantic_metric_permissions(matched_metrics: list[Any]) -> dict[str, Any]:
    """Summarize whether matched metrics expose permission and sensitive-field context."""

    context_count = 0
    constrained_count = 0
    for metric in matched_metrics:
        if not isinstance(metric, dict):
            continue
        constraints = metric.get("permission_constraints")
        if not isinstance(constraints, dict):
            continue
        sensitive_fields = _list_payload(constraints.get("sensitive_fields"))
        role_policies = _list_payload(constraints.get("role_policies"))
        context_count += 1
        if sensitive_fields or role_policies:
            constrained_count += 1

    total = len(matched_metrics)
    return {
        "context_count": context_count,
        "coverage": round(context_count / total, 4) if total else 0.0,
        "constrained_count": constrained_count,
    }


def summarize_semantic_metric_definitions(matched_metrics: list[Any]) -> dict[str, Any]:
    """Summarize whether matched semantic metrics carry enough explainable definition data."""

    required_fields = ("expression", "source_table", "default_time_column")
    missing_field_counts: dict[str, int] = {}
    samples: list[dict[str, Any]] = []
    complete_count = 0

    for metric in matched_metrics:
        if not isinstance(metric, dict):
            for field in required_fields:
                missing_field_counts[field] = missing_field_counts.get(field, 0) + 1
            continue

        missing_fields = [
            field for field in required_fields if not str(metric.get(field) or "").strip()
        ]
        for field in missing_fields:
            missing_field_counts[field] = missing_field_counts.get(field, 0) + 1
        if missing_fields:
            continue

        complete_count += 1
        if len(samples) < 5:
            samples.append(
                {
                    "name": str(metric.get("name") or "unknown"),
                    "expression": str(metric.get("expression") or ""),
                    "source_table": str(metric.get("source_table") or ""),
                    "default_time_column": str(metric.get("default_time_column") or ""),
                }
            )

    total = len(matched_metrics)
    return {
        "complete_count": complete_count,
        "coverage": round(complete_count / total, 4) if total else 0.0,
        "missing_field_counts": dict(sorted(missing_field_counts.items())),
        "samples": samples,
    }


def summarize_session_stage_timings(
    session: dict[str, Any],
    *,
    execution_elapsed_ms: Any,
) -> dict[str, Any]:
    try:
        created_at_dt = _SESSION_DIAGNOSTICS.parse_iso_timestamp(session.get("created_at"))
        updated_at_dt = _SESSION_DIAGNOSTICS.parse_iso_timestamp(session.get("updated_at"))
        if created_at_dt is None or updated_at_dt is None:
            return {}
        state_history = session.get("state_history") or []
        if not isinstance(state_history, list):
            return {}
        return _SESSION_DIAGNOSTICS.build_timing_summary_from_values(
            created_at=created_at_dt,
            updated_at=updated_at_dt,
            state_history=state_history,
            execution_elapsed_ms=int(execution_elapsed_ms or 0)
            if execution_elapsed_ms
            else None,
        )
    except Exception:
        return {}


def summarize_grounding_repair_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    total = max(1, len(cases))
    semantic_context_observed = _count(cases, "semantic_context_observed")
    semantic_revision_observed = _count(cases, "semantic_revision_observed")
    semantic_matched_metric_count = sum_case_int(cases, "semantic_matched_metric_count")
    semantic_metric_definition_complete_count = sum_case_int(
        cases, "semantic_metric_definition_complete_count"
    )
    semantic_metric_permission_context_count = sum_case_int(
        cases, "semantic_metric_permission_context_count"
    )
    grounding_evidence_observed = _count(cases, "grounding_evidence_observed")
    repair_taxonomy_observed = _count(cases, "repair_taxonomy_observed")
    return {
        "semantic_context_observed_case_count": semantic_context_observed,
        "semantic_context_observed_case_rate": round(
            semantic_context_observed / total,
            4,
        ),
        "semantic_revision_observed_case_count": semantic_revision_observed,
        "semantic_revision_observed_case_rate": round(
            semantic_revision_observed / total,
            4,
        ),
        "semantic_governance_signal_count": sum_case_int(
            cases, "semantic_governance_signal_count"
        ),
        "semantic_governance_signal_type_counts": merge_counter_case_key(
            cases, "semantic_governance_signal_type_counts"
        ),
        "semantic_metric_definition_complete_count": (
            semantic_metric_definition_complete_count
        ),
        "semantic_metric_definition_coverage": round(
            semantic_metric_definition_complete_count
            / max(1, semantic_matched_metric_count),
            4,
        ),
        "semantic_metric_definition_missing_field_counts": merge_counter_case_key(
            cases, "semantic_metric_definition_missing_field_counts"
        ),
        "semantic_metric_permission_context_count": semantic_metric_permission_context_count,
        "semantic_metric_permission_context_coverage": round(
            semantic_metric_permission_context_count / max(1, semantic_matched_metric_count),
            4,
        ),
        "semantic_metric_constrained_count": sum_case_int(
            cases, "semantic_metric_constrained_count"
        ),
        "grounding_evidence_observed_case_count": grounding_evidence_observed,
        "grounding_evidence_observed_case_rate": round(
            grounding_evidence_observed / total,
            4,
        ),
        "avg_grounding_evidence_count": _avg_case_int(cases, "grounding_evidence_count"),
        "grounding_evidence_scope_counts": merge_counter_case_key(
            cases, "grounding_evidence_scope_counts"
        ),
        "grounding_evidence_status_counts": merge_counter_case_key(
            cases, "grounding_evidence_status_counts"
        ),
        "grounding_sensitive_field_case_count": sum(
            1
            for item in cases
            if isinstance(item, dict) and _safe_int(item.get("grounding_sensitive_field_count")) > 0
        ),
        "grounding_role_scope_applied_filter_count": sum_case_int(
            cases, "grounding_role_scope_applied_filter_count"
        ),
        "grounding_evidence_trimmed_case_count": _count(cases, "grounding_evidence_trimmed"),
        "repair_taxonomy_observed_case_count": repair_taxonomy_observed,
        "repair_taxonomy_observed_case_rate": round(repair_taxonomy_observed / total, 4),
        "repair_taxonomy_attempt_count": sum_case_int(cases, "repair_taxonomy_attempt_count"),
        "repair_taxonomy_failure_family_counts": merge_counter_case_key(
            cases, "repair_taxonomy_failure_family_counts"
        ),
        "repair_taxonomy_category_counts": merge_counter_case_key(
            cases, "repair_taxonomy_category_counts"
        ),
        "repair_taxonomy_layer_counts": merge_counter_case_key(
            cases, "repair_taxonomy_layer_counts"
        ),
        "repair_taxonomy_retryable_count": sum_case_int(
            cases, "repair_taxonomy_retryable_count"
        ),
        "repair_taxonomy_needs_user_input_count": sum_case_int(
            cases, "repair_taxonomy_needs_user_input_count"
        ),
    }


def merge_counter_case_key(cases: list[dict[str, Any]], key: str) -> dict[str, int]:
    merged: dict[str, int] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        payload = item.get(key)
        if not isinstance(payload, dict):
            continue
        for raw_name, raw_count in payload.items():
            count = _safe_int(raw_count)
            if count <= 0:
                continue
            name = str(raw_name)
            merged[name] = merged.get(name, 0) + count
    return dict(sorted(merged.items()))


def merge_failure_stage_counter_case_key(
    cases: list[dict[str, Any]], key: str
) -> dict[str, int]:
    merged: dict[str, int] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        payload = item.get(key)
        if not isinstance(payload, dict):
            continue
        for raw_name, raw_count in payload.items():
            count = _safe_int(raw_count)
            if count <= 0:
                continue
            name = normalize_failure_stage(raw_name)
            merged[name] = merged.get(name, 0) + count
    return dict(sorted(merged.items()))


def merge_list_case_key(
    cases: list[dict[str, Any]], key: str, *, limit: int
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for item in cases:
        if not isinstance(item, dict):
            continue
        payload = item.get(key)
        if not isinstance(payload, list):
            continue
        for value in payload:
            if not isinstance(value, dict):
                continue
            merged.append(dict(value))
            if len(merged) >= limit:
                return merged
    return merged


def merge_trace_failed_event_sample_case_key(
    cases: list[dict[str, Any]], key: str, *, limit: int
) -> list[dict[str, Any]]:
    return [
        _normalize_trace_failed_event_sample(sample)
        for sample in merge_list_case_key(cases, key, limit=limit)
    ]


def _normalize_trace_failed_event_sample(sample: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(sample)
    normalized["failure_stage"] = normalize_failure_stage(
        normalized.get("failure_stage") or normalized.get("stage")
    )
    return normalized


def sum_case_int(cases: list[dict[str, Any]], key: str) -> int:
    return sum(_safe_int(item.get(key)) for item in cases if isinstance(item, dict))


def _avg_case_int(cases: list[dict[str, Any]], key: str) -> float:
    total = max(1, len(cases))
    return round(sum_case_int(cases, key) / total, 4)


def _count(cases: list[dict[str, Any]], key: str) -> int:
    return sum(1 for item in cases if isinstance(item, dict) and bool(item.get(key)))


def _int_counter_dict(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    counts: dict[str, int] = {}
    for key, raw_count in value.items():
        count = _safe_int(raw_count)
        if count > 0:
            counts[str(key)] = count
    return counts


def _increment_counter(counter: dict[str, int], value: Any) -> None:
    text = str(value or "").strip()
    if not text:
        return
    counter[text] = counter.get(text, 0) + 1


def _build_trace_failed_event_sample(event: dict[str, Any]) -> dict[str, Any]:
    sample: dict[str, Any] = {}
    for source_field, target_field in (
        ("trace_id", "trace_id"),
        ("stage", "stage"),
        ("status", "status"),
        ("message", "message"),
        ("error_type", "error_type"),
    ):
        text = str(event.get(source_field) or "").strip()
        if text:
            sample[target_field] = text

    sample["failure_stage"] = normalize_failure_stage(event.get("stage"))

    if "message" not in sample:
        for source_field in ("reason", "error"):
            text = str(event.get(source_field) or "").strip()
            if text:
                sample["message"] = text
                break

    risk_flags = _trace_risk_flag_codes(event.get("risk_flags"))
    if risk_flags:
        sample["risk_flags"] = risk_flags
    return sample


def _trace_risk_flag_codes(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    codes: list[str] = []
    for item in value:
        if isinstance(item, dict):
            text = str(
                item.get("code")
                or item.get("name")
                or item.get("type")
                or item.get("message")
                or ""
            ).strip()
        else:
            text = str(item or "").strip()
        if text:
            codes.append(text)
        if len(codes) >= _TRACE_FAILED_EVENT_SAMPLE_LIMIT:
            break
    return codes


def _list_payload(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
