from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import (
    format_boolean_label,
    format_failure_stage_distribution,
    format_plain_distribution,
    format_runtime_feedback_provider_distribution,
    format_runtime_feedback_tag_distribution,
    format_trusted_observability_evidence_distribution,
    format_trusted_observability_review_action_distribution,
    format_trusted_observability_semantic_evidence_distribution,
)

from app.query_runtime.failure_attribution import normalize_failure_stage_distribution


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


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


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )


def _serialize_payload(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _build_chat_messages(row: dict[str, Any]) -> list[dict[str, str]]:
    question = str(row.get("question") or "")
    instruction = str(row.get("instruction") or "请根据输入完成任务。")
    input_payload = _serialize_payload(row.get("input", {}))
    output_payload = _serialize_payload(row.get("output", {}))
    return [
        {
            "role": "system",
            "content": "你是 InsightSQL 的训练助手，需要根据用户反馈样本生成稳定、可执行的结构化结果。",
        },
        {
            "role": "user",
            "content": "\n\n".join(
                [
                    instruction,
                    f"原始问题: {question}",
                    f"输入上下文: {input_payload}",
                ]
            ),
        },
        {
            "role": "assistant",
            "content": output_payload,
        },
    ]


def _collect_quality_slices(rows: list[dict[str, Any]]) -> dict[str, Any]:
    provider_distribution: dict[str, int] = {}
    tag_distribution: dict[str, int] = {}
    fallback_record_count = 0
    repair_record_count = 0
    for row in rows:
        input_payload = row.get("input", {})
        if not isinstance(input_payload, dict):
            input_payload = {}
        metadata = row.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}
        trace = input_payload.get("trace") if isinstance(input_payload.get("trace"), dict) else row.get("trace", {})
        if not isinstance(trace, dict):
            trace = {}
        provider_summary = trace.get("provider_summary", {}) if isinstance(trace.get("provider_summary"), dict) else {}
        understanding_trace = trace.get("understanding_trace", {}) if isinstance(trace.get("understanding_trace"), dict) else {}
        insight_trace = trace.get("insight_trace", {}) if isinstance(trace.get("insight_trace"), dict) else {}
        repair_summary = trace.get("repair_summary", {}) if isinstance(trace.get("repair_summary"), dict) else {}
        provider = (
            metadata.get("provider")
            or provider_summary.get("understanding_provider")
            or understanding_trace.get("provider")
            or "unknown"
        )
        provider_distribution[str(provider)] = provider_distribution.get(str(provider), 0) + 1
        if (
            provider_summary.get("understanding_used_fallback")
            or provider_summary.get("insight_used_fallback")
            or understanding_trace.get("used_fallback")
            or insight_trace.get("used_fallback")
        ):
            fallback_record_count += 1
        if int(repair_summary.get("repair_attempt_count", 0) or 0) > 0:
            repair_record_count += 1
        tags = input_payload.get("tags", [])
        if isinstance(tags, list):
            for tag in tags:
                tag_key = str(tag)
                tag_distribution[tag_key] = tag_distribution.get(tag_key, 0) + 1
    return {
        "provider_distribution": provider_distribution,
        "tag_distribution": tag_distribution,
        "fallback_record_count": fallback_record_count,
        "repair_record_count": repair_record_count,
    }


def _read_int_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        count = int(raw_count or 0)
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return distribution


def _read_failure_stage_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    return normalize_failure_stage_distribution(payload.get(key, {}))


def _read_str_dict(payload: dict[str, Any], key: str) -> dict[str, str]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    return {str(raw_key): str(raw_value) for raw_key, raw_value in value.items()}


def _read_string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _merge_int_distributions(*distributions: dict[str, int]) -> dict[str, int]:
    merged: dict[str, int] = {}
    for distribution in distributions:
        for key, count in distribution.items():
            if count <= 0:
                continue
            merged[key] = merged.get(key, 0) + count
    return dict(sorted(merged.items()))


def _merge_unique_strings(*groups: list[str], limit: int = 10) -> list[str]:
    merged: list[str] = []
    for group in groups:
        for item in group:
            if item in merged:
                continue
            merged.append(item)
            if len(merged) >= limit:
                return merged
    return merged


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labeled: dict[str, int] = {}
    for key, count in distribution.items():
        label = labels.get(key, key)
        labeled[label] = labeled.get(label, 0) + count
    return dict(sorted(labeled.items()))


class RuntimeFeedbackTrainingPackBuilder:
    def build(
        self,
        *,
        feedback_manifest_path: Path,
        preference_dataset_path: Path,
        preference_manifest_path: Path,
        revision_dataset_path: Path,
        revision_manifest_path: Path,
        runtime_dashboard_path: Path,
        output_path: Path | None = None,
        output_dataset_dir: Path | None = None,
        min_records: int = 20,
        min_negative_records: int = 3,
        min_revision_records: int = 3,
    ) -> dict[str, Any]:
        feedback_manifest = _read_json(feedback_manifest_path)
        preference_rows = _read_jsonl(preference_dataset_path)
        preference_manifest = _read_json(preference_manifest_path)
        revision_rows = _read_jsonl(revision_dataset_path)
        revision_manifest = _read_json(revision_manifest_path)
        runtime_dashboard = _read_json(runtime_dashboard_path)
        runtime_dashboard_distributions = runtime_dashboard.get("distributions", {})
        if not isinstance(runtime_dashboard_distributions, dict):
            runtime_dashboard_distributions = {}
        dashboard_tag_distribution = _read_int_distribution(
            runtime_dashboard_distributions,
            "tag_distribution",
        )

        feedback_record_count = int(feedback_manifest.get("record_count", 0) or 0)
        preference_record_count = int(preference_manifest.get("record_count", 0) or 0)
        revision_record_count = int(revision_manifest.get("record_count", 0) or 0)
        needs_revision_count = int(preference_manifest.get("needs_revision_count", 0) or 0)
        accepted_count = int(preference_manifest.get("accepted_count", 0) or 0)
        average_preference_score = float(preference_manifest.get("average_preference_score", 0.0) or 0.0)
        preference_skipped_result_quality_needs_review_count = int(
            preference_manifest.get("skipped_result_quality_needs_review_count", 0) or 0
        )
        revision_skipped_result_quality_needs_review_count = int(
            revision_manifest.get("skipped_result_quality_needs_review_count", 0) or 0
        )
        skipped_result_quality_needs_review_count = (
            preference_skipped_result_quality_needs_review_count
            + revision_skipped_result_quality_needs_review_count
        )
        preference_warning_code_distribution = _read_int_distribution(
            preference_manifest, "skipped_result_quality_warning_code_distribution"
        )
        revision_warning_code_distribution = _read_int_distribution(
            revision_manifest, "skipped_result_quality_warning_code_distribution"
        )
        skipped_result_quality_warning_code_distribution = _merge_int_distributions(
            preference_warning_code_distribution,
            revision_warning_code_distribution,
        )
        runtime_warning_labels = _read_str_dict(runtime_dashboard, "result_quality_warning_labels")
        preference_warning_label_distribution = _read_int_distribution(
            preference_manifest, "skipped_result_quality_warning_label_distribution"
        ) or _label_distribution(preference_warning_code_distribution, runtime_warning_labels)
        revision_warning_label_distribution = _read_int_distribution(
            revision_manifest, "skipped_result_quality_warning_label_distribution"
        ) or _label_distribution(revision_warning_code_distribution, runtime_warning_labels)
        skipped_result_quality_warning_label_distribution = _merge_int_distributions(
            preference_warning_label_distribution,
            revision_warning_label_distribution,
        )
        skipped_result_quality_failed_trace_stage_distribution = _merge_int_distributions(
            _read_failure_stage_distribution(
                preference_manifest, "skipped_result_quality_failed_trace_stage_distribution"
            ),
            _read_failure_stage_distribution(
                revision_manifest, "skipped_result_quality_failed_trace_stage_distribution"
            ),
        )
        skipped_result_quality_trace_failure_record_count = int(
            preference_manifest.get(
                "skipped_result_quality_trace_failure_record_count",
                0,
            )
            or 0
        ) + int(
            revision_manifest.get(
                "skipped_result_quality_trace_failure_record_count",
                0,
            )
            or 0
        )
        skipped_result_quality_trace_failure_samples = _merge_unique_strings(
            _read_string_list(
                preference_manifest,
                "skipped_result_quality_trace_failure_samples",
            ),
            _read_string_list(
                revision_manifest,
                "skipped_result_quality_trace_failure_samples",
            ),
        )
        trusted_observability_evidence_type_distribution = _merge_int_distributions(
            _read_int_distribution(
                preference_manifest, "trusted_observability_evidence_type_distribution"
            ),
            _read_int_distribution(
                revision_manifest, "trusted_observability_evidence_type_distribution"
            ),
        )
        trusted_observability_missing_evidence_distribution = _merge_int_distributions(
            _read_int_distribution(
                preference_manifest,
                "trusted_observability_missing_evidence_distribution",
            ),
            _read_int_distribution(
                revision_manifest,
                "trusted_observability_missing_evidence_distribution",
            ),
        )
        trusted_observability_review_action_distribution = _merge_int_distributions(
            _read_int_distribution(
                preference_manifest,
                "trusted_observability_review_action_distribution",
            ),
            _read_int_distribution(
                revision_manifest,
                "trusted_observability_review_action_distribution",
            ),
        )
        trusted_observability_semantic_evidence_count_distribution = _merge_int_distributions(
            _read_int_distribution(
                preference_manifest,
                "trusted_observability_semantic_evidence_count_distribution",
            ),
            _read_int_distribution(
                revision_manifest,
                "trusted_observability_semantic_evidence_count_distribution",
            ),
        )
        trusted_observability_trace_failure_record_count = int(
            preference_manifest.get(
                "trusted_observability_trace_failure_record_count",
                0,
            )
            or 0
        ) + int(
            revision_manifest.get(
                "trusted_observability_trace_failure_record_count",
                0,
            )
            or 0
        )
        trusted_observability_trace_failure_samples = _merge_unique_strings(
            _read_string_list(
                preference_manifest,
                "trusted_observability_trace_failure_samples",
            ),
            _read_string_list(
                revision_manifest,
                "trusted_observability_trace_failure_samples",
            ),
        )
        result_quality_quarantine_clear = skipped_result_quality_needs_review_count == 0
        trusted_observability_coverage_clear = not trusted_observability_missing_evidence_distribution

        unmet_conditions: list[str] = []
        if preference_record_count < min_records:
            unmet_conditions.append(f"偏好样本数不足，当前 {preference_record_count} < {min_records}")
        if needs_revision_count < min_negative_records:
            unmet_conditions.append(f"负样本数不足，当前 {needs_revision_count} < {min_negative_records}")
        if revision_record_count < min_revision_records:
            unmet_conditions.append(f"修订样本数不足，当前 {revision_record_count} < {min_revision_records}")
        if not result_quality_quarantine_clear:
            unmet_conditions.append(
                "结果质量待复核样本已被隔离，"
                f"当前 {skipped_result_quality_needs_review_count} 条需先完成复核"
            )
        if not trusted_observability_coverage_clear:
            unmet_conditions.append(
                "可信观测证据缺失，"
                "当前缺失类型 "
                f"{format_trusted_observability_evidence_distribution(trusted_observability_missing_evidence_distribution)}"
            )

        supervised_mix_rows: list[dict[str, Any]] = []
        instruction_mix_rows: list[dict[str, Any]] = []
        chat_mix_rows: list[dict[str, Any]] = []
        for row in preference_rows:
            mixed = dict(row)
            metadata = dict(mixed.get("metadata", {}))
            metadata["training_target"] = "preference"
            mixed["metadata"] = metadata
            supervised_mix_rows.append(mixed)
            instruction_mix_rows.append(
                {
                    "task": mixed.get("task"),
                    "question": mixed.get("question"),
                    "instruction": mixed.get("instruction"),
                    "input": _serialize_payload(mixed.get("input", {})),
                    "output": _serialize_payload(mixed.get("output", {})),
                    "metadata": metadata,
                }
            )
            chat_mix_rows.append(
                {
                    "task": mixed.get("task"),
                    "messages": _build_chat_messages(mixed),
                    "metadata": metadata,
                }
            )
        for row in revision_rows:
            mixed = dict(row)
            metadata = dict(mixed.get("metadata", {}))
            metadata["training_target"] = "revision"
            mixed["metadata"] = metadata
            supervised_mix_rows.append(mixed)
            instruction_mix_rows.append(
                {
                    "task": mixed.get("task"),
                    "question": mixed.get("question"),
                    "instruction": mixed.get("instruction"),
                    "input": _serialize_payload(mixed.get("input", {})),
                    "output": _serialize_payload(mixed.get("output", {})),
                    "metadata": metadata,
                }
            )
            chat_mix_rows.append(
                {
                    "task": mixed.get("task"),
                    "messages": _build_chat_messages(mixed),
                    "metadata": metadata,
                }
            )
        quality_slices = _collect_quality_slices(supervised_mix_rows)
        summary_tag_distribution = dashboard_tag_distribution or quality_slices["tag_distribution"]

        asset_paths = {
            "feedback_manifest_path": str(feedback_manifest_path),
            "preference_dataset_path": str(preference_dataset_path),
            "preference_manifest_path": str(preference_manifest_path),
            "revision_dataset_path": str(revision_dataset_path),
            "revision_manifest_path": str(revision_manifest_path),
            "runtime_dashboard_path": str(runtime_dashboard_path),
        }
        ready_for_preference_tuning = not unmet_conditions
        ready_for_revision_tuning = (
            revision_record_count >= min_revision_records
            and result_quality_quarantine_clear
            and trusted_observability_coverage_clear
        )
        ready_for_supervised_mix_tuning = (
            len(supervised_mix_rows) >= min_records
            and result_quality_quarantine_clear
            and trusted_observability_coverage_clear
        )

        if output_dataset_dir is not None:
            output_dataset_dir.mkdir(parents=True, exist_ok=True)
            preference_pack_path = output_dataset_dir / "runtime_feedback_preference_pack.jsonl"
            revision_pack_path = output_dataset_dir / "runtime_feedback_revision_pack.jsonl"
            supervised_mix_path = output_dataset_dir / "runtime_feedback_supervised_mix.jsonl"
            instruction_mix_path = output_dataset_dir / "runtime_feedback_instruction_mix.jsonl"
            chat_mix_path = output_dataset_dir / "runtime_feedback_chat_mix.jsonl"
            _write_jsonl(preference_pack_path, preference_rows)
            _write_jsonl(revision_pack_path, revision_rows)
            _write_jsonl(supervised_mix_path, supervised_mix_rows)
            _write_jsonl(instruction_mix_path, instruction_mix_rows)
            _write_jsonl(chat_mix_path, chat_mix_rows)
            pack_manifest = {
                "preference_record_count": len(preference_rows),
                "revision_record_count": len(revision_rows),
                "supervised_mix_record_count": len(supervised_mix_rows),
                "instruction_mix_record_count": len(instruction_mix_rows),
                "chat_mix_record_count": len(chat_mix_rows),
                "preference_skipped_result_quality_needs_review_count": preference_skipped_result_quality_needs_review_count,
                "revision_skipped_result_quality_needs_review_count": revision_skipped_result_quality_needs_review_count,
                "skipped_result_quality_needs_review_count": skipped_result_quality_needs_review_count,
                "skipped_result_quality_warning_code_distribution": skipped_result_quality_warning_code_distribution,
                "skipped_result_quality_warning_label_distribution": skipped_result_quality_warning_label_distribution,
                "skipped_result_quality_failed_trace_stage_distribution": skipped_result_quality_failed_trace_stage_distribution,
                "skipped_result_quality_trace_failure_record_count": skipped_result_quality_trace_failure_record_count,
                "skipped_result_quality_trace_failure_samples": skipped_result_quality_trace_failure_samples,
                "trusted_observability_evidence_type_distribution": trusted_observability_evidence_type_distribution,
                "trusted_observability_missing_evidence_distribution": trusted_observability_missing_evidence_distribution,
                "trusted_observability_review_action_distribution": trusted_observability_review_action_distribution,
                "trusted_observability_semantic_evidence_count_distribution": trusted_observability_semantic_evidence_count_distribution,
                "trusted_observability_trace_failure_record_count": trusted_observability_trace_failure_record_count,
                "trusted_observability_trace_failure_samples": trusted_observability_trace_failure_samples,
                "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
                **quality_slices,
                "ready_for_preference_tuning": ready_for_preference_tuning,
                "ready_for_revision_tuning": ready_for_revision_tuning,
            }
            pack_manifest_path = output_dataset_dir / "runtime_feedback_training_pack_manifest.json"
            pack_manifest_path.write_text(json.dumps(pack_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            asset_paths.update(
                {
                    "preference_pack_path": str(preference_pack_path),
                    "revision_pack_path": str(revision_pack_path),
                    "supervised_mix_path": str(supervised_mix_path),
                    "instruction_mix_path": str(instruction_mix_path),
                    "chat_mix_path": str(chat_mix_path),
                    "pack_manifest_path": str(pack_manifest_path),
                }
            )

        payload = {
            "summary": {
                "feedback_record_count": feedback_record_count,
                "preference_record_count": preference_record_count,
                "revision_record_count": revision_record_count,
                "supervised_mix_record_count": len(supervised_mix_rows),
                "instruction_mix_record_count": len(instruction_mix_rows),
                "chat_mix_record_count": len(chat_mix_rows),
                "visualization_override_record_count": int(
                    runtime_dashboard.get("summary", {}).get("visualization_override_record_count", 0) or 0
                ),
                "accepted_count": accepted_count,
                "needs_revision_count": needs_revision_count,
                "average_preference_score": average_preference_score,
                "preference_skipped_result_quality_needs_review_count": preference_skipped_result_quality_needs_review_count,
                "revision_skipped_result_quality_needs_review_count": revision_skipped_result_quality_needs_review_count,
                "skipped_result_quality_needs_review_count": skipped_result_quality_needs_review_count,
                "skipped_result_quality_warning_code_distribution": skipped_result_quality_warning_code_distribution,
                "skipped_result_quality_warning_label_distribution": skipped_result_quality_warning_label_distribution,
                "skipped_result_quality_failed_trace_stage_distribution": skipped_result_quality_failed_trace_stage_distribution,
                "skipped_result_quality_trace_failure_record_count": skipped_result_quality_trace_failure_record_count,
                "skipped_result_quality_trace_failure_samples": skipped_result_quality_trace_failure_samples,
                "trusted_observability_evidence_type_distribution": trusted_observability_evidence_type_distribution,
                "trusted_observability_missing_evidence_distribution": trusted_observability_missing_evidence_distribution,
                "trusted_observability_review_action_distribution": trusted_observability_review_action_distribution,
                "trusted_observability_semantic_evidence_count_distribution": trusted_observability_semantic_evidence_count_distribution,
                "trusted_observability_trace_failure_record_count": trusted_observability_trace_failure_record_count,
                "trusted_observability_trace_failure_samples": trusted_observability_trace_failure_samples,
                "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
                "min_records": min_records,
                "min_negative_records": min_negative_records,
                "min_revision_records": min_revision_records,
                "ready_for_preference_tuning": ready_for_preference_tuning,
                "ready_for_revision_tuning": ready_for_revision_tuning,
                "ready_for_supervised_mix_tuning": ready_for_supervised_mix_tuning,
                "unmet_conditions": unmet_conditions,
                "helpful_rate": float(runtime_dashboard.get("summary", {}).get("helpful_rate", 0.0) or 0.0),
                "accepted_rate": float(runtime_dashboard.get("summary", {}).get("accepted_rate", 0.0) or 0.0),
                "fallback_record_count": quality_slices["fallback_record_count"],
                "repair_record_count": quality_slices["repair_record_count"],
                "provider_distribution": quality_slices["provider_distribution"],
                "tag_distribution": summary_tag_distribution,
            },
            "assets": asset_paths,
            "runtime_dashboard": runtime_dashboard,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            output_path.with_suffix(".md").write_text(self.render_markdown(payload), encoding="utf-8")
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        unmet = summary.get("unmet_conditions", [])
        skipped_warning_distribution = (
            summary.get("skipped_result_quality_warning_label_distribution")
            or summary.get("skipped_result_quality_warning_code_distribution")
            or {}
        )
        lines = [
            "# 运行反馈训练包",
            "",
            "## 摘要",
            "",
            f"- 反馈记录: `{summary['feedback_record_count']}`",
            f"- 偏好样本: `{summary['preference_record_count']}`",
            f"- 修订样本: `{summary['revision_record_count']}`",
            f"- 监督混合样本: `{summary['supervised_mix_record_count']}`",
            f"- 指令混合样本: `{summary['instruction_mix_record_count']}`",
            f"- 对话混合样本: `{summary['chat_mix_record_count']}`",
            f"- 可视化覆盖样本: `{summary['visualization_override_record_count']}`",
            f"- 已接受样本: `{summary['accepted_count']}`",
            f"- 需修订样本: `{summary['needs_revision_count']}`",
            f"- 平均偏好分: `{summary['average_preference_score']}`",
            f"- 偏好样本隔离待复核记录: `{summary['preference_skipped_result_quality_needs_review_count']}`",
            f"- 修订样本隔离待复核记录: `{summary['revision_skipped_result_quality_needs_review_count']}`",
            f"- 隔离样本结果质量待复核记录: `{summary['skipped_result_quality_needs_review_count']}`",
            f"- 隔离样本结果质量复核信号: `{format_plain_distribution(skipped_warning_distribution)}`",
            f"- 隔离样本失败轨迹阶段: `{format_failure_stage_distribution(summary['skipped_result_quality_failed_trace_stage_distribution'])}`",
            f"- 隔离样本失败轨迹记录: `{summary['skipped_result_quality_trace_failure_record_count']}`",
            f"- 可信观测证据类型: `{format_trusted_observability_evidence_distribution(summary['trusted_observability_evidence_type_distribution'])}`",
            f"- 可信观测缺失证据: `{format_trusted_observability_evidence_distribution(summary['trusted_observability_missing_evidence_distribution'])}`",
            f"- 可信观测复核行动: `{format_trusted_observability_review_action_distribution(summary['trusted_observability_review_action_distribution'])}`",
            f"- 可信观测语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['trusted_observability_semantic_evidence_count_distribution'])}`",
            f"- 可信观测失败轨迹记录: `{summary['trusted_observability_trace_failure_record_count']}`",
            f"- 可信观测准入: `{format_boolean_label(summary['trusted_observability_coverage_clear'])}`",
            f"- 有帮助比例: `{summary['helpful_rate']}`",
            f"- 接受比例: `{summary['accepted_rate']}`",
            f"- 回退关联记录: `{summary['fallback_record_count']}`",
            f"- 修复关联记录: `{summary['repair_record_count']}`",
            f"- 供应商分布: `{format_runtime_feedback_provider_distribution(summary['provider_distribution'])}`",
            f"- 标签分布: `{format_runtime_feedback_tag_distribution(summary['tag_distribution'])}`",
            f"- 偏好调优就绪: `{format_boolean_label(summary['ready_for_preference_tuning'])}`",
            f"- 修订调优就绪: `{format_boolean_label(summary['ready_for_revision_tuning'])}`",
            f"- 监督混合调优就绪: `{format_boolean_label(summary['ready_for_supervised_mix_tuning'])}`",
            "",
            "## 未满足条件",
            "",
        ]
        if unmet:
            for item in unmet:
                lines.append(f"- {item}")
        else:
            lines.append("- 无")
        lines.append("")
        return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Package runtime feedback assets for later preference-style tuning.")
    parser.add_argument(
        "--feedback-manifest",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_manifest.json"),
    )
    parser.add_argument(
        "--preference-manifest",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference_manifest.json"),
    )
    parser.add_argument(
        "--preference-dataset",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference.jsonl"),
    )
    parser.add_argument(
        "--revision-manifest",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision_manifest.json"),
    )
    parser.add_argument(
        "--revision-dataset",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision.jsonl"),
    )
    parser.add_argument(
        "--runtime-dashboard",
        default=str(root / "modeling" / "reports" / "runtime-feedback-dashboard-latest.json"),
    )
    parser.add_argument(
        "--output",
        default=str(root / "modeling" / "reports" / "runtime-feedback-training-pack-latest.json"),
    )
    parser.add_argument(
        "--output-dataset-dir",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "training_pack"),
    )
    parser.add_argument("--min-records", type=int, default=20)
    parser.add_argument("--min-negative-records", type=int, default=3)
    parser.add_argument("--min-revision-records", type=int, default=3)
    args = parser.parse_args()

    payload = RuntimeFeedbackTrainingPackBuilder().build(
        feedback_manifest_path=Path(args.feedback_manifest),
        preference_dataset_path=Path(args.preference_dataset),
        preference_manifest_path=Path(args.preference_manifest),
        revision_dataset_path=Path(args.revision_dataset),
        revision_manifest_path=Path(args.revision_manifest),
        runtime_dashboard_path=Path(args.runtime_dashboard),
        output_path=Path(args.output),
        output_dataset_dir=Path(args.output_dataset_dir),
        min_records=args.min_records,
        min_negative_records=args.min_negative_records,
        min_revision_records=args.min_revision_records,
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
