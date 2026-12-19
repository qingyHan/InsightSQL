from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.application.governance_labels import (
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.query_runtime.failure_attribution import (
    FAILURE_STAGE_LABELS,
    FailureAttributionStage,
    normalize_failure_stage_distribution,
)
from evaluation.feedback.result_quality_review import (
    result_quality_failed_trace_stages,
    result_quality_needs_review,
    result_quality_observed,
    result_quality_warning_codes,
)
from evaluation.feedback.trusted_observability_export import (
    trusted_observability_evidence_type_distribution,
    trusted_observability_review_actions,
    trusted_observability_trace_failure_samples,
)
from evaluation.metrics.provider_classification import is_model_backed_provider
from evaluation.reporting.display_labels import format_boolean_label

TARGET_RUNTIME_FEEDBACK_RECORD_COUNT = 50
TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT = 10
TARGET_RUNTIME_FEEDBACK_REVISION_COUNT = 10
TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT = 10
FEEDBACK_TYPE_LABELS = {
    "result_quality": "结果质量",
    "visualization_preference": "图表偏好",
    "workflow": "工作流体验",
    "ui_experience": "页面交互",
}
FEEDBACK_TAG_LABELS = {
    "runtime": "运行态",
    "workflow": "工作流体验",
    "chart": "图表",
    "insight": "洞察",
    "accepted": "保留结果",
    "revision": "需要修订",
    "handoff": "交接",
    "visual_override": "图表调整",
    "metric_mismatch": "指标口径不准",
    "dimension_mismatch": "维度选择不准",
    "sql_issue": "SQL 可疑",
    "weak_evidence": "洞察证据不足",
    "chart_preference": "图表偏好",
    "repair_helpful": "修复有帮助",
    "latency": "响应偏慢",
    "needs_followup": "需要追问",
    "result_quality": "结果质量",
    "bootstrap": "Bootstrap 样本",
}
RUNTIME_FEEDBACK_PROVIDER_LABELS = {
    "api": "统一远程 API",
    "local_api": "本地/API 路由",
    "compatible_api": "兼容 API",
    "local_hybrid_api": "本地混合 API",
    "local": "本地模型",
    "heuristic": "规则引擎",
    "heuristic_fast_path": "规则快速路径",
    "fallback": "回退链路",
    "policy_guard": "策略阻断",
    "openai": "OpenAI",
    "deepseek": "DeepSeek",
    "unknown": "未知",
}
VISUALIZATION_OVERRIDE_LABELS = {
    "bar": "柱状图",
    "line": "折线图",
    "pie": "饼图",
    "table": "表格",
    "treemap": "矩形树图",
    "scatter": "散点图",
}
FEEDBACK_IMPACT_CONSUMER_LABELS = {
    "understanding": "意图理解",
    "planning": "查询规划",
    "sql_generation": "SQL 生成",
    "visualization": "可视化",
    "insight": "洞察生成",
}
FEEDBACK_SIGNAL_TYPE_LABELS = {
    "default_metric_fallback_negative": "默认指标回退负反馈",
    "semantic_object_mismatch": "语义对象不一致",
    "clarification_slot_frequency": "追问槽位频次",
}
RESULT_QUALITY_REVIEW_ACTION_LABELS = {
    "result_quality_review": "结果质量复核",
    "mark_for_revision": "标记为修订样本",
}
TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS = (
    trusted_observability_evidence_type_labels()
)
TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS = (
    trusted_observability_review_action_labels()
)
TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS = (
    trusted_observability_semantic_evidence_labels()
)
FAILURE_STAGE_LABELS_BY_VALUE = {
    stage.value: label for stage, label in FAILURE_STAGE_LABELS.items()
}
FAILURE_STAGE_ORDER = tuple(stage.value for stage in FailureAttributionStage)
TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_COUNT_KEYS = (
    "semantic_matched_metric_count",
    "semantic_matched_dimension_count",
    "semantic_matched_term_count",
    "semantic_time_rule_count",
    "semantic_sensitive_field_count",
    "semantic_role_policy_count",
    "semantic_schema_warning_count",
)
SEMANTIC_CONTEXT_EVIDENCE_COLLECTION_KEYS = {
    "semantic_matched_metric_count": "matched_metrics",
    "semantic_matched_dimension_count": "matched_dimensions",
    "semantic_matched_term_count": "matched_terms",
    "semantic_time_rule_count": "time_rules",
    "semantic_sensitive_field_count": "sensitive_fields",
    "semantic_role_policy_count": "role_policies",
    "semantic_schema_warning_count": "schema_warnings",
}


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labeled: dict[str, int] = {}
    for key, count in distribution.items():
        label = labels.get(key, key)
        labeled[label] = labeled.get(label, 0) + count
    return dict(sorted(labeled.items(), key=lambda item: (-item[1], item[0]))[:10])


def _sorted_distribution_entries(
    distribution: dict[str, int],
    *,
    order: tuple[str, ...] | None = None,
) -> list[tuple[str, int]]:
    entries: list[tuple[str, int]] = []
    for key, value in distribution.items():
        try:
            count = int(value or 0)
        except (TypeError, ValueError):
            continue
        if count > 0:
            entries.append((str(key), count))

    def sort_key(item: tuple[str, int]) -> tuple[int, str]:
        key = item[0]
        if order and key in order:
            return (order.index(key), "")
        return (len(order or ()), key)

    return sorted(entries, key=sort_key)


def _append_distribution_lines(
    lines: list[str],
    distribution: dict[str, int],
    *,
    labels: dict[str, str] | None = None,
    order: tuple[str, ...] | None = None,
    empty_text: str,
) -> None:
    entries = _sorted_distribution_entries(distribution, order=order)
    if entries:
        for key, value in entries:
            lines.append(f"- {(labels or {}).get(key, key)}: {value}")
    else:
        lines.append(empty_text)


def _trusted_observability_observed(trace: dict[str, Any]) -> bool:
    if _trusted_observability_evidence_types(trace):
        return True
    summary = trace.get("trusted_observability_summary")
    if not isinstance(summary, dict):
        return False
    try:
        return int(summary.get("trace_event_count") or 0) > 0
    except (TypeError, ValueError):
        return False


def _trusted_observability_evidence_types(
    trace: dict[str, Any],
    ui_context: dict[str, Any] | None = None,
) -> list[str]:
    distribution = trusted_observability_evidence_type_distribution(
        {"trace": trace, "ui_context": ui_context or {}}
    )
    return list(distribution)


def _trusted_observability_semantic_evidence_counts(
    trace: dict[str, Any],
    ui_context: dict[str, Any],
) -> dict[str, int]:
    summary = trace.get("trusted_observability_summary")
    if isinstance(summary, dict):
        summary_counts = _read_semantic_evidence_counts(summary)
        if summary_counts:
            return summary_counts

    semantic_context = trace.get("semantic_context")
    if isinstance(semantic_context, dict):
        context_counts = {
            count_key: len(collection)
            for count_key, collection_key in SEMANTIC_CONTEXT_EVIDENCE_COLLECTION_KEYS.items()
            if isinstance((collection := semantic_context.get(collection_key)), list)
            and len(collection) > 0
        }
        if context_counts:
            return context_counts

    ui_counts = ui_context.get("trusted_observability_semantic_evidence_counts")
    if isinstance(ui_counts, dict):
        return _read_semantic_evidence_counts(ui_counts)
    return {}


def _read_semantic_evidence_counts(payload: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key in TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_COUNT_KEYS:
        try:
            count = int(payload.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if count > 0:
            counts[key] = count
    return counts


def _safe_positive_int(value: Any) -> int:
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return max(count, 0)


def _trusted_observability_missing_evidence_types(
    trace: dict[str, Any],
    *,
    evidence_types: list[str],
    semantic_evidence_counts: dict[str, int],
) -> list[str]:
    summary = trace.get("trusted_observability_summary")
    summary = summary if isinstance(summary, dict) else {}
    evidence_type_set = set(evidence_types)
    missing: list[str] = []

    trace_events = trace.get("trace_events")
    if not isinstance(trace_events, list) or not trace_events:
        if (
            _safe_positive_int(summary.get("trace_event_count")) <= 0
            and "trace_events" not in evidence_type_set
        ):
            missing.append("trace_events")

    semantic_context = trace.get("semantic_context")
    if not isinstance(semantic_context, dict) or not semantic_context:
        if not semantic_evidence_counts:
            missing.append("semantic_context")

    if "sql_generation_provenance" not in evidence_type_set:
        missing.append("sql_generation_provenance")

    safety_decisions = trace.get("safety_decisions")
    if not isinstance(safety_decisions, list) or not safety_decisions:
        if (
            _safe_positive_int(summary.get("safety_decision_count")) <= 0
            and "safety_decisions" not in evidence_type_set
        ):
            missing.append("safety_decisions")

    repair_attempts = trace.get("repair_attempts")
    repair_summary = trace.get("repair_summary")
    repair_summary = repair_summary if isinstance(repair_summary, dict) else {}
    repair_attempts_recorded = isinstance(repair_attempts, list)
    repair_attempt_count_recorded = (
        "normalized_repair_attempt_count" in summary
        or "repair_attempt_count" in repair_summary
    )
    if (
        not repair_attempts_recorded
        and not repair_attempt_count_recorded
        and "repair_attempts" not in evidence_type_set
    ):
        missing.append("repair_attempts")
    return missing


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


class RuntimeFeedbackDashboardBuilder:
    def build(
        self,
        *,
        feedback_path: Path,
        feedback_manifest_path: Path,
        preference_path: Path,
        preference_manifest_path: Path,
        revision_manifest_path: Path,
        collection_workbook_manifest_path: Path | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        feedback_rows = _read_jsonl(feedback_path)
        feedback_manifest = _read_json(feedback_manifest_path)
        preference_rows = _read_jsonl(preference_path)
        preference_manifest = _read_json(preference_manifest_path)
        revision_manifest = _read_json(revision_manifest_path)
        collection_workbook_summary = (
            _read_json(collection_workbook_manifest_path)
            if collection_workbook_manifest_path is not None
            else {}
        )

        feedback_type_distribution: dict[str, int] = {}
        runtime_backend_distribution: dict[str, int] = {}
        provider_distribution: dict[str, int] = {}
        tag_distribution: dict[str, int] = {}
        visualization_override_distribution: dict[str, int] = {}
        result_quality_warning_code_distribution: dict[str, int] = {}
        result_quality_review_action_distribution: dict[str, int] = {}
        failed_trace_stage_distribution: dict[str, int] = {}
        feedback_impact_consumer_distribution: dict[str, int] = {}
        feedback_signal_type_distribution: dict[str, int] = {}
        trusted_observability_evidence_type_distribution: dict[str, int] = {}
        trusted_observability_missing_evidence_distribution: dict[str, int] = {}
        trusted_observability_review_action_distribution: dict[str, int] = {}
        trusted_observability_semantic_evidence_count_distribution: dict[str, int] = {}
        trusted_observability_trace_failure_samples_list: list[str] = []
        ratings: list[int] = []
        recent_comments: list[dict[str, Any]] = []
        override_record_count = 0
        result_quality_feedback_record_count = 0
        result_quality_needs_review_record_count = 0
        result_quality_review_action_record_count = 0
        model_backed_feedback_record_count = 0
        feedback_consumed_record_count = 0
        understanding_feedback_consumed_record_count = 0
        trusted_observability_observed_record_count = 0
        trusted_observability_missing_record_count = 0
        trusted_observability_semantic_evidence_record_count = 0
        trusted_observability_trace_failure_record_count = 0

        for row in feedback_rows:
            feedback_type = str(row.get("feedback_type", "unknown"))
            feedback_type_distribution[feedback_type] = (
                feedback_type_distribution.get(feedback_type, 0) + 1
            )

            ui_context = row.get("ui_context", {})
            if not isinstance(ui_context, dict):
                ui_context = {}

            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            runtime_backend = str(trace.get("runtime_backend", "unknown"))
            runtime_backend_distribution[runtime_backend] = (
                runtime_backend_distribution.get(runtime_backend, 0) + 1
            )

            understanding_trace = trace.get("understanding_trace", {})
            if not isinstance(understanding_trace, dict):
                understanding_trace = {}
            provider = str(understanding_trace.get("provider", "unknown"))
            provider_distribution[provider] = provider_distribution.get(provider, 0) + 1
            if is_model_backed_provider(provider):
                model_backed_feedback_record_count += 1
            for stage in result_quality_failed_trace_stages(row):
                failed_trace_stage_distribution[stage] = (
                    failed_trace_stage_distribution.get(stage, 0) + 1
                )
            trace_failure_samples = trusted_observability_trace_failure_samples(row)
            if trace_failure_samples:
                trusted_observability_trace_failure_record_count += 1
            for sample in trace_failure_samples:
                if sample in trusted_observability_trace_failure_samples_list:
                    continue
                trusted_observability_trace_failure_samples_list.append(sample)
                if len(trusted_observability_trace_failure_samples_list) >= 10:
                    break
            evidence_types = _trusted_observability_evidence_types(trace, ui_context)
            if evidence_types or _trusted_observability_observed(trace):
                trusted_observability_observed_record_count += 1
            for evidence_type in evidence_types:
                trusted_observability_evidence_type_distribution[evidence_type] = (
                    trusted_observability_evidence_type_distribution.get(evidence_type, 0)
                    + 1
                )
            semantic_evidence_counts = _trusted_observability_semantic_evidence_counts(
                trace,
                ui_context,
            )
            if semantic_evidence_counts:
                trusted_observability_semantic_evidence_record_count += 1
            for count_key, count in semantic_evidence_counts.items():
                trusted_observability_semantic_evidence_count_distribution[count_key] = (
                    trusted_observability_semantic_evidence_count_distribution.get(
                        count_key,
                        0,
                    )
                    + count
                )
            missing_evidence_types = _trusted_observability_missing_evidence_types(
                trace,
                evidence_types=evidence_types,
                semantic_evidence_counts=semantic_evidence_counts,
            )
            if missing_evidence_types:
                trusted_observability_missing_record_count += 1
            for evidence_type in missing_evidence_types:
                trusted_observability_missing_evidence_distribution[evidence_type] = (
                    trusted_observability_missing_evidence_distribution.get(evidence_type, 0)
                    + 1
                )
            for action in trusted_observability_review_actions(row):
                action_key = action.get("key")
                if not isinstance(action_key, str) or not action_key.strip():
                    continue
                try:
                    action_count = int(action.get("count", 1) or 1)
                except (TypeError, ValueError):
                    action_count = 1
                if action_count <= 0:
                    continue
                trusted_observability_review_action_distribution[action_key] = (
                    trusted_observability_review_action_distribution.get(action_key, 0)
                    + action_count
                )

            feedback_impact_summary = trace.get("feedback_impact_summary", {})
            if not isinstance(feedback_impact_summary, dict):
                feedback_impact_summary = {}
            if feedback_impact_summary.get("consumed"):
                feedback_consumed_record_count += 1
            consumers = feedback_impact_summary.get("consumers", [])
            if isinstance(consumers, list):
                for consumer in consumers:
                    consumer_key = str(consumer)
                    feedback_impact_consumer_distribution[consumer_key] = (
                        feedback_impact_consumer_distribution.get(consumer_key, 0) + 1
                    )
                    if consumer_key == "understanding":
                        understanding_feedback_consumed_record_count += 1
            signal_types = feedback_impact_summary.get("signal_types", [])
            if isinstance(signal_types, list):
                for signal_type in signal_types:
                    signal_key = str(signal_type)
                    feedback_signal_type_distribution[signal_key] = (
                        feedback_signal_type_distribution.get(signal_key, 0) + 1
                    )

            rating = row.get("rating")
            if isinstance(rating, int):
                ratings.append(rating)

            tags = row.get("tags", [])
            if isinstance(tags, list):
                for tag in tags:
                    tag_key = str(tag)
                    tag_distribution[tag_key] = tag_distribution.get(tag_key, 0) + 1

            overrides = ui_context.get("visualization_overrides", [])
            if isinstance(overrides, list) and overrides:
                override_record_count += 1
                for item in overrides:
                    if not isinstance(item, dict):
                        continue
                    chart_type = item.get("chart_type")
                    if isinstance(chart_type, str):
                        visualization_override_distribution[chart_type] = (
                            visualization_override_distribution.get(chart_type, 0) + 1
                        )

            warning_codes = result_quality_warning_codes(row)
            quality_observed = result_quality_observed(row)
            quality_needs_review = result_quality_needs_review(row)
            if quality_observed:
                result_quality_feedback_record_count += 1
            if quality_needs_review:
                result_quality_needs_review_record_count += 1
            for warning_code in warning_codes:
                result_quality_warning_code_distribution[warning_code] = (
                    result_quality_warning_code_distribution.get(warning_code, 0) + 1
                )
            review_action = ui_context.get("result_quality_review_action")
            if isinstance(review_action, dict):
                action_key = review_action.get("key")
                if isinstance(action_key, str) and action_key.strip():
                    result_quality_review_action_record_count += 1
                    result_quality_review_action_distribution[action_key] = (
                        result_quality_review_action_distribution.get(action_key, 0) + 1
                    )

            comment = row.get("comment")
            if isinstance(comment, str) and comment.strip():
                recent_comments.append(
                    {
                        "session_id": row.get("session_id"),
                        "feedback_type": feedback_type,
                        "helpful": bool(row.get("helpful")),
                        "rating": rating,
                        "comment": comment.strip(),
                        "runtime_backend": runtime_backend,
                        "provider": provider,
                        "created_at": row.get("created_at"),
                    }
                )

        accepted_count = int(preference_manifest.get("accepted_count", 0) or 0)
        needs_revision_count = int(preference_manifest.get("needs_revision_count", 0) or 0)
        record_count = int(feedback_manifest.get("record_count", len(feedback_rows)) or 0)
        helpful_count = int(feedback_manifest.get("helpful_count", 0) or 0)
        unhelpful_count = int(feedback_manifest.get("unhelpful_count", 0) or 0)

        provider_mix_ready = (
            model_backed_feedback_record_count >= TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT
        )
        result_quality_review_clear = result_quality_needs_review_record_count == 0
        trusted_observability_coverage_clear = (
            record_count > 0 and trusted_observability_missing_record_count == 0
        )
        payload = {
            "feedback_path": str(feedback_path),
            "feedback_manifest_path": str(feedback_manifest_path),
            "preference_path": str(preference_path),
            "preference_manifest_path": str(preference_manifest_path),
            "revision_manifest_path": str(revision_manifest_path),
            "summary": {
                "record_count": record_count,
                "helpful_count": helpful_count,
                "unhelpful_count": unhelpful_count,
                "helpful_rate": round((helpful_count / record_count), 4) if record_count else 0.0,
                "comment_count": sum(
                    1
                    for row in feedback_rows
                    if isinstance(row.get("comment"), str) and row.get("comment", "").strip()
                ),
                "average_rating": round(sum(ratings) / len(ratings), 4) if ratings else 0.0,
                "preference_record_count": int(
                    preference_manifest.get("record_count", len(preference_rows)) or 0
                ),
                "revision_record_count": int(revision_manifest.get("record_count", 0) or 0),
                "accepted_count": accepted_count,
                "needs_revision_count": needs_revision_count,
                "accepted_rate": round((accepted_count / len(preference_rows)), 4)
                if preference_rows
                else 0.0,
                "average_preference_score": float(
                    preference_manifest.get("average_preference_score", 0.0) or 0.0
                ),
                "visualization_override_record_count": override_record_count,
                "result_quality_feedback_record_count": result_quality_feedback_record_count,
                "result_quality_needs_review_record_count": result_quality_needs_review_record_count,
                "result_quality_review_action_record_count": result_quality_review_action_record_count,
                "result_quality_review_clear": result_quality_review_clear,
                "trusted_observability_observed_record_count": (
                    trusted_observability_observed_record_count
                ),
                "trusted_observability_observed_rate": round(
                    trusted_observability_observed_record_count / record_count,
                    4,
                )
                if record_count
                else 0.0,
                "trusted_observability_missing_record_count": (
                    trusted_observability_missing_record_count
                ),
                "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
                "trusted_observability_semantic_evidence_record_count": (
                    trusted_observability_semantic_evidence_record_count
                ),
                "trusted_observability_trace_failure_record_count": (
                    trusted_observability_trace_failure_record_count
                ),
                "model_backed_feedback_record_count": model_backed_feedback_record_count,
                "model_backed_feedback_rate": round(
                    (model_backed_feedback_record_count / record_count), 4
                )
                if record_count
                else 0.0,
                "feedback_consumed_record_count": feedback_consumed_record_count,
                "feedback_consumed_rate": round((feedback_consumed_record_count / record_count), 4)
                if record_count
                else 0.0,
                "understanding_feedback_consumed_record_count": understanding_feedback_consumed_record_count,
                "model_backed_provider_count": sum(
                    1 for provider in provider_distribution if is_model_backed_provider(provider)
                ),
                "target_record_count": TARGET_RUNTIME_FEEDBACK_RECORD_COUNT,
                "target_preference_count": TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT,
                "target_revision_count": TARGET_RUNTIME_FEEDBACK_REVISION_COUNT,
                "target_model_backed_record_count": TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT,
                "remaining_record_count": max(
                    0, TARGET_RUNTIME_FEEDBACK_RECORD_COUNT - record_count
                ),
                "remaining_preference_count": max(
                    0,
                    TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT
                    - int(preference_manifest.get("record_count", len(preference_rows)) or 0),
                ),
                "remaining_revision_count": max(
                    0,
                    TARGET_RUNTIME_FEEDBACK_REVISION_COUNT
                    - int(revision_manifest.get("record_count", 0) or 0),
                ),
                "remaining_model_backed_record_count": max(
                    0,
                    TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT
                    - model_backed_feedback_record_count,
                ),
                "provider_mix_ready": provider_mix_ready,
                "ready_for_operational_tuning": bool(
                    record_count >= TARGET_RUNTIME_FEEDBACK_RECORD_COUNT
                    and int(preference_manifest.get("record_count", len(preference_rows)) or 0)
                    >= TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT
                    and int(revision_manifest.get("record_count", 0) or 0)
                    >= TARGET_RUNTIME_FEEDBACK_REVISION_COUNT
                    and provider_mix_ready
                    and result_quality_review_clear
                    and trusted_observability_coverage_clear
                ),
            },
            "distributions": {
                "feedback_type_distribution": feedback_type_distribution,
                "runtime_backend_distribution": runtime_backend_distribution,
                "provider_distribution": provider_distribution,
                "tag_distribution": dict(
                    sorted(tag_distribution.items(), key=lambda item: (-item[1], item[0]))[:10]
                ),
                "visualization_override_distribution": dict(
                    sorted(
                        visualization_override_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "result_quality_warning_code_distribution": dict(
                    sorted(
                        result_quality_warning_code_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "result_quality_warning_label_distribution": _label_distribution(
                    result_quality_warning_code_distribution,
                    RESULT_QUALITY_WARNING_LABELS,
                ),
                "result_quality_review_action_distribution": dict(
                    sorted(
                        result_quality_review_action_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "failed_trace_stage_distribution": dict(
                    sorted(
                        failed_trace_stage_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "feedback_impact_consumer_distribution": dict(
                    sorted(
                        feedback_impact_consumer_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "feedback_signal_type_distribution": dict(
                    sorted(
                        feedback_signal_type_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "trusted_observability_evidence_type_distribution": dict(
                    sorted(
                        trusted_observability_evidence_type_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "trusted_observability_missing_evidence_distribution": dict(
                    sorted(
                        trusted_observability_missing_evidence_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "trusted_observability_review_action_distribution": dict(
                    sorted(
                        trusted_observability_review_action_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
                "trusted_observability_semantic_evidence_count_distribution": dict(
                    sorted(
                        trusted_observability_semantic_evidence_count_distribution.items(),
                        key=lambda item: (-item[1], item[0]),
                    )[:10]
                ),
            },
            "result_quality_warning_labels": dict(RESULT_QUALITY_WARNING_LABELS),
            "collection_workbook_summary": collection_workbook_summary,
            "trusted_observability_trace_failure_samples": (
                trusted_observability_trace_failure_samples_list
            ),
            "recent_comments": recent_comments[:10],
        }

        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        distributions = payload["distributions"]
        lines = [
            "# 运行反馈运营看板",
            "",
            "## 摘要",
            "",
            f"- 运行反馈记录: `{summary['record_count']}`",
            f"- 有帮助反馈: `{summary['helpful_count']}`",
            f"- 无帮助反馈: `{summary['unhelpful_count']}`",
            f"- 有帮助比例: `{summary['helpful_rate']}`",
            f"- 评论记录: `{summary['comment_count']}`",
            f"- 平均评分: `{summary['average_rating']}`",
            f"- 偏好样本: `{summary['preference_record_count']}`",
            f"- 修订样本: `{summary['revision_record_count']}`",
            f"- 接受样本: `{summary['accepted_count']}`",
            f"- 需修订样本: `{summary['needs_revision_count']}`",
            f"- 接受比例: `{summary['accepted_rate']}`",
            f"- 平均偏好分: `{summary['average_preference_score']}`",
            f"- 可视化覆盖样本: `{summary['visualization_override_record_count']}`",
            f"- 结果质量反馈记录: `{summary['result_quality_feedback_record_count']}`",
            f"- 结果质量待复核记录: `{summary['result_quality_needs_review_record_count']}`",
            f"- 结果质量复核行动记录: `{summary['result_quality_review_action_record_count']}`",
            f"- 结果质量复核准入: `{format_boolean_label(summary['result_quality_review_clear'])}`",
            f"- 可信观测已覆盖记录: `{summary['trusted_observability_observed_record_count']}`",
            f"- 可信观测覆盖率: `{summary['trusted_observability_observed_rate']}`",
            f"- 可信观测缺失记录: `{summary['trusted_observability_missing_record_count']}`",
            f"- 可信观测准入: `{format_boolean_label(summary['trusted_observability_coverage_clear'])}`",
            f"- 可信观测语义证据记录: `{summary['trusted_observability_semantic_evidence_record_count']}`",
            f"- 可信观测失败轨迹记录: `{summary['trusted_observability_trace_failure_record_count']}`",
            f"- 模型驱动反馈记录: `{summary['model_backed_feedback_record_count']}`",
            f"- 模型驱动反馈占比: `{summary['model_backed_feedback_rate']}`",
            f"- 反馈已消费记录: `{summary['feedback_consumed_record_count']}`",
            f"- 反馈已消费比例: `{summary['feedback_consumed_rate']}`",
            f"- 意图理解已消费记录: `{summary['understanding_feedback_consumed_record_count']}`",
            f"- 目标运行反馈记录: `{summary['target_record_count']}`",
            f"- 运行反馈剩余缺口: `{summary['remaining_record_count']}`",
            f"- 目标偏好反馈记录: `{summary['target_preference_count']}`",
            f"- 偏好反馈剩余缺口: `{summary['remaining_preference_count']}`",
            f"- 目标修订反馈记录: `{summary['target_revision_count']}`",
            f"- 修订反馈剩余缺口: `{summary['remaining_revision_count']}`",
            f"- 目标模型驱动反馈记录: `{summary['target_model_backed_record_count']}`",
            f"- 模型驱动反馈剩余缺口: `{summary['remaining_model_backed_record_count']}`",
            f"- 模型来源准入: `{format_boolean_label(summary['provider_mix_ready'])}`",
            f"- 可进入运营调优: `{format_boolean_label(summary['ready_for_operational_tuning'])}`",
            "",
            "## 运行后端分布",
            "",
        ]
        runtime_backend_distribution = distributions.get("runtime_backend_distribution", {})
        _append_distribution_lines(
            lines,
            runtime_backend_distribution,
            labels=RUNTIME_FEEDBACK_PROVIDER_LABELS,
            order=tuple(RUNTIME_FEEDBACK_PROVIDER_LABELS),
            empty_text="- 暂无运行反馈",
        )

        lines.extend(
            [
                "",
                "## 供应商分布",
                "",
            ]
        )
        provider_distribution = distributions.get("provider_distribution", {})
        _append_distribution_lines(
            lines,
            provider_distribution,
            labels=RUNTIME_FEEDBACK_PROVIDER_LABELS,
            order=tuple(RUNTIME_FEEDBACK_PROVIDER_LABELS),
            empty_text="- 暂无供应商分布",
        )

        lines.extend(
            [
                "",
                "## 反馈类型分布",
                "",
            ]
        )
        feedback_type_distribution = distributions.get("feedback_type_distribution", {})
        _append_distribution_lines(
            lines,
            feedback_type_distribution,
            labels=FEEDBACK_TYPE_LABELS,
            order=tuple(FEEDBACK_TYPE_LABELS),
            empty_text="- 暂无反馈类型分布",
        )

        lines.extend(
            [
                "",
                "## 标签分布",
                "",
            ]
        )
        tag_distribution = distributions.get("tag_distribution", {})
        _append_distribution_lines(
            lines,
            tag_distribution,
            labels=FEEDBACK_TAG_LABELS,
            order=tuple(FEEDBACK_TAG_LABELS),
            empty_text="- 暂无标签",
        )

        lines.extend(
            [
                "",
                "## 可视化覆盖分布",
                "",
            ]
        )
        visualization_override_distribution = distributions.get(
            "visualization_override_distribution", {}
        )
        _append_distribution_lines(
            lines,
            visualization_override_distribution,
            labels=VISUALIZATION_OVERRIDE_LABELS,
            order=tuple(VISUALIZATION_OVERRIDE_LABELS),
            empty_text="- 暂无可视化覆盖",
        )

        lines.extend(
            [
                "",
                "## 结果质量告警代码",
                "",
            ]
        )
        result_quality_warning_code_distribution = distributions.get(
            "result_quality_warning_code_distribution", {}
        )
        _append_distribution_lines(
            lines,
            result_quality_warning_code_distribution,
            labels=RESULT_QUALITY_WARNING_LABELS,
            empty_text="- 暂无结果质量告警代码",
        )

        lines.extend(
            [
                "",
                "## 结果质量告警标签",
                "",
            ]
        )
        result_quality_warning_label_distribution = distributions.get(
            "result_quality_warning_label_distribution", {}
        )
        _append_distribution_lines(
            lines,
            result_quality_warning_label_distribution,
            empty_text="- 暂无结果质量告警标签",
        )

        lines.extend(
            [
                "",
                "## 结果质量复核行动",
                "",
            ]
        )
        result_quality_review_action_distribution = distributions.get(
            "result_quality_review_action_distribution", {}
        )
        _append_distribution_lines(
            lines,
            result_quality_review_action_distribution,
            labels=RESULT_QUALITY_REVIEW_ACTION_LABELS,
            order=tuple(RESULT_QUALITY_REVIEW_ACTION_LABELS),
            empty_text="- 暂无结果质量复核行动",
        )

        lines.extend(
            [
                "",
                "## 失败轨迹阶段分布",
                "",
            ]
        )
        failed_trace_stage_distribution = normalize_failure_stage_distribution(
            distributions.get("failed_trace_stage_distribution", {})
        )
        _append_distribution_lines(
            lines,
            failed_trace_stage_distribution,
            labels=FAILURE_STAGE_LABELS_BY_VALUE,
            order=FAILURE_STAGE_ORDER,
            empty_text="- 暂无失败轨迹阶段",
        )

        lines.extend(
            [
                "",
                "## 反馈影响消费方",
                "",
            ]
        )
        feedback_impact_consumer_distribution = distributions.get(
            "feedback_impact_consumer_distribution", {}
        )
        _append_distribution_lines(
            lines,
            feedback_impact_consumer_distribution,
            labels=FEEDBACK_IMPACT_CONSUMER_LABELS,
            order=tuple(FEEDBACK_IMPACT_CONSUMER_LABELS),
            empty_text="- 暂无反馈影响消费方",
        )

        lines.extend(
            [
                "",
                "## 反馈信号类型",
                "",
            ]
        )
        feedback_signal_type_distribution = distributions.get(
            "feedback_signal_type_distribution", {}
        )
        _append_distribution_lines(
            lines,
            feedback_signal_type_distribution,
            labels=FEEDBACK_SIGNAL_TYPE_LABELS,
            order=tuple(FEEDBACK_SIGNAL_TYPE_LABELS),
            empty_text="- 暂无反馈信号类型",
        )

        lines.extend(
            [
                "",
                "## 可信观测缺失证据",
                "",
            ]
        )
        missing_evidence_distribution = distributions.get(
            "trusted_observability_missing_evidence_distribution", {}
        )
        _append_distribution_lines(
            lines,
            missing_evidence_distribution,
            labels=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
            order=tuple(TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS),
            empty_text="- 暂无可信观测缺失证据",
        )

        lines.extend(
            [
                "",
                "## 可信观测复核行动",
                "",
            ]
        )
        trusted_review_action_distribution = distributions.get(
            "trusted_observability_review_action_distribution", {}
        )
        _append_distribution_lines(
            lines,
            trusted_review_action_distribution,
            labels=TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
            order=tuple(TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS),
            empty_text="- 暂无可信观测复核行动",
        )

        lines.extend(
            [
                "",
                "## 可信观测语义证据",
                "",
            ]
        )
        semantic_evidence_count_distribution = distributions.get(
            "trusted_observability_semantic_evidence_count_distribution", {}
        )
        _append_distribution_lines(
            lines,
            semantic_evidence_count_distribution,
            labels=TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS,
            order=tuple(TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS),
            empty_text="- 暂无可信观测语义证据",
        )

        lines.extend(
            [
                "",
                "## 可信观测失败轨迹样本",
                "",
            ]
        )
        trace_failure_samples = payload.get("trusted_observability_trace_failure_samples", [])
        if isinstance(trace_failure_samples, list) and trace_failure_samples:
            for sample in trace_failure_samples[:10]:
                lines.append(f"- {sample}")
        else:
            lines.append("- 暂无可信观测失败轨迹样本")

        lines.extend(
            [
                "",
                "## 最新评论",
                "",
            ]
        )
        recent_comments = payload.get("recent_comments", [])
        if recent_comments:
            for item in recent_comments:
                feedback_type = str(item.get("feedback_type") or "unknown")
                runtime_backend = str(item.get("runtime_backend") or "unknown")
                provider = str(item.get("provider") or "unknown")
                lines.append(
                    f"- `{item.get('created_at') or '-'}` "
                    f"[{RUNTIME_FEEDBACK_PROVIDER_LABELS.get(runtime_backend, runtime_backend)}/"
                    f"{RUNTIME_FEEDBACK_PROVIDER_LABELS.get(provider, provider)}] "
                    f"{FEEDBACK_TYPE_LABELS.get(feedback_type, feedback_type)} / 评分 `{item.get('rating')}`: {item.get('comment')}"
                )
        else:
            lines.append("- 暂无评论")
        lines.append("")
        return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Build a runtime feedback operations dashboard.")
    parser.add_argument(
        "--feedback",
        default=str(root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"),
    )
    parser.add_argument(
        "--feedback-manifest",
        default=str(
            root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_manifest.json"
        ),
    )
    parser.add_argument(
        "--preference",
        default=str(
            root / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference.jsonl"
        ),
    )
    parser.add_argument(
        "--preference-manifest",
        default=str(
            root
            / "modeling"
            / "exports"
            / "runtime_feedback"
            / "runtime_feedback_preference_manifest.json"
        ),
    )
    parser.add_argument(
        "--revision-manifest",
        default=str(
            root
            / "modeling"
            / "exports"
            / "runtime_feedback"
            / "runtime_feedback_revision_manifest.json"
        ),
    )
    parser.add_argument(
        "--collection-workbook-manifest",
        default=str(
            root
            / "datasets"
            / "labels"
            / "runtime_feedback"
            / "runtime_feedback_collection_workbook_manifest.json"
        ),
    )
    parser.add_argument(
        "--output",
        default=str(root / "modeling" / "reports" / "runtime-feedback-dashboard-latest.json"),
    )
    args = parser.parse_args()

    payload = RuntimeFeedbackDashboardBuilder().build(
        feedback_path=Path(args.feedback),
        feedback_manifest_path=Path(args.feedback_manifest),
        preference_path=Path(args.preference),
        preference_manifest_path=Path(args.preference_manifest),
        revision_manifest_path=Path(args.revision_manifest),
        collection_workbook_manifest_path=Path(args.collection_workbook_manifest),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
