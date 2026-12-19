from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import (
    RUNTIME_FEEDBACK_PROVIDER_LABELS,
    format_boolean_label,
)

PLACEHOLDER_PATTERN = re.compile(r"<[^<>]+>")
ROOT = Path(__file__).resolve().parents[2]


REAL_REQUIRED_APPROVAL_FIELDS = [
    "privacy_checked",
    "sql_checked",
    "semantic_checked",
    "evidence_checked",
    "reviewer",
    "reviewed_at",
]
DEMO_REQUIRED_APPROVAL_FIELDS = [
    "question_ok",
    "expected_ir_ok",
    "reviewer",
    "reviewed_at",
]
REVIEW_TYPE_LABELS = {
    "real": "真实留出集",
    "demo_enterprise": "Demo 企业留出集",
    "unknown": "未知",
}
APPROVAL_FIELD_LABELS = {
    "privacy_checked": "隐私检查",
    "sql_checked": "SQL 检查",
    "semantic_checked": "语义检查",
    "evidence_checked": "证据检查",
    "reviewer": "审核人",
    "reviewed_at": "审核时间",
    "question_ok": "问题可用",
    "expected_ir_ok": "期望 IR 可用",
    "question_resolution": "问题解析",
}


def _read_reviewed_payload(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _format_review_type_label(review_type: Any) -> str:
    text = str(review_type or "unknown")
    return REVIEW_TYPE_LABELS.get(text, text)


def _format_approval_field_label(field: Any) -> str:
    text = str(field)
    return APPROVAL_FIELD_LABELS.get(text, text)


def _format_provider_label(provider: Any) -> str:
    text = str(provider or "unknown")
    return RUNTIME_FEEDBACK_PROVIDER_LABELS.get(text, text)


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class HoldoutReviewValidator:
    def validate(self, reviewed_path: Path, *, output_path: Path | None = None) -> dict[str, Any]:
        payload = _read_reviewed_payload(reviewed_path)
        candidates = (
            payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
        )
        review_type = self._detect_review_type(candidates)
        summary = {
            "review_type": review_type,
            "candidate_count": len(candidates),
            "pending_count": 0,
            "approved_count": 0,
            "rejected_count": 0,
            "invalid_approved_count": 0,
            "placeholder_input_count": 0,
            "placeholder_resolution_pending_count": 0,
            "resolved_question_count": 0,
            "clarification_resolution_count": 0,
            "redacted_question_preferred_count": 0,
            "provider_distribution": {},
            "review_status_distribution": {},
        }
        issues: list[dict[str, Any]] = []

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            status = str(candidate.get("review_status", "pending"))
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
            metadata = (
                candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
            )
            provider = str(metadata.get("provider", "unknown"))
            summary["provider_distribution"][provider] = (
                summary["provider_distribution"].get(provider, 0) + 1
            )
            summary["review_status_distribution"][status] = (
                summary["review_status_distribution"].get(status, 0) + 1
            )
            if template.get("question_use_redacted"):
                summary["redacted_question_preferred_count"] += 1
            placeholder_state = self._placeholder_resolution_state(
                candidate, template, question_resolution
            )
            if placeholder_state["placeholder_count"] > 0:
                summary["placeholder_input_count"] += 1
            if placeholder_state["has_resolved_question"]:
                summary["resolved_question_count"] += 1
            elif placeholder_state["has_clarification_answers"]:
                summary["clarification_resolution_count"] += 1
            elif placeholder_state["needs_resolution"]:
                summary["placeholder_resolution_pending_count"] += 1

            if status == "rejected":
                summary["rejected_count"] += 1
            elif template.get("approved"):
                summary["approved_count"] += 1
                missing = self._collect_missing_fields(template, review_type)
                if missing:
                    summary["invalid_approved_count"] += 1
                    issues.append(
                        {
                            "candidate_id": candidate.get("candidate_id"),
                            "type": "invalid_approved",
                            "review_type": review_type,
                            "missing_fields": sorted(set(missing)),
                        }
                    )
                elif placeholder_state["needs_resolution"]:
                    issues.append(
                        {
                            "candidate_id": candidate.get("candidate_id"),
                            "type": "placeholder_resolution_missing",
                            "review_type": review_type,
                            "missing_fields": ["question_resolution"],
                        }
                    )
            else:
                summary["pending_count"] += 1

        report = {
            "reviewed_path": _portable_path(reviewed_path),
            "summary": summary,
            "issues": issues,
            "valid": summary["invalid_approved_count"] == 0,
            "evaluation_ready": summary["invalid_approved_count"] == 0
            and summary["placeholder_resolution_pending_count"] == 0,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self.render_markdown(report), encoding="utf-8"
            )
        return report

    def _detect_review_type(self, candidates: list[Any]) -> str:
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = candidate.get("review_template", {})
            if not isinstance(template, dict):
                continue
            if "question_ok" in template or "expected_ir_ok" in template:
                return "demo_enterprise"
            if any(field in template for field in REAL_REQUIRED_APPROVAL_FIELDS):
                return "real"
        return "unknown"

    def _collect_missing_fields(self, template: dict[str, Any], review_type: str) -> list[str]:
        missing: list[str] = []
        if review_type == "demo_enterprise":
            for field in DEMO_REQUIRED_APPROVAL_FIELDS:
                if field in ("reviewer", "reviewed_at"):
                    if not str(template.get(field, "")).strip():
                        missing.append(field)
                    continue
                if not bool(template.get(field)):
                    missing.append(field)
            return missing

        for field in REAL_REQUIRED_APPROVAL_FIELDS:
            if field in ("reviewer", "reviewed_at"):
                if not str(template.get(field, "")).strip():
                    missing.append(field)
                continue
            if not bool(template.get(field)):
                missing.append(field)
        return missing

    def render_markdown(self, report: dict[str, Any]) -> str:
        summary = report["summary"]
        lines = [
            "# 留出集审核校验",
            "",
            f"- 审核类型: `{_format_review_type_label(summary['review_type'])}`",
            f"- 候选数: `{summary['candidate_count']}`",
            f"- 待审核: `{summary['pending_count']}`",
            f"- 已批准: `{summary['approved_count']}`",
            f"- 已拒绝: `{summary['rejected_count']}`",
            f"- 异常批准: `{summary['invalid_approved_count']}`",
            f"- 占位输入: `{summary['placeholder_input_count']}`",
            f"- 占位解析待补: `{summary['placeholder_resolution_pending_count']}`",
            f"- 已解析问题: `{summary['resolved_question_count']}`",
            f"- 澄清解析问题: `{summary['clarification_resolution_count']}`",
            f"- 校验通过: `{format_boolean_label(report['valid'])}`",
            f"- 评测就绪: `{format_boolean_label(report['evaluation_ready'])}`",
            "",
        ]
        if summary["provider_distribution"]:
            lines.extend(["## 供应商分布", ""])
            for provider, count in summary["provider_distribution"].items():
                lines.append(f"- `{_format_provider_label(provider)}`: `{count}`")
            lines.append("")
        if report["issues"]:
            lines.extend(["## 问题明细", ""])
            for issue in report["issues"]:
                missing_fields = [
                    _format_approval_field_label(field)
                    for field in issue.get("missing_fields", [])
                ]
                lines.append(
                    f"- `{issue['candidate_id']}`: {'、'.join(missing_fields)}"
                )
        else:
            lines.extend(["## 问题明细", "", "- 无"])
        lines.append("")
        return "\n".join(lines)

    def _placeholder_resolution_state(
        self,
        candidate: dict[str, Any],
        template: dict[str, Any],
        question_resolution: dict[str, Any],
    ) -> dict[str, Any]:
        question = str(candidate.get("question", "")).strip()
        question_redacted = str(candidate.get("question_redacted", "")).strip()
        evaluation_question = (
            question_redacted if bool(template.get("question_use_redacted")) else question
        )
        placeholder_count = len(PLACEHOLDER_PATTERN.findall(evaluation_question))
        resolved_question = str(question_resolution.get("resolved_question", "")).strip()
        clarification_answers = (
            question_resolution.get("clarification_answers")
            if isinstance(question_resolution.get("clarification_answers"), dict)
            else {}
        )
        has_resolved_question = bool(resolved_question) and not PLACEHOLDER_PATTERN.search(
            resolved_question
        )
        has_clarification_answers = bool(clarification_answers)
        needs_resolution = (
            placeholder_count > 0 and not has_resolved_question and not has_clarification_answers
        )
        return {
            "placeholder_count": placeholder_count,
            "has_resolved_question": has_resolved_question,
            "has_clarification_answers": has_clarification_answers,
            "needs_resolution": needs_resolution,
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate reviewed holdout files before merging to final shadow holdout."
    )
    parser.add_argument("--reviewed", required=True, help="Path to reviewed holdout JSON.")
    parser.add_argument("--output", required=True, help="Where to write validation JSON.")
    args = parser.parse_args()

    report = HoldoutReviewValidator().validate(Path(args.reviewed), output_path=Path(args.output))
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
