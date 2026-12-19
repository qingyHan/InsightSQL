from __future__ import annotations

from typing import Any

from app.application.governance_labels import trusted_observability_review_action_labels
from app.query_runtime.failure_attribution import (
    FAILURE_STAGE_LABELS,
    FailureAttributionStage,
    normalize_failure_stage,
)
from evaluation.metrics.sql_generation_provenance import (
    summarize_sql_generation_provenance_steps,
)

TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_COUNT_KEYS = (
    "semantic_matched_metric_count",
    "semantic_matched_dimension_count",
    "semantic_matched_term_count",
    "semantic_time_rule_count",
    "semantic_sensitive_field_count",
    "semantic_role_policy_count",
    "semantic_schema_warning_count",
)

SEMANTIC_CONTEXT_EVIDENCE_COLLECTION_KEYS = {
    "semantic_matched_metric_count": "matched_metrics",
    "semantic_matched_dimension_count": "matched_dimensions",
    "semantic_matched_term_count": "matched_terms",
    "semantic_time_rule_count": "time_rules",
    "semantic_sensitive_field_count": "sensitive_fields",
    "semantic_role_policy_count": "role_policies",
    "semantic_schema_warning_count": "schema_warnings",
}

TRUSTED_OBSERVABILITY_MISSING_EVIDENCE_ORDER = (
    "trace_events",
    "semantic_context",
    "sql_generation_provenance",
    "safety_decisions",
    "repair_attempts",
)
TRUSTED_OBSERVABILITY_TRACE_FAILURE_STATUSES = {"failed", "blocked"}
TRUSTED_OBSERVABILITY_TRACE_FAILURE_SAMPLE_LIMIT = 10

TRUSTED_OBSERVABILITY_REVIEW_ACTIONS = {
    "trace_events": {
        "key": "fill_trace_events",
        "reason": "样本缺少阶段轨迹，无法判断失败或阻断发生在哪个问数阶段。",
    },
    "semantic_context": {
        "key": "fill_semantic_context",
        "reason": "样本缺少语义上下文，无法解释指标、维度、术语或时间口径来源。",
    },
    "sql_generation_provenance": {
        "key": "fill_sql_generation_provenance",
        "reason": "样本缺少 SQL 生成 owner/compiler/dialect 证据，无法定位生成链路责任。",
    },
    "safety_decisions": {
        "key": "fill_safety_decisions",
        "reason": "样本缺少安全网关决策，无法说明只读、权限或敏感字段判断。",
    },
    "repair_attempts": {
        "key": "fill_repair_attempts",
        "reason": "样本缺少修复尝试记录或零次修复声明，无法判断是否进入 repair loop。",
    },
}
TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS = (
    trusted_observability_review_action_labels()
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_string(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def _trace_risk_flag_codes(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    codes: list[str] = []
    for index, item in enumerate(value):
        code: str | None = None
        if isinstance(item, str):
            code = _read_string(item)
        elif isinstance(item, dict):
            code = (
                _read_string(item.get("code"))
                or _read_string(item.get("name"))
                or _read_string(item.get("type"))
                or _read_string(item.get("message"))
            )
        if code is None:
            code = f"risk_{index + 1}"
        codes.append(code)
    return codes[:5]


def _trace_failure_error_type(payload: dict[str, Any]) -> str | None:
    error_payload = _as_dict(payload.get("error"))
    technical_detail = _as_dict(payload.get("technical_detail"))
    return (
        _read_string(payload.get("error_type"))
        or _read_string(error_payload.get("error_type"))
        or _read_string(technical_detail.get("error_type"))
    )


def _failure_stage_label(value: Any) -> str | None:
    text = _read_string(value)
    if text is None:
        return None
    stage = normalize_failure_stage(text)
    if stage == FailureAttributionStage.UNKNOWN.value and text.lower() != "unknown":
        return text
    return FAILURE_STAGE_LABELS[FailureAttributionStage(stage)]


def _format_trace_failure_sample(
    payload: dict[str, Any],
    *,
    require_failure_status: bool,
) -> str | None:
    status = _read_string(payload.get("status"))
    if require_failure_status and status:
        if status.lower() not in TRUSTED_OBSERVABILITY_TRACE_FAILURE_STATUSES:
            return None
    if require_failure_status and not status:
        return None

    risk_flag_codes = _trace_risk_flag_codes(payload.get("risk_flags"))
    parts = [
        _read_string(payload.get("trace_id")),
        _failure_stage_label(payload.get("failure_stage") or payload.get("stage")),
        status,
        _read_string(payload.get("message")) or _read_string(payload.get("user_summary")),
        _trace_failure_error_type(payload),
        " / ".join(risk_flag_codes) if risk_flag_codes else None,
    ]
    sample = " / ".join(part for part in parts if part)
    return sample or None


def _trace_failure_sample_items(
    value: Any,
    *,
    require_failure_status: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        return []
    samples: list[str] = []
    for item in value:
        if isinstance(item, str):
            sample = _normalize_trace_failure_sample_text(_read_string(item))
        elif isinstance(item, dict):
            sample = _format_trace_failure_sample(
                item,
                require_failure_status=require_failure_status,
            )
        else:
            sample = None
        if sample:
            samples.append(sample)
    return samples


def _normalize_trace_failure_sample_text(sample: str | None) -> str | None:
    if sample is None:
        return None
    parts = [part.strip() for part in sample.split(" / ")]
    if len(parts) < 2:
        return sample
    stage_label = _failure_stage_label(parts[1])
    if stage_label is None:
        return sample
    return " / ".join([parts[0], stage_label, *parts[2:]])


def _trace_failure_sample_dedupe_key(value: str) -> tuple[str, ...]:
    parts = [part.strip() for part in value.split(" / ")]
    if len(parts) >= 4:
        return (parts[0], parts[2], *parts[3:])
    return (value,)


def _extend_unique_trace_failure_samples(
    target: list[str], values: list[str], *, limit: int
) -> None:
    existing_keys = {_trace_failure_sample_dedupe_key(value) for value in target}
    for value in values:
        key = _trace_failure_sample_dedupe_key(value)
        if key in existing_keys:
            continue
        target.append(value)
        existing_keys.add(key)
        if len(target) >= limit:
            return


def _read_positive_int_distribution(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        try:
            count = int(raw_count or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return dict(sorted(distribution.items()))


def _merge_max_int_distributions(*distributions: dict[str, int]) -> dict[str, int]:
    merged: dict[str, int] = {}
    for distribution in distributions:
        for key, count in distribution.items():
            if count <= 0:
                continue
            merged[key] = max(merged.get(key, 0), count)
    return dict(sorted(merged.items()))


def merge_int_distributions(*distributions: dict[str, int]) -> dict[str, int]:
    merged: dict[str, int] = {}
    for distribution in distributions:
        for key, count in distribution.items():
            if count <= 0:
                continue
            merged[key] = merged.get(key, 0) + count
    return dict(sorted(merged.items()))


def _raw_evidence_type_distribution(trace: dict[str, Any]) -> dict[str, int]:
    distribution: dict[str, int] = {}
    trace_events = trace.get("trace_events")
    if isinstance(trace_events, list) and trace_events:
        distribution["trace_events"] = len(trace_events)
    semantic_context = trace.get("semantic_context")
    if isinstance(semantic_context, dict) and semantic_context:
        distribution["semantic_context"] = 1
    safety_decisions = trace.get("safety_decisions")
    if isinstance(safety_decisions, list) and safety_decisions:
        distribution["safety_decisions"] = len(safety_decisions)
    repair_attempts = trace.get("repair_attempts")
    if isinstance(repair_attempts, list) and repair_attempts:
        distribution["repair_attempts"] = len(repair_attempts)
    sql_generation_provenance_summary = summarize_sql_generation_provenance_steps(
        trace.get("sql_draft")
    )
    try:
        sql_generation_provenance_count = int(
            sql_generation_provenance_summary.get("observed_step_count") or 0
        )
    except (TypeError, ValueError):
        sql_generation_provenance_count = 0
    if sql_generation_provenance_count > 0:
        distribution["sql_generation_provenance"] = sql_generation_provenance_count
    return distribution


def trusted_observability_evidence_type_distribution(row: dict[str, Any]) -> dict[str, int]:
    trace = _as_dict(row.get("trace"))
    ui_context = _as_dict(row.get("ui_context"))
    summary = _as_dict(trace.get("trusted_observability_summary"))
    semantic_evidence_counts = trusted_observability_semantic_evidence_count_distribution(row)
    semantic_context_distribution = {"semantic_context": 1} if semantic_evidence_counts else {}
    return _merge_max_int_distributions(
        _raw_evidence_type_distribution(trace),
        _read_positive_int_distribution(summary.get("evidence_type_distribution")),
        _read_positive_int_distribution(
            ui_context.get("trusted_observability_evidence_type_distribution")
        ),
        semantic_context_distribution,
    )


def trusted_observability_missing_evidence_distribution(row: dict[str, Any]) -> dict[str, int]:
    trace = _as_dict(row.get("trace"))
    ui_context = _as_dict(row.get("ui_context"))
    summary = _as_dict(trace.get("trusted_observability_summary"))
    summary_missing = _read_positive_int_distribution(
        summary.get("missing_evidence_distribution")
    )
    ui_missing = _read_positive_int_distribution(
        ui_context.get("trusted_observability_missing_evidence_distribution")
    )
    if isinstance(summary.get("missing_evidence_distribution"), dict) or isinstance(
        ui_context.get("trusted_observability_missing_evidence_distribution"), dict
    ):
        return _merge_max_int_distributions(summary_missing, ui_missing)

    evidence_distribution = trusted_observability_evidence_type_distribution(row)
    semantic_evidence_counts = trusted_observability_semantic_evidence_count_distribution(
        row
    )
    inferred: dict[str, int] = {}
    trace_events = trace.get("trace_events")
    if not isinstance(trace_events, list) or not trace_events:
        try:
            trace_event_count = int(summary.get("trace_event_count", 0) or 0)
        except (TypeError, ValueError):
            trace_event_count = 0
        if trace_event_count <= 0 and evidence_distribution.get("trace_events", 0) <= 0:
            inferred["trace_events"] = 1

    semantic_context = trace.get("semantic_context")
    if not isinstance(semantic_context, dict) or not semantic_context:
        if (
            not semantic_evidence_counts
            and evidence_distribution.get("semantic_context", 0) <= 0
        ):
            inferred["semantic_context"] = 1

    if evidence_distribution.get("sql_generation_provenance", 0) <= 0:
        inferred["sql_generation_provenance"] = 1

    safety_decisions = trace.get("safety_decisions")
    if not isinstance(safety_decisions, list) or not safety_decisions:
        try:
            safety_decision_count = int(summary.get("safety_decision_count", 0) or 0)
        except (TypeError, ValueError):
            safety_decision_count = 0
        if (
            safety_decision_count <= 0
            and evidence_distribution.get("safety_decisions", 0) <= 0
        ):
            inferred["safety_decisions"] = 1

    repair_attempts = trace.get("repair_attempts")
    repair_summary = _as_dict(trace.get("repair_summary"))
    repair_attempts_recorded = isinstance(repair_attempts, list)
    repair_attempt_count_recorded = (
        "normalized_repair_attempt_count" in summary
        or "repair_attempt_count" in repair_summary
    )
    if not repair_attempts_recorded and not repair_attempt_count_recorded:
        if evidence_distribution.get("repair_attempts", 0) <= 0:
            inferred["repair_attempts"] = 1
    return dict(sorted(inferred.items()))


def trusted_observability_review_actions(row: dict[str, Any]) -> list[dict[str, Any]]:
    missing_distribution = trusted_observability_missing_evidence_distribution(row)
    ordered_evidence_types = [
        evidence_type
        for evidence_type in TRUSTED_OBSERVABILITY_MISSING_EVIDENCE_ORDER
        if evidence_type in missing_distribution
    ]
    ordered_evidence_types.extend(
        sorted(
            evidence_type
            for evidence_type in missing_distribution
            if evidence_type not in TRUSTED_OBSERVABILITY_MISSING_EVIDENCE_ORDER
        )
    )

    actions: list[dict[str, Any]] = []
    for evidence_type in ordered_evidence_types:
        action = TRUSTED_OBSERVABILITY_REVIEW_ACTIONS.get(evidence_type)
        if not action:
            action = {
                "key": f"fill_{evidence_type}",
                "label": f"补齐 {evidence_type}",
                "reason": "样本缺少该类可信观测证据，训练或评测前需要补齐。",
            }
        action_key = str(action["key"])
        fallback_label = str(action.get("label") or f"补齐 {evidence_type}")
        actions.append(
            {
                "key": action_key,
                "evidence_type": evidence_type,
                "label": TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS.get(
                    action_key, fallback_label
                ),
                "reason": action["reason"],
                "count": missing_distribution[evidence_type],
            }
        )
    return actions


def trusted_observability_semantic_evidence_count_distribution(
    row: dict[str, Any],
) -> dict[str, int]:
    trace = _as_dict(row.get("trace"))
    ui_context = _as_dict(row.get("ui_context"))
    summary = _as_dict(trace.get("trusted_observability_summary"))
    semantic_context = _as_dict(trace.get("semantic_context"))
    semantic_context_counts = {
        count_key: len(collection)
        for count_key, collection_key in SEMANTIC_CONTEXT_EVIDENCE_COLLECTION_KEYS.items()
        if isinstance((collection := semantic_context.get(collection_key)), list)
        and len(collection) > 0
    }
    summary_counts = _read_positive_int_distribution(
        {
            key: summary.get(key, 0)
            for key in TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_COUNT_KEYS
        }
    )
    return _merge_max_int_distributions(
        summary_counts,
        semantic_context_counts,
        _read_positive_int_distribution(
            ui_context.get("trusted_observability_semantic_evidence_counts")
        ),
    )


def trusted_observability_trace_failure_samples(
    row: dict[str, Any],
    *,
    limit: int = TRUSTED_OBSERVABILITY_TRACE_FAILURE_SAMPLE_LIMIT,
) -> list[str]:
    trace = _as_dict(row.get("trace"))
    ui_context = _as_dict(row.get("ui_context"))
    summary = _as_dict(trace.get("trusted_observability_summary"))
    samples: list[str] = []
    for values in (
        _trace_failure_sample_items(
            trace.get("trace_events"),
            require_failure_status=True,
        ),
        _trace_failure_sample_items(summary.get("trace_failed_event_samples")),
        _trace_failure_sample_items(
            ui_context.get("trusted_observability_trace_failure_samples")
        ),
    ):
        _extend_unique_trace_failure_samples(samples, values, limit=limit)
        if len(samples) >= limit:
            break
    return samples[:limit]
