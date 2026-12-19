from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _normalize_question(question: str) -> str:
    normalized = question.strip().replace("？", "?")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.rstrip("?").strip()


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class RealHoldoutReviewedDeduper:
    def dedupe(
        self,
        *,
        reviewed_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        payload = _read_json(reviewed_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )

        approved_groups: dict[str, list[dict[str, Any]]] = {}
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = (
                candidate.get("review_template", {})
                if isinstance(candidate.get("review_template"), dict)
                else {}
            )
            duplicate_resolution = (
                candidate.get("duplicate_resolution", {})
                if isinstance(candidate.get("duplicate_resolution"), dict)
                else {}
            )
            is_duplicate_archive = (
                str(duplicate_resolution.get("status", "")).strip().lower() == "archived_duplicate"
            )
            if not bool(template.get("approved")) and not is_duplicate_archive:
                continue
            key = _normalize_question(self._effective_evaluation_question(candidate))
            if not key:
                continue
            approved_groups.setdefault(key, []).append(candidate)

        archived_candidates: list[dict[str, Any]] = []
        duplicate_group_count = 0
        archived_candidate_count = 0

        for normalized_question, group in approved_groups.items():
            if len(group) <= 1:
                continue
            duplicate_group_count += 1
            canonical = sorted(group, key=self._canonical_sort_key)[0]
            canonical_id = str(canonical.get("candidate_id", ""))
            self._promote_canonical_candidate(canonical)
            for duplicate in group:
                if duplicate is canonical:
                    continue
                archived_candidates.append(
                    {
                        "candidate_id": str(duplicate.get("candidate_id", "")),
                        "canonical_candidate_id": canonical_id,
                        "normalized_question": normalized_question,
                        "question": self._effective_evaluation_question(duplicate),
                    }
                )
                self._archive_duplicate_candidate(
                    candidate=duplicate,
                    canonical_candidate=canonical,
                    normalized_question=normalized_question,
                )
                archived_candidate_count += 1

        output_payload = (
            json.loads(json.dumps(payload, ensure_ascii=False))
            if payload
            else {"candidates": candidates}
        )
        output_payload["dedupe_summary"] = {
            "duplicate_group_count": duplicate_group_count,
            "archived_candidate_count": archived_candidate_count,
            "approved_candidate_count_after": sum(
                1
                for candidate in candidates
                if isinstance(candidate, dict)
                and bool(
                    (
                        (candidate.get("review_template") or {})
                        if isinstance(candidate.get("review_template"), dict)
                        else {}
                    ).get("approved")
                )
            ),
        }
        if archived_candidates:
            history = output_payload.get("duplicate_archive", [])
            if not isinstance(history, list):
                history = []
            history.extend(archived_candidates)
            output_payload["duplicate_archive"] = history

        target_path = output_path or reviewed_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps(output_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        return {
            "reviewed_path": _portable_path(reviewed_path),
            "output_path": _portable_path(target_path),
            "duplicate_group_count": duplicate_group_count,
            "archived_candidate_count": archived_candidate_count,
            "approved_candidate_count_after": output_payload["dedupe_summary"][
                "approved_candidate_count_after"
            ],
        }

    def _effective_evaluation_question(self, candidate: dict[str, Any]) -> str:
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
        resolved_question = str(question_resolution.get("resolved_question", "")).strip()
        if resolved_question:
            return resolved_question
        if bool(template.get("question_use_redacted")):
            return str(candidate.get("question_redacted", "")).strip()
        return str(candidate.get("question", "")).strip()

    def _canonical_sort_key(self, candidate: dict[str, Any]) -> tuple[int, int, str]:
        semantic_rank = -self._semantic_alignment_score(candidate)
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        reviewed_at_rank = -self._sortable_timestamp(str(template.get("reviewed_at", "")))
        created_at_rank = -self._sortable_timestamp(str(metadata.get("created_at", "")))
        candidate_id = str(candidate.get("candidate_id", ""))
        return (semantic_rank, reviewed_at_rank, created_at_rank, candidate_id)

    def _sortable_timestamp(self, raw_value: str) -> int:
        value = raw_value.strip()
        if not value:
            return 0
        normalized = value.replace("Z", "+00:00")
        try:
            return int(datetime.fromisoformat(normalized).timestamp())
        except ValueError:
            digits = re.sub(r"\D", "", value)
            return int(digits) if digits else 0

    def _archive_duplicate_candidate(
        self,
        *,
        candidate: dict[str, Any],
        canonical_candidate: dict[str, Any],
        normalized_question: str,
    ) -> None:
        candidate["review_status"] = "rejected"
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        note_prefix = f"[duplicate-archived -> {canonical_candidate.get('candidate_id')}] "
        existing_notes = str(template.get("notes", ""))
        if note_prefix not in existing_notes:
            template["notes"] = f"{note_prefix}{existing_notes}".strip()
        template["approved"] = False
        candidate["review_template"] = template
        candidate["duplicate_resolution"] = {
            "status": "archived_duplicate",
            "canonical_candidate_id": str(canonical_candidate.get("candidate_id", "")),
            "canonical_question": self._effective_evaluation_question(canonical_candidate),
            "normalized_question": normalized_question,
            "archived_at": datetime.now(UTC).isoformat(),
        }

    def _promote_canonical_candidate(self, candidate: dict[str, Any]) -> None:
        candidate["review_status"] = "approved"
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        template["approved"] = True
        existing_notes = str(template.get("notes", ""))
        template["notes"] = re.sub(
            r"^\[duplicate-archived -> [^\]]+\]\s*", "", existing_notes
        ).strip()
        candidate["review_template"] = template
        if "duplicate_resolution" in candidate:
            candidate.pop("duplicate_resolution", None)

    def _semantic_alignment_score(self, candidate: dict[str, Any]) -> int:
        question = self._effective_evaluation_question(candidate)
        target_ir = (
            candidate.get("target_ir", {}) if isinstance(candidate.get("target_ir"), dict) else {}
        )
        score = 0
        for metric in target_ir.get("metrics", []):
            if self._term_matches_question(str(metric), question):
                score += 1
        for dimension in target_ir.get("dimensions", []):
            if self._term_matches_question(str(dimension), question):
                score += 2
        return score

    def _term_matches_question(self, term: str, question: str) -> bool:
        normalized_term = term.strip()
        normalized_question = question.strip()
        if not normalized_term or not normalized_question:
            return False
        synonyms = {
            "门店": ["门店", "店"],
            "品类": ["品类", "类别"],
            "一级品类": ["一级品类", "品类", "类别"],
            "二级品类": ["二级品类", "品类", "类别"],
            "客户等级": ["客户等级", "会员等级"],
            "渠道": ["渠道"],
            "区域": ["区域", "大区"],
            "营收": ["营收", "销售额", "收入"],
            "毛利": ["毛利", "利润"],
            "毛利率": ["毛利率"],
        }
        candidates = synonyms.get(normalized_term, [normalized_term])
        return any(item and item in normalized_question for item in candidates)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Archive duplicate approved real holdout reviewed candidates."
    )
    parser.add_argument(
        "--reviewed",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json"),
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path. Defaults to in-place update.",
    )
    args = parser.parse_args()

    summary = RealHoldoutReviewedDeduper().dedupe(
        reviewed_path=Path(args.reviewed),
        output_path=Path(args.output) if args.output else None,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
