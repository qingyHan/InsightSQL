"""Case classification utilities for evaluation layer filtering.

Shared between EvaluationRunner and ReleaseScorecardBuilder so that
complex-gate / L1 / comparison bucket logic lives in exactly one place.
"""

from __future__ import annotations

import re
from typing import Any


def _reference_sql_text(item: dict[str, Any]) -> str:
    """Extract reference SQL text from an evaluation case item."""
    raw_expected = item.get("expected")
    expected = raw_expected if isinstance(raw_expected, dict) else {}
    return str(expected.get("reference_sql") or item.get("reference_sql") or "")


_COMPLEX_GATE_CATEGORIES: frozenset[str] = frozenset(
    {
        # Current category names (sme_suite.json)
        "join",
        "having",
        "window",
        "cte",
        "subquery",
        "complex",
        "join_having",
        "window_join",
        "aggregate",
        "reason",
        # Additional dataset category aliases used by curated evaluation cases.
        "complex_combo",
        "aggregate_share",
        "reason_multi_step",
    }
)

_COMPLEX_GATE_ID_PATTERN = re.compile(r"join|having|window|cte|subquery|complex|aggregate|reason")
_COMPLEX_GATE_SQL_PATTERN = re.compile(r"(?i)\bJOIN\b|\bWITH\b|\bOVER\b|\bHAVING\b|\(\s*SELECT")


def is_complex_gate_case(item: dict[str, Any]) -> bool:
    """Return True if *item* belongs to the complex-gate 39-case layer.

    Classification rules (in priority order):
    1. metadata.category in the hard-coded complex-gate set
       (with exclusion for clarify_* cases in the "reason" category,
       which are clarification-focused, not multi-step reasoning)
    2. case id matches the complex-gate regex
    3. reference_sql contains JOIN / WITH / OVER / HAVING / (SELECT
    """
    raw_metadata = item.get("metadata")
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    category = str(metadata.get("category") or "").strip()
    case_id = str(item.get("id") or "")
    if category in _COMPLEX_GATE_CATEGORIES:
        # clarify_* cases are in the "reason" category but are clarification-
        # focused single_sql cases, not complex multi-step reasoning.
        if category == "reason" and case_id.startswith("clarify"):
            pass
        else:
            return True
    if _COMPLEX_GATE_ID_PATTERN.search(case_id):
        return True
    reference_sql = _reference_sql_text(item)
    return bool(_COMPLEX_GATE_SQL_PATTERN.search(reference_sql))


def is_l1_case(item: dict[str, Any]) -> bool:
    """Return True if *item* is a simple L1 case.

    Curated smoke reports can predate metadata tagging. In that case, treat
    non-complex cases as the L1 regression anchor so the scorecard does not
    silently publish an empty simple_l1 layer.
    """
    raw_metadata = item.get("metadata")
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    explicit_complexity = str(
        metadata.get("complexity") or item.get("complexity") or ""
    ).strip()
    if explicit_complexity:
        return explicit_complexity.upper() == "L1"
    return not is_complex_gate_case(item)
