from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from evaluation.datasets.enterprise_demo_environment import (
    load_demo_enterprise_semantic_config,
    prepare_demo_enterprise_via_api,
)
from evaluation.runners.run import EvaluationRunner
from evaluation.runners.semantic_config import semantic_config_for_mode
from tests.utils.client import TestClient


class DemoEnterpriseEvaluationRunner(EvaluationRunner):
    def _prepare_environment(
        self,
        client: TestClient,
        *,
        mode: str,
        dataset_path: Path,
        environment: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del dataset_path, environment
        datasource = prepare_demo_enterprise_via_api(
            client,
            datasource_name=None,
            force_rebuild=False,
        )
        semantic_config = self._base_semantic_config(mode)
        # Preserve the enterprise semantic model for per-case overrides; the
        # parent runner otherwise uses the default demo semantic config.
        self._environment_semantic_base = copy.deepcopy(semantic_config)
        self._upsert_semantic_config(client, datasource["id"], semantic_config)
        return datasource

    def _base_semantic_config(self, mode: str) -> dict[str, Any]:
        return semantic_config_for_mode(load_demo_enterprise_semantic_config(), mode)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run evaluation on the complex demo enterprise analytics dataset."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_suite.json"
        ),
        help="Path to enterprise demo evaluation dataset JSON.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "evaluation"
            / "reports"
            / "demo-enterprise-eval-latest.json"
        ),
        help="Path to write enterprise demo evaluation report JSON.",
    )
    parser.add_argument(
        "--mode",
        default="full",
        choices=[
            "full",
            "semantic_minimal",
            "no_clarification",
            "no_grounding",
            "no_repair",
            "no_ir_compiler",
        ],
        help="Evaluation mode to run.",
    )
    args = parser.parse_args()

    runner = DemoEnterpriseEvaluationRunner()
    report = runner.run(Path(args.dataset), output_path=Path(args.output), mode=args.mode)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
