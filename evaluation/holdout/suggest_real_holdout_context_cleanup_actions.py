from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


class RealHoldoutContextCleanupSuggestionBuilder:
    _CONFLICT_KEYWORDS = ("各门店", "哪个门店")
    _CONFLICT_COMPARISON_TERMS = ("对比", "最高", "下滑最明显", "为什么有差异")
    _TIME_PREFIXES = ("最近30天", "上个月", "近30天", "近7天", "本月", "去年")

    def build(self, *, queue_path: Path, output_dir: Path) -> dict[str, Any]:
        rows = self._read_queue_rows(queue_path)
        suggestions = [self._build_suggestion_row(row) for row in rows]
        output_dir.mkdir(parents=True, exist_ok=True)
        output_csv_path = output_dir / "real_holdout_context_cleanup_suggestions.csv"
        output_json_path = output_dir / "real_holdout_context_cleanup_suggestions.json"
        manifest_path = output_dir / "real_holdout_context_cleanup_suggestions_manifest.json"
        self._write_csv(output_csv_path, suggestions)
        output_json_path.write_text(
            json.dumps({"rows": suggestions}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        manifest = {
            "row_count": len(suggestions),
            "suggested_resolved_count": sum(
                1 for row in suggestions if row.get("suggested_cleanup_status") == "resolved"
            ),
            "suggested_excluded_count": sum(
                1 for row in suggestions if row.get("suggested_cleanup_status") == "excluded"
            ),
            "manual_review_count": sum(
                1 for row in suggestions if row.get("suggested_cleanup_status") == "manual_review"
            ),
            "output_csv_path": _portable_path(output_csv_path),
            "output_json_path": _portable_path(output_json_path),
            "source_queue_path": _portable_path(queue_path),
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _read_queue_rows(self, queue_path: Path) -> list[dict[str, str]]:
        if not queue_path.exists():
            return []
        with queue_path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]

    def _build_suggestion_row(self, row: dict[str, str]) -> dict[str, str]:
        question = str(row.get("question", "")).strip()
        focus_values = self._parse_json_list(row.get("implicit_literal_focus_values_json", ""))
        focus_value = focus_values[0] if len(focus_values) == 1 else ""
        suggestion = self._suggest(question=question, focus_value=focus_value)
        return {
            **row,
            "suggested_cleanup_status": suggestion["status"],
            "suggested_resolved_question": suggestion["resolved_question"],
            "suggested_confidence": suggestion["confidence"],
            "suggestion_reason": suggestion["reason"],
        }

    def _suggest(self, *, question: str, focus_value: str) -> dict[str, str]:
        if not question or not focus_value:
            return {
                "status": "manual_review",
                "resolved_question": "",
                "confidence": "low",
                "reason": "缺少稳定的隐式过滤值，不能自动给出可靠建议。",
            }
        if self._should_exclude(question):
            return {
                "status": "excluded",
                "resolved_question": "",
                "confidence": "high",
                "reason": f"问题意图需要跨门店比较，但当前隐式过滤值固定为“{focus_value}”，与独立 holdout 语义冲突。",
            }
        rewritten = self._rewrite_with_focus(question, focus_value)
        if rewritten == question:
            return {
                "status": "manual_review",
                "resolved_question": "",
                "confidence": "low",
                "reason": "问题文本已包含或接近包含隐式过滤值，需要人工判断是否仍应保留。",
            }
        return {
            "status": "resolved",
            "resolved_question": rewritten,
            "confidence": "medium",
            "reason": f"建议把隐式过滤值“{focus_value}”显式写回问题文本，使候选与实际语义保持一致。",
        }

    def _should_exclude(self, question: str) -> bool:
        if any(keyword in question for keyword in self._CONFLICT_KEYWORDS):
            return True
        if "店铺" in question and "对比" in question:
            return True
        if "门店" in question and any(term in question for term in self._CONFLICT_COMPARISON_TERMS):
            return True
        return False

    def _rewrite_with_focus(self, question: str, focus_value: str) -> str:
        if focus_value in question:
            return question
        suffix = question[-1] if question and question[-1] in "？?。！!" else ""
        base_question = question[:-1] if suffix else question
        for prefix in self._TIME_PREFIXES:
            if base_question.startswith(prefix):
                return f"{prefix}{focus_value}{base_question[len(prefix) :]}{suffix}"
        return f"{focus_value}{base_question}{suffix}"

    def _write_csv(self, path: Path, rows: list[dict[str, str]]) -> None:
        fieldnames = list(rows[0].keys()) if rows else self._default_fields()
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def _default_fields(self) -> list[str]:
        return [
            "candidate_id",
            "question",
            "implicit_literal_focus_values_json",
            "cleanup_status",
            "resolved_question",
            "suggested_cleanup_status",
            "suggested_resolved_question",
            "suggested_confidence",
            "suggestion_reason",
        ]

    def _parse_json_list(self, value: str | None) -> list[str]:
        if not value:
            return []
        try:
            payload = json.loads(value)
        except json.JSONDecodeError:
            return []
        if not isinstance(payload, list):
            return []
        return [str(item).strip() for item in payload if str(item).strip()]


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Build suggestion preview for real holdout context cleanup queue."
    )
    parser.add_argument(
        "--queue",
        default=str(
            root
            / "datasets"
            / "labels"
            / "real_holdout"
            / "real_holdout_context_cleanup_queue.csv"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(root / "datasets" / "labels" / "real_holdout"),
    )
    args = parser.parse_args()

    summary = RealHoldoutContextCleanupSuggestionBuilder().build(
        queue_path=Path(args.queue),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
