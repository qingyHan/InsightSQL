from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
from typing import Any

from evaluation.runners.runtime_bootstrap import DEFAULT_EVALUATION_REFERENCE_DATE

from app.utils.time_parser import parse_time_range

ROOT = Path(__file__).resolve().parents[2]


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class ReviewedRealHoldoutMerger:
    def merge(
        self,
        *,
        reviewed_candidates_path: Path,
        output_dataset_path: Path,
        output_manifest_path: Path | None = None,
    ) -> dict[str, Any]:
        payload = json.loads(reviewed_candidates_path.read_text(encoding="utf-8"))
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        approved_cases: list[dict[str, Any]] = []
        pending_count = 0
        rejected_count = 0
        invalid_approved_count = 0
        time_rebased_count = 0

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
            standalone_context_resolution = (
                candidate.get("standalone_context_resolution", {})
                if isinstance(candidate.get("standalone_context_resolution"), dict)
                else {}
            )
            if not template.get("approved"):
                if candidate.get("review_status") == "rejected":
                    rejected_count += 1
                else:
                    pending_count += 1
                continue
            if not self._is_valid_approved_candidate(candidate, template):
                invalid_approved_count += 1
                pending_count += 1
                continue
            target_ir = (
                candidate.get("target_ir", {})
                if isinstance(candidate.get("target_ir"), dict)
                else {}
            )
            resolved_question = self._resolve_evaluation_question(
                candidate=candidate,
                template=template,
                question_resolution=question_resolution,
                standalone_context_resolution=standalone_context_resolution,
            )
            target_sql = self._target_sql(candidate)
            target_ir, target_sql, time_rebased = self._rebase_relative_time_assets(
                target_ir=target_ir,
                target_sql=target_sql,
                resolved_question=resolved_question,
            )
            if time_rebased:
                time_rebased_count += 1
            reference_sql = self._single_step_reference_sql(candidate, target_sql)
            reference_bind_params = self._single_step_reference_bind_params(
                candidate,
                original_target_ir=(
                    candidate.get("target_ir", {})
                    if isinstance(candidate.get("target_ir"), dict)
                    else {}
                ),
                rebased_target_ir=target_ir,
            )
            clarification_answers = (
                question_resolution.get("clarification_answers")
                if isinstance(question_resolution.get("clarification_answers"), dict)
                else {}
            )
            approved_case = {
                "id": candidate.get("candidate_id"),
                "question": resolved_question,
                "execute": reference_sql is not None,
                "clarification_answers": clarification_answers,
                "expected": {
                    "intent_type": target_ir.get("intent_type"),
                    "metrics": target_ir.get("metrics", []),
                    "dimensions": target_ir.get("dimensions", []),
                    "requires_clarification": bool(target_ir.get("requires_clarification")),
                    "strategy": self._infer_expected_strategy(candidate),
                },
                "reference": {
                    "target_ir": target_ir,
                    "target_sql": target_sql,
                    "insight_summary": candidate.get("insight_summary"),
                },
                "metadata": {
                    "category": "real_shadow_holdout",
                    "complexity": self._infer_complexity(target_ir),
                    "source_session_id": candidate.get("source_session_id"),
                    "provider": (candidate.get("metadata", {}) or {}).get("provider"),
                    "model": (candidate.get("metadata", {}) or {}).get("model"),
                    "placeholder_resolution_status": question_resolution.get(
                        "resolution_status",
                        "resolved" if resolved_question or clarification_answers else "pending",
                    ),
                },
                "review": {
                    "notes": template.get("notes", ""),
                    "privacy_checked": bool(template.get("privacy_checked")),
                    "sql_checked": bool(template.get("sql_checked")),
                    "semantic_checked": bool(template.get("semantic_checked")),
                    "evidence_checked": bool(template.get("evidence_checked")),
                    "reviewer": template.get("reviewer", ""),
                    "reviewed_at": template.get("reviewed_at", ""),
                    "label_quality": template.get("label_quality", "pending"),
                    "resolved_question_used": resolved_question
                    != str(
                        candidate.get("question_redacted")
                        if template.get("question_use_redacted")
                        else candidate.get("question")
                    ),
                    "standalone_context_resolution_used": bool(
                        str(standalone_context_resolution.get("status", "")).strip().lower()
                        == "resolved"
                        and str(standalone_context_resolution.get("resolved_question", "")).strip()
                    ),
                    "clarification_resolution_used": bool(clarification_answers),
                },
            }
            if reference_sql is not None:
                approved_case["reference_sql"] = reference_sql
                if reference_bind_params:
                    approved_case["reference_bind_params"] = reference_bind_params
                if self._production_result_adds_derived_columns(target_ir):
                    approved_case["l2_compare_reference_columns_only"] = True
            approved_cases.append(approved_case)

        manifest = {
            "reviewed_candidates_path": _portable_path(reviewed_candidates_path),
            "approved_count": len(approved_cases),
            "pending_count": pending_count,
            "rejected_count": rejected_count,
            "invalid_approved_count": invalid_approved_count,
            "time_rebased_count": time_rebased_count,
            "output_dataset_path": _portable_path(output_dataset_path),
        }
        output_dataset_path.parent.mkdir(parents=True, exist_ok=True)
        output_dataset_path.write_text(
            json.dumps(approved_cases, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if output_manifest_path is not None:
            output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
            output_manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return manifest

    def _is_valid_approved_candidate(
        self, candidate: dict[str, Any], template: dict[str, Any]
    ) -> bool:
        required_checks = ["privacy_checked", "sql_checked", "semantic_checked", "evidence_checked"]
        if any(not bool(template.get(key)) for key in required_checks):
            return False
        if (
            not isinstance(template.get("reviewer"), str)
            or not template.get("reviewer", "").strip()
        ):
            return False
        if (
            not isinstance(template.get("reviewed_at"), str)
            or not template.get("reviewed_at", "").strip()
        ):
            return False
        target_ir = candidate.get("target_ir")
        if not isinstance(target_ir, dict) or not target_ir.get("intent_type"):
            return False
        return True

    def _infer_complexity(self, target_ir: dict[str, Any]) -> str:
        metrics = target_ir.get("metrics", []) if isinstance(target_ir.get("metrics"), list) else []
        dimensions = (
            target_ir.get("dimensions", []) if isinstance(target_ir.get("dimensions"), list) else []
        )
        if len(metrics) > 1 or len(dimensions) > 1:
            return "L3"
        if target_ir.get("requires_clarification"):
            return "L2"
        return "L1"

    def _infer_expected_strategy(self, candidate: dict[str, Any]) -> str:
        target_sql_draft = candidate.get("target_sql_draft", {})
        if isinstance(target_sql_draft, dict):
            steps = target_sql_draft.get("steps", [])
            if isinstance(steps, list) and len(steps) > 1:
                return "multi_step"
        target_sql = candidate.get("target_sql", [])
        if isinstance(target_sql, list) and len(target_sql) > 1:
            return "multi_step"
        return "single_sql"

    def _target_sql(self, candidate: dict[str, Any]) -> list[str]:
        target_sql = candidate.get("target_sql", [])
        if not isinstance(target_sql, list):
            return []
        return [str(item).strip() for item in target_sql if str(item).strip()]

    def _rebase_relative_time_assets(
        self,
        *,
        target_ir: dict[str, Any],
        target_sql: list[str],
        resolved_question: str,
    ) -> tuple[dict[str, Any], list[str], bool]:
        rebased_target_ir = deepcopy(target_ir)
        if not self._looks_like_relative_time_question(resolved_question):
            return rebased_target_ir, target_sql, False
        existing_time_range = (
            rebased_target_ir.get("time_range")
            if isinstance(rebased_target_ir.get("time_range"), dict)
            else None
        )
        if existing_time_range is None:
            return rebased_target_ir, target_sql, False
        old_start = self._non_empty_string(existing_time_range.get("start"))
        old_end = self._non_empty_string(existing_time_range.get("end"))
        if old_start is None or old_end is None:
            return rebased_target_ir, target_sql, False
        parsed_time_range = parse_time_range(
            resolved_question,
            today=self._evaluation_reference_date(),
        )
        if parsed_time_range is None:
            return rebased_target_ir, target_sql, False
        new_start = self._non_empty_string(parsed_time_range.get("start"))
        new_end = self._non_empty_string(parsed_time_range.get("end"))
        if new_start is None or new_end is None:
            return rebased_target_ir, target_sql, False
        if old_start == new_start and old_end == new_end:
            return rebased_target_ir, target_sql, False

        rebased_target_sql = [
            self._replace_date_literal(
                sql,
                old_start=old_start,
                old_end=old_end,
                new_start=new_start,
                new_end=new_end,
            )
            for sql in target_sql
        ]
        rebased_target_ir["time_range"] = {"start": new_start, "end": new_end}
        return rebased_target_ir, rebased_target_sql, True

    def _replace_date_literal(
        self,
        sql: str,
        *,
        old_start: str,
        old_end: str,
        new_start: str,
        new_end: str,
    ) -> str:
        return (
            sql.replace(f"'{old_start}'", f"'{new_start}'")
            .replace(f'"{old_start}"', f'"{new_start}"')
            .replace(f"'{old_end}'", f"'{new_end}'")
            .replace(f'"{old_end}"', f'"{new_end}"')
        )

    def _looks_like_relative_time_question(self, question: str) -> bool:
        text = str(question or "").strip()
        if not text:
            return False
        relative_markers = (
            "最近",
            "近",
            "过去",
            "昨天",
            "前天",
            "本周",
            "本月",
            "本季度",
            "今年",
            "上周",
            "上月",
            "上个月",
            "上季度",
            "去年",
        )
        return any(marker in text for marker in relative_markers)

    def _non_empty_string(self, value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        stripped = value.strip()
        return stripped or None

    def _evaluation_reference_date(self) -> date:
        raw_value = (
            os.environ.get("INSIGHTSQL_EVAL_REFERENCE_DATE")
            or os.environ.get("INSIGHTSQL_REFERENCE_DATE")
            or DEFAULT_EVALUATION_REFERENCE_DATE
        )
        try:
            return date.fromisoformat(raw_value)
        except ValueError:
            return date.fromisoformat(DEFAULT_EVALUATION_REFERENCE_DATE)

    def _single_step_reference_sql(
        self, candidate: dict[str, Any], target_sql: list[str]
    ) -> str | None:
        if self._infer_expected_strategy(candidate) != "single_sql":
            return None
        if len(target_sql) != 1:
            return None
        sql = target_sql[0]
        if "..." in sql:
            return None
        return sql

    def _single_step_reference_bind_params(
        self,
        candidate: dict[str, Any],
        *,
        original_target_ir: dict[str, Any],
        rebased_target_ir: dict[str, Any],
    ) -> dict[str, Any]:
        if self._infer_expected_strategy(candidate) != "single_sql":
            return {}
        target_sql_draft = candidate.get("target_sql_draft", {})
        steps = (
            target_sql_draft.get("steps", [])
            if isinstance(target_sql_draft, dict)
            else []
        )
        if len(steps) != 1 or not isinstance(steps[0], dict):
            return {}
        bind_params = steps[0].get("bind_params", {})
        if not isinstance(bind_params, dict):
            return {}

        rebased_params = deepcopy(bind_params)
        original_time_range = original_target_ir.get("time_range")
        rebased_time_range = rebased_target_ir.get("time_range")
        if not isinstance(original_time_range, dict) or not isinstance(
            rebased_time_range, dict
        ):
            return rebased_params
        replacements = (
            (original_time_range.get("start"), rebased_time_range.get("start")),
            (original_time_range.get("end"), rebased_time_range.get("end")),
        )
        for key, value in rebased_params.items():
            for old_value, new_value in replacements:
                if value == old_value and new_value is not None:
                    rebased_params[key] = new_value
                    break
        return rebased_params

    def _production_result_adds_derived_columns(self, target_ir: dict[str, Any]) -> bool:
        metrics = {
            str(metric).strip()
            for metric in target_ir.get("metrics", [])
            if str(metric).strip()
        }
        auto_derivation_rules = (
            ("毛利率", {"毛利", "营收"}),
            ("客单价", {"营收", "订单数"}),
        )
        return any(
            derived_metric not in metrics and dependencies <= metrics
            for derived_metric, dependencies in auto_derivation_rules
        )

    def _resolve_evaluation_question(
        self,
        *,
        candidate: dict[str, Any],
        template: dict[str, Any],
        question_resolution: dict[str, Any],
        standalone_context_resolution: dict[str, Any],
    ) -> str:
        standalone_resolved_question = str(
            standalone_context_resolution.get("resolved_question", "")
        ).strip()
        if (
            str(standalone_context_resolution.get("status", "")).strip().lower() == "resolved"
            and standalone_resolved_question
        ):
            return standalone_resolved_question
        resolved_question = str(question_resolution.get("resolved_question", "")).strip()
        if resolved_question:
            return resolved_question
        return str(
            candidate.get("question_redacted")
            if template.get("question_use_redacted")
            else candidate.get("question")
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge reviewed real holdout candidates into approved dataset."
    )
    parser.add_argument(
        "--reviewed-candidates",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.reviewed.json"
        ),
        help="Path to reviewed candidate JSON.",
    )
    parser.add_argument(
        "--output-dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_shadow_holdout.json"
        ),
        help="Where to write approved holdout dataset.",
    )
    parser.add_argument(
        "--output-manifest",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "real_shadow_holdout_manifest.json"
        ),
        help="Where to write merge manifest.",
    )
    args = parser.parse_args()

    manifest = ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=Path(args.reviewed_candidates),
        output_dataset_path=Path(args.output_dataset),
        output_manifest_path=Path(args.output_manifest),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
