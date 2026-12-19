from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class SemanticEvidence:
    """One textual evidence item linking a question span to a semantic object."""

    slot_type: str
    canonical_name: str
    matched_term: str
    match_source: str
    start_index: int
    end_index: int
    term_length: int

    def model_dump(self) -> dict[str, Any]:
        return {
            "slot_type": self.slot_type,
            "canonical_name": self.canonical_name,
            "matched_term": self.matched_term,
            "match_source": self.match_source,
            "start_index": self.start_index,
            "end_index": self.end_index,
            "term_length": self.term_length,
        }


class SemanticEvidenceService:
    """Builds auditable evidence for semantic metric/dimension grounding."""

    def build_business_term_trace_map(
        self,
        semantic: SemanticConfig,
        *,
        target_type: str,
        allowed_names: set[str],
    ) -> dict[str, list[str]]:
        trace_map: dict[str, list[str]] = defaultdict(list)
        for business_term in semantic.business_terms:
            if (
                business_term.target_type != target_type
                or business_term.target_name not in allowed_names
                or not isinstance(business_term.term, str)
                or not business_term.term.strip()
            ):
                continue
            trace_map[business_term.target_name].append(business_term.term.strip())
        return {name: list(dict.fromkeys(terms)) for name, terms in trace_map.items()}

    def build_match_trace(
        self,
        question: str,
        items: list[Any],
        *,
        source_type: str,
        business_term_map: dict[str, list[str]] | None = None,
    ) -> list[dict[str, Any]]:
        matches: list[SemanticEvidence] = []
        business_term_map = business_term_map or {}
        for item in items:
            canonical_name = getattr(item, "name", "")
            terms = [
                ("name", canonical_name),
                ("display_name", getattr(item, "display_name", None)),
                *[("synonym", synonym) for synonym in (getattr(item, "synonyms", []) or [])],
                *[("business_term", term) for term in business_term_map.get(canonical_name, [])],
            ]
            for source, term in terms:
                if not isinstance(term, str) or not term or term not in question:
                    continue
                start_index = question.find(term)
                matches.append(
                    SemanticEvidence(
                        slot_type=source_type,
                        canonical_name=canonical_name,
                        matched_term=term,
                        match_source=source,
                        start_index=start_index,
                        end_index=start_index + len(term),
                        term_length=len(term),
                    )
                )
        return [
            item.model_dump()
            for item in sorted(
                matches,
                key=lambda evidence: (
                    evidence.start_index,
                    -evidence.term_length,
                    evidence.canonical_name,
                ),
            )
        ]

    def resolve_candidates_from_trace(
        self,
        match_trace: list[dict[str, Any]],
        *,
        excluded_spans: list[tuple[int, int]] | None = None,
        include_sources: set[str] | None = None,
    ) -> tuple[list[str], list[tuple[int, int]]]:
        matches: list[str] = []
        accepted_spans = list(excluded_spans or [])
        for item in match_trace:
            canonical_name = item.get("canonical_name")
            start_index = item.get("start_index")
            end_index = item.get("end_index")
            match_source = str(item.get("match_source") or "").strip()
            if not isinstance(canonical_name, str) or not canonical_name:
                continue
            if not isinstance(start_index, int) or not isinstance(end_index, int):
                continue
            if include_sources is not None and match_source not in include_sources:
                continue
            term_span = (start_index, end_index)
            if any(
                term_span[0] < accepted_end and accepted_start < term_span[1]
                for accepted_start, accepted_end in accepted_spans
            ):
                continue
            if canonical_name not in matches:
                matches.append(canonical_name)
                accepted_spans.append(term_span)
        return matches, accepted_spans
