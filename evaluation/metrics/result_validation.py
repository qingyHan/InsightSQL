from __future__ import annotations

from typing import Any


def summarize_result_validation_context(
    *,
    sql_result_match: bool,
    sql_result_detail: dict[str, Any],
    execution_result: dict[str, Any],
    grounded_context: dict[str, Any],
    semantic_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    required = bool(sql_result_detail.get("required", False))
    evaluated = bool(sql_result_detail.get("evaluated", False))
    detail_reason = str(sql_result_detail.get("reason") or "").strip()
    source = str(sql_result_detail.get("source") or "").strip()
    error_type = str(execution_result.get("error_type") or "").strip()
    semantic_warning_count = _semantic_warning_count(
        grounded_context,
        semantic_context or {},
    )
    empty_result = _is_empty_result(execution_result, sql_result_detail, detail_reason)
    semantic_mismatch = bool(
        required
        and evaluated
        and not sql_result_match
        and (
            semantic_warning_count > 0
            or _has_semantic_context_warning(grounded_context, semantic_context or {})
        )
    )

    if not required:
        status = "not_required"
        reason = detail_reason or "no_reference"
    elif not evaluated:
        status = "failed" if empty_result else "not_evaluated"
        reason = "empty_result" if empty_result else detail_reason or "not_evaluated"
    elif sql_result_match:
        status = "passed"
        reason = detail_reason or "matched"
    else:
        status = "failed"
        reason = (
            "empty_result"
            if empty_result
            else "semantic_mismatch"
            if semantic_mismatch
            else detail_reason or "mismatch"
        )

    if not source:
        source = "execution" if empty_result else "none"

    return {
        "observed": required or evaluated or bool(detail_reason) or bool(error_type),
        "status": status,
        "reason": reason,
        "source": source,
        "reference_required": required,
        "evaluated": evaluated,
        "matched": bool(sql_result_match),
        "semantic_mismatch": semantic_mismatch,
        "semantic_warning_count": semantic_warning_count,
        "empty_result": empty_result,
        "execution_error_type": error_type or None,
    }


def summarize_result_validation_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    observed_cases = [
        item
        for item in cases
        if isinstance(item, dict) and bool(item.get("result_validation_observed"))
    ]
    total = max(1, len(cases))
    failed_case_count = _count_by_value(
        observed_cases,
        "result_validation_status",
        "failed",
    )
    semantic_mismatch_case_count = sum(
        1 for item in observed_cases if bool(item.get("result_validation_semantic_mismatch"))
    )
    empty_result_case_count = sum(
        1 for item in observed_cases if bool(item.get("result_validation_empty_result"))
    )
    return {
        "result_validation_observed_case_count": len(observed_cases),
        "result_validation_observed_case_rate": round(len(observed_cases) / total, 4),
        "result_validation_passed_case_count": _count_by_value(
            observed_cases,
            "result_validation_status",
            "passed",
        ),
        "result_validation_failed_case_count": failed_case_count,
        "result_validation_failed_case_rate": round(failed_case_count / total, 4),
        "result_validation_not_evaluated_case_count": _count_by_value(
            observed_cases,
            "result_validation_status",
            "not_evaluated",
        ),
        "result_validation_not_required_case_count": _count_by_value(
            observed_cases,
            "result_validation_status",
            "not_required",
        ),
        "result_validation_semantic_mismatch_case_count": semantic_mismatch_case_count,
        "result_validation_semantic_mismatch_case_rate": round(
            semantic_mismatch_case_count / total,
            4,
        ),
        "result_validation_empty_result_case_count": empty_result_case_count,
        "result_validation_empty_result_case_rate": round(
            empty_result_case_count / total,
            4,
        ),
        "result_validation_status_counts": _count_case_key(
            observed_cases,
            "result_validation_status",
        ),
        "result_validation_reason_counts": _count_case_key(
            observed_cases,
            "result_validation_reason",
        ),
        "result_validation_source_counts": _count_case_key(
            observed_cases,
            "result_validation_source",
        ),
    }


def _is_empty_result(
    execution_result: dict[str, Any],
    sql_result_detail: dict[str, Any],
    detail_reason: str,
) -> bool:
    if str(execution_result.get("error_type") or "").strip() == "EMPTY_RESULT":
        return True
    if detail_reason == "observed_dataset_missing":
        datasets = execution_result.get("datasets")
        return not isinstance(datasets, list) or len(datasets) == 0
    if detail_reason == "row_count_mismatch":
        observed_count = _safe_int(sql_result_detail.get("observed"))
        expected_count = _safe_int(sql_result_detail.get("expected"))
        return observed_count == 0 and expected_count > 0
    return False


def _safe_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return 0
    return 0


def _semantic_warning_count(
    grounded_context: dict[str, Any],
    semantic_context: dict[str, Any],
) -> int:
    warnings_seen: set[str] = set()
    warnings = grounded_context.get("semantic_warnings")
    if isinstance(warnings, list):
        warnings_seen.update(item.strip() for item in warnings if isinstance(item, str) and item.strip())
    nested_context = grounded_context.get("semantic_context")
    for payload in (nested_context, semantic_context):
        if not isinstance(payload, dict):
            continue
        nested_warnings = payload.get("schema_warnings")
        if isinstance(nested_warnings, list):
            warnings_seen.update(
                item.strip()
                for item in nested_warnings
                if isinstance(item, str) and item.strip()
            )
    return len(warnings_seen)


def _has_semantic_context_warning(
    grounded_context: dict[str, Any],
    semantic_context: dict[str, Any],
) -> bool:
    contexts = [grounded_context.get("semantic_context"), semantic_context]
    for payload in contexts:
        if not isinstance(payload, dict):
            continue
        for key in ("schema_warnings", "missing_metrics", "missing_dimensions"):
            value = payload.get(key)
            if isinstance(value, list) and value:
                return True
    return False


def _count_by_value(cases: list[dict[str, Any]], key: str, expected: str) -> int:
    return sum(1 for item in cases if str(item.get(key) or "") == expected)


def _count_case_key(cases: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in cases:
        value = str(item.get(key) or "").strip()
        if not value:
            continue
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))
