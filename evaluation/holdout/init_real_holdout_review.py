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


class RealHoldoutReviewInitializer:
    def initialize(
        self,
        *,
        candidates_path: Path,
        output_path: Path,
    ) -> dict[str, Any]:
        payload = json.loads(candidates_path.read_text(encoding="utf-8"))
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        contract_path = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "manifests"
            / "contracts"
            / "real_holdout_review_contract.json"
        )
        enriched_candidates = [
            self._enrich_candidate(candidate)
            for candidate in candidates
            if isinstance(candidate, dict)
        ]
        template = {
            "source_candidates_path": _portable_path(candidates_path),
            "review_contract_path": _portable_path(contract_path),
            "review_guidance": {
                "approved_requires_all_checks": True,
                "required_checks": [
                    "privacy_checked",
                    "sql_checked",
                    "semantic_checked",
                    "evidence_checked",
                ],
                "suggested_statuses": ["pending", "approved", "rejected"],
            },
            "candidates": enriched_candidates,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "candidate_count": len(enriched_candidates),
            "output_path": _portable_path(output_path),
        }

    def _enrich_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        candidate = dict(candidate)
        candidate.setdefault("review_status", "pending")
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        review_template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        review_template.setdefault("approved", False)
        review_template.setdefault("privacy_checked", False)
        review_template.setdefault("sql_checked", False)
        review_template.setdefault("semantic_checked", False)
        review_template.setdefault("evidence_checked", False)
        review_template.setdefault("question_use_redacted", True)
        review_template.setdefault("notes", "")
        review_template.setdefault("reviewer", "")
        review_template.setdefault("reviewed_at", "")
        review_template.setdefault("rejection_reason", "")
        review_template.setdefault("label_quality", "pending")
        review_template.setdefault("risk_level", metadata.get("risk_level", "standard"))
        review_template.setdefault(
            "checklist",
            [
                "问题文本无明显隐私泄漏",
                "目标 IR 与问题语义一致",
                "SQL 草案与口径基本合理",
                "洞察摘要没有明显幻觉或越权字段",
            ],
        )
        candidate["review_template"] = review_template
        return candidate


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Initialize a reviewed real holdout file from raw candidates."
    )
    parser.add_argument(
        "--candidates",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.json"
        ),
        help="Path to raw real holdout candidates.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.reviewed.json"
        ),
        help="Where to write the reviewable candidate file.",
    )
    args = parser.parse_args()

    payload = RealHoldoutReviewInitializer().initialize(
        candidates_path=Path(args.candidates),
        output_path=Path(args.output),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
