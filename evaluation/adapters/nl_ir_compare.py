from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.adapters.nl_ir_eval import SUPPORTED_BACKENDS, NLIREvaluationRunner


class NLIRCompareRunner:
    def __init__(self) -> None:
        self.runner = NLIREvaluationRunner()

    def run(
        self,
        dataset_path: Path,
        *,
        backends: list[str],
        output_path: Path | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        reports: dict[str, Any] = {}
        for backend in backends:
            if backend not in SUPPORTED_BACKENDS:
                raise ValueError(
                    f"未知 backend: {backend}，可选值: {', '.join(SUPPORTED_BACKENDS)}"
                )
            report = self.runner.run(dataset_path, backend=backend, output_path=None, limit=limit)
            reports[backend] = {
                "case_count": report["case_count"],
                "summary": report["summary"],
            }

        baseline_key = "heuristic" if "heuristic" in reports else next(iter(reports), None)
        comparisons: dict[str, Any] = {}
        if baseline_key is not None:
            baseline_summary = reports[baseline_key]["summary"]
            for backend, report in reports.items():
                if backend == baseline_key:
                    continue
                comparisons[backend] = {
                    "delta_vs_baseline": {
                        key: round(
                            float(report["summary"].get(key, 0.0))
                            - float(baseline_summary.get(key, 0.0)),
                            4,
                        )
                        for key in baseline_summary
                        if isinstance(baseline_summary.get(key), (int, float))
                        and isinstance(report["summary"].get(key), (int, float))
                    }
                }

        payload = {
            "dataset_path": str(dataset_path),
            "backends": reports,
            "baseline_backend": baseline_key,
            "comparisons": comparisons,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare multiple backends on exported NL->IR datasets."
    )
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Path to nl_ir JSONL file.",
    )
    parser.add_argument(
        "--backends",
        default="heuristic,local_api",
        help="Comma-separated backend list to compare.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "nl-ir-compare-latest.json"
        ),
        help="Where to write compare report JSON.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional record limit.")
    args = parser.parse_args()

    backends = [item.strip() for item in args.backends.split(",") if item.strip()]
    report = NLIRCompareRunner().run(
        Path(args.dataset),
        backends=backends,
        output_path=Path(args.output),
        limit=args.limit,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
