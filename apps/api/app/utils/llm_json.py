from __future__ import annotations

import json
from typing import Any


def validate_candidate_schema(candidate: dict[str, Any]) -> tuple[bool, str | None]:
    """
    Validate that candidate dict has correct structure and field types.
    Returns (is_valid, error_message).
    """
    if not isinstance(candidate, dict):
        return False, f"Expected dict, got {type(candidate).__name__}"

    # Field type validation
    if "intent" in candidate or "intent_type" in candidate:
        intent = candidate.get("intent") or candidate.get("intent_type")
        if intent is not None and not isinstance(intent, str):
            return False, f"intent must be string, got {type(intent).__name__}"

    if "metrics" in candidate:
        metrics = candidate["metrics"]
        if not isinstance(metrics, list):
            return False, f"metrics must be list, got {type(metrics).__name__}"
        for item in metrics:
            if not isinstance(item, str):
                return False, f"metrics items must be strings, got {type(item).__name__}"

    if "dimensions" in candidate:
        dimensions = candidate["dimensions"]
        if not isinstance(dimensions, list):
            return False, f"dimensions must be list, got {type(dimensions).__name__}"
        for item in dimensions:
            if not isinstance(item, str):
                return False, f"dimensions items must be strings, got {type(item).__name__}"

    if "time_range" in candidate:
        time_range = candidate["time_range"]
        if time_range is not None:
            if not isinstance(time_range, dict):
                return False, f"time_range must be dict, got {type(time_range).__name__}"
            if "start" in time_range and not isinstance(time_range["start"], str):
                return False, "time_range.start must be string"
            if "end" in time_range and not isinstance(time_range["end"], str):
                return False, "time_range.end must be string"

    if "business_object" in candidate:
        business_object = candidate["business_object"]
        if business_object is not None and not isinstance(business_object, str):
            return False, f"business_object must be string, got {type(business_object).__name__}"

    if "comparison_basis" in candidate:
        comparison_basis = candidate["comparison_basis"]
        if comparison_basis is not None:
            if not isinstance(comparison_basis, str):
                return (
                    False,
                    f"comparison_basis must be string, got {type(comparison_basis).__name__}",
                )
            if comparison_basis not in {"year_over_year", "period_over_period"}:
                return False, f"comparison_basis invalid value: {comparison_basis}"

    if "aggregation_mode" in candidate:
        aggregation_mode = candidate["aggregation_mode"]
        if aggregation_mode is not None:
            valid_modes = {"auto", "aggregate", "comparison", "share_of_total", "ranking", "trend"}
            if not isinstance(aggregation_mode, str):
                return (
                    False,
                    f"aggregation_mode must be string, got {type(aggregation_mode).__name__}",
                )
            if aggregation_mode not in valid_modes:
                return False, f"aggregation_mode invalid value: {aggregation_mode}"

    if "evidence_expectation" in candidate:
        evidence_expectation = candidate["evidence_expectation"]
        if evidence_expectation is not None:
            valid_expectations = {"basic", "standard", "strict"}
            if not isinstance(evidence_expectation, str):
                return (
                    False,
                    f"evidence_expectation must be string, got {type(evidence_expectation).__name__}",
                )
            if evidence_expectation not in valid_expectations:
                return False, f"evidence_expectation invalid value: {evidence_expectation}"

    if "drilldown_target" in candidate:
        drilldown_target = candidate["drilldown_target"]
        if drilldown_target is not None and not isinstance(drilldown_target, str):
            return False, f"drilldown_target must be string, got {type(drilldown_target).__name__}"

    if "filters" in candidate:
        filters = candidate["filters"]
        if not isinstance(filters, list):
            return False, f"filters must be list, got {type(filters).__name__}"
        for filter_item in filters:
            if not isinstance(filter_item, dict):
                return False, f"filter items must be dicts, got {type(filter_item).__name__}"
            if "dimension_name" in filter_item and not isinstance(
                filter_item["dimension_name"], str
            ):
                return False, "filter.dimension_name must be string"
            if "operator" in filter_item and not isinstance(filter_item["operator"], str):
                return False, "filter.operator must be string"
            # value can be various types, so no strict type check

    if "metric_filters" in candidate:
        metric_filters = candidate["metric_filters"]
        if not isinstance(metric_filters, list):
            return False, f"metric_filters must be list, got {type(metric_filters).__name__}"
        for filter_item in metric_filters:
            if not isinstance(filter_item, dict):
                return False, f"metric_filter items must be dicts, got {type(filter_item).__name__}"
            if "metric_name" in filter_item and not isinstance(filter_item["metric_name"], str):
                return False, "metric_filter.metric_name must be string"
            if "field" in filter_item and not isinstance(filter_item["field"], str):
                return False, "metric_filter.field must be string"
            if "operator" in filter_item and not isinstance(filter_item["operator"], str):
                return False, "metric_filter.operator must be string"
            # value can be various types, so no strict type check

    if "result_limit" in candidate:
        result_limit = candidate["result_limit"]
        if result_limit is not None:
            if not isinstance(result_limit, int):
                return False, f"result_limit must be integer, got {type(result_limit).__name__}"
            if result_limit <= 0:
                return False, "result_limit must be positive"

    if "partition_dimensions" in candidate:
        partition_dimensions = candidate["partition_dimensions"]
        if not isinstance(partition_dimensions, list):
            return (
                False,
                f"partition_dimensions must be list, got {type(partition_dimensions).__name__}",
            )
        for item in partition_dimensions:
            if not isinstance(item, str):
                return (
                    False,
                    f"partition_dimensions items must be strings, got {type(item).__name__}",
                )

    if "ranking_order" in candidate:
        ranking_order = candidate["ranking_order"]
        if ranking_order is not None:
            if not isinstance(ranking_order, str):
                return False, f"ranking_order must be string, got {type(ranking_order).__name__}"
            if ranking_order.lower() not in {"asc", "desc"}:
                return False, f"ranking_order invalid value: {ranking_order}"

    if "ranking_window_function" in candidate:
        ranking_window_function = candidate["ranking_window_function"]
        if ranking_window_function is not None:
            if not isinstance(ranking_window_function, str):
                return (
                    False,
                    f"ranking_window_function must be string, got {type(ranking_window_function).__name__}",
                )
            if ranking_window_function.lower() not in {"row_number", "rank", "dense_rank"}:
                return False, f"ranking_window_function invalid value: {ranking_window_function}"

    if "confidence" in candidate:
        confidence = candidate["confidence"]
        if confidence is not None and not isinstance(confidence, (int, float)):
            return False, f"confidence must be numeric, got {type(confidence).__name__}"

    if "assumptions" in candidate:
        assumptions = candidate["assumptions"]
        if not isinstance(assumptions, list):
            return False, f"assumptions must be list, got {type(assumptions).__name__}"
        for item in assumptions:
            if not isinstance(item, str):
                return False, f"assumptions items must be strings, got {type(item).__name__}"

    return True, None


def extract_json_payload(text: str) -> dict[str, Any] | None:
    candidate = (text or "").strip()
    if not candidate:
        return None

    if candidate.startswith("```"):
        candidate = _strip_markdown_fence(candidate)

    direct = _try_load_json_object(candidate)
    if direct is not None:
        return direct

    repaired = _repair_truncated_json_object(candidate)
    if repaired is not None:
        return repaired

    for opener, closer in (("{", "}"), ("[", "]")):
        start = candidate.find(opener)
        if start == -1:
            continue
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(candidate)):
            char = candidate[index]
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if char == opener:
                depth += 1
            elif char == closer:
                depth -= 1
                if depth == 0:
                    segment = candidate[start : index + 1]
                    parsed = _try_load_json_object(segment)
                    if parsed is not None:
                        return parsed
                    break
    return None


def _strip_markdown_fence(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _try_load_json_object(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        return parsed
    return None


def _repair_truncated_json_object(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    if start == -1:
        return None

    candidate = text[start:]
    stack: list[str] = []
    in_string = False
    escaped = False
    safe_cut: int | None = None

    for index, char in enumerate(candidate):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue

        if char in "{[":
            stack.append(char)
            continue
        if char in "}]":
            if not stack:
                continue
            opener = stack[-1]
            if (opener, char) in {("{", "}"), ("[", "]")}:
                stack.pop()
                if not stack:
                    parsed = _try_load_json_object(candidate[: index + 1])
                    if parsed is not None:
                        return parsed
            continue
        if char == "," and stack == ["{"]:
            safe_cut = index

    if safe_cut is None:
        return None

    repaired = candidate[:safe_cut].rstrip()
    if not repaired.startswith("{"):
        return None
    parsed = _try_load_json_object(f"{repaired}}}")
    if parsed is not None:
        return parsed
    return None
