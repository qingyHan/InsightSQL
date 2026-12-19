from __future__ import annotations

from typing import Any


def summarize_result_quality_context(follow_up_context: dict[str, Any]) -> dict[str, Any]:
    result_quality = (
        follow_up_context.get("result_quality", {})
        if isinstance(follow_up_context, dict)
        else {}
    )
    if not isinstance(result_quality, dict):
        result_quality = {}
    visualization = result_quality.get("visualization", {})
    if not isinstance(visualization, dict):
        visualization = {}
    insight = result_quality.get("insight", {})
    if not isinstance(insight, dict):
        insight = {}
    visualization_warning_codes = _string_list(visualization.get("warning_codes"))
    insight_warning_codes = _string_list(insight.get("warning_codes"))
    return {
        "observed": bool(visualization or insight),
        "visualization_observed": bool(visualization),
        "visualization_coverage_status": str(visualization.get("coverage_status") or "unknown"),
        "visualization_chart_count": _safe_int(visualization.get("chart_count")),
        "visualization_non_empty_dataset_count": _safe_int(
            visualization.get("non_empty_dataset_count")
        ),
        "visualization_uncovered_dataset_count": len(
            _string_list(visualization.get("uncovered_dataset_ids"))
        ),
        "visualization_chart_dataset_ref_drift_count": _safe_int(
            visualization.get("chart_dataset_ref_drift_count")
        ),
        "visualization_option_contract_violation_count": _safe_int(
            visualization.get("option_contract_violation_count")
        ),
        "visualization_explained_chart_count": _safe_int(
            visualization.get("explained_chart_count")
        ),
        "visualization_chart_explanation_coverage": _safe_float(
            visualization.get("chart_explanation_coverage")
        ),
        "visualization_chart_explanation_reason_count": _safe_int(
            visualization.get("chart_explanation_reason_count")
        ),
        "visualization_chart_explanation_transformation_count": _safe_int(
            visualization.get("chart_explanation_transformation_count")
        ),
        "visualization_chart_result_consistency_checked_count": _safe_int(
            visualization.get("chart_result_consistency_checked_count")
        ),
        "visualization_chart_result_consistency_coverage": _safe_float(
            visualization.get("chart_result_consistency_coverage")
        ),
        "visualization_chart_result_mismatch_count": _safe_int(
            visualization.get("chart_result_mismatch_count")
        ),
        "visualization_warning_codes": visualization_warning_codes,
        "insight_observed": bool(insight),
        "insight_coverage_status": str(insight.get("coverage_status") or "unknown"),
        "insight_statement_count": _safe_int(insight.get("statement_count")),
        "insight_suggestion_count": _safe_int(insight.get("suggestion_count")),
        "insight_actionable_count": _safe_int(insight.get("actionable_count")),
        "insight_actionable_suggestion_count": _safe_int(
            insight.get("actionable_suggestion_count")
        ),
        "insight_non_actionable_suggestion_count": _safe_int(
            insight.get("non_actionable_suggestion_count")
        ),
        "insight_suggestion_actionability_coverage": _safe_float(
            insight.get("suggestion_actionability_coverage")
        ),
        "insight_unsupported_statement_count": _safe_int(
            insight.get("unsupported_statement_count")
        ),
        "insight_evidence_ref_drift_count": _safe_int(
            insight.get("evidence_ref_drift_count")
        ),
        "insight_evidence_field_ref_drift_count": _safe_int(
            insight.get("evidence_field_ref_drift_count")
        ),
        "insight_used_fallback": bool(insight.get("used_fallback", False)),
        "insight_warning_codes": insight_warning_codes,
        "warning_codes": sorted(set(visualization_warning_codes + insight_warning_codes)),
    }


def summarize_result_quality_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    total = max(1, len(cases))
    result_quality_observed = _count(cases, "result_quality_observed")
    visualization_quality_observed = _count(cases, "visualization_quality_observed")
    insight_quality_observed = _count(cases, "insight_quality_observed")
    return {
        "result_quality_observed_case_count": result_quality_observed,
        "result_quality_observed_case_rate": round(result_quality_observed / total, 4),
        "result_quality_warning_code_counts": merge_list_counter_case_key(
            cases, "result_quality_warning_codes"
        ),
        "visualization_quality_observed_case_count": visualization_quality_observed,
        "visualization_quality_observed_case_rate": round(
            visualization_quality_observed / total,
            4,
        ),
        "visualization_needs_review_case_count": sum(
            1
            for item in cases
            if isinstance(item, dict)
            and item.get("visualization_coverage_status") == "needs_review"
        ),
        "avg_visualization_chart_count": _avg_case_int(cases, "visualization_chart_count"),
        "avg_visualization_uncovered_dataset_count": _avg_case_int(
            cases, "visualization_uncovered_dataset_count"
        ),
        "avg_visualization_chart_dataset_ref_drift_count": _avg_case_int(
            cases, "visualization_chart_dataset_ref_drift_count"
        ),
        "avg_visualization_option_contract_violation_count": _avg_case_int(
            cases, "visualization_option_contract_violation_count"
        ),
        "avg_visualization_explained_chart_count": _avg_case_int(
            cases, "visualization_explained_chart_count"
        ),
        "avg_visualization_chart_explanation_coverage": _avg_case_float(
            cases, "visualization_chart_explanation_coverage"
        ),
        "avg_visualization_chart_explanation_reason_count": _avg_case_int(
            cases, "visualization_chart_explanation_reason_count"
        ),
        "avg_visualization_chart_explanation_transformation_count": _avg_case_int(
            cases, "visualization_chart_explanation_transformation_count"
        ),
        "avg_visualization_chart_result_consistency_checked_count": _avg_case_int(
            cases, "visualization_chart_result_consistency_checked_count"
        ),
        "avg_visualization_chart_result_consistency_coverage": _avg_case_float(
            cases, "visualization_chart_result_consistency_coverage"
        ),
        "avg_visualization_chart_result_mismatch_count": _avg_case_int(
            cases, "visualization_chart_result_mismatch_count"
        ),
        "visualization_warning_code_counts": merge_list_counter_case_key(
            cases, "visualization_warning_codes"
        ),
        "insight_quality_observed_case_count": insight_quality_observed,
        "insight_quality_observed_case_rate": round(insight_quality_observed / total, 4),
        "insight_needs_review_case_count": sum(
            1
            for item in cases
            if isinstance(item, dict) and item.get("insight_coverage_status") == "needs_review"
        ),
        "avg_insight_statement_count": _avg_case_int(cases, "insight_statement_count"),
        "avg_insight_suggestion_count": _avg_case_int(cases, "insight_suggestion_count"),
        "avg_insight_actionable_count": _avg_case_int(cases, "insight_actionable_count"),
        "avg_insight_actionable_suggestion_count": _avg_case_int(
            cases, "insight_actionable_suggestion_count"
        ),
        "avg_insight_non_actionable_suggestion_count": _avg_case_int(
            cases, "insight_non_actionable_suggestion_count"
        ),
        "avg_insight_suggestion_actionability_coverage": _avg_case_float(
            cases, "insight_suggestion_actionability_coverage"
        ),
        "avg_insight_unsupported_statement_count": _avg_case_int(
            cases, "insight_unsupported_statement_count"
        ),
        "avg_insight_evidence_ref_drift_count": _avg_case_int(
            cases, "insight_evidence_ref_drift_count"
        ),
        "avg_insight_evidence_field_ref_drift_count": _avg_case_int(
            cases, "insight_evidence_field_ref_drift_count"
        ),
        "insight_fallback_case_count": _count(cases, "insight_used_fallback"),
        "insight_fallback_case_rate": round(_count(cases, "insight_used_fallback") / total, 4),
        "insight_warning_code_counts": merge_list_counter_case_key(cases, "insight_warning_codes"),
    }


def merge_list_counter_case_key(cases: list[dict[str, Any]], key: str) -> dict[str, int]:
    merged: dict[str, int] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        values = item.get(key)
        if not isinstance(values, list):
            continue
        for value in values:
            text = str(value or "").strip()
            if text:
                merged[text] = merged.get(text, 0) + 1
    return dict(sorted(merged.items()))


def _count(cases: list[dict[str, Any]], key: str) -> int:
    return sum(1 for item in cases if isinstance(item, dict) and bool(item.get(key)))


def _avg_case_int(cases: list[dict[str, Any]], key: str) -> float:
    total = max(1, len(cases))
    return round(sum(_safe_int(item.get(key)) for item in cases if isinstance(item, dict)) / total, 4)


def _avg_case_float(cases: list[dict[str, Any]], key: str) -> float:
    total = max(1, len(cases))
    return round(
        sum(_safe_float(item.get(key)) for item in cases if isinstance(item, dict)) / total,
        4,
    )


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]
