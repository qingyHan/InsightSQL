"""Inject reference_sql into evaluation datasets by compiling expected IR → SQL.

Uses the project's own SQL generator to produce deterministic reference SQL
from the structured ``expected`` fields in each case (intent_type, metrics,
dimensions, strategy) combined with the demo semantic config.

Usage::

    cd <repo-root>
    python -m evaluation.datasets.inject_reference_sql \\
        --dataset configs/evaluation/sme_suite.json \\
        --output configs/evaluation/sme_suite.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from evaluation.datasets.dataset_format import (  # noqa: E402
    load_evaluation_cases,  # noqa: E402 - environment setup required before project imports
)
from evaluation.datasets.demo_environment import (  # noqa: E402 - environment setup required before project imports
    DEFAULT_SCHEMA_SNAPSHOT,
    DEFAULT_SEMANTIC_CONFIG,
)

# Metric name → expression mapping from semantic config
_METRIC_MAP: dict[str, dict[str, str]] = {}
for _m in DEFAULT_SEMANTIC_CONFIG["metrics"]:
    _METRIC_MAP[_m["name"]] = {
        "expression": _m["expression"],
        "source_table": _m["source_table"],
        "time_column": _m.get("default_time_column", "order_date"),
    }

# Dimension name → column mapping
_DIM_MAP: dict[str, dict[str, str]] = {}
for _d in DEFAULT_SEMANTIC_CONFIG["dimensions"]:
    _DIM_MAP[_d["name"]] = {
        "column": _d["column"],
        "source_table": _d["source_table"],
    }


def _compile_reference_sql(
    expected: dict[str, Any],
    question: str,
) -> str | None:
    """Compile a reference SQL from structured expected fields.

    Returns None if the case doesn't have enough information to generate SQL.
    """
    metrics = expected.get("metrics", [])
    dimensions = expected.get("dimensions", [])
    strategy = expected.get("strategy", "single_sql")

    if not metrics:
        return None

    # Only handle single_sql strategy for now
    if strategy not in ("single_sql", None, ""):
        return None

    table = DEFAULT_SEMANTIC_CONFIG.get("default_entity_table", "sales_orders")

    select_parts: list[str] = []
    group_parts: list[str] = []

    for dim_name in dimensions:
        dim_info = _DIM_MAP.get(dim_name)
        if not dim_info:
            continue
        col = dim_info["column"]
        select_parts.append(f"t0.{col} AS {dim_name}")
        group_parts.append(f"t0.{col}")

    for metric_name in metrics:
        m_info = _METRIC_MAP.get(metric_name)
        if not m_info:
            continue
        expr = m_info["expression"]
        # Replace bare column names with table alias
        for col_info in DEFAULT_SCHEMA_SNAPSHOT["tables"][0]["columns"]:
            cname = col_info["name"]
            if cname in expr and f"t0.{cname}" not in expr:
                expr = expr.replace(cname, f"t0.{cname}")
        select_parts.append(f"{expr} AS {metric_name}")

    if not select_parts:
        return None

    sql_parts = [f"SELECT {', '.join(select_parts)}"]
    sql_parts.append(f"FROM {table} t0")

    # Add time filter based on question heuristics
    time_clause = _infer_time_clause(question)
    if time_clause:
        sql_parts.append(f"WHERE {time_clause}")

    if group_parts:
        sql_parts.append(f"GROUP BY {', '.join(group_parts)}")

    intent = expected.get("intent_type", "overview")
    if intent == "ranking" and metrics:
        first_metric = metrics[0]
        sql_parts.append(f"ORDER BY {first_metric} DESC")
    elif group_parts:
        first_metric = metrics[0] if metrics else None
        if first_metric:
            sql_parts.append(f"ORDER BY {first_metric} DESC")

    sql_parts.append("LIMIT 200")

    return "\n".join(sql_parts)


def _infer_time_clause(question: str) -> str | None:
    """Infer a WHERE time clause from Chinese time expressions in the question."""
    today = date.today()
    first_of_month = today.replace(day=1)
    last_month_end = first_of_month - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)

    if "上个月" in question or "上月" in question:
        return f"t0.order_date >= '{last_month_start}' AND t0.order_date < '{first_of_month}'"
    if "最近30天" in question or "近30天" in question:
        d30 = today - timedelta(days=30)
        end = today + timedelta(days=1)
        return f"t0.order_date >= '{d30}' AND t0.order_date < '{end}'"
    if "今年" in question:
        year_start = today.replace(month=1, day=1)
        next_year = today.replace(year=today.year + 1, month=1, day=1)
        return f"t0.order_date >= '{year_start}' AND t0.order_date < '{next_year}'"
    if "本月" in question:
        next_month = (first_of_month + timedelta(days=32)).replace(day=1)
        return f"t0.order_date >= '{first_of_month}' AND t0.order_date < '{next_month}'"
    return None


def inject_reference_sql(
    dataset_path: Path,
    output_path: Path,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Inject reference_sql into dataset cases that don't already have one.

    When *force* is True, overwrite existing reference_sql as well.
    """
    raw_text = dataset_path.read_text(encoding="utf-8").lstrip()
    preserve_object = raw_text.startswith("{")
    meta, cases = load_evaluation_cases(dataset_path)

    injected = 0
    skipped = 0
    failed = 0

    for case in cases:
        if case.get("reference_sql") and not force:
            skipped += 1
            continue

        expected = case.get("expected", {})
        question = case.get("question", "")

        sql = _compile_reference_sql(expected, question)
        if sql:
            case["reference_sql"] = sql
            injected += 1
        else:
            failed += 1

    if preserve_object:
        out_payload = {**meta, "cases": cases}
    else:
        out_payload = cases

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "total_cases": len(cases),
        "injected": injected,
        "skipped": skipped,
        "failed": failed,
        "output_path": str(output_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inject reference SQL into evaluation datasets.")
    parser.add_argument("--dataset", required=True, help="Path to evaluation dataset JSON.")
    parser.add_argument(
        "--output", default=None, help="Output path (defaults to overwriting input)."
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing reference_sql.")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    output_path = Path(args.output) if args.output else dataset_path

    result = inject_reference_sql(dataset_path, output_path, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
