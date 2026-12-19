from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.runners.run import EvaluationRunner


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _build_gap(primary: dict[str, Any], secondary: dict[str, Any], key: str) -> float:
    return round(_safe_float(primary.get(key)) - _safe_float(secondary.get(key)), 4)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run cross-schema evaluation and compare performance gaps."
    )
    parser.add_argument(
        "--primary-dataset",
        default=str(
            Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "sme_test.json"
        ),
        help="Primary schema dataset path.",
    )
    parser.add_argument(
        "--secondary-dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_suite.json"
        ),
        help="Secondary schema dataset path.",
    )
    parser.add_argument(
        "--mode",
        default="full",
        help="Evaluation mode passed to evaluation.runners.run",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "cross-schema-gap-latest.json"
        ),
        help="Path for comparison report.",
    )
    args = parser.parse_args()

    runner = EvaluationRunner()
    primary_report = runner.run(Path(args.primary_dataset), mode=args.mode)
    secondary_report = runner.run(Path(args.secondary_dataset), mode=args.mode)
    primary_summary = primary_report.get("summary", {})
    secondary_summary = secondary_report.get("summary", {})

    payload = {
        "mode": args.mode,
        "primary_dataset": str(Path(args.primary_dataset)),
        "secondary_dataset": str(Path(args.secondary_dataset)),
        "primary_case_count": primary_report.get("case_count", 0),
        "secondary_case_count": secondary_report.get("case_count", 0),
        "primary_summary": primary_summary,
        "secondary_summary": secondary_summary,
        "gaps": {
            "end_to_end_accuracy_gap": _build_gap(
                primary_summary, secondary_summary, "end_to_end_accuracy"
            ),
            "sql_result_match_rate_gap": _build_gap(
                primary_summary, secondary_summary, "sql_result_match_rate"
            ),
            "execution_success_rate_gap": _build_gap(
                primary_summary, secondary_summary, "execution_success_rate"
            ),
            "intent_accuracy_gap": _build_gap(
                primary_summary, secondary_summary, "intent_accuracy"
            ),
        },
    }
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["gaps"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
