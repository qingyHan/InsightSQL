from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import format_holdout_review_status_label
from evaluation.reporting.report_metadata import stamp_report_metadata

SYNC_REASON_REPLACEMENTS = (
    ("intent_type 已变化", "意图类型已变化"),
    ("metrics 已变化", "指标已变化"),
    ("dimensions 已变化", "维度已变化"),
    ("filters 已变化", "过滤条件已变化"),
    ("standalone context 要求已变化", "独立上下文要求已变化"),
    ("current=", "当前="),
    ("reviewed=", "历史审核="),
)
ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _human_sync_reason(reason: Any) -> str:
    text = str(reason)
    for source, target in SYNC_REASON_REPLACEMENTS:
        text = text.replace(source, target)
    return text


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


class RealHoldoutReviewSynchronizer:
    def analyze(
        self,
        *,
        candidates_path: Path,
        reviewed_path: Path,
        report_output_path: Path | None = None,
        output_reviewed_path: Path | None = None,
    ) -> dict[str, Any]:
        candidates_payload = _read_json(candidates_path)
        reviewed_payload = _read_json(reviewed_path)
        candidates = [
            item for item in candidates_payload.get("candidates", []) if isinstance(item, dict)
        ]
        reviewed_candidates = [
            item for item in reviewed_payload.get("candidates", []) if isinstance(item, dict)
        ]

        reviewed_by_question: dict[str, list[dict[str, Any]]] = {}
        for candidate in reviewed_candidates:
            reviewed_by_question.setdefault(self._candidate_question_key(candidate), []).append(
                candidate
            )

        carried_candidates: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        carried_review_count = 0
        overlap_count = 0
        reused_reviewed_ids: set[str] = set()

        synced_candidates: list[dict[str, Any]] = []
        for candidate in candidates:
            synced_candidate = json.loads(json.dumps(candidate, ensure_ascii=False))
            normalized_question = self._candidate_question_key(candidate)
            matches = reviewed_by_question.get(normalized_question, [])
            if not matches:
                synced_candidate["review_sync"] = {
                    "status": "new_candidate",
                    "matched_review_candidate_id": None,
                    "reasons": [],
                }
                synced_candidates.append(synced_candidate)
                continue

            overlap_count += 1
            best_match = self._select_best_review_match(candidate, matches)
            best_match_id = str(best_match.get("candidate_id", ""))
            review_carry_decision = self._evaluate_review_carry_decision(
                candidate, best_match
            )
            if review_carry_decision["carryable"]:
                synced_candidate["review_status"] = str(
                    best_match.get(
                        "review_status", synced_candidate.get("review_status", "pending")
                    )
                )
                if "privacy_review_status" in best_match:
                    synced_candidate["privacy_review_status"] = best_match.get(
                        "privacy_review_status"
                    )
                if isinstance(best_match.get("review_template"), dict):
                    synced_candidate["review_template"] = json.loads(
                        json.dumps(best_match.get("review_template"), ensure_ascii=False)
                    )
                if isinstance(best_match.get("question_resolution"), dict):
                    synced_candidate["question_resolution"] = json.loads(
                        json.dumps(best_match.get("question_resolution"), ensure_ascii=False)
                    )
                synced_candidate["review_sync"] = {
                    "status": "carried_review",
                    "matched_review_candidate_id": best_match_id,
                    "reasons": [],
                }
                carried_review_count += 1
                reused_reviewed_ids.add(best_match_id)
                carried_candidates.append(
                    {
                        "candidate_id": str(candidate.get("candidate_id", "")),
                        "reviewed_candidate_id": best_match_id,
                        "question": str(candidate.get("question", "")),
                    }
                )
            else:
                synced_candidate["review_sync"] = {
                    "status": "conflict_re_review_required",
                    "matched_review_candidate_id": best_match_id,
                    "reasons": review_carry_decision["reasons"],
                }
                conflicts.append(
                    {
                        "candidate_id": str(candidate.get("candidate_id", "")),
                        "reviewed_candidate_id": best_match_id,
                        "question": str(candidate.get("question", "")),
                        "normalized_question": normalized_question,
                        "reasons": review_carry_decision["reasons"],
                    }
                )
            synced_candidates.append(synced_candidate)

        orphaned_review_candidates = [
            self._reviewed_candidate_snapshot(candidate)
            for candidate in reviewed_candidates
            if str(candidate.get("candidate_id", "")) not in reused_reviewed_ids
        ]

        payload = {
            "summary": {
                "current_candidate_count": len(candidates),
                "existing_reviewed_count": len(reviewed_candidates),
                "question_overlap_count": overlap_count,
                "carried_review_count": carried_review_count,
                "conflict_overlap_count": len(conflicts),
                "new_candidate_count": len(candidates) - overlap_count,
                "orphaned_review_count": len(orphaned_review_candidates),
            },
            "carried_candidates": carried_candidates,
            "conflicts": conflicts,
            "orphaned_review_candidates": orphaned_review_candidates,
            "report_sources": {
                "candidates_path": _portable_path(candidates_path),
                "reviewed_path": _portable_path(reviewed_path),
            },
        }
        if output_reviewed_path is not None:
            output_reviewed_path.parent.mkdir(parents=True, exist_ok=True)
            synced_payload = {
                "source_candidates_path": _portable_path(candidates_path),
                "source_reviewed_path": _portable_path(reviewed_path),
                "sync_summary": payload["summary"],
                "review_contract_path": reviewed_payload.get("review_contract_path"),
                "review_guidance": reviewed_payload.get("review_guidance"),
                "orphaned_review_candidates": orphaned_review_candidates,
                "candidates": synced_candidates,
            }
            output_reviewed_path.write_text(
                json.dumps(synced_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if report_output_path is not None:
            report_output_path.parent.mkdir(parents=True, exist_ok=True)
            report_output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            stamp_report_metadata(report_output_path, report_kind="real_holdout_review_sync_report")
            report_output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload.get("summary", {})
        lines = [
            "# 真实留出集审核同步报告",
            "",
            "## 摘要",
            "",
            f"- 当前候选: `{summary.get('current_candidate_count', 0)}`",
            f"- 历史审核记录: `{summary.get('existing_reviewed_count', 0)}`",
            f"- 按标准化问题匹配重叠: `{summary.get('question_overlap_count', 0)}`",
            f"- 可安全继承审核: `{summary.get('carried_review_count', 0)}`",
            f"- 冲突重叠: `{summary.get('conflict_overlap_count', 0)}`",
            f"- 无历史审核的新候选: `{summary.get('new_candidate_count', 0)}`",
            f"- 孤立历史审核记录: `{summary.get('orphaned_review_count', 0)}`",
            "",
            "## 冲突项",
            "",
        ]
        conflicts = payload.get("conflicts", [])
        if conflicts:
            for item in conflicts:
                lines.append(
                    f"- `{item['candidate_id']}` 对比 `{item['reviewed_candidate_id']}`: {item['question']}"
                )
                for reason in item.get("reasons", []):
                    lines.append(f"  - {_human_sync_reason(reason)}")
        else:
            lines.append("- 无")
        lines.append("")
        orphaned = payload.get("orphaned_review_candidates", [])
        lines.extend(["## 孤立历史审核记录", ""])
        if orphaned:
            for item in orphaned:
                status_label = format_holdout_review_status_label(str(item["review_status"]))
                approved_label = "是" if bool(item["approved"]) else "否"
                lines.append(
                    f"- `{item['candidate_id']}`: {item['question']} / 审核状态 `{status_label}` / 是否批准 `{approved_label}`"
                )
        else:
            lines.append("- 无")
        lines.append("")
        return "\n".join(lines)

    def _candidate_question_key(self, candidate: dict[str, Any]) -> str:
        normalized_question = str(candidate.get("question_normalized", "")).strip()
        if normalized_question:
            return normalized_question
        return _normalize_question(str(candidate.get("question", "")))

    def _select_best_review_match(
        self, candidate: dict[str, Any], matches: list[dict[str, Any]]
    ) -> dict[str, Any]:
        candidate_signature = self._semantic_signature(candidate)
        aligned_matches = [
            item for item in matches if self._semantic_signature(item) == candidate_signature
        ]
        pool = aligned_matches or matches
        return sorted(pool, key=self._review_match_sort_key)[0]

    def _review_match_sort_key(self, candidate: dict[str, Any]) -> tuple[int, int, str]:
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        approved = 0 if bool(template.get("approved")) else 1
        reviewed_at = str(template.get("reviewed_at", ""))
        return (approved, 0 if reviewed_at else 1, reviewed_at)

    def _semantic_signature(self, candidate: dict[str, Any]) -> dict[str, Any]:
        target_ir = (
            candidate.get("target_ir", {}) if isinstance(candidate.get("target_ir"), dict) else {}
        )
        metrics = target_ir.get("metrics", []) if isinstance(target_ir.get("metrics"), list) else []
        dimensions = (
            target_ir.get("dimensions", []) if isinstance(target_ir.get("dimensions"), list) else []
        )
        filters = target_ir.get("filters", []) if isinstance(target_ir.get("filters"), list) else []
        return {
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
            "requires_clarification": bool(target_ir.get("requires_clarification")),
            "requires_standalone_context_resolution": bool(
                (candidate.get("metadata") or {}).get("requires_standalone_context_resolution")
            ),
        }

    def _evaluate_review_carry_decision(
        self, candidate: dict[str, Any], reviewed_candidate: dict[str, Any]
    ) -> dict[str, Any]:
        current_signature = self._semantic_signature(candidate)
        reviewed_signature = self._semantic_signature(reviewed_candidate)
        reasons: list[str] = []
        if current_signature["intent_type"] != reviewed_signature["intent_type"]:
            reasons.append(
                f"intent_type 已变化：current={current_signature['intent_type']} / reviewed={reviewed_signature['intent_type']}"
            )
        if current_signature["metrics"] != reviewed_signature["metrics"]:
            reasons.append(
                f"metrics 已变化：current={current_signature['metrics']} / reviewed={reviewed_signature['metrics']}"
            )
        if current_signature["dimensions"] != reviewed_signature["dimensions"]:
            reasons.append(
                f"dimensions 已变化：current={current_signature['dimensions']} / reviewed={reviewed_signature['dimensions']}"
            )
        if current_signature["filters"] != reviewed_signature["filters"]:
            reasons.append(
                f"filters 已变化：current={current_signature['filters']} / reviewed={reviewed_signature['filters']}"
            )
        if (
            current_signature["requires_standalone_context_resolution"]
            != reviewed_signature["requires_standalone_context_resolution"]
        ):
            reasons.append(
                "standalone context 要求已变化：当前候选依赖会话上下文时，历史审核结果不能直接继承。"
            )
        return {"carryable": not reasons, "reasons": reasons}

    def _reviewed_candidate_snapshot(self, candidate: dict[str, Any]) -> dict[str, Any]:
        template = (
            candidate.get("review_template", {})
            if isinstance(candidate.get("review_template"), dict)
            else {}
        )
        return {
            "candidate_id": str(candidate.get("candidate_id", "")),
            "question": str(candidate.get("question", "")),
            "review_status": str(candidate.get("review_status", "pending")),
            "approved": bool(template.get("approved")),
            "reviewed_at": str(template.get("reviewed_at", "")),
        }


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Analyze review carry alignment between current real holdout candidates and reviewed records."
    )
    parser.add_argument(
        "--candidates",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.json"),
    )
    parser.add_argument(
        "--reviewed",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json"),
    )
    parser.add_argument(
        "--report-output",
        default=str(root / "modeling" / "reports" / "real-holdout-review-sync-latest.json"),
    )
    parser.add_argument(
        "--output-reviewed",
        default=None,
        help="Optional path to write a synced review preview file without mutating the source reviewed file.",
    )
    args = parser.parse_args()

    payload = RealHoldoutReviewSynchronizer().analyze(
        candidates_path=Path(args.candidates),
        reviewed_path=Path(args.reviewed),
        report_output_path=Path(args.report_output),
        output_reviewed_path=Path(args.output_reviewed) if args.output_reviewed else None,
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
