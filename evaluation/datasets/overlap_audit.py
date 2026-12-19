from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def build_dataset_overlap_audit(
    dataset: list[dict[str, Any]],
    *,
    root_dir: Path,
    overlap_sources: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Report exact question overlap with runtime few-shot sources."""

    dataset_questions: list[dict[str, str]] = []
    for index, item in enumerate(dataset, start=1):
        question = str(item.get("question") or "").strip()
        if not question:
            continue
        dataset_questions.append(
            {
                "case_id": str(item.get("id") or f"case_{index}"),
                "question": question,
                "normalized_question": normalize_question_for_overlap(question),
            }
        )

    source_index: dict[str, list[dict[str, str]]] = {}
    sources = (
        overlap_sources
        if overlap_sources is not None
        else load_few_shot_overlap_sources(root_dir)
    )
    for source in sources:
        normalized = source.get("normalized_question", "")
        if not normalized:
            continue
        source_index.setdefault(normalized, []).append(source)

    exact_overlaps: list[dict[str, Any]] = []
    unique_questions: set[str] = set()
    source_count = 0
    for item in dataset_questions:
        sources = source_index.get(item["normalized_question"], [])
        if not sources:
            continue
        unique_questions.add(item["normalized_question"])
        source_count += len(sources)
        exact_overlaps.append(
            {
                "case_id": item["case_id"],
                "question": item["question"],
                "sources": [
                    {
                        "source_type": source["source_type"],
                        "source_file": source["source_file"],
                        "source_id": source.get("source_id", ""),
                    }
                    for source in sources
                ],
            }
        )

    return {
        "dataset_question_count": len(dataset_questions),
        "unique_dataset_question_count": len(
            {item["normalized_question"] for item in dataset_questions}
        ),
        "exact_overlap_count": len(exact_overlaps),
        "exact_overlap_unique_question_count": len(unique_questions),
        "exact_overlap_source_count": source_count,
        "has_exact_overlap": bool(exact_overlaps),
        "risk_level": "high" if exact_overlaps else "none",
        "exact_overlaps": exact_overlaps,
    }


def load_few_shot_overlap_sources(root_dir: Path) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []
    examples_dir = root_dir / "configs" / "examples"
    for path in sorted(examples_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            question = str(item.get("question") or "").strip()
            if not question:
                continue
            sources.append(
                {
                    "source_type": "few_shot_example",
                    "source_file": str(path.relative_to(root_dir)),
                    "source_id": str(item.get("id") or ""),
                    "question": question,
                    "normalized_question": normalize_question_for_overlap(question),
                }
            )

    evaluation_dir = root_dir / "configs" / "evaluation"
    for filename in (
        "real_holdout_candidates.reviewed.json",
        "demo_enterprise_holdout_candidates.reviewed.json",
    ):
        path = evaluation_dir / filename
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        if not isinstance(candidates, list):
            continue
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("review_status") != "approved":
                continue
            if candidate.get("privacy_review_status") not in {None, "approved"}:
                continue
            raw_question = candidate.get("question_redacted") or candidate.get("question")
            if not isinstance(raw_question, str) or not raw_question.strip():
                continue
            question = raw_question.strip()
            sources.append(
                {
                    "source_type": "reviewed_holdout",
                    "source_file": str(path.relative_to(root_dir)),
                    "source_id": str(candidate.get("candidate_id") or ""),
                    "question": question,
                    "normalized_question": normalize_question_for_overlap(question),
                }
            )
    return sources


def normalize_question_for_overlap(question: str) -> str:
    return re.sub(r"\s+", "", question.strip())
