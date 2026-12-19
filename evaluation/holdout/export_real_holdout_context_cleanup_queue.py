from __future__ import annotations

import argparse
import csv
import json
import os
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


class RealHoldoutContextCleanupQueueExporter:
    def export(self, *, candidates_path: Path, output_dir: Path) -> dict[str, Any]:
        payload = _read_candidates(candidates_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        csv_path = output_dir / "real_holdout_context_cleanup_queue.csv"
        manifest_path = output_dir / "real_holdout_context_cleanup_queue_manifest.json"
        existing_rows = self._read_existing_rows(csv_path)
        rows = [
            self._to_row(
                candidate,
                existing_row=existing_rows.get(str(candidate.get("candidate_id", "")).strip()),
            )
            for candidate in candidates
            if self._needs_cleanup(candidate)
        ]
        fieldnames = (
            sorted({key for row in rows for key in row.keys()}) if rows else self._default_fields()
        )

        with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        summary = {
            "candidate_count": len(rows),
            "unique_question_count": len(
                {row["question_normalized"] for row in rows if row.get("question_normalized")}
            ),
            "high_priority_count": sum(1 for row in rows if row.get("review_priority") == "high"),
            "medium_priority_count": sum(
                1 for row in rows if row.get("review_priority") == "medium"
            ),
            "pending_count": sum(
                1
                for row in rows
                if str(row.get("cleanup_status", "")).strip().lower() in {"", "pending"}
            ),
            "resolved_count": sum(
                1
                for row in rows
                if str(row.get("cleanup_status", "")).strip().lower() == "resolved"
            ),
            "excluded_count": sum(
                1
                for row in rows
                if str(row.get("cleanup_status", "")).strip().lower() == "excluded"
            ),
            "output_csv_path": _portable_path(csv_path),
            "source_candidates_path": _portable_path(candidates_path),
        }
        manifest_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return summary

    def _read_existing_rows(self, csv_path: Path) -> dict[str, dict[str, str]]:
        if not csv_path.exists():
            return {}
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = [dict(row) for row in csv.DictReader(handle)]
        return {
            str(row.get("candidate_id", "")).strip(): row
            for row in rows
            if str(row.get("candidate_id", "")).strip()
        }

    def _needs_cleanup(self, candidate: Any) -> bool:
        if not isinstance(candidate, dict):
            return False
        metadata = candidate.get("metadata", {})
        if not isinstance(metadata, dict):
            return False
        return bool(metadata.get("requires_standalone_context_resolution"))

    def _to_row(
        self, candidate: dict[str, Any], *, existing_row: dict[str, str] | None = None
    ) -> dict[str, str]:
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        implicit_values = metadata.get("implicit_literal_focus_values")
        if not isinstance(implicit_values, list):
            implicit_values = []
        literal_values = metadata.get("literal_focus_values")
        if not isinstance(literal_values, list):
            literal_values = []
        row = {
            "candidate_id": str(candidate.get("candidate_id", "")),
            "source_session_id": str(candidate.get("source_session_id", "")),
            "question": str(candidate.get("question", "")),
            "question_normalized": str(candidate.get("question_normalized", "")),
            "source_provider": str(metadata.get("provider", "")),
            "source_model": str(metadata.get("model", "")),
            "duplicate_group_id": str(metadata.get("duplicate_group_id", "")),
            "duplicate_group_size": str(metadata.get("duplicate_group_size", "")),
            "duplicate_rank": str(metadata.get("duplicate_rank", "")),
            "review_priority": str(metadata.get("review_priority", "")),
            "implicit_literal_focus_values_json": self._json_cell(implicit_values),
            "literal_focus_values_json": self._json_cell(literal_values),
            "cleanup_action": "rewrite_question_or_exclude",
            "cleanup_status": "pending",
            "resolved_question": "",
            "cleanup_notes": "",
        }
        if existing_row:
            preserved_fields = {
                key: value
                for key, value in existing_row.items()
                if key not in row
                or key in {"cleanup_action", "cleanup_status", "resolved_question", "cleanup_notes"}
            }
            row.update({key: value for key, value in preserved_fields.items() if value is not None})
        return row

    def _default_fields(self) -> list[str]:
        return [
            "candidate_id",
            "source_session_id",
            "question",
            "question_normalized",
            "source_provider",
            "source_model",
            "duplicate_group_id",
            "duplicate_group_size",
            "duplicate_rank",
            "review_priority",
            "implicit_literal_focus_values_json",
            "literal_focus_values_json",
            "cleanup_action",
            "cleanup_status",
            "resolved_question",
            "cleanup_notes",
        ]

    def _json_cell(self, payload: Any) -> str:
        if not payload:
            return ""
        return json.dumps(payload, ensure_ascii=False)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Export real holdout candidates requiring standalone-context cleanup."
    )
    parser.add_argument(
        "--candidates",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.json"),
        help="Path to real holdout candidate JSON.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(root / "datasets" / "labels" / "real_holdout"),
        help="Directory to write cleanup queue CSV and manifest.",
    )
    args = parser.parse_args()

    summary = RealHoldoutContextCleanupQueueExporter().export(
        candidates_path=Path(args.candidates),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
