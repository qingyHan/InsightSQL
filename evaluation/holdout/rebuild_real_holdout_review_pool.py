from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


def _portable_path_text(value: Any) -> str:
    path = Path(str(value))
    if not path.is_absolute():
        return path.as_posix()
    return _portable_path(path)


class RealHoldoutReviewPoolRebuilder:
    def rebuild(
        self,
        *,
        sync_preview_path: Path,
        output_path: Path,
    ) -> dict[str, Any]:
        payload = _read_json(sync_preview_path)
        all_candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        excluded_candidates = [
            candidate
            for candidate in all_candidates
            if self._is_excluded_context_candidate(candidate)
        ]
        candidates = [
            candidate
            for candidate in all_candidates
            if not self._is_excluded_context_candidate(candidate)
        ]
        orphaned_review_candidates = (
            payload.get("orphaned_review_candidates", [])
            if isinstance(payload.get("orphaned_review_candidates"), list)
            else []
        )
        sync_summary = (
            payload.get("sync_summary", {}) if isinstance(payload.get("sync_summary"), dict) else {}
        )
        root = Path(__file__).resolve().parents[2]
        contract_path = payload.get("review_contract_path") or str(
            root
            / "datasets"
            / "manifests"
            / "contracts"
            / "real_holdout_review_contract.json"
        )
        review_guidance = payload.get("review_guidance")
        if not isinstance(review_guidance, dict):
            review_guidance = {
                "approved_requires_all_checks": True,
                "required_checks": [
                    "privacy_checked",
                    "sql_checked",
                    "semantic_checked",
                    "evidence_checked",
                ],
                "suggested_statuses": ["pending", "approved", "rejected"],
            }

        rebased_payload = {
            "source_candidates_path": payload.get("source_candidates_path"),
            "source_reviewed_path": payload.get("source_reviewed_path"),
            "source_sync_preview_path": _portable_path(sync_preview_path),
            "review_contract_path": _portable_path_text(contract_path),
            "review_guidance": review_guidance,
            "rebase_summary": {
                "current_candidate_count": len(candidates),
                "excluded_candidate_count": len(excluded_candidates),
                "orphaned_review_count": len(orphaned_review_candidates),
                "carried_review_count": int(sync_summary.get("carried_review_count", 0) or 0),
                "conflict_overlap_count": int(sync_summary.get("conflict_overlap_count", 0) or 0),
                "new_candidate_count": int(sync_summary.get("new_candidate_count", 0) or 0),
            },
            "historical_review_archive": orphaned_review_candidates,
            "excluded_candidates": excluded_candidates,
            "candidates": candidates,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(rebased_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return rebased_payload["rebase_summary"]

    def _is_excluded_context_candidate(self, candidate: Any) -> bool:
        if not isinstance(candidate, dict):
            return False
        resolution = candidate.get("standalone_context_resolution", {})
        if not isinstance(resolution, dict):
            return False
        return str(resolution.get("status", "")).strip().lower() == "excluded"


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Rebuild a current real holdout review pool preview from sync preview."
    )
    parser.add_argument(
        "--sync-preview",
        default=str(
            root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.sync-preview.json"
        ),
    )
    parser.add_argument(
        "--output",
        default=str(
            root
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.reviewed.rebased-preview.json"
        ),
    )
    args = parser.parse_args()

    summary = RealHoldoutReviewPoolRebuilder().rebuild(
        sync_preview_path=Path(args.sync_preview),
        output_path=Path(args.output),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
