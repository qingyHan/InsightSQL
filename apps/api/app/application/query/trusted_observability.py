from __future__ import annotations

from typing import Any

from app.query_runtime.failure_attribution import (
    is_failed_trace_status,
    normalize_failure_stage,
)

_TRACE_FAILED_EVENT_SAMPLE_LIMIT = 5


def build_trusted_observability_summary(
    *,
    trace_events: list[Any],
    semantic_context: Any,
    safety_decisions: list[Any],
    repair_attempts: list[Any],
    grounded_context: dict[str, Any] | None = None,
    sql_draft: Any = None,
) -> dict[str, Any]:
    trace_stage_counts: dict[str, int] = {}
    trace_failed_stage_counts: dict[str, int] = {}
    trace_failed_event_samples: list[dict[str, Any]] = []
    failed_stage_count = 0
    for event in trace_events:
        stage = _read_string(event, "stage", default="unknown")
        status = _read_string(event, "status").lower()
        trace_stage_counts[stage] = trace_stage_counts.get(stage, 0) + 1
        if is_failed_trace_status(status):
            failed_stage_count += 1
            failure_stage = normalize_failure_stage(stage)
            trace_failed_stage_counts[failure_stage] = (
                trace_failed_stage_counts.get(failure_stage, 0) + 1
            )
            if len(trace_failed_event_samples) < _TRACE_FAILED_EVENT_SAMPLE_LIMIT:
                trace_failed_event_samples.append(
                    _build_trace_failed_event_sample(event, failure_stage=failure_stage)
                )

    safety_block_count = sum(
        1
        for decision in safety_decisions
        if _read_string(decision, "decision") == "block"
    )
    repair_success_count = sum(
        1 for attempt in repair_attempts if _read_value(attempt, "success") is True
    )

    evidence_type_distribution: dict[str, int] = {}
    if trace_events:
        evidence_type_distribution["trace_events"] = len(trace_events)
    if _has_semantic_context(semantic_context):
        evidence_type_distribution["semantic_context"] = 1
    if safety_decisions:
        evidence_type_distribution["safety_decisions"] = len(safety_decisions)
    if repair_attempts:
        evidence_type_distribution["repair_attempts"] = len(repair_attempts)
    sql_generation_provenance_count = _sql_generation_provenance_step_count(sql_draft)
    if sql_generation_provenance_count > 0:
        evidence_type_distribution["sql_generation_provenance"] = (
            sql_generation_provenance_count
        )
    missing_evidence_distribution = _build_missing_evidence_distribution(
        trace_events=trace_events,
        semantic_context=semantic_context,
        safety_decisions=safety_decisions,
        repair_attempts=repair_attempts,
        evidence_type_distribution=evidence_type_distribution,
    )

    semantic_context_version = _read_value(semantic_context, "semantic_version")
    grounded_context_version = (
        grounded_context.get("semantic_version") if isinstance(grounded_context, dict) else None
    )
    semantic_version = str(
        semantic_context_version or grounded_context_version or "unversioned"
    )
    semantic_schema_warning_count = _read_collection_count(
        semantic_context, "schema_warnings"
    )
    if semantic_schema_warning_count == 0 and isinstance(grounded_context, dict):
        semantic_schema_warning_count = _read_collection_count(
            grounded_context, "schema_warnings"
        )
    return {
        "trace_event_count": len(trace_events),
        "trace_failed_stage_count": failed_stage_count,
        "trace_failed_stage_counts": dict(sorted(trace_failed_stage_counts.items())),
        "trace_failed_event_samples": trace_failed_event_samples,
        "trace_stage_counts": dict(sorted(trace_stage_counts.items())),
        "semantic_version": semantic_version,
        "semantic_matched_metric_count": _read_collection_count(
            semantic_context, "matched_metrics"
        ),
        "semantic_matched_dimension_count": _read_collection_count(
            semantic_context, "matched_dimensions"
        ),
        "semantic_matched_term_count": _read_collection_count(
            semantic_context, "matched_terms"
        ),
        "semantic_time_rule_count": _read_collection_count(
            semantic_context, "time_rules"
        ),
        "semantic_sensitive_field_count": _read_collection_count(
            semantic_context, "sensitive_fields"
        ),
        "semantic_role_policy_count": _read_collection_count(
            semantic_context, "role_policies"
        ),
        "semantic_schema_warning_count": semantic_schema_warning_count,
        "safety_decision_count": len(safety_decisions),
        "safety_decision_block_count": safety_block_count,
        "normalized_repair_attempt_count": len(repair_attempts),
        "normalized_repair_success_count": repair_success_count,
        "evidence_type_distribution": dict(sorted(evidence_type_distribution.items())),
        "missing_evidence_distribution": dict(
            sorted(missing_evidence_distribution.items())
        ),
    }


def _has_semantic_context(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, dict):
        return bool(value)
    return True


def _build_missing_evidence_distribution(
    *,
    trace_events: Any,
    semantic_context: Any,
    safety_decisions: Any,
    repair_attempts: Any,
    evidence_type_distribution: dict[str, int],
) -> dict[str, int]:
    distribution: dict[str, int] = {}
    if not isinstance(trace_events, list) or not trace_events:
        distribution["trace_events"] = 1
    if not _has_semantic_context(semantic_context):
        distribution["semantic_context"] = 1
    if evidence_type_distribution.get("sql_generation_provenance", 0) <= 0:
        distribution["sql_generation_provenance"] = 1
    if not isinstance(safety_decisions, list) or not safety_decisions:
        distribution["safety_decisions"] = 1
    if (
        not isinstance(repair_attempts, list)
        and evidence_type_distribution.get("repair_attempts", 0) <= 0
    ):
        distribution["repair_attempts"] = 1
    return distribution


def _read_string(value: Any, key: str, *, default: str = "") -> str:
    raw_value = _read_value(value, key)
    text = str(raw_value or default).strip()
    return text or default


def _read_value(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def _build_trace_failed_event_sample(event: Any, *, failure_stage: str) -> dict[str, Any]:
    sample: dict[str, Any] = {}
    for field in ("trace_id", "stage", "status", "message", "error_type"):
        text = _read_string(event, field)
        if text:
            sample[field] = text
    sample["failure_stage"] = failure_stage
    if "message" not in sample:
        for field in ("reason", "error"):
            text = _read_string(event, field)
            if text:
                sample["message"] = text
                break
    risk_flags = _trace_risk_flag_codes(_read_value(event, "risk_flags"))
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


def _read_collection_count(value: Any, key: str) -> int:
    collection = _read_value(value, key)
    if isinstance(collection, (str, bytes)) or collection is None:
        return 0
    try:
        return len(collection)
    except TypeError:
        return 0


def _sql_generation_provenance_step_count(sql_draft: Any) -> int:
    steps = _read_value(sql_draft, "steps")
    if not isinstance(steps, list):
        return 0
    return sum(1 for step in steps if _has_sql_generation_provenance(step))


def _has_sql_generation_provenance(step: Any) -> bool:
    derived_spec = _read_value(step, "derived_spec")
    if not isinstance(derived_spec, dict):
        return False
    provenance = derived_spec.get("generation_provenance")
    if not isinstance(provenance, dict):
        return False
    return bool(
        _read_string(provenance, "source")
        or _read_string(provenance, "owner")
        or _read_string(provenance, "compiler_mode")
        or _read_string(provenance, "dialect")
        or _read_string(provenance, "fallback_reason")
        or provenance.get("fallback") is True
    )
