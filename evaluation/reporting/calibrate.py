from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path(__file__).resolve().parents[1] / ".runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL", f"sqlite:///{(RUNTIME_DIR / 'system.db').as_posix()}"
)
os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")
os.environ.setdefault("INSIGHTSQL_DEFAULT_USER_ROLE", "admin")
os.environ.setdefault("INSIGHTSQL_SCHEDULER_ENABLED", "false")

from app.application.planning.service import (  # noqa: E402
    PlanningService,  # noqa: E402 - environment setup required before project imports
)
from app.application.understanding.service import (  # noqa: E402
    UnderstandingService,  # noqa: E402 - environment setup required before project imports
)
from app.models.semantic_schemas import (  # noqa: E402
    SemanticConfig,
)
from evaluation.datasets.demo_environment import (  # noqa: E402 - environment setup required before project imports
    DEFAULT_SCHEMA_SNAPSHOT,
    DEFAULT_SEMANTIC_CONFIG,
)


class DecompositionCalibrator:
    def __init__(self) -> None:
        self.understanding_service = UnderstandingService()
        self.planning_service = PlanningService()
        self.semantic = SemanticConfig.model_validate(DEFAULT_SEMANTIC_CONFIG)
        self.snapshot = DEFAULT_SCHEMA_SNAPSHOT

    def run(self, dataset_path: Path, *, output_path: Path | None = None) -> dict[str, Any]:
        dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
        if not isinstance(dataset, list):
            raise ValueError("校准数据集必须是 JSON 数组")

        case_reports: list[dict[str, Any]] = []
        for item in dataset:
            question = str(item.get("question", ""))
            expected_strategy = str(item.get("expected_strategy", "single_sql"))
            request, _, clarification_questions, _ = asyncio.run(
                self.understanding_service.analyze(question, self.semantic, self.snapshot)
            )
            if clarification_questions:
                continue
            grounded_context = self.planning_service.ground_schema(
                question, request, self.snapshot, self.semantic
            )
            plan = self.planning_service.build_query_plan(
                question, request, grounded_context, self.semantic
            )
            case_reports.append(
                {
                    "id": item.get("id"),
                    "question": question,
                    "expected_strategy": expected_strategy,
                    "predicted_strategy": plan.strategy,
                    "decomposition_score": plan.decomposition_score,
                    "route_score": plan.route_score,
                    "complexity": item.get("metadata", {}).get("complexity", "unknown"),
                    "category": item.get("metadata", {}).get("category", "unknown"),
                    "matched": plan.strategy == expected_strategy,
                }
            )

        thresholds = [1, 2, 3, 4]
        threshold_reports = {
            str(threshold): self._evaluate_threshold(case_reports, threshold)
            for threshold in thresholds
        }
        best_threshold = max(
            thresholds, key=lambda threshold: threshold_reports[str(threshold)]["accuracy"]
        )
        summary = {
            "case_count": len(case_reports),
            "best_threshold": best_threshold,
            "best_accuracy": threshold_reports[str(best_threshold)]["accuracy"],
            "actual_plan_accuracy": round(
                sum(1 for item in case_reports if item["matched"]) / max(len(case_reports), 1),
                4,
            ),
            "category_distribution": dict(
                sorted(Counter(item["category"] for item in case_reports).items())
            ),
        }
        report = {
            "dataset_path": str(dataset_path),
            "summary": summary,
            "threshold_reports": threshold_reports,
            "cases": case_reports,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return report

    def _evaluate_threshold(
        self, case_reports: list[dict[str, Any]], threshold: int
    ) -> dict[str, Any]:
        confusion = {
            "tp": 0,
            "tn": 0,
            "fp": 0,
            "fn": 0,
        }
        for item in case_reports:
            predicted = "multi_step" if item["decomposition_score"] >= threshold else "single_sql"
            expected = item["expected_strategy"]
            if predicted == "multi_step" and expected == "multi_step":
                confusion["tp"] += 1
            elif predicted == "single_sql" and expected == "single_sql":
                confusion["tn"] += 1
            elif predicted == "multi_step" and expected == "single_sql":
                confusion["fp"] += 1
            else:
                confusion["fn"] += 1

        total = max(len(case_reports), 1)
        accuracy = round((confusion["tp"] + confusion["tn"]) / total, 4)
        precision = round(confusion["tp"] / max(confusion["tp"] + confusion["fp"], 1), 4)
        recall = round(confusion["tp"] / max(confusion["tp"] + confusion["fn"], 1), 4)
        return {
            "threshold": threshold,
            "accuracy": accuracy,
            "precision": precision,
            "recall": recall,
            "confusion": confusion,
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calibrate the decomposition threshold on labeled local data."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "decomposition_calibration.json"
        ),
        help="Path to decomposition calibration dataset.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "backend"
            / "evaluation"
            / "reports"
            / "calibration-latest.json"
        ),
        help="Path to write calibration report JSON.",
    )
    args = parser.parse_args()

    calibrator = DecompositionCalibrator()
    report = calibrator.run(Path(args.dataset), output_path=Path(args.output))
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
