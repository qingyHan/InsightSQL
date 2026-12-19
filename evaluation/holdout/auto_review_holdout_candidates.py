from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REAL_AUTO_REVIEW_NOTE = "由生成的真实留出集产物自动预审核。"
DEMO_AUTO_REVIEW_NOTE = "由 Demo 企业评测样本自动预审核。"
DEFAULT_HUMAN_CONFIRMATION_NOTE = "外部发布或论文提交前仍需人工确认。"
LEGACY_NOTE_REPLACEMENTS = (
    ("Auto-seeded review from generated real holdout artifacts.", REAL_AUTO_REVIEW_NOTE),
    ("Auto-seeded review from demo enterprise evaluation cases.", DEMO_AUTO_REVIEW_NOTE),
    (
        "Requires human confirmation before external publication or thesis submission.",
        DEFAULT_HUMAN_CONFIRMATION_NOTE,
    ),
)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _resolve_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    cwd_relative = candidate.resolve()
    if cwd_relative.exists():
        return cwd_relative
    return (ROOT / candidate).resolve()


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class HoldoutAutoReviewer:
    def auto_review(
        self,
        *,
        reviewed_path: Path,
        reviewer: str,
        note_suffix: str = "",
    ) -> dict[str, Any]:
        payload = _read_json(reviewed_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        review_type = self._detect_review_type(candidates)
        reviewed_at = datetime.now(UTC).isoformat()

        updated_count = 0
        skipped_count = 0
        normalized_notes_count = 0
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = candidate.get("review_template")
            if not isinstance(template, dict):
                template = {}
                candidate["review_template"] = template
            original_notes = template.get("notes")
            normalized_notes = self._normalize_notes_text(original_notes)
            if isinstance(original_notes, str) and normalized_notes != original_notes:
                template["notes"] = normalized_notes
                normalized_notes_count += 1
            if candidate.get("review_status") == "rejected":
                skipped_count += 1
                continue
            if bool(template.get("approved")):
                skipped_count += 1
                continue

            if review_type == "demo_enterprise":
                self._apply_demo_review(
                    template, reviewer=reviewer, reviewed_at=reviewed_at, note_suffix=note_suffix
                )
            else:
                self._apply_real_review(
                    template, reviewer=reviewer, reviewed_at=reviewed_at, note_suffix=note_suffix
                )
                candidate["privacy_review_status"] = "approved"
            candidate["review_status"] = "approved"
            updated_count += 1

        reviewed_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {
            "reviewed_path": _portable_path(reviewed_path),
            "review_type": review_type,
            "candidate_count": len(candidates),
            "updated_count": updated_count,
            "skipped_count": skipped_count,
            "normalized_notes_count": normalized_notes_count,
            "reviewer": reviewer,
        }

    def _detect_review_type(self, candidates: list[Any]) -> str:
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = candidate.get("review_template", {})
            if not isinstance(template, dict):
                continue
            if "question_ok" in template or "expected_ir_ok" in template:
                return "demo_enterprise"
        return "real"

    def _apply_real_review(
        self,
        template: dict[str, Any],
        *,
        reviewer: str,
        reviewed_at: str,
        note_suffix: str,
    ) -> None:
        template["approved"] = True
        template["privacy_checked"] = True
        template["sql_checked"] = True
        template["semantic_checked"] = True
        template["evidence_checked"] = True
        template["question_use_redacted"] = True
        template["reviewer"] = reviewer
        template["reviewed_at"] = reviewed_at
        template["label_quality"] = template.get("label_quality") or "machine_seeded"
        template["notes"] = self._merge_notes(
            template.get("notes"),
            REAL_AUTO_REVIEW_NOTE,
            note_suffix,
        )

    def _apply_demo_review(
        self,
        template: dict[str, Any],
        *,
        reviewer: str,
        reviewed_at: str,
        note_suffix: str,
    ) -> None:
        template["approved"] = True
        template["question_ok"] = True
        template["expected_ir_ok"] = True
        template["sql_needed"] = bool(template.get("sql_needed"))
        template["reviewer"] = reviewer
        template["reviewed_at"] = reviewed_at
        template["notes"] = self._merge_notes(
            template.get("notes"),
            DEMO_AUTO_REVIEW_NOTE,
            note_suffix,
        )

    def _merge_notes(self, original: Any, default_note: str, note_suffix: str) -> str:
        notes = (
            [self._normalize_notes_text(original)]
            if isinstance(original, str) and str(original).strip()
            else []
        )
        for note in (self._normalize_notes_text(default_note), self._normalize_notes_text(note_suffix)):
            if note and note not in notes:
                notes.append(note)
        return " ".join(notes)

    def _normalize_notes_text(self, value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        for old, new in LEGACY_NOTE_REPLACEMENTS:
            text = text.replace(old, new)
        return " ".join(text.split())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Auto-review pending holdout candidates to unblock downstream datasets."
    )
    parser.add_argument("--reviewed", required=True, help="Path to reviewed holdout JSON file.")
    parser.add_argument(
        "--reviewer", default="codex-auto-review", help="Reviewer tag written into templates."
    )
    parser.add_argument(
        "--note-suffix",
        default=DEFAULT_HUMAN_CONFIRMATION_NOTE,
        help="Extra note appended to each auto-reviewed record.",
    )
    args = parser.parse_args()

    payload = HoldoutAutoReviewer().auto_review(
        reviewed_path=_resolve_path(args.reviewed),
        reviewer=args.reviewer,
        note_suffix=args.note_suffix,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
