from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from evaluation.feedback.result_quality_review import (
    result_quality_failed_trace_stages,
    result_quality_needs_review,
    result_quality_warning_codes,
)
from evaluation.feedback.trusted_observability_export import (
    merge_int_distributions,
    trusted_observability_evidence_type_distribution,
    trusted_observability_missing_evidence_distribution,
    trusted_observability_review_actions,
    trusted_observability_semantic_evidence_count_distribution,
    trusted_observability_trace_failure_samples,
)
from evaluation.metrics.provider_classification import is_model_backed_provider

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FEEDBACK = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
DEFAULT_OUTPUT = (
    ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision.jsonl"
)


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


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labeled: dict[str, int] = {}
    for key, count in distribution.items():
        label = labels.get(key, key)
        labeled[label] = labeled.get(label, 0) + count
    return dict(sorted(labeled.items()))


def _extend_unique_strings(target: list[str], values: list[str], *, limit: int = 10) -> None:
    for value in values:
        if value in target:
            continue
        target.append(value)
        if len(target) >= limit:
            return


def _trace_metadata(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
    understanding_trace = trace.get("understanding_trace", {})
    if not isinstance(understanding_trace, dict):
        understanding_trace = {}
    return trace, understanding_trace


class RuntimeFeedbackRevisionExporter:
    def export(self, *, feedback_path: Path, output_path: Path) -> dict[str, Any]:
        rows = _read_jsonl(feedback_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        exported: list[dict[str, Any]] = []
        feedback_type_distribution: dict[str, int] = {}
        skipped_result_quality_needs_review_count = 0
        skipped_result_quality_warning_code_distribution: dict[str, int] = {}
        skipped_result_quality_failed_trace_stage_distribution: dict[str, int] = {}
        trusted_evidence_type_distribution: dict[str, int] = {}
        trusted_missing_evidence_distribution: dict[str, int] = {}
        trusted_review_action_distribution: dict[str, int] = {}
        trusted_semantic_evidence_count_distribution: dict[str, int] = {}
        trusted_trace_failure_record_count = 0
        trusted_trace_failure_samples: list[str] = []
        skipped_result_quality_trace_failure_record_count = 0
        skipped_result_quality_trace_failure_samples: list[str] = []
        for row in rows:
            row_trusted_trace_failure_samples = trusted_observability_trace_failure_samples(row)
            if result_quality_needs_review(row):
                skipped_result_quality_needs_review_count += 1
                if row_trusted_trace_failure_samples:
                    skipped_result_quality_trace_failure_record_count += 1
                    _extend_unique_strings(
                        skipped_result_quality_trace_failure_samples,
                        row_trusted_trace_failure_samples,
                    )
                for warning_code in result_quality_warning_codes(row):
                    skipped_result_quality_warning_code_distribution[warning_code] = (
                        skipped_result_quality_warning_code_distribution.get(warning_code, 0) + 1
                    )
                for stage in result_quality_failed_trace_stages(row):
                    skipped_result_quality_failed_trace_stage_distribution[stage] = (
                        skipped_result_quality_failed_trace_stage_distribution.get(stage, 0) + 1
                    )
                continue

            helpful = bool(row.get("helpful"))
            rating = int(row.get("rating", 0) or 0)
            if helpful and rating >= 4:
                continue

            feedback_type = str(row.get("feedback_type", "unknown"))
            feedback_type_distribution[feedback_type] = (
                feedback_type_distribution.get(feedback_type, 0) + 1
            )
            if row_trusted_trace_failure_samples:
                trusted_trace_failure_record_count += 1
                _extend_unique_strings(
                    trusted_trace_failure_samples,
                    row_trusted_trace_failure_samples,
                )
            row_trusted_evidence_type_distribution = (
                trusted_observability_evidence_type_distribution(row)
            )
            row_trusted_missing_evidence_distribution = (
                trusted_observability_missing_evidence_distribution(row)
            )
            row_trusted_semantic_evidence_count_distribution = (
                trusted_observability_semantic_evidence_count_distribution(row)
            )
            row_trusted_review_actions = trusted_observability_review_actions(row)
            trusted_evidence_type_distribution = merge_int_distributions(
                trusted_evidence_type_distribution,
                row_trusted_evidence_type_distribution,
            )
            trusted_missing_evidence_distribution = merge_int_distributions(
                trusted_missing_evidence_distribution,
                row_trusted_missing_evidence_distribution,
            )
            trusted_semantic_evidence_count_distribution = merge_int_distributions(
                trusted_semantic_evidence_count_distribution,
                row_trusted_semantic_evidence_count_distribution,
            )
            for action in row_trusted_review_actions:
                action_key = str(action.get("key") or "")
                if not action_key:
                    continue
                action_count = int(action.get("count") or 0)
                if action_count <= 0:
                    continue
                trusted_review_action_distribution[action_key] = (
                    trusted_review_action_distribution.get(action_key, 0) + action_count
                )

            comment = row.get("comment")
            revision_instruction = (
                comment
                if isinstance(comment, str) and comment.strip()
                else "请根据用户反馈修正本次结果或交互。"
            )
            trace, understanding_trace = _trace_metadata(row)
            provider = understanding_trace.get("provider")
            model = understanding_trace.get("model")

            exported.append(
                {
                    "task": "runtime_feedback_revision",
                    "question": row.get("raw_question"),
                    "instruction": "用户认为当前结果或工作流需要修订。请结合结构化请求、计划与运行反馈，生成更合适的修订方向。",
                    "input": {
                        "structured_request": row.get("structured_request", {}),
                        "query_plan": row.get("query_plan", {}),
                        "feedback_type": feedback_type,
                        "rating": rating,
                        "helpful": helpful,
                        "comment": row.get("comment"),
                        "tags": row.get("tags", []),
                        "ui_context": row.get("ui_context", {}),
                        "trace": trace,
                    },
                    "output": {
                        "revision_required": True,
                        "revision_instruction": revision_instruction,
                        "target_action": "revise_answer",
                    },
                    "metadata": {
                        "session_id": row.get("session_id"),
                        "feedback_id": row.get("feedback_id"),
                        "runtime_backend": trace.get("runtime_backend"),
                        "provider": provider,
                        "model": model,
                        "model_backed": is_model_backed_provider(provider),
                        "trusted_observability_evidence_type_distribution": row_trusted_evidence_type_distribution,
                        "trusted_observability_missing_evidence_distribution": row_trusted_missing_evidence_distribution,
                        "trusted_observability_review_actions": row_trusted_review_actions,
                        "trusted_observability_semantic_evidence_count_distribution": row_trusted_semantic_evidence_count_distribution,
                        "trusted_observability_trace_failure_samples": row_trusted_trace_failure_samples,
                    },
                }
            )

        output_path.write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in exported)
            + ("\n" if exported else ""),
            encoding="utf-8",
        )
        manifest = {
            "source_feedback_path": str(feedback_path),
            "output_path": str(output_path),
            "record_count": len(exported),
            "feedback_type_distribution": feedback_type_distribution,
            "skipped_result_quality_needs_review_count": skipped_result_quality_needs_review_count,
            "skipped_result_quality_warning_code_distribution": dict(
                sorted(skipped_result_quality_warning_code_distribution.items())
            ),
            "skipped_result_quality_warning_label_distribution": _label_distribution(
                skipped_result_quality_warning_code_distribution,
                RESULT_QUALITY_WARNING_LABELS,
            ),
            "skipped_result_quality_failed_trace_stage_distribution": dict(
                sorted(skipped_result_quality_failed_trace_stage_distribution.items())
            ),
            "skipped_result_quality_trace_failure_record_count": skipped_result_quality_trace_failure_record_count,
            "skipped_result_quality_trace_failure_samples": skipped_result_quality_trace_failure_samples,
            "trusted_observability_evidence_type_distribution": trusted_evidence_type_distribution,
            "trusted_observability_missing_evidence_distribution": trusted_missing_evidence_distribution,
            "trusted_observability_review_action_distribution": dict(
                sorted(trusted_review_action_distribution.items())
            ),
            "trusted_observability_semantic_evidence_count_distribution": trusted_semantic_evidence_count_distribution,
            "trusted_observability_trace_failure_record_count": trusted_trace_failure_record_count,
            "trusted_observability_trace_failure_samples": trusted_trace_failure_samples,
        }
        manifest_path = output_path.with_name(f"{output_path.stem}_manifest.json")
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert runtime feedback into revision-style training samples."
    )
    parser.add_argument("--feedback", default=str(DEFAULT_FEEDBACK))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    manifest = RuntimeFeedbackRevisionExporter().export(
        feedback_path=Path(args.feedback),
        output_path=Path(args.output),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
