from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _read_candidates(path: Path) -> dict[str, Any]:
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


class RealHoldoutContextCleanupApplier:
    def apply(self, *, candidates_path: Path, queue_path: Path) -> dict[str, Any]:
        payload = _read_candidates(candidates_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        queue_rows = self._read_queue_rows(queue_path)
        queue_by_candidate_id = {
            str(row.get("candidate_id", "")).strip(): row
            for row in queue_rows
            if str(row.get("candidate_id", "")).strip()
        }

        updated_count = 0
        resolved_count = 0
        excluded_count = 0
        invalid_rows: list[dict[str, Any]] = []
        untouched_candidate_count = 0

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            candidate_id = str(candidate.get("candidate_id", "")).strip()
            row = queue_by_candidate_id.get(candidate_id)
            if row is None:
                untouched_candidate_count += 1
                continue

            resolution = self._apply_row(candidate, row)
            if resolution["updated"]:
                updated_count += 1
            if resolution["status"] == "resolved":
                resolved_count += 1
            elif resolution["status"] == "excluded":
                excluded_count += 1
            if resolution["error"]:
                invalid_rows.append(
                    {
                        "candidate_id": candidate_id,
                        "error": resolution["error"],
                    }
                )

        candidates_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {
            "candidate_count": len([item for item in candidates if isinstance(item, dict)]),
            "queue_row_count": len(queue_rows),
            "updated_count": updated_count,
            "resolved_count": resolved_count,
            "excluded_count": excluded_count,
            "untouched_candidate_count": untouched_candidate_count,
            "invalid_row_count": len(invalid_rows),
            "invalid_rows": invalid_rows,
            "candidates_path": _portable_path(candidates_path),
            "queue_path": _portable_path(queue_path),
        }

    def _read_queue_rows(self, queue_path: Path) -> list[dict[str, str]]:
        if not queue_path.exists():
            return []
        with queue_path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]

    def _apply_row(self, candidate: dict[str, Any], row: dict[str, str]) -> dict[str, Any]:
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        implicit_values = metadata.get("implicit_literal_focus_values")
        if not isinstance(implicit_values, list):
            implicit_values = []

        cleanup_status = str(row.get("cleanup_status", "")).strip().lower()
        cleanup_action = str(row.get("cleanup_action", "")).strip() or "rewrite_question_or_exclude"
        resolved_question = str(row.get("resolved_question", "")).strip()
        cleanup_notes = str(row.get("cleanup_notes", "")).strip()
        current_resolution = (
            candidate.get("standalone_context_resolution", {})
            if isinstance(candidate.get("standalone_context_resolution"), dict)
            else {}
        )

        result = {
            "updated": False,
            "status": cleanup_status or str(current_resolution.get("status", "")),
            "error": "",
        }
        if cleanup_status in ("", "pending"):
            return result
        if cleanup_status == "excluded":
            candidate["standalone_context_resolution"] = {
                "status": "excluded",
                "cleanup_action": cleanup_action,
                "resolved_question": "",
                "notes": cleanup_notes,
                "updated_at": datetime.now(UTC).isoformat(),
            }
            result["updated"] = True
            result["status"] = "excluded"
            return result
        if cleanup_status != "resolved":
            result["error"] = f"unsupported cleanup_status={cleanup_status}"
            return result
        if not resolved_question:
            result["error"] = "resolved cleanup_status requires non-empty resolved_question"
            return result
        missing_values = [
            value for value in implicit_values if value and value not in resolved_question
        ]
        if missing_values:
            result["error"] = f"resolved_question missing implicit values: {missing_values}"
            return result
        candidate["standalone_context_resolution"] = {
            "status": "resolved",
            "cleanup_action": cleanup_action,
            "resolved_question": resolved_question,
            "notes": cleanup_notes,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        result["updated"] = True
        result["status"] = "resolved"
        return result


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Apply real holdout context cleanup queue results back to candidate JSON."
    )
    parser.add_argument(
        "--candidates",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.json"),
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
    args = parser.parse_args()

    payload = RealHoldoutContextCleanupApplier().apply(
        candidates_path=Path(args.candidates),
        queue_path=Path(args.queue),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
