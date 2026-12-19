from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class DemoEnterpriseHoldoutReviewInitializer:
    def initialize(
        self,
        *,
        candidates_path: Path,
        output_path: Path,
    ) -> dict[str, Any]:
        payload = json.loads(candidates_path.read_text(encoding="utf-8"))
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = candidate.get("review_template")
            if not isinstance(template, dict):
                template = {}
            template.setdefault("approved", False)
            template.setdefault("question_ok", False)
            template.setdefault("expected_ir_ok", False)
            template.setdefault("sql_needed", False)
            template.setdefault("notes", "")
            template.setdefault("reviewer", "")
            template.setdefault("reviewed_at", "")
            candidate["review_template"] = template
        template = {
            "source_candidates_path": _portable_path(candidates_path),
            "review_contract_path": _portable_path(
                Path(__file__).resolve().parents[2]
                / "data"
                / "manifests"
                / "contracts"
                / "demo_enterprise_holdout_review_contract.json"
            ),
            "review_guidance": "demo_enterprise holdout 用于评测 IR 与策略是否与预期一致；通过样本需至少确认 question_ok 与 expected_ir_ok。",
            "candidates": candidates,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "candidate_count": len(candidates),
            "output_path": _portable_path(output_path),
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Initialize a reviewed demo enterprise holdout file from raw candidates."
    )
    parser.add_argument(
        "--candidates",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_holdout_candidates.json"
        ),
        help="Path to raw demo enterprise holdout candidates.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_holdout_candidates.reviewed.json"
        ),
        help="Where to write the reviewable candidate file.",
    )
    args = parser.parse_args()

    payload = DemoEnterpriseHoldoutReviewInitializer().initialize(
        candidates_path=Path(args.candidates),
        output_path=Path(args.output),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
