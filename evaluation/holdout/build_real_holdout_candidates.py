from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from evaluation.metrics.provider_classification import is_model_backed_provider

ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> Any:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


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


class RealHoldoutCandidateBuilder:
    def build(
        self,
        *,
        session_exports_dir: Path | None = None,
        session_exports_dirs: list[Path] | None = None,
        derived_candidates_path: Path | None = None,
        derived_candidates_paths: list[Path] | None = None,
        output_path: Path | None = None,
        provider: str | None = None,
        model: str | None = None,
        limit: int | None = None,
        only_model_backed: bool = False,
        dedupe_by_question: bool = False,
        exclude_bootstrap_sources: bool = True,
    ) -> dict[str, Any]:
        resolved_session_dirs = self._resolve_session_export_dirs(
            session_exports_dir=session_exports_dir,
            session_exports_dirs=session_exports_dirs,
        )
        resolved_derived_paths = self._resolve_derived_candidate_paths(
            derived_candidates_path=derived_candidates_path,
            derived_candidates_paths=derived_candidates_paths,
        )
        nl_ir_rows: list[dict[str, Any]] = []
        ir_sql_rows: list[dict[str, Any]] = []
        insight_rows: list[dict[str, Any]] = []
        missing_session_export_dirs: list[str] = []
        for export_dir in resolved_session_dirs:
            if not (export_dir / "session_nl_ir.jsonl").exists():
                missing_session_export_dirs.append(_portable_path(export_dir))
            nl_ir_rows.extend(_read_jsonl(export_dir / "session_nl_ir.jsonl"))
            ir_sql_rows.extend(_read_jsonl(export_dir / "session_ir_sql.jsonl"))
            insight_rows.extend(_read_jsonl(export_dir / "session_result_insight.jsonl"))

        ir_sql_map = {str(row.get("id", "")): row for row in ir_sql_rows}
        insight_map = {str(row.get("id", "")): row for row in insight_rows}

        session_candidates: list[dict[str, Any]] = []
        skipped_bootstrap_candidate_count = 0
        for index, row in enumerate(nl_ir_rows, start=1):
            session_id = str(row.get("id", "")).strip()
            if not session_id:
                continue
            bootstrap_source = self._is_bootstrap_source(row)
            if exclude_bootstrap_sources and bootstrap_source:
                skipped_bootstrap_candidate_count += 1
                continue
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            trace_provider = str(trace.get("provider", "unknown"))
            trace_model = str(trace.get("model", "unknown"))
            if provider and trace_provider != provider:
                continue
            if model and trace_model != model:
                continue
            ir_sql_row = ir_sql_map.get(session_id, {})
            insight_row = insight_map.get(session_id, {})
            question = str(row.get("question", ""))
            normalized_question = _normalize_question(question)
            model_backed = is_model_backed_provider(trace_provider)
            literal_focus_values = self._extract_literal_focus_values(row.get("target_ir", {}))
            implicit_literal_focus_values = [
                value for value in literal_focus_values if value and value not in question
            ]
            candidate = {
                "candidate_id": f"real_holdout_{index:03d}",
                "source_session_id": session_id,
                "review_status": "pending",
                "privacy_review_status": "pending",
                "question": question,
                "question_redacted": self._redact_question(question),
                "question_normalized": normalized_question,
                "target_ir": row.get("target_ir", {}),
                "target_sql_draft": ir_sql_row.get("target_sql_draft", {}),
                "target_sql": self._collect_sql_targets(ir_sql_row.get("target_sql_draft", {})),
                "insight_summary": self._extract_insight_summary(insight_row),
                "metadata": {
                    "source": "completed_query_session",
                    "provider": trace_provider,
                    "model": trace_model,
                    "model_backed": model_backed,
                    "bootstrap_source": bootstrap_source,
                    "created_at": row.get("created_at"),
                    "datasource_id_redacted": True,
                    "contains_literal_focus_value": self._contains_literal_focus_value(
                        row.get("target_ir", {})
                    ),
                    "literal_focus_values": literal_focus_values,
                    "implicit_literal_focus_values": implicit_literal_focus_values,
                    "requires_standalone_context_resolution": bool(implicit_literal_focus_values),
                },
                "review_template": {
                    "approved": False,
                    "privacy_checked": False,
                    "sql_checked": False,
                    "notes": "",
                    "question_use_redacted": self._should_prefer_redacted(question),
                },
            }
            session_candidates.append(candidate)

        derived_candidates, invalid_derived_candidates = self._load_derived_candidates(
            derived_candidates_paths=resolved_derived_paths,
            start_index=len(session_candidates) + 1,
        )

        raw_candidates = [*session_candidates, *derived_candidates]

        grouped_candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for candidate in raw_candidates:
            grouped_candidates[str(candidate.get("question_normalized", ""))].append(candidate)

        duplicate_groups: list[dict[str, Any]] = []
        model_backed_unique_question_count = 0
        for normalized_question, group in grouped_candidates.items():
            representative = self._select_group_representative(group)
            if any(bool((item.get("metadata") or {}).get("model_backed")) for item in group):
                model_backed_unique_question_count += 1
            duplicate_groups.append(
                {
                    "normalized_question": normalized_question,
                    "candidate_count": len(group),
                    "candidate_ids": [str(item.get("candidate_id", "")) for item in group],
                    "source_session_ids": [
                        str(item.get("source_session_id", "")) for item in group
                    ],
                    "providers": sorted(
                        {
                            str((item.get("metadata") or {}).get("provider", "unknown"))
                            for item in group
                            if isinstance(item, dict)
                        }
                    ),
                    "model_backed_present": any(
                        bool((item.get("metadata") or {}).get("model_backed")) for item in group
                    ),
                    "representative_candidate_id": str(representative.get("candidate_id", "")),
                }
            )
            sorted_group = sorted(group, key=self._duplicate_rank_sort_key)
            for rank, item in enumerate(sorted_group, start=1):
                metadata = (
                    item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}
                )
                metadata["duplicate_group_id"] = normalized_question
                metadata["duplicate_group_size"] = len(group)
                metadata["duplicate_rank"] = rank
                metadata["eligible_unique_candidate"] = item is representative
                metadata["review_priority"] = self._resolve_review_priority(
                    model_backed=bool(metadata.get("model_backed")),
                    duplicate_group_size=len(group),
                    duplicate_rank=rank,
                    requires_standalone_context_resolution=bool(
                        metadata.get("requires_standalone_context_resolution")
                    ),
                )
                item["metadata"] = metadata

        candidates = raw_candidates
        if only_model_backed:
            candidates = [
                candidate
                for candidate in candidates
                if bool((candidate.get("metadata") or {}).get("model_backed"))
            ]
        if dedupe_by_question:
            candidates = [
                candidate
                for candidate in candidates
                if bool((candidate.get("metadata") or {}).get("eligible_unique_candidate"))
            ]

        if limit is not None:
            candidates = candidates[:limit]

        payload = {
            "session_exports_dir": _portable_path(resolved_session_dirs[0])
            if len(resolved_session_dirs) == 1
            else None,
            "session_exports_dirs": [_portable_path(path) for path in resolved_session_dirs],
            "derived_candidates_path": _portable_path(resolved_derived_paths[0])
            if len(resolved_derived_paths) == 1
            else None,
            "derived_candidates_paths": [_portable_path(path) for path in resolved_derived_paths],
            "candidate_count": len(candidates),
            "filters": {
                "provider": provider,
                "model": model,
                "limit": limit,
                "only_model_backed": only_model_backed,
                "dedupe_by_question": dedupe_by_question,
                "exclude_bootstrap_sources": exclude_bootstrap_sources,
            },
            "source_summary": {
                "session_candidate_count": len(session_candidates),
                "session_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in session_candidates
                        if str(candidate.get("question_normalized", "")).strip()
                    }
                ),
                "session_model_backed_candidate_count": sum(
                    1
                    for candidate in session_candidates
                    if bool((candidate.get("metadata") or {}).get("model_backed"))
                ),
                "session_model_backed_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in session_candidates
                        if bool((candidate.get("metadata") or {}).get("model_backed"))
                        and str(candidate.get("question_normalized", "")).strip()
                    }
                ),
                "bootstrap_session_candidate_count": skipped_bootstrap_candidate_count,
                "derived_candidate_count": len(derived_candidates),
                "derived_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in derived_candidates
                        if str(candidate.get("question_normalized", "")).strip()
                    }
                ),
                "derived_model_backed_candidate_count": sum(
                    1
                    for candidate in derived_candidates
                    if bool((candidate.get("metadata") or {}).get("model_backed"))
                ),
                "derived_model_backed_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in derived_candidates
                        if bool((candidate.get("metadata") or {}).get("model_backed"))
                        and str(candidate.get("question_normalized", "")).strip()
                    }
                ),
                "invalid_derived_candidate_count": len(invalid_derived_candidates),
                "raw_candidate_count": len(raw_candidates),
                "raw_unique_question_count": len(grouped_candidates),
                "duplicate_question_group_count": sum(
                    1 for group in grouped_candidates.values() if len(group) > 1
                ),
                "duplicate_candidate_count": sum(
                    max(0, len(group) - 1) for group in grouped_candidates.values()
                ),
                "model_backed_candidate_count": sum(
                    1
                    for candidate in raw_candidates
                    if bool((candidate.get("metadata") or {}).get("model_backed"))
                ),
                "model_backed_unique_question_count": model_backed_unique_question_count,
                "context_bound_candidate_count": sum(
                    1
                    for candidate in raw_candidates
                    if bool(
                        (candidate.get("metadata") or {}).get(
                            "requires_standalone_context_resolution"
                        )
                    )
                ),
                "context_bound_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in raw_candidates
                        if bool(
                            (candidate.get("metadata") or {}).get(
                                "requires_standalone_context_resolution"
                            )
                        )
                    }
                ),
                "included_candidate_count": len(candidates),
                "included_unique_question_count": len(
                    {str(candidate.get("question_normalized", "")) for candidate in candidates}
                ),
                "included_context_bound_candidate_count": sum(
                    1
                    for candidate in candidates
                    if bool(
                        (candidate.get("metadata") or {}).get(
                            "requires_standalone_context_resolution"
                        )
                    )
                ),
                "included_context_bound_unique_question_count": len(
                    {
                        str(candidate.get("question_normalized", ""))
                        for candidate in candidates
                        if bool(
                            (candidate.get("metadata") or {}).get(
                                "requires_standalone_context_resolution"
                            )
                        )
                        and str(candidate.get("question_normalized", "")).strip()
                    }
                ),
                "skipped_non_model_backed_count": sum(
                    1
                    for candidate in raw_candidates
                    if only_model_backed
                    and not bool((candidate.get("metadata") or {}).get("model_backed"))
                ),
                "skipped_duplicate_candidate_count": sum(
                    1
                    for candidate in raw_candidates
                    if dedupe_by_question
                    and not bool((candidate.get("metadata") or {}).get("eligible_unique_candidate"))
                ),
                "skipped_bootstrap_candidate_count": skipped_bootstrap_candidate_count,
                "missing_session_export_dir_count": len(missing_session_export_dirs),
                "missing_session_export_dirs": missing_session_export_dirs,
            },
            "duplicate_groups": sorted(
                duplicate_groups,
                key=lambda item: (
                    -int(item.get("candidate_count", 0)),
                    str(item.get("normalized_question", "")),
                ),
            ),
            "invalid_derived_candidates": invalid_derived_candidates,
            "candidates": candidates,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return payload

    def _resolve_session_export_dirs(
        self,
        *,
        session_exports_dir: Path | None,
        session_exports_dirs: list[Path] | None,
    ) -> list[Path]:
        resolved_dirs: list[Path] = []
        if session_exports_dirs:
            resolved_dirs.extend(session_exports_dirs)
        if session_exports_dir is not None and session_exports_dir not in resolved_dirs:
            resolved_dirs.append(session_exports_dir)
        if not resolved_dirs:
            resolved_dirs.append(
                Path(__file__).resolve().parents[2] / "modeling" / "exports" / "sessions"
            )
        return resolved_dirs

    def _resolve_derived_candidate_paths(
        self,
        *,
        derived_candidates_path: Path | None,
        derived_candidates_paths: list[Path] | None,
    ) -> list[Path]:
        resolved_paths: list[Path] = []
        if derived_candidates_paths:
            resolved_paths.extend(derived_candidates_paths)
        if derived_candidates_path is not None and derived_candidates_path not in resolved_paths:
            resolved_paths.append(derived_candidates_path)
        return resolved_paths

    def _is_bootstrap_source(self, row: dict[str, Any]) -> bool:
        if bool(row.get("bootstrap_source")):
            return True
        session_origin = row.get("session_origin", {})
        if isinstance(session_origin, dict) and bool(session_origin.get("bootstrap_source")):
            return True
        return False

    def _load_derived_candidates(
        self,
        *,
        derived_candidates_paths: list[Path],
        start_index: int,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        candidates: list[dict[str, Any]] = []
        invalid_records: list[dict[str, Any]] = []
        next_index = start_index
        for path in derived_candidates_paths:
            payload = _read_json(path)
            if isinstance(payload, dict):
                raw_candidates = payload.get("candidates", [])
            elif isinstance(payload, list):
                raw_candidates = payload
            else:
                invalid_records.append(
                    {
                        "source_path": _portable_path(path),
                        "candidate_index": None,
                        "reason": "derived candidate file must be a JSON object with `candidates` or a JSON array",
                    }
                )
                continue
            if not isinstance(raw_candidates, list):
                invalid_records.append(
                    {
                        "source_path": _portable_path(path),
                        "candidate_index": None,
                        "reason": "`candidates` must be a JSON array",
                    }
                )
                continue
            for candidate_index, item in enumerate(raw_candidates, start=1):
                normalized_candidate, error_reason = self._normalize_derived_candidate(
                    raw_candidate=item,
                    source_path=path,
                    generated_index=next_index,
                )
                if normalized_candidate is None:
                    invalid_records.append(
                        {
                            "source_path": _portable_path(path),
                            "candidate_index": candidate_index,
                            "reason": error_reason or "invalid derived candidate payload",
                        }
                    )
                    continue
                candidates.append(normalized_candidate)
                next_index += 1
        return candidates, invalid_records

    def _normalize_derived_candidate(
        self,
        *,
        raw_candidate: Any,
        source_path: Path,
        generated_index: int,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not isinstance(raw_candidate, dict):
            return None, "candidate must be a JSON object"
        question = str(raw_candidate.get("question", "")).strip()
        if not question:
            return None, "`question` is required"
        target_ir = raw_candidate.get("target_ir")
        if not isinstance(target_ir, dict):
            return None, "`target_ir` must be a JSON object"

        metadata = raw_candidate.get("metadata", {})
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            return None, "`metadata` must be a JSON object"

        derived_from_session_id = str(
            metadata.get("derived_from_session_id") or raw_candidate.get("source_session_id") or ""
        ).strip()
        derived_from_candidate_id = str(metadata.get("derived_from_candidate_id") or "").strip()
        derived_from_question = str(metadata.get("derived_from_question") or "").strip()
        if not any((derived_from_session_id, derived_from_candidate_id, derived_from_question)):
            return None, "derived candidate must record at least one real provenance field"

        raw_trace_provider = str(metadata.get("provider") or "").strip()
        explicit_model_backed = metadata.get("model_backed")
        if not raw_trace_provider and not isinstance(explicit_model_backed, bool):
            return (
                None,
                "derived candidate must record metadata.provider or metadata.model_backed for source classification",
            )

        trace_provider = raw_trace_provider or "real_derived"
        trace_model = str(
            metadata.get("model") or metadata.get("source_model") or "real-derived-question"
        )
        literal_focus_values = self._extract_literal_focus_values(target_ir)
        implicit_literal_focus_values = [
            value for value in literal_focus_values if value and value not in question
        ]
        model_backed = (
            explicit_model_backed
            if isinstance(explicit_model_backed, bool)
            else is_model_backed_provider(trace_provider)
        )
        target_sql_draft = raw_candidate.get("target_sql_draft", {})
        if not isinstance(target_sql_draft, dict):
            target_sql_draft = {}
        target_sql = raw_candidate.get("target_sql")
        if not isinstance(target_sql, list) or not all(
            isinstance(item, str) for item in target_sql
        ):
            target_sql = self._collect_sql_targets(target_sql_draft)

        review_template = raw_candidate.get("review_template", {})
        if not isinstance(review_template, dict):
            review_template = {}
        normalized_review_template = {
            "approved": bool(review_template.get("approved", False)),
            "privacy_checked": bool(review_template.get("privacy_checked", False)),
            "sql_checked": bool(review_template.get("sql_checked", False)),
            "semantic_checked": bool(review_template.get("semantic_checked", False)),
            "evidence_checked": bool(review_template.get("evidence_checked", False)),
            "notes": str(review_template.get("notes", "")),
            "question_use_redacted": bool(
                review_template.get("question_use_redacted", self._should_prefer_redacted(question))
            ),
        }
        for optional_key in ("reviewer", "reviewed_at", "label_quality"):
            if optional_key in review_template:
                normalized_review_template[optional_key] = review_template.get(optional_key)

        candidate = {
            "candidate_id": str(
                raw_candidate.get("candidate_id") or f"real_holdout_derived_{generated_index:03d}"
            ),
            "source_session_id": derived_from_session_id,
            "review_status": str(raw_candidate.get("review_status") or "pending"),
            "privacy_review_status": str(raw_candidate.get("privacy_review_status") or "pending"),
            "question": question,
            "question_redacted": str(
                raw_candidate.get("question_redacted") or self._redact_question(question)
            ),
            "question_normalized": _normalize_question(question),
            "target_ir": target_ir,
            "target_sql_draft": target_sql_draft,
            "target_sql": target_sql,
            "insight_summary": raw_candidate.get("insight_summary"),
            "metadata": {
                **metadata,
                "source": "real_derived_question",
                "provider": trace_provider,
                "model": trace_model,
                "model_backed": model_backed,
                "created_at": raw_candidate.get("created_at") or metadata.get("created_at"),
                "datasource_id_redacted": bool(metadata.get("datasource_id_redacted", True)),
                "contains_literal_focus_value": self._contains_literal_focus_value(target_ir),
                "literal_focus_values": literal_focus_values,
                "implicit_literal_focus_values": implicit_literal_focus_values,
                "requires_standalone_context_resolution": bool(implicit_literal_focus_values),
                "derived_from_session_id": derived_from_session_id,
                "derived_from_candidate_id": derived_from_candidate_id,
                "derived_from_question": derived_from_question,
                "derivation_kind": str(metadata.get("derivation_kind") or "explicit_rewrite"),
                "source_file": _portable_path(source_path),
            },
            "review_template": normalized_review_template,
        }
        if isinstance(raw_candidate.get("question_resolution"), dict):
            candidate["question_resolution"] = json.loads(
                json.dumps(raw_candidate.get("question_resolution"), ensure_ascii=False)
            )
        return candidate, None

    def _collect_sql_targets(self, draft: dict[str, Any]) -> list[str]:
        if not isinstance(draft, dict):
            return []
        sql_targets: list[str] = []
        for step in draft.get("steps", []):
            if isinstance(step, dict) and isinstance(step.get("sql"), str):
                sql_targets.append(step["sql"])
        return sql_targets

    def _extract_insight_summary(self, insight_row: dict[str, Any]) -> str | None:
        report = (
            insight_row.get("target_insight_report", {}) if isinstance(insight_row, dict) else {}
        )
        if isinstance(report, dict):
            summary = report.get("summary")
            if isinstance(summary, str) and summary.strip():
                return summary
        return None

    def _redact_question(self, question: str) -> str:
        redacted = re.sub(r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?", "<DATE>", question)
        redacted = re.sub(r"\d+(\.\d+)?", "<NUM>", redacted)
        redacted = re.sub(r"(朝阳店|海淀店|望京店|服装品类)", "<ENTITY>", redacted)
        return redacted

    def _contains_literal_focus_value(self, target_ir: Any) -> bool:
        return bool(self._extract_literal_focus_values(target_ir))

    def _should_prefer_redacted(self, question: str) -> bool:
        return self._redact_question(question) != question

    def _duplicate_rank_sort_key(self, candidate: dict[str, Any]) -> tuple[int, int, str, str]:
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        return (
            0 if bool(metadata.get("model_backed")) else 1,
            0 if not bool(metadata.get("contains_literal_focus_value")) else 1,
            -self._sortable_created_at(metadata.get("created_at")),
            str(candidate.get("source_session_id", "")),
        )

    def _select_group_representative(self, group: list[dict[str, Any]]) -> dict[str, Any]:
        return sorted(group, key=self._duplicate_rank_sort_key)[0]

    def _resolve_review_priority(
        self,
        *,
        model_backed: bool,
        duplicate_group_size: int,
        duplicate_rank: int,
        requires_standalone_context_resolution: bool,
    ) -> str:
        if model_backed and duplicate_rank == 1 and not requires_standalone_context_resolution:
            return "high"
        if model_backed and duplicate_rank == 1:
            return "medium"
        if model_backed:
            return "low"
        if duplicate_group_size <= 1:
            return "low"
        return "backlog"

    def _sortable_created_at(self, raw_value: Any) -> int:
        if not isinstance(raw_value, str) or not raw_value.strip():
            return 0
        digits = re.sub(r"\D", "", raw_value)
        if not digits:
            return 0
        try:
            return int(digits)
        except ValueError:
            return 0

    def _extract_literal_focus_values(self, target_ir: Any) -> list[str]:
        if not isinstance(target_ir, dict):
            return []
        values: list[str] = []
        filters = target_ir.get("filters", [])
        if not isinstance(filters, list):
            return values
        for item in filters:
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            if value in (None, ""):
                continue
            if isinstance(value, (str, int, float)):
                values.append(str(value))
        return list(dict.fromkeys(values))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build reviewable real holdout candidates from completed query sessions."
    )
    parser.add_argument(
        "--session-exports-dir",
        action="append",
        default=None,
        help="Path to session export directory.",
    )
    parser.add_argument(
        "--derived-candidates",
        action="append",
        default=None,
        help="Optional JSON file containing explicitly labeled real-derived holdout candidates.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.json"
        ),
        help="Where to write candidate JSON.",
    )
    parser.add_argument(
        "--provider", default=None, help="Optional provider filter, e.g. local/openai."
    )
    parser.add_argument("--model", default=None, help="Optional model filter.")
    parser.add_argument("--limit", type=int, default=None, help="Optional candidate limit.")
    parser.add_argument(
        "--only-model-backed",
        action="store_true",
        help="Exclude heuristic / unknown providers and keep only model-backed candidate sessions.",
    )
    parser.add_argument(
        "--dedupe-by-question",
        action="store_true",
        help="Keep only the highest-priority candidate per normalized question.",
    )
    parser.add_argument(
        "--include-bootstrap-sources",
        action="store_true",
        help="Include bootstrap_training_signals sessions when building real holdout candidates.",
    )
    args = parser.parse_args()

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dirs=[Path(path) for path in args.session_exports_dir]
        if args.session_exports_dir
        else None,
        derived_candidates_paths=[Path(path) for path in args.derived_candidates]
        if args.derived_candidates
        else None,
        output_path=Path(args.output),
        provider=args.provider,
        model=args.model,
        limit=args.limit,
        only_model_backed=args.only_model_backed,
        dedupe_by_question=args.dedupe_by_question,
        exclude_bootstrap_sources=not args.include_bootstrap_sources,
    )
    print(
        json.dumps(
            {
                "candidate_count": payload["candidate_count"],
                "filters": payload["filters"],
                "source_summary": payload.get("source_summary", {}),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
