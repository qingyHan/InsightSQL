from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


class RealHoldoutContextCleanupSuggestionPromoter:
    def promote(self, *, queue_path: Path, suggestions_path: Path) -> dict[str, Any]:
        queue_rows = self._read_csv_rows(queue_path)
        suggestion_rows = self._read_csv_rows(suggestions_path)
        suggestion_by_candidate_id = {
            str(row.get("candidate_id", "")).strip(): row
            for row in suggestion_rows
            if str(row.get("candidate_id", "")).strip()
        }

        promoted_resolved_count = 0
        promoted_excluded_count = 0
        untouched_count = 0

        for row in queue_rows:
            candidate_id = str(row.get("candidate_id", "")).strip()
            suggestion = suggestion_by_candidate_id.get(candidate_id)
            cleanup_status = str(row.get("cleanup_status", "")).strip().lower()
            if cleanup_status and cleanup_status != "pending":
                untouched_count += 1
                continue
            if suggestion is None:
                untouched_count += 1
                continue
            suggested_status = str(suggestion.get("suggested_cleanup_status", "")).strip().lower()
            if suggested_status not in {"resolved", "excluded"}:
                untouched_count += 1
                continue
            row["cleanup_status"] = suggested_status
            row["cleanup_notes"] = str(suggestion.get("suggestion_reason", "")).strip()
            if suggested_status == "resolved":
                row["resolved_question"] = str(
                    suggestion.get("suggested_resolved_question", "")
                ).strip()
                promoted_resolved_count += 1
            else:
                row["resolved_question"] = ""
                promoted_excluded_count += 1

        fieldnames = list(queue_rows[0].keys()) if queue_rows else []
        with queue_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(queue_rows)

        return {
            "queue_path": _portable_path(queue_path),
            "suggestions_path": _portable_path(suggestions_path),
            "row_count": len(queue_rows),
            "promoted_resolved_count": promoted_resolved_count,
            "promoted_excluded_count": promoted_excluded_count,
            "untouched_count": untouched_count,
        }

    def _read_csv_rows(self, path: Path) -> list[dict[str, str]]:
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Promote cleanup suggestions into the real holdout cleanup queue."
    )
    parser.add_argument(
        "--queue",
        default=str(
            root
            / "datasets"
            / "labels"
            / "real_holdout"
            / "real_holdout_context_cleanup_queue.csv"
        ),
    )
    parser.add_argument(
        "--suggestions",
        default=str(
            root
            / "datasets"
            / "labels"
            / "real_holdout"
            / "real_holdout_context_cleanup_suggestions.csv"
        ),
    )
    args = parser.parse_args()

    payload = RealHoldoutContextCleanupSuggestionPromoter().promote(
        queue_path=Path(args.queue),
        suggestions_path=Path(args.suggestions),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
