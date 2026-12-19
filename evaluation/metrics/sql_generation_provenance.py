from __future__ import annotations

from typing import Any

FALLBACK_SOURCES = {"template_generation", "llm_sql_generation_fallback"}


def summarize_sql_generation_provenance_steps(sql_draft_payload: Any) -> dict[str, Any]:
    steps = sql_draft_payload.get("steps", []) if isinstance(sql_draft_payload, dict) else []
    source_counts: dict[str, int] = {}
    owner_counts: dict[str, int] = {}
    compiler_mode_counts: dict[str, int] = {}
    dialect_counts: dict[str, int] = {}
    fallback_sources: set[str] = set()
    missing_step_ids: list[str] = []
    observed_step_count = 0
    dialect_observed_step_count = 0
    fallback_step_count = 0
    step_count = 0

    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        step_count += 1
        provenance = normalize_sql_generation_provenance_step(step)
        if provenance is None:
            missing_step_ids.append(str(step.get("step_id") or f"step_{index + 1}"))
            continue
        observed_step_count += 1
        source = str(provenance.get("source") or "unknown").strip() or "unknown"
        owner = str(provenance.get("owner") or "unknown").strip() or "unknown"
        compiler_mode = (
            str(provenance.get("compiler_mode") or "unknown").strip() or "unknown"
        )
        dialect = str(provenance.get("dialect") or "").strip().lower()
        _increment(source_counts, source)
        _increment(owner_counts, owner)
        _increment(compiler_mode_counts, compiler_mode)
        if dialect:
            dialect_observed_step_count += 1
            _increment(dialect_counts, dialect)
        if bool(provenance.get("fallback")):
            fallback_step_count += 1
            fallback_sources.add(source)

    return {
        "observed": observed_step_count > 0,
        "step_count": step_count,
        "observed_step_count": observed_step_count,
        "missing_step_count": max(0, step_count - observed_step_count),
        "observed_step_rate": (
            round(observed_step_count / step_count, 4) if step_count else 0.0
        ),
        "dialect_observed_step_count": dialect_observed_step_count,
        "dialect_missing_step_count": max(0, observed_step_count - dialect_observed_step_count),
        "dialect_observed_step_rate": (
            round(dialect_observed_step_count / observed_step_count, 4)
            if observed_step_count
            else 0.0
        ),
        "missing_step_ids": missing_step_ids[:5],
        "source_counts": dict(sorted(source_counts.items())),
        "owner_counts": dict(sorted(owner_counts.items())),
        "compiler_mode_counts": dict(sorted(compiler_mode_counts.items())),
        "dialect_counts": dict(sorted(dialect_counts.items())),
        "fallback_step_count": fallback_step_count,
        "fallback_sources": sorted(fallback_sources),
    }


def summarize_sql_generation_provenance_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    total = max(1, len(cases))
    observed_case_count = sum(
        1
        for item in cases
        if isinstance(item, dict) and bool(item.get("sql_generation_provenance_observed"))
    )
    return {
        "sql_generation_provenance_observed_case_count": observed_case_count,
        "sql_generation_provenance_observed_case_rate": round(observed_case_count / total, 4),
        "sql_generation_provenance_step_count": _sum_case_int(
            cases,
            "sql_generation_provenance_step_count",
        ),
        "sql_generation_provenance_observed_step_count": _sum_case_int(
            cases,
            "sql_generation_provenance_observed_step_count",
        ),
        "sql_generation_provenance_missing_step_count": _sum_case_int(
            cases,
            "sql_generation_provenance_missing_step_count",
        ),
        "sql_generation_provenance_observed_step_rate": _provenance_observed_step_rate(cases),
        "sql_generation_dialect_observed_step_count": _sum_case_int(
            cases,
            "sql_generation_dialect_observed_step_count",
        ),
        "sql_generation_dialect_missing_step_count": _sum_case_int(
            cases,
            "sql_generation_dialect_missing_step_count",
        ),
        "sql_generation_dialect_observed_step_rate": _dialect_observed_step_rate(cases),
        "sql_generation_provenance_fallback_step_count": _sum_case_int(
            cases,
            "sql_generation_provenance_fallback_step_count",
        ),
        "sql_generation_source_counts": _merge_case_counts(
            cases,
            "sql_generation_source_counts",
        ),
        "sql_generation_owner_counts": _merge_case_counts(
            cases,
            "sql_generation_owner_counts",
        ),
        "sql_generation_compiler_mode_counts": _merge_case_counts(
            cases,
            "sql_generation_compiler_mode_counts",
        ),
        "sql_generation_dialect_counts": _merge_case_counts(
            cases,
            "sql_generation_dialect_counts",
        ),
    }


def normalize_sql_generation_provenance_step(step: dict[str, Any]) -> dict[str, Any] | None:
    derived_spec = step.get("derived_spec", {})
    if not isinstance(derived_spec, dict):
        return None
    raw_provenance = derived_spec.get("generation_provenance")
    if isinstance(raw_provenance, dict):
        source = str(raw_provenance.get("source") or "").strip()
        if source:
            return _complete_provenance(
                source=source,
                execution_mode=str(step.get("execution_mode") or "sql"),
                derived_spec=derived_spec,
                raw_provenance=raw_provenance,
            )

    source = str(derived_spec.get("source") or "").strip()
    execution_mode = str(step.get("execution_mode") or "sql").strip() or "sql"
    if not source and execution_mode == "derived":
        operation = str(derived_spec.get("operation") or "").strip()
        if operation:
            source = "derived_step"
    if not source:
        return None
    return _complete_provenance(
        source=source,
        execution_mode=execution_mode,
        derived_spec=derived_spec,
        raw_provenance={},
    )


def _complete_provenance(
    *,
    source: str,
    execution_mode: str,
    derived_spec: dict[str, Any],
    raw_provenance: dict[str, Any],
) -> dict[str, Any]:
    compiler_mode = str(
        raw_provenance.get("compiler_mode")
        or derived_spec.get("compiler_mode")
        or derived_spec.get("operation")
        or _default_compiler_mode(source)
    ).strip()
    fallback_flag = raw_provenance.get("fallback")
    fallback = (
        fallback_flag
        if isinstance(fallback_flag, bool)
        else source in FALLBACK_SOURCES
        or bool(raw_provenance.get("fallback_reason"))
        or bool(derived_spec.get("compiler_fallback_reason"))
    )
    provenance: dict[str, Any] = {
        "source": source,
        "owner": str(raw_provenance.get("owner") or _owner_for_source(source, compiler_mode)),
        "compiler_mode": compiler_mode or "unknown",
        "execution_mode": str(raw_provenance.get("execution_mode") or execution_mode),
        "fallback": bool(fallback),
    }
    dialect = str(raw_provenance.get("dialect") or derived_spec.get("dialect") or "").strip().lower()
    if dialect:
        provenance["dialect"] = dialect
    return provenance


def _default_compiler_mode(source: str) -> str:
    if source == "logical_plan_compiler":
        return "logical_plan"
    if source in {"template_generation", "llm_sql_generation", "llm_sql_generation_fallback"}:
        return source
    if source == "derived_step":
        return "derived"
    return "unknown"


def _owner_for_source(source: str, compiler_mode: str) -> str:
    if source == "logical_plan_compiler" and compiler_mode.startswith("multi_source_"):
        return "MultiSourceSQLCompiler"
    if source == "logical_plan_compiler":
        return "SQLLogicalPlanDraftCompiler"
    if source == "template_generation":
        return "SQLTemplateDraftCompiler"
    if source in {"llm_sql_generation", "llm_sql_generation_fallback"}:
        return "SQLLLMFallbackGenerator"
    if source == "derived_step":
        return "SQLDerivedStepBuilder"
    return "unknown"


def _increment(counts: dict[str, int], key: str) -> None:
    counts[key] = counts.get(key, 0) + 1


def _sum_case_int(cases: list[dict[str, Any]], key: str) -> int:
    return sum(_safe_int(item.get(key)) for item in cases if isinstance(item, dict))


def _merge_case_counts(cases: list[dict[str, Any]], key: str) -> dict[str, int]:
    merged: dict[str, int] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        payload = item.get(key)
        if not isinstance(payload, dict):
            continue
        for name, raw_count in payload.items():
            count = _safe_int(raw_count)
            if count > 0:
                normalized = str(name)
                merged[normalized] = merged.get(normalized, 0) + count
    return dict(sorted(merged.items()))


def _dialect_observed_step_rate(cases: list[dict[str, Any]]) -> float:
    observed = _sum_case_int(cases, "sql_generation_dialect_observed_step_count")
    missing = _sum_case_int(cases, "sql_generation_dialect_missing_step_count")
    denominator = observed + missing
    return round(observed / denominator, 4) if denominator else 0.0


def _provenance_observed_step_rate(cases: list[dict[str, Any]]) -> float:
    observed = _sum_case_int(cases, "sql_generation_provenance_observed_step_count")
    missing = _sum_case_int(cases, "sql_generation_provenance_missing_step_count")
    denominator = observed + missing
    return round(observed / denominator, 4) if denominator else 0.0


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
