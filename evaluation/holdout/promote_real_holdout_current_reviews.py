from __future__ import annotations

import argparse
import json
import os
import re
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


def _portable_metadata_path(value: Any) -> str:
    text = str(value or "").strip().replace("\\", "/")
    if text.startswith("../configs/"):
        text = text[3:]
    if text.startswith("./"):
        text = text[2:]
    if not text:
        return ""
    candidate = Path(text)
    if candidate.is_absolute():
        return _portable_path(candidate)
    return candidate.as_posix()


class RealHoldoutCurrentReviewPromoter:
    def promote(
        self,
        *,
        historical_reviewed_path: Path,
        current_reviewed_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        historical_payload = _read_json(historical_reviewed_path)
        current_payload = _read_json(current_reviewed_path)

        historical_candidates = (
            historical_payload.get("candidates", [])
            if isinstance(historical_payload.get("candidates"), list)
            else []
        )
        current_candidates = (
            current_payload.get("candidates", [])
            if isinstance(current_payload.get("candidates"), list)
            else []
        )

        merged_candidates: list[dict[str, Any]] = [
            candidate for candidate in historical_candidates if isinstance(candidate, dict)
        ]
        merged_index = {
            str(candidate.get("candidate_id", "")): index
            for index, candidate in enumerate(merged_candidates)
            if str(candidate.get("candidate_id", "")).strip()
        }
        merged_semantic_index = {
            self._semantic_key(candidate): index
            for index, candidate in enumerate(merged_candidates)
            if self._semantic_key(candidate)
        }

        promoted_count = 0
        approved_promoted_count = 0
        rejected_promoted_count = 0
        skipped_pending_count = 0
        collision_renamed_count = 0

        for candidate in current_candidates:
            if not isinstance(candidate, dict):
                continue
            candidate_id = str(candidate.get("candidate_id", "")).strip()
            if not candidate_id:
                continue

            review_template = (
                candidate.get("review_template", {})
                if isinstance(candidate.get("review_template"), dict)
                else {}
            )
            review_status = str(candidate.get("review_status", "pending")).strip() or "pending"
            has_decision = review_status == "rejected" or bool(review_template.get("approved"))
            if not has_decision:
                skipped_pending_count += 1
                continue

            promoted_candidate = json.loads(json.dumps(candidate, ensure_ascii=False))
            semantic_key = self._semantic_key(promoted_candidate)
            existing_index = merged_index.get(candidate_id)
            if existing_index is not None:
                existing_candidate = merged_candidates[existing_index]
                if self._semantic_key(existing_candidate) != semantic_key:
                    candidate_id = self._allocate_candidate_id(
                        base_candidate_id=candidate_id,
                        merged_index=merged_index,
                    )
                    promoted_candidate["candidate_id"] = candidate_id
                    promotion_metadata = (
                        promoted_candidate.get("promotion_metadata", {})
                        if isinstance(promoted_candidate.get("promotion_metadata"), dict)
                        else {}
                    )
                    promotion_metadata["source_current_candidate_id"] = str(
                        candidate.get("candidate_id", "")
                    )
                    promotion_metadata["collision_strategy"] = "candidate_id_renamed"
                    promoted_candidate["promotion_metadata"] = promotion_metadata
                    collision_renamed_count += 1
                    existing_index = None

            if existing_index is None and semantic_key:
                semantic_match_index = merged_semantic_index.get(semantic_key)
                if semantic_match_index is not None:
                    existing_index = semantic_match_index

            if existing_index is None:
                merged_index[candidate_id] = len(merged_candidates)
                merged_candidates.append(promoted_candidate)
            else:
                merged_candidates[existing_index] = promoted_candidate
                merged_index[candidate_id] = existing_index
            merged_semantic_index[self._semantic_key(promoted_candidate)] = merged_index[
                candidate_id
            ]

            promoted_count += 1
            if review_status == "rejected":
                rejected_promoted_count += 1
            elif bool(review_template.get("approved")):
                approved_promoted_count += 1

        output_payload = {
            **historical_payload,
            "source_candidates_path": _portable_metadata_path(
                historical_payload.get("source_candidates_path")
            ),
            "source_current_reviewed_path": _portable_path(current_reviewed_path),
            "candidates": merged_candidates,
        }
        destination_path = output_path or historical_reviewed_path
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        destination_path.write_text(
            json.dumps(output_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        return {
            "historical_reviewed_path": _portable_path(historical_reviewed_path),
            "current_reviewed_path": _portable_path(current_reviewed_path),
            "output_path": _portable_path(destination_path),
            "historical_candidate_count_before": len(historical_candidates),
            "current_candidate_count": len(current_candidates),
            "promoted_count": promoted_count,
            "approved_promoted_count": approved_promoted_count,
            "rejected_promoted_count": rejected_promoted_count,
            "collision_renamed_count": collision_renamed_count,
            "skipped_pending_count": skipped_pending_count,
            "historical_candidate_count_after": len(merged_candidates),
        }

    def _semantic_key(self, candidate: dict[str, Any]) -> str:
        target_ir = (
            candidate.get("target_ir", {}) if isinstance(candidate.get("target_ir"), dict) else {}
        )
        metrics = target_ir.get("metrics", []) if isinstance(target_ir.get("metrics"), list) else []
        dimensions = (
            target_ir.get("dimensions", []) if isinstance(target_ir.get("dimensions"), list) else []
        )
        filters = target_ir.get("filters", []) if isinstance(target_ir.get("filters"), list) else []
        signature = {
            "question": _normalize_question(str(candidate.get("question", ""))),
            "intent_type": target_ir.get("intent_type"),
            "metrics": sorted(str(item) for item in metrics),
            "dimensions": sorted(str(item) for item in dimensions),
            "filters": sorted(
                (
                    str(item.get("dimension_name", "")),
                    str(item.get("operator", "")),
                    json.dumps(item.get("value"), ensure_ascii=False),
                )
                for item in filters
                if isinstance(item, dict)
            ),
        }
        if not signature["question"]:
            return ""
        return json.dumps(signature, ensure_ascii=False, sort_keys=True)

    def _allocate_candidate_id(
        self, *, base_candidate_id: str, merged_index: dict[str, int]
    ) -> str:
        suffix = 1
        while True:
            candidate_id = f"{base_candidate_id}__p{suffix}"
            if candidate_id not in merged_index:
                return candidate_id
            suffix += 1


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Promote reviewed items from the current real holdout review pool back into the historical reviewed file."
    )
    parser.add_argument(
        "--historical-reviewed",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json"),
    )
    parser.add_argument(
        "--current-reviewed",
        default=str(
            root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.current.json"
        ),
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path. Defaults to overwriting the historical reviewed file.",
    )
    args = parser.parse_args()

    payload = RealHoldoutCurrentReviewPromoter().promote(
        historical_reviewed_path=Path(args.historical_reviewed),
        current_reviewed_path=Path(args.current_reviewed),
        output_path=Path(args.output) if args.output else None,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
