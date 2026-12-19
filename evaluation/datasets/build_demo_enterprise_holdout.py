from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases


class DemoEnterpriseHoldoutBuilder:
    def build(
        self,
        *,
        dataset_path: Path,
        output_path: Path | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        _meta, dataset = load_evaluation_cases(dataset_path)

        candidates: list[dict[str, Any]] = []
        for index, item in enumerate(dataset, start=1):
            if not isinstance(item, dict):
                continue
            expected = item.get("expected", {}) if isinstance(item.get("expected"), dict) else {}
            metadata = item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}
            reference_sql = str(item.get("reference_sql") or "").strip()
            candidate = {
                "candidate_id": f"demo_enterprise_holdout_{index:03d}",
                "source_case_id": item.get("id", f"enterprise_case_{index:03d}"),
                "source_dataset": str(dataset_path),
                "review_status": "pending",
                "question": str(item.get("question", "")),
                "expected_ir_stub": {
                    "intent_type": expected.get("intent_type"),
                    "metrics": expected.get("metrics", []),
                    "dimensions": expected.get("dimensions", []),
                    "strategy": expected.get("strategy"),
                },
                "metadata": {
                    "category": metadata.get("category", "enterprise_demo"),
                    "complexity": metadata.get("complexity", "L2"),
                    "source_layer": metadata.get("source_layer", "analytics"),
                    "requires_raw_cross_check": metadata.get("source_layer", "analytics") == "raw",
                },
                "review_template": {
                    "approved": False,
                    "question_ok": False,
                    "expected_ir_ok": False,
                    "sql_needed": False,
                    "notes": "",
                },
            }
            if reference_sql:
                candidate["reference_sql"] = reference_sql
            if item.get("reference_step_id"):
                candidate["reference_step_id"] = item.get("reference_step_id")
            candidates.append(candidate)

        if limit is not None:
            candidates = candidates[:limit]

        payload = {
            "dataset_path": str(dataset_path),
            "candidate_count": len(candidates),
            "candidates": candidates,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build reviewable holdout candidates from demo_enterprise suite."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_suite.json"
        ),
        help="Path to demo enterprise evaluation dataset JSON.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_holdout_candidates.json"
        ),
        help="Where to write candidate JSON.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional candidate limit.")
    args = parser.parse_args()

    payload = DemoEnterpriseHoldoutBuilder().build(
        dataset_path=Path(args.dataset),
        output_path=Path(args.output),
        limit=args.limit,
    )
    print(json.dumps({"candidate_count": payload["candidate_count"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
