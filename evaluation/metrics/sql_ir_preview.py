from __future__ import annotations

from typing import Any

from evaluation.metrics.sql_preview_diff import build_sql_preview_diff


def summarize_sql_ir_preview_steps(sql_draft_payload: Any) -> dict[str, Any]:
    steps = sql_draft_payload.get("steps", []) if isinstance(sql_draft_payload, dict) else []
    status_counts: dict[str, int] = {}
    modes: set[str] = set()
    reason_samples: list[str] = []
    preview_sql_samples: list[str] = []
    production_sql_samples: list[str] = []
    diff_samples: list[dict[str, Any]] = []
    diff_clause_counts: dict[str, int] = {}
    available_step_count = 0
    skipped_step_count = 0
    matches_production_step_count = 0
    diff_step_count = 0
    observed_step_count = 0

    for step in steps:
        if not isinstance(step, dict):
            continue
        derived_spec = step.get("derived_spec", {})
        if not isinstance(derived_spec, dict):
            continue
        preview = derived_spec.get("sql_ir_preview")
        if not isinstance(preview, dict):
            continue
        observed_step_count += 1
        status = str(preview.get("status") or "unknown").strip() or "unknown"
        status_counts[status] = status_counts.get(status, 0) + 1
        mode = str(preview.get("mode") or "").strip()
        if mode:
            modes.add(mode)
        if status == "available":
            available_step_count += 1
            preview_sql = str(preview.get("sql") or "").strip()
            production_sql = str(step.get("sql") or "").strip()
            if preview_sql and len(preview_sql_samples) < 3:
                preview_sql_samples.append(preview_sql)
            if production_sql and len(production_sql_samples) < 3:
                production_sql_samples.append(production_sql)
            if preview_sql and production_sql:
                diff_summary = build_sql_preview_diff(preview_sql, production_sql)
                if diff_summary["normalized_equal"]:
                    matches_production_step_count += 1
                else:
                    diff_step_count += 1
                    changed_clauses = [
                        str(item) for item in diff_summary.get("changed_clauses", [])
                    ]
                    for clause_name in changed_clauses:
                        diff_clause_counts[clause_name] = (
                            diff_clause_counts.get(clause_name, 0) + 1
                        )
                    if len(diff_samples) < 3:
                        diff_samples.append(
                            {
                                "changed_clauses": changed_clauses,
                                "preview_clauses": diff_summary.get("preview_clauses", {}),
                                "production_clauses": diff_summary.get(
                                    "production_clauses", {}
                                ),
                            }
                        )
        elif status == "skipped":
            skipped_step_count += 1
            reason = str(preview.get("reason") or "").strip()
            if reason and reason not in reason_samples and len(reason_samples) < 5:
                reason_samples.append(reason)

    if observed_step_count == 0:
        status = "unavailable"
    elif available_step_count == observed_step_count:
        status = "available"
    elif skipped_step_count == observed_step_count:
        status = "skipped"
    else:
        status = "mixed"

    return {
        "observed": observed_step_count > 0,
        "status": status,
        "step_count": observed_step_count,
        "available_step_count": available_step_count,
        "skipped_step_count": skipped_step_count,
        "status_counts": status_counts,
        "modes": sorted(modes),
        "reason_samples": reason_samples,
        "preview_sql_samples": preview_sql_samples,
        "production_sql_samples": production_sql_samples,
        "diff_samples": diff_samples,
        "diff_clause_counts": diff_clause_counts,
        "matches_production_step_count": matches_production_step_count,
        "diff_step_count": diff_step_count,
    }


def summarize_sql_ir_preview_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    total = max(1, len(cases))
    observed_case_count = _count(cases, "sql_ir_preview_observed")
    available_case_count = _count(cases, "sql_ir_preview_available")
    skipped_case_count = sum(
        1
        for item in cases
        if isinstance(item, dict) and item.get("sql_ir_preview_status") == "skipped"
    )
    mixed_case_count = sum(
        1
        for item in cases
        if isinstance(item, dict) and item.get("sql_ir_preview_status") == "mixed"
    )
    diff_case_count = sum(
        1
        for item in cases
        if isinstance(item, dict) and _safe_int(item.get("sql_ir_preview_diff_step_count")) > 0
    )
    return {
        "sql_ir_preview_observed_case_count": observed_case_count,
        "sql_ir_preview_observed_case_rate": round(observed_case_count / total, 4),
        "sql_ir_preview_available_case_count": available_case_count,
        "sql_ir_preview_available_case_rate": round(available_case_count / total, 4),
        "sql_ir_preview_skipped_case_count": skipped_case_count,
        "sql_ir_preview_skipped_case_rate": round(skipped_case_count / total, 4),
        "sql_ir_preview_mixed_case_count": mixed_case_count,
        "sql_ir_preview_mixed_case_rate": round(mixed_case_count / total, 4),
        "sql_ir_preview_diff_case_count": diff_case_count,
        "sql_ir_preview_diff_case_rate": round(diff_case_count / total, 4),
        "sql_ir_preview_diff_clause_counts": merge_sql_ir_preview_diff_clause_counts(cases),
    }


def merge_sql_ir_preview_diff_clause_counts(cases: list[dict[str, Any]]) -> dict[str, int]:
    merged: dict[str, int] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        clause_counts = item.get("sql_ir_preview_diff_clause_counts")
        if not isinstance(clause_counts, dict):
            continue
        for clause_name, raw_count in clause_counts.items():
            count = _safe_int(raw_count)
            if count > 0:
                normalized_clause = str(clause_name)
                merged[normalized_clause] = merged.get(normalized_clause, 0) + count
    return dict(sorted(merged.items()))


def _count(cases: list[dict[str, Any]], key: str) -> int:
    return sum(1 for item in cases if isinstance(item, dict) and bool(item.get(key)))


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
