from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases
from evaluation.datasets.demo_environment import DEFAULT_SEMANTIC_CONFIG

COMPLEX_GATE_CATEGORIES = {
    "join",
    "having",
    "window",
    "cte",
    "subquery",
    "complex_combo",
    "join_having",
    "window_join",
    "aggregate_share",
    "reason_multi_step",
}

COMPLEX_GATE_ID_PATTERN = re.compile(
    r"join|having|window|cte|subquery|complex|aggregate_share|reason_multi",
    re.IGNORECASE,
)

COMPLEX_SQL_PATTERN = re.compile(
    r"\bJOIN\b|\bWITH\b|\bOVER\b|\bHAVING\b|\(\s*SELECT",
    re.IGNORECASE,
)


def _allowed_names(items: list[dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for item in items:
        for field in ("name", "display_name"):
            value = item.get(field)
            if isinstance(value, str) and value.strip():
                names.add(value.strip())
    return names


def _case_is_complex_gate_case(item: dict[str, Any]) -> bool:
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    category = str(metadata.get("category") or "").strip()
    if category in COMPLEX_GATE_CATEGORIES:
        return True
    case_id = str(item.get("id") or "")
    if COMPLEX_GATE_ID_PATTERN.search(case_id):
        return True
    reference_sql = item.get("reference_sql")
    return isinstance(reference_sql, str) and bool(COMPLEX_SQL_PATTERN.search(reference_sql))


def lint_dataset_semantic_contract(
    dataset_path: Path,
    *,
    semantic_config: dict[str, Any] | None = None,
    complex_suite: bool = False,
) -> dict[str, Any]:
    """检查评测 expected 是否仍指向当前语义模型中存在的指标和维度。

    该检查只暴露数据契约问题，不改变评测通过率，避免把语义资产漂移误判为模型失败。
    """

    _, cases = load_evaluation_cases(dataset_path)
    config = semantic_config or DEFAULT_SEMANTIC_CONFIG
    allowed_metrics = _allowed_names(config.get("metrics", []))
    allowed_dimensions = _allowed_names(config.get("dimensions", []))
    evaluated_cases = [
        item for item in cases if not complex_suite or _case_is_complex_gate_case(item)
    ]

    issues: list[dict[str, Any]] = []
    for item in evaluated_cases:
        expected = item.get("expected") if isinstance(item.get("expected"), dict) else {}
        expected_metrics = (
            expected.get("metrics") if isinstance(expected.get("metrics"), list) else []
        )
        expected_dimensions = (
            expected.get("dimensions") if isinstance(expected.get("dimensions"), list) else []
        )
        unknown_metrics = [
            str(metric)
            for metric in expected_metrics
            if str(metric).strip() and str(metric).strip() not in allowed_metrics
        ]
        unknown_dimensions = [
            str(dimension)
            for dimension in expected_dimensions
            if str(dimension).strip() and str(dimension).strip() not in allowed_dimensions
        ]
        if not unknown_metrics and not unknown_dimensions:
            continue
        issues.append(
            {
                "case_id": item.get("id"),
                "question": item.get("question"),
                "category": (item.get("metadata") or {}).get("category")
                if isinstance(item.get("metadata"), dict)
                else None,
                "complexity": (item.get("metadata") or {}).get("complexity")
                if isinstance(item.get("metadata"), dict)
                else None,
                "unknown_metrics": unknown_metrics,
                "unknown_dimensions": unknown_dimensions,
                "expected_metrics": expected_metrics,
                "expected_dimensions": expected_dimensions,
            }
        )

    return {
        "dataset": str(dataset_path),
        "complex_suite": bool(complex_suite),
        "case_count": len(evaluated_cases),
        "issue_count": len(issues),
        "issue_rate": round(len(issues) / len(evaluated_cases), 4) if evaluated_cases else 0.0,
        "allowed_metrics": sorted(allowed_metrics),
        "allowed_dimensions": sorted(allowed_dimensions),
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Lint evaluation expected fields against the active semantic config."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "sme_suite.json"
        ),
        help="Path to evaluation dataset JSON.",
    )
    parser.add_argument(
        "--complex-suite",
        action="store_true",
        help="Only check complex gate cases.",
    )
    parser.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="Exit with status 1 when semantic contract issues are found.",
    )
    args = parser.parse_args()

    report = lint_dataset_semantic_contract(
        Path(args.dataset), complex_suite=bool(args.complex_suite)
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.fail_on_issues and report["issue_count"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
