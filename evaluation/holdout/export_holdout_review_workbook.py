from __future__ import annotations

import argparse
import csv
import json
import os
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER_PATTERN = re.compile(r"<[^<>]+>")
HUMAN_NOTE_REPLACEMENTS = (
    (" target_ir ", "目标语义结构"),
    ("target_ir", "目标语义结构"),
)


def _read_reviewed(path: Path) -> dict[str, Any]:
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


class HoldoutReviewWorkbookExporter:
    def export(
        self, *, reviewed_path: Path, output_dir: Path, output_stem: str | None = None
    ) -> dict[str, Any]:
        payload = _read_reviewed(reviewed_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        review_type = self._detect_review_type(candidates)
        output_dir.mkdir(parents=True, exist_ok=True)

        stem = output_stem or f"{review_type}_holdout_review_workbook"
        csv_path = output_dir / f"{stem}.csv"
        manifest_path = output_dir / f"{stem}_manifest.json"
        rows = [
            self._to_row(candidate, review_type)
            for candidate in candidates
            if isinstance(candidate, dict)
        ]
        fieldnames = (
            sorted({key for row in rows for key in row.keys()})
            if rows
            else self._default_fields(review_type)
        )
        with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

        summary = {
            "review_type": review_type,
            "candidate_count": len(rows),
            "pending_count": sum(1 for row in rows if row.get("review_status") == "pending"),
            "approved_marked_count": sum(1 for row in rows if row.get("approved") == "true"),
            "needs_concretization_count": sum(
                1 for row in rows if row.get("needs_concretization") == "true"
            ),
            "resolved_concretization_count": sum(
                1 for row in rows if row.get("resolution_status") == "resolved"
            ),
            "clarification_seed_count": sum(
                1 for row in rows if row.get("clarification_answers_json")
            ),
            "output_csv_path": _portable_path(csv_path),
            "source_reviewed_path": _portable_path(reviewed_path),
        }
        manifest_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return summary

    def _detect_review_type(self, candidates: list[Any]) -> str:
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = candidate.get("review_template", {})
            if not isinstance(template, dict):
                continue
            if "question_ok" in template or "expected_ir_ok" in template:
                return "demo_enterprise"
            if "privacy_checked" in template or "semantic_checked" in template:
                return "real"
        return "unknown"

    def _to_row(self, candidate: dict[str, Any], review_type: str) -> dict[str, str]:
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        question_resolution = (
            candidate.get("question_resolution", {})
            if isinstance(candidate.get("question_resolution"), dict)
            else {}
        )
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        standalone_context_resolution = (
            candidate.get("standalone_context_resolution", {})
            if isinstance(candidate.get("standalone_context_resolution"), dict)
            else {}
        )
        question = str(candidate.get("question", ""))
        question_redacted = str(candidate.get("question_redacted", ""))
        evaluation_question = (
            question_redacted if bool(template.get("question_use_redacted")) else question
        )
        placeholder_count = self._placeholder_count(evaluation_question)
        resolved_question = str(question_resolution.get("resolved_question", "")).strip()
        clarification_answers = (
            question_resolution.get("clarification_answers")
            if isinstance(question_resolution.get("clarification_answers"), dict)
            else {}
        )
        needs_concretization = (
            placeholder_count > 0 and not resolved_question and not clarification_answers
        )
        base_row = {
            "candidate_id": str(candidate.get("candidate_id", "")),
            "review_status": str(candidate.get("review_status", "pending")),
            "question": question,
            "question_redacted": question_redacted,
            "approved": str(bool(template.get("approved"))).lower(),
            "reviewer": str(template.get("reviewer", "")),
            "reviewed_at": str(template.get("reviewed_at", "")),
            "notes": self._human_note(template.get("notes", "")),
            "source_provider": str(metadata.get("provider", "")),
            "source_model": str(metadata.get("model", "")),
        }
        if review_type == "demo_enterprise":
            base_row.update(
                {
                    "question_ok": str(bool(template.get("question_ok"))).lower(),
                    "expected_ir_ok": str(bool(template.get("expected_ir_ok"))).lower(),
                    "sql_needed": str(bool(template.get("sql_needed"))).lower(),
                    "source_case_id": str(candidate.get("source_case_id", "")),
                    "complexity": str(metadata.get("complexity", "")),
                    "source_layer": str(metadata.get("source_layer", "")),
                }
            )
            return base_row

        base_row.update(
            {
                "privacy_checked": str(bool(template.get("privacy_checked"))).lower(),
                "sql_checked": str(bool(template.get("sql_checked"))).lower(),
                "semantic_checked": str(bool(template.get("semantic_checked"))).lower(),
                "evidence_checked": str(bool(template.get("evidence_checked"))).lower(),
                "question_use_redacted": str(bool(template.get("question_use_redacted"))).lower(),
                "evaluation_question": evaluation_question,
                "placeholder_count": str(placeholder_count),
                "needs_concretization": str(needs_concretization).lower(),
                "suggested_question_for_eval": question if placeholder_count > 0 else "",
                "resolution_status": str(
                    question_resolution.get(
                        "resolution_status", "pending" if placeholder_count > 0 else "not_needed"
                    )
                ),
                "resolved_question": resolved_question,
                "clarification_answers_json": self._json_cell(clarification_answers),
                "resolution_reviewer": str(question_resolution.get("reviewer", "")),
                "resolution_reviewed_at": str(question_resolution.get("reviewed_at", "")),
                "resolution_notes": self._human_note(question_resolution.get("notes", "")),
                "standalone_context_status": str(standalone_context_resolution.get("status", "")),
                "standalone_context_resolved_question": str(
                    standalone_context_resolution.get("resolved_question", "")
                ),
                "standalone_context_notes": self._human_note(
                    standalone_context_resolution.get("notes", "")
                ),
                "label_quality": str(template.get("label_quality", "")),
                "risk_level": str(template.get("risk_level", "")),
                "rejection_reason": str(template.get("rejection_reason", "")),
            }
        )
        return base_row

    def _default_fields(self, review_type: str) -> list[str]:
        if review_type == "demo_enterprise":
            return [
                "candidate_id",
                "review_status",
                "question",
                "approved",
                "question_ok",
                "expected_ir_ok",
                "sql_needed",
                "reviewer",
                "reviewed_at",
                "notes",
            ]
        return [
            "candidate_id",
            "review_status",
            "question",
            "question_redacted",
            "evaluation_question",
            "approved",
            "privacy_checked",
            "sql_checked",
            "semantic_checked",
            "evidence_checked",
            "placeholder_count",
            "needs_concretization",
            "suggested_question_for_eval",
            "resolution_status",
            "resolved_question",
            "clarification_answers_json",
            "resolution_reviewer",
            "resolution_reviewed_at",
            "resolution_notes",
            "standalone_context_status",
            "standalone_context_resolved_question",
            "standalone_context_notes",
            "reviewer",
            "reviewed_at",
            "notes",
        ]

    def _placeholder_count(self, question: str) -> int:
        if not question.strip():
            return 0
        return len(PLACEHOLDER_PATTERN.findall(question))

    def _json_cell(self, payload: Any) -> str:
        if not payload:
            return ""
        return json.dumps(payload, ensure_ascii=False)

    def _human_note(self, value: Any) -> str:
        text = str(value or "")
        for old, new in HUMAN_NOTE_REPLACEMENTS:
            text = text.replace(old, new)
        return text


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export reviewed holdout JSON into a reviewer-friendly CSV workbook."
    )
    parser.add_argument("--reviewed", required=True, help="Path to reviewed holdout JSON.")
    parser.add_argument(
        "--output-dir", required=True, help="Directory to write workbook CSV and manifest."
    )
    parser.add_argument(
        "--output-stem", default=None, help="Optional filename stem without extension."
    )
    args = parser.parse_args()

    summary = HoldoutReviewWorkbookExporter().export(
        reviewed_path=Path(args.reviewed),
        output_dir=Path(args.output_dir),
        output_stem=args.output_stem,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
