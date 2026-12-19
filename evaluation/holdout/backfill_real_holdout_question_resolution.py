from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER_PATTERN = re.compile(r"<[^<>]+>")
SOURCE_QUESTION_RESOLUTION_NOTE = (
    "已复用 reviewed candidate 中存量源问题，作为内部真实留出集评测输入。"
)
STANDALONE_CONTEXT_RESOLUTION_NOTE = (
    "已根据独立上下文修复结果，将门店和时间范围显式写回评测问题。"
)
LEGACY_QUESTION_RESOLUTION_NOTES = (
    (
        "Resolved from existing source question already stored in reviewed candidate for internal holdout evaluation.",
        SOURCE_QUESTION_RESOLUTION_NOTE,
    ),
    (
        "Resolved from standalone context by explicitly writing both store and time range back into the evaluation question.",
        STANDALONE_CONTEXT_RESOLUTION_NOTE,
    ),
)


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


class RealHoldoutQuestionResolutionBackfiller:
    def backfill(
        self,
        *,
        reviewed_path: Path,
        output_path: Path | None = None,
        reviewer: str = "codex-source-backfill",
    ) -> dict[str, Any]:
        payload = _read_json(reviewed_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        updated_count = 0
        skipped_existing_count = 0
        unresolved_count = 0
        normalized_notes_count = 0

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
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
            original_notes = question_resolution.get("notes")
            normalized_notes = self._normalize_notes_text(original_notes)
            if isinstance(original_notes, str) and normalized_notes != original_notes:
                question_resolution["notes"] = normalized_notes
                candidate["question_resolution"] = question_resolution
                normalized_notes_count += 1
            if not bool(template.get("approved")):
                continue
            evaluation_question = self._evaluation_question(candidate, template)
            if not PLACEHOLDER_PATTERN.search(evaluation_question):
                continue

            if self._has_resolution(question_resolution):
                skipped_existing_count += 1
                continue

            original_question = str(candidate.get("question", "")).strip()
            if not original_question or PLACEHOLDER_PATTERN.search(original_question):
                unresolved_count += 1
                continue

            candidate["question_resolution"] = {
                "resolution_status": "resolved",
                "resolved_question": original_question,
                "clarification_answers": {},
                "reviewer": reviewer,
                "reviewed_at": datetime.now(UTC).isoformat(),
                "notes": SOURCE_QUESTION_RESOLUTION_NOTE,
            }
            updated_count += 1

        target_path = output_path or reviewed_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {
            "reviewed_path": _portable_path(reviewed_path),
            "output_path": _portable_path(target_path),
            "candidate_count": len(candidates),
            "updated_count": updated_count,
            "skipped_existing_count": skipped_existing_count,
            "unresolved_count": unresolved_count,
            "normalized_notes_count": normalized_notes_count,
        }
        return summary

    def _evaluation_question(self, candidate: dict[str, Any], template: dict[str, Any]) -> str:
        if bool(template.get("question_use_redacted")):
            return str(candidate.get("question_redacted", "")).strip()
        return str(candidate.get("question", "")).strip()

    def _has_resolution(self, question_resolution: dict[str, Any]) -> bool:
        resolved_question = str(question_resolution.get("resolved_question", "")).strip()
        if resolved_question and not PLACEHOLDER_PATTERN.search(resolved_question):
            return True
        clarification_answers = question_resolution.get("clarification_answers")
        return isinstance(clarification_answers, dict) and bool(clarification_answers)

    def _normalize_notes_text(self, value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        for old, new in LEGACY_QUESTION_RESOLUTION_NOTES:
            text = text.replace(old, new)
        return " ".join(text.split())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill question_resolution for approved real holdout candidates."
    )
    parser.add_argument(
        "--reviewed",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.reviewed.json"
        ),
        help="Path to reviewed real holdout candidate JSON.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path. Defaults to overwriting the reviewed file.",
    )
    parser.add_argument(
        "--reviewer",
        default="codex-source-backfill",
        help="Reviewer label to stamp into question_resolution.",
    )
    args = parser.parse_args()

    summary = RealHoldoutQuestionResolutionBackfiller().backfill(
        reviewed_path=Path(args.reviewed),
        output_path=Path(args.output) if args.output else None,
        reviewer=args.reviewer,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
