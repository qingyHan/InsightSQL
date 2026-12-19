from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from evaluation.feedback.result_quality_review import (
    result_quality_failed_trace_stages,
    result_quality_needs_review,
    result_quality_observed,
    result_quality_warning_codes,
)
from evaluation.feedback.runtime_feedback_dashboard import (
    TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT,
    TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT,
    TARGET_RUNTIME_FEEDBACK_RECORD_COUNT,
    TARGET_RUNTIME_FEEDBACK_REVISION_COUNT,
)
from evaluation.feedback.trusted_observability_export import (
    merge_int_distributions,
    trusted_observability_evidence_type_distribution,
    trusted_observability_semantic_evidence_count_distribution,
)
from evaluation.metrics.provider_classification import is_model_backed_provider
from evaluation.reporting.command_hints import (
    api_python_module_command,
    api_python_script_command,
)
from evaluation.reporting.display_labels import (
    FAILURE_STAGE_LABELS,
    RUNTIME_FEEDBACK_PROVIDER_LABELS,
    RUNTIME_FEEDBACK_TYPE_LABELS,
    TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
    format_boolean_label,
    format_failure_stage_distribution,
    format_plain_distribution,
    format_trusted_observability_evidence_distribution,
    format_trusted_observability_semantic_evidence_distribution,
)
QUEUE_PRIORITY_LABELS = {
    "high": "高优先级",
    "medium": "中优先级",
    "low": "低优先级",
}
MODEL_DISPLAY_LABELS = {
    "heuristic": "规则引擎",
    "heuristic-simulator": "规则引擎模拟器",
    "deterministic-share-of-total": "规则快速路径",
    "unknown": "未知模型",
    "": "未知模型",
}


def _sorted_distribution(counter: Counter[str]) -> dict[str, int]:
    return dict(sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:10])


def _label_distribution(distribution: dict[str, int]) -> dict[str, int]:
    labeled: Counter[str] = Counter()
    for code, count in distribution.items():
        labeled[RESULT_QUALITY_WARNING_LABELS.get(code, code)] += count
    return _sorted_distribution(labeled)


def _display_label(value: Any, labels: dict[str, str]) -> str:
    text = str(value or "unknown")
    return labels.get(text, text)


def _display_model_label(value: Any) -> str:
    text = str(value or "")
    return MODEL_DISPLAY_LABELS.get(text, text or "未知模型")


def _display_label_list(values: Any, labels: dict[str, str], *, separator: str) -> str:
    if not isinstance(values, list):
        return "无"
    rendered = separator.join(
        _display_label(value, labels) for value in values if str(value or "").strip()
    )
    return rendered or "无"


def _human_report_text(value: Any) -> str:
    text = str(value or "").strip()
    replacements = (
        ("model-backed query sessions", "模型驱动查询会话"),
        ("model-backed 会话", "模型驱动会话"),
        ("model-backed", "模型驱动"),
        ("heuristic", "规则引擎"),
        ("dashboard", "看板"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("session", "会话"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = text.replace("query 会话s", "查询会话")
    text = text.replace("模型驱动 查询会话", "模型驱动查询会话")
    text = text.replace("真实查询会话s", "真实查询会话")
    text = text.replace("的 模型驱动", "的模型驱动")
    text = text.replace("条 模型驱动", "条模型驱动")
    text = text.replace("累积 规则引擎 会话", "累积规则引擎会话")
    text = text.replace("未覆盖 会话", "未覆盖会话")
    text = text.replace("未覆盖会话 队列", "未覆盖会话队列")
    text = text.replace("与 看板", "与看板")
    text = text.replace("修订反馈 样本", "修订反馈样本")
    text = text.replace("最新反馈、偏好反馈、修订反馈", "最新反馈、偏好反馈、修订反馈")
    return text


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


def _normalize_question(question: str) -> str:
    normalized = question.strip().replace("？", "?")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.rstrip("?").strip()


def _trusted_observability_observed(
    row: dict[str, Any],
    evidence_type_distribution: dict[str, int],
    semantic_evidence_count_distribution: dict[str, int],
) -> bool:
    if evidence_type_distribution or semantic_evidence_count_distribution:
        return True
    trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
    for collection_key in ("trace_events", "safety_decisions", "repair_attempts"):
        collection = trace.get(collection_key)
        if isinstance(collection, list) and collection:
            return True
    summary = trace.get("trusted_observability_summary")
    if not isinstance(summary, dict):
        return False
    for count_key in (
        "trace_event_count",
        "safety_decision_count",
        "normalized_repair_attempt_count",
    ):
        try:
            if int(summary.get(count_key, 0) or 0) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _trusted_observability_missing_evidence(
    row: dict[str, Any],
    evidence_type_distribution: dict[str, int],
    semantic_evidence_count_distribution: dict[str, int],
) -> list[str]:
    trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
    summary = trace.get("trusted_observability_summary")
    summary = summary if isinstance(summary, dict) else {}
    missing: list[str] = []
    trace_events = trace.get("trace_events")
    if not isinstance(trace_events, list) or not trace_events:
        try:
            trace_event_count = int(summary.get("trace_event_count", 0) or 0)
        except (TypeError, ValueError):
            trace_event_count = 0
        if trace_event_count <= 0 and evidence_type_distribution.get("trace_events", 0) <= 0:
            missing.append("trace_events")

    semantic_context = trace.get("semantic_context")
    if not isinstance(semantic_context, dict) or not semantic_context:
        if not semantic_evidence_count_distribution:
            missing.append("semantic_context")

    if evidence_type_distribution.get("sql_generation_provenance", 0) <= 0:
        missing.append("sql_generation_provenance")

    safety_decisions = trace.get("safety_decisions")
    if not isinstance(safety_decisions, list) or not safety_decisions:
        try:
            safety_decision_count = int(summary.get("safety_decision_count", 0) or 0)
        except (TypeError, ValueError):
            safety_decision_count = 0
        if (
            safety_decision_count <= 0
            and evidence_type_distribution.get("safety_decisions", 0) <= 0
        ):
            missing.append("safety_decisions")

    repair_attempts = trace.get("repair_attempts")
    repair_summary = trace.get("repair_summary")
    repair_attempts_recorded = isinstance(repair_attempts, list)
    repair_summary = repair_summary if isinstance(repair_summary, dict) else {}
    repair_attempt_count_recorded = (
        "normalized_repair_attempt_count" in summary
        or "repair_attempt_count" in repair_summary
    )
    if not repair_attempts_recorded and not repair_attempt_count_recorded:
        if (
            evidence_type_distribution.get("repair_attempts", 0) <= 0
        ):
            missing.append("repair_attempts")
    return missing


class RuntimeFeedbackGapReportBuilder:
    def build(
        self,
        *,
        session_manifest_path: Path,
        session_nl_ir_path: Path,
        feedback_path: Path,
        feedback_manifest_path: Path,
        preference_manifest_path: Path,
        revision_manifest_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        session_manifest = _read_json(session_manifest_path)
        session_rows = _read_jsonl(session_nl_ir_path)
        feedback_rows = _read_jsonl(feedback_path)
        feedback_manifest = _read_json(feedback_manifest_path)
        preference_manifest = _read_json(preference_manifest_path)
        revision_manifest = _read_json(revision_manifest_path)

        feedback_session_ids = {
            str(row.get("session_id", "")).strip()
            for row in feedback_rows
            if str(row.get("session_id", "")).strip()
        }
        feedback_understanding_trace_by_session = (
            self._feedback_understanding_trace_by_session(feedback_rows)
        )
        question_counter: Counter[str] = Counter()
        provider_session_counts: Counter[str] = Counter()
        provider_feedback_counts: Counter[str] = Counter()
        provider_unique_questions: defaultdict[str, set[str]] = defaultdict(set)

        unique_question_count = 0
        seen_unique_questions: set[str] = set()
        model_backed_unique_questions: set[str] = set()
        prioritized_queue: list[dict[str, Any]] = []
        model_backed_session_count = 0
        model_backed_feedback_session_count = 0
        session_by_id: dict[str, dict[str, Any]] = {}

        for row in session_rows:
            session_id = str(row.get("id", "")).strip()
            question = str(row.get("question", "")).strip()
            if not session_id or not question:
                continue
            session_by_id[session_id] = row
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            trace = self._trace_with_feedback_fallback(
                trace,
                feedback_understanding_trace_by_session.get(session_id, {}),
            )
            provider = str(trace.get("provider", "unknown"))
            model = str(trace.get("model", "unknown"))
            provider_session_counts[provider] += 1
            normalized_question = _normalize_question(question)
            question_counter[normalized_question] += 1
            provider_unique_questions[provider].add(normalized_question)
            if normalized_question not in seen_unique_questions:
                seen_unique_questions.add(normalized_question)
                unique_question_count += 1
            is_model_backed = is_model_backed_provider(provider)
            if is_model_backed:
                model_backed_session_count += 1
                model_backed_unique_questions.add(normalized_question)
            if session_id in feedback_session_ids:
                provider_feedback_counts[provider] += 1
                if is_model_backed:
                    model_backed_feedback_session_count += 1
                continue

            prioritized_queue.append(
                {
                    "session_id": session_id,
                    "provider": provider,
                    "model": model,
                    "datasource_id": str(row.get("datasource_id", "")).strip(),
                    "created_at": str(row.get("created_at", "")).strip(),
                    "question": question,
                    "normalized_question": normalized_question,
                    "intent_type": self._extract_intent_type(row),
                    "metric_count": self._extract_metric_count(row),
                    "dimension_count": self._extract_dimension_count(row),
                    "is_model_backed": is_model_backed,
                }
            )

        for item in prioritized_queue:
            item["duplicate_question_count"] = question_counter[item["normalized_question"]]
            item["priority_label"] = self._build_priority_label(
                is_model_backed=item["is_model_backed"],
                duplicate_question_count=item["duplicate_question_count"],
            )
            item["priority_score"] = self._priority_score(
                is_model_backed=item["is_model_backed"],
                duplicate_question_count=item["duplicate_question_count"],
                created_at=item["created_at"],
            )

        prioritized_queue.sort(
            key=lambda item: (
                int(item["priority_score"]),
                item.get("created_at", ""),
                item.get("session_id", ""),
            ),
            reverse=True,
        )

        provider_profiles = {
            provider: {
                "session_count": provider_session_counts[provider],
                "feedback_session_count": provider_feedback_counts[provider],
                "uncovered_session_count": max(
                    0,
                    provider_session_counts[provider] - provider_feedback_counts[provider],
                ),
                "unique_question_count": len(provider_unique_questions[provider]),
                "model_backed": is_model_backed_provider(provider),
            }
            for provider in sorted(provider_session_counts)
        }

        feedback_record_count = int(feedback_manifest.get("record_count", len(feedback_rows)) or 0)
        preference_record_count = int(preference_manifest.get("record_count", 0) or 0)
        revision_record_count = int(revision_manifest.get("record_count", 0) or 0)
        session_count = int(session_manifest.get("session_count", len(session_rows)) or 0)
        feedback_linked_session_count = len(feedback_session_ids)
        uncovered_session_count = max(0, session_count - feedback_linked_session_count)
        model_backed_uncovered_session_count = max(
            0, model_backed_session_count - model_backed_feedback_session_count
        )
        result_quality_feedback_record_count = 0
        result_quality_needs_review_record_count = 0
        result_quality_warning_counter: Counter[str] = Counter()
        result_quality_failed_trace_stage_counter: Counter[str] = Counter()
        result_quality_review_records: list[dict[str, Any]] = []
        model_backed_feedback_record_count = 0
        trusted_observability_observed_record_count = 0
        trusted_observability_semantic_evidence_record_count = 0
        trusted_observability_evidence_type_counter: dict[str, int] = {}
        trusted_observability_semantic_evidence_count_counter: dict[str, int] = {}
        trusted_observability_missing_evidence_counter: Counter[str] = Counter()
        trusted_observability_missing_records: list[dict[str, Any]] = []
        for row in feedback_rows:
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            understanding_trace = trace.get("understanding_trace", {})
            if not isinstance(understanding_trace, dict):
                understanding_trace = {}
            feedback_provider = str(understanding_trace.get("provider") or "unknown")
            if is_model_backed_provider(feedback_provider):
                model_backed_feedback_record_count += 1
            quality_observed = result_quality_observed(row)
            quality_needs_review = result_quality_needs_review(row)
            warning_codes = result_quality_warning_codes(row)
            failed_trace_stages = result_quality_failed_trace_stages(row)
            result_quality_warning_counter.update(warning_codes)
            result_quality_failed_trace_stage_counter.update(failed_trace_stages)
            if quality_observed:
                result_quality_feedback_record_count += 1
            if quality_needs_review:
                result_quality_needs_review_record_count += 1
                result_quality_review_records.append(
                    self._build_result_quality_review_record(
                        row,
                        session_by_id=session_by_id,
                        warning_codes=warning_codes,
                        failed_trace_stages=failed_trace_stages,
                    )
                )
            evidence_type_distribution = trusted_observability_evidence_type_distribution(row)
            semantic_evidence_count_distribution = (
                trusted_observability_semantic_evidence_count_distribution(row)
            )
            trusted_observed = _trusted_observability_observed(
                row,
                evidence_type_distribution,
                semantic_evidence_count_distribution,
            )
            missing_evidence = _trusted_observability_missing_evidence(
                row,
                evidence_type_distribution,
                semantic_evidence_count_distribution,
            )
            trusted_observability_missing_evidence_counter.update(missing_evidence)
            if trusted_observed:
                trusted_observability_observed_record_count += 1
            if missing_evidence:
                trusted_observability_missing_records.append(
                    self._build_trusted_observability_missing_record(
                        row,
                        session_by_id=session_by_id,
                        evidence_type_distribution=evidence_type_distribution,
                        semantic_evidence_count_distribution=semantic_evidence_count_distribution,
                        missing_evidence=missing_evidence,
                    )
                )
            if semantic_evidence_count_distribution:
                trusted_observability_semantic_evidence_record_count += 1
            trusted_observability_evidence_type_counter = merge_int_distributions(
                trusted_observability_evidence_type_counter,
                evidence_type_distribution,
            )
            trusted_observability_semantic_evidence_count_counter = (
                merge_int_distributions(
                    trusted_observability_semantic_evidence_count_counter,
                    semantic_evidence_count_distribution,
                )
            )
        result_quality_review_clear = result_quality_needs_review_record_count == 0
        result_quality_warning_code_distribution = _sorted_distribution(
            result_quality_warning_counter
        )
        result_quality_failed_trace_stage_distribution = _sorted_distribution(
            result_quality_failed_trace_stage_counter
        )
        trusted_observability_missing_record_count = len(
            trusted_observability_missing_records
        )
        trusted_observability_coverage_clear = (
            feedback_record_count > 0 and trusted_observability_missing_record_count == 0
        )
        remaining_record_count = max(
            0, TARGET_RUNTIME_FEEDBACK_RECORD_COUNT - feedback_record_count
        )
        remaining_preference_count = max(
            0, TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT - preference_record_count
        )
        remaining_revision_count = max(
            0, TARGET_RUNTIME_FEEDBACK_REVISION_COUNT - revision_record_count
        )
        remaining_model_backed_record_count = max(
            0,
            TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT
            - model_backed_feedback_record_count,
        )
        model_backed_queue_candidate_count = sum(
            1 for item in prioritized_queue if bool(item.get("is_model_backed"))
        )
        non_model_backed_queue_candidate_count = max(
            0, len(prioritized_queue) - model_backed_queue_candidate_count
        )
        minimum_new_model_backed_session_count = max(
            0,
            remaining_model_backed_record_count - model_backed_queue_candidate_count,
        )
        minimum_new_session_count = max(
            0,
            remaining_record_count - len(prioritized_queue),
            minimum_new_model_backed_session_count,
        )
        collection_plan = {
            "target_record_count": TARGET_RUNTIME_FEEDBACK_RECORD_COUNT,
            "current_record_count": feedback_record_count,
            "remaining_record_count": remaining_record_count,
            "target_preference_count": TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT,
            "current_preference_count": preference_record_count,
            "remaining_preference_count": remaining_preference_count,
            "target_revision_count": TARGET_RUNTIME_FEEDBACK_REVISION_COUNT,
            "current_revision_count": revision_record_count,
            "remaining_revision_count": remaining_revision_count,
            "target_model_backed_record_count": TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT,
            "current_model_backed_record_count": model_backed_feedback_record_count,
            "remaining_model_backed_record_count": remaining_model_backed_record_count,
            "queued_session_candidate_count": len(prioritized_queue),
            "model_backed_queued_session_candidate_count": model_backed_queue_candidate_count,
            "non_model_backed_queued_session_candidate_count": non_model_backed_queue_candidate_count,
            "minimum_new_session_count": minimum_new_session_count,
            "requires_new_sessions": minimum_new_session_count > 0,
            "minimum_new_model_backed_session_count": minimum_new_model_backed_session_count,
            "requires_model_backed_sessions": (
                minimum_new_model_backed_session_count > 0
            ),
            "needs_preference_labels": remaining_preference_count > 0,
            "needs_revision_labels": remaining_revision_count > 0,
        }

        blockers: list[str] = []
        recommended_actions: list[dict[str, str]] = []
        if feedback_record_count < TARGET_RUNTIME_FEEDBACK_RECORD_COUNT:
            blockers.append(
                f"运行反馈目标为 {TARGET_RUNTIME_FEEDBACK_RECORD_COUNT} 条，当前仅 {feedback_record_count} 条，仍缺 "
                f"{TARGET_RUNTIME_FEEDBACK_RECORD_COUNT - feedback_record_count} 条。"
            )
        if preference_record_count < TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT:
            blockers.append(
                f"偏好反馈目标为 {TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT} 条，当前仅 {preference_record_count} 条，仍缺 "
                f"{TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT - preference_record_count} 条。"
            )
        if revision_record_count < TARGET_RUNTIME_FEEDBACK_REVISION_COUNT:
            blockers.append(
                f"修订反馈目标为 {TARGET_RUNTIME_FEEDBACK_REVISION_COUNT} 条，当前仅 {revision_record_count} 条，仍缺 "
                f"{TARGET_RUNTIME_FEEDBACK_REVISION_COUNT - revision_record_count} 条。"
            )
        if remaining_model_backed_record_count > 0:
            blockers.append(
                f"模型驱动反馈目标为 {TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT} 条，当前仅 "
                f"{model_backed_feedback_record_count} 条，仍缺 {remaining_model_backed_record_count} 条。"
            )
        if (
            model_backed_uncovered_session_count > 0
            and remaining_model_backed_record_count > 0
        ):
            blockers.append(
                f"当前仍有 {model_backed_uncovered_session_count} 条模型驱动会话未采集反馈，真实训练闭环证据不足。"
            )
        if result_quality_needs_review_record_count > 0:
            blockers.append(
                f"结果质量仍有 {result_quality_needs_review_record_count} 条待复核，不能直接进入运行调优。"
            )
            recommended_actions.append(
                {
                    "label": "复核结果质量反馈",
                    "command": "GET /api/runtime-feedback/dashboard",
                    "reason": "先处理图表、洞察和证据引用相关 warning，再把运行反馈视作可进入训练闭环的可信样本。",
                }
            )
        if trusted_observability_missing_record_count > 0:
            blockers.append(
                f"可信观测仍有 {trusted_observability_missing_record_count} 条反馈样本缺少可追溯证据，不能直接进入运行调优。"
            )
            recommended_actions.append(
                {
                    "label": "补齐可信观测证据",
                    "command": "GET /api/runtime-feedback/dashboard",
                    "reason": "先确认轨迹事件、语义上下文、安全决策和修复尝试是否随反馈一起落盘，再把样本送入训练闭环。",
                }
            )
        if model_backed_queue_candidate_count > 0:
            recommended_actions.append(
                {
                    "label": "优先采集未覆盖的模型驱动会话反馈",
                    "command": (
                        "查看 modeling/reports/runtime-feedback-gap-report-latest.queue.csv，"
                        "优先处理高优先级会话。"
                    ),
                    "reason": "优先补齐真实模型链路上的反馈样本，比继续累积规则引擎会话更能提升训练闭环价值。",
                }
            )
        elif prioritized_queue:
            recommended_actions.append(
                {
                    "label": "补齐规则引擎未覆盖会话反馈",
                    "command": (
                        "查看 modeling/reports/runtime-feedback-gap-report-latest.queue.csv，"
                        "处理低优先级未覆盖会话。"
                    ),
                    "reason": (
                        "当前未覆盖会话队列没有模型驱动样本；补齐这些反馈只能改善覆盖率，"
                        "不能解决模型驱动样本缺口。"
                    ),
                }
            )
        if collection_plan["requires_new_sessions"]:
            recommended_actions.append(
                {
                    "label": "采集新增真实查询反馈",
                    "command": (
                        "运行新增模型驱动查询会话并提交反馈；"
                        f"minimum_new_session_count={collection_plan['minimum_new_session_count']}；"
                        "完成后 POST /api/runtime-feedback/refresh-runs"
                    ),
                    "reason": "当前未覆盖会话队列不足以覆盖目标样本缺口，需要继续产生真实查询并沉淀反馈。",
                }
            )
        if remaining_model_backed_record_count > 0:
            recommended_actions.append(
                {
                    "label": "采集新增模型驱动查询反馈",
                    "command": api_python_script_command(
                        "tools/dev/run_runtime_feedback_smoke.py",
                        f"--target-records {remaining_model_backed_record_count}",
                        "--negative-records 0 --require-model-backed --refresh-assets",
                        env_prefix="INSIGHTSQL_LLM_BACKEND=api",
                    ),
                    "reason": (
                        "运行调优至少需要模型驱动反馈样本；当前模型驱动反馈不足，"
                        "不能把纯规则引擎反馈当成运行调优成熟证据。"
                    ),
                }
            )
            recommended_actions.append(
                {
                    "label": "采集新增本地/API 路由模型驱动查询反馈",
                    "command": api_python_script_command(
                        "tools/dev/run_runtime_feedback_smoke.py",
                        f"--target-records {remaining_model_backed_record_count}",
                        "--negative-records 0 --require-model-backed --refresh-assets",
                        env_prefix="INSIGHTSQL_LLM_BACKEND=local_api",
                    ),
                    "reason": (
                        "远程 API 鉴权、额度或可达性受限时，可切换到已配置的本地/API 路由"
                        "采集模型驱动反馈；仍需通过真实查询会话路由写入反馈样本。"
                    ),
                }
            )
        if feedback_record_count < TARGET_RUNTIME_FEEDBACK_RECORD_COUNT:
            recommended_actions.append(
                {
                    "label": "刷新运行反馈导出与看板",
                    "command": api_python_module_command(
                        "evaluation.feedback.refresh_runtime_feedback_assets",
                        "--output modeling/reports/runtime-feedback-export-refresh-latest.json",
                    ),
                    "reason": "确保最新反馈、偏好、修订样本和缺口报告保持一致。",
                }
            )

        humanized_recommended_actions = [
            {
                **item,
                "label": _human_report_text(item.get("label")),
                "reason": _human_report_text(item.get("reason")),
            }
            for item in recommended_actions
        ]

        payload = {
            "summary": {
                "session_count": session_count,
                "feedback_record_count": feedback_record_count,
                "feedback_linked_session_count": feedback_linked_session_count,
                "feedback_coverage_rate": round((feedback_linked_session_count / session_count), 4)
                if session_count
                else 0.0,
                "uncovered_session_count": uncovered_session_count,
                "unique_question_count": unique_question_count,
                "model_backed_session_count": model_backed_session_count,
                "model_backed_unique_question_count": len(model_backed_unique_questions),
                "model_backed_feedback_session_count": model_backed_feedback_session_count,
                "model_backed_feedback_coverage_rate": round(
                    (model_backed_feedback_session_count / model_backed_session_count), 4
                )
                if model_backed_session_count
                else 0.0,
                "model_backed_uncovered_session_count": model_backed_uncovered_session_count,
                "model_backed_feedback_record_count": model_backed_feedback_record_count,
                "preference_record_count": preference_record_count,
                "revision_record_count": revision_record_count,
                "target_record_count": TARGET_RUNTIME_FEEDBACK_RECORD_COUNT,
                "target_preference_count": TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT,
                "target_revision_count": TARGET_RUNTIME_FEEDBACK_REVISION_COUNT,
                "target_model_backed_record_count": TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT,
                "remaining_record_count": remaining_record_count,
                "remaining_preference_count": remaining_preference_count,
                "remaining_revision_count": remaining_revision_count,
                "remaining_model_backed_record_count": remaining_model_backed_record_count,
                "result_quality_feedback_record_count": result_quality_feedback_record_count,
                "result_quality_needs_review_record_count": result_quality_needs_review_record_count,
                "result_quality_warning_code_distribution": result_quality_warning_code_distribution,
                "result_quality_warning_label_distribution": _label_distribution(
                    result_quality_warning_code_distribution
                ),
                "result_quality_failed_trace_stage_distribution": (
                    result_quality_failed_trace_stage_distribution
                ),
                "result_quality_review_clear": result_quality_review_clear,
                "trusted_observability_observed_record_count": (
                    trusted_observability_observed_record_count
                ),
                "trusted_observability_missing_record_count": (
                    trusted_observability_missing_record_count
                ),
                "trusted_observability_observed_rate": round(
                    trusted_observability_observed_record_count / feedback_record_count,
                    4,
                )
                if feedback_record_count
                else 0.0,
                "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
                "trusted_observability_evidence_type_distribution": (
                    trusted_observability_evidence_type_counter
                ),
                "trusted_observability_missing_evidence_distribution": _sorted_distribution(
                    trusted_observability_missing_evidence_counter
                ),
                "trusted_observability_semantic_evidence_record_count": (
                    trusted_observability_semantic_evidence_record_count
                ),
                "trusted_observability_semantic_evidence_count_distribution": (
                    trusted_observability_semantic_evidence_count_counter
                ),
                "ready_for_operational_tuning": bool(
                    feedback_record_count >= TARGET_RUNTIME_FEEDBACK_RECORD_COUNT
                    and preference_record_count >= TARGET_RUNTIME_FEEDBACK_PREFERENCE_COUNT
                    and revision_record_count >= TARGET_RUNTIME_FEEDBACK_REVISION_COUNT
                    and model_backed_feedback_record_count
                    >= TARGET_RUNTIME_FEEDBACK_MODEL_BACKED_RECORD_COUNT
                    and result_quality_review_clear
                    and trusted_observability_coverage_clear
                ),
            },
            "provider_coverage": provider_profiles,
            "collection_queue": {
                "candidate_count": len(prioritized_queue),
                "top_candidates": prioritized_queue[:20],
            },
            "collection_plan": collection_plan,
            "trusted_observability_gap": {
                "missing_record_count": trusted_observability_missing_record_count,
                "top_missing_records": trusted_observability_missing_records[:50],
            },
            "result_quality_review_gap": {
                "needs_review_record_count": result_quality_needs_review_record_count,
                "top_review_records": result_quality_review_records[:50],
            },
            "blockers": [_human_report_text(item) for item in blockers],
            "recommended_actions": humanized_recommended_actions,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
            self._write_queue_csv(
                output_path.with_name(f"{output_path.stem}.queue.csv"), prioritized_queue
            )
            self._write_trusted_observability_csv(
                output_path.with_name(f"{output_path.stem}.trusted-observability.csv"),
                trusted_observability_missing_records,
            )
            self._write_result_quality_csv(
                output_path.with_name(f"{output_path.stem}.result-quality.csv"),
                result_quality_review_records,
            )
        return payload

    def _feedback_understanding_trace_by_session(
        self,
        feedback_rows: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        trace_by_session: dict[str, dict[str, Any]] = {}
        for row in feedback_rows:
            session_id = str(row.get("session_id", "")).strip()
            if not session_id or session_id in trace_by_session:
                continue
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            understanding_trace = trace.get("understanding_trace")
            if isinstance(understanding_trace, dict) and understanding_trace:
                trace_by_session[session_id] = understanding_trace
        return trace_by_session

    def _trace_with_feedback_fallback(
        self,
        session_trace: dict[str, Any],
        feedback_understanding_trace: dict[str, Any],
    ) -> dict[str, Any]:
        provider = str(session_trace.get("provider") or "").strip()
        if provider and provider != "unknown":
            return session_trace
        if feedback_understanding_trace:
            return feedback_understanding_trace
        return session_trace

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        lines = [
            "# 运行反馈缺口报告",
            "",
            "## 摘要",
            "",
            f"- 会话数: `{summary['session_count']}` / 已关联反馈会话: `{summary['feedback_linked_session_count']}` / 覆盖率: `{summary['feedback_coverage_rate']}`",
            f"- 运行反馈目标: `{summary['target_record_count']}` / 当前: `{summary['feedback_record_count']}` / 剩余: `{summary['remaining_record_count']}`",
            f"- 偏好反馈目标: `{summary['target_preference_count']}` / 当前: `{summary['preference_record_count']}` / 剩余: `{summary['remaining_preference_count']}`",
            f"- 修订反馈目标: `{summary['target_revision_count']}` / 当前: `{summary['revision_record_count']}` / 剩余: `{summary['remaining_revision_count']}`",
            f"- 模型驱动反馈目标: `{summary.get('target_model_backed_record_count', 0)}` / 当前: `{summary.get('model_backed_feedback_record_count', 0)}` / 剩余: `{summary.get('remaining_model_backed_record_count', 0)}`",
            f"- 运行调优准入: `{format_boolean_label(summary['ready_for_operational_tuning'])}`",
            f"- 结果质量反馈记录: `{summary['result_quality_feedback_record_count']}`",
            f"- 结果质量待复核记录: `{summary['result_quality_needs_review_record_count']}`",
            f"- 结果质量告警标签: `{format_plain_distribution(summary['result_quality_warning_label_distribution'])}`",
            f"- 结果质量失败轨迹阶段: `{format_failure_stage_distribution(summary['result_quality_failed_trace_stage_distribution'])}`",
            f"- 结果质量复核准入: `{format_boolean_label(summary['result_quality_review_clear'])}`",
            f"- 可信观测已覆盖记录: `{summary['trusted_observability_observed_record_count']}`",
            f"- 可信观测缺失记录: `{summary['trusted_observability_missing_record_count']}`",
            f"- 可信观测覆盖率: `{summary['trusted_observability_observed_rate']}`",
            f"- 可信观测准入: `{format_boolean_label(summary['trusted_observability_coverage_clear'])}`",
            f"- 可信观测证据类型: `{format_trusted_observability_evidence_distribution(summary['trusted_observability_evidence_type_distribution'])}`",
            f"- 可信观测缺失证据: `{format_trusted_observability_evidence_distribution(summary['trusted_observability_missing_evidence_distribution'])}`",
            f"- 可信观测语义证据记录: `{summary['trusted_observability_semantic_evidence_record_count']}`",
            f"- 可信观测语义证据计数: `{format_trusted_observability_semantic_evidence_distribution(summary['trusted_observability_semantic_evidence_count_distribution'])}`",
            (
                f"- 模型驱动会话: `{summary['model_backed_session_count']}` / "
                f"已关联反馈: `{summary['model_backed_feedback_session_count']}` / "
                f"覆盖率: `{summary['model_backed_feedback_coverage_rate']}`"
            ),
            "",
            "## 供应商覆盖",
            "",
        ]
        provider_coverage = payload.get("provider_coverage", {})
        if provider_coverage:
            for provider, profile in provider_coverage.items():
                provider_label = _display_label(provider, RUNTIME_FEEDBACK_PROVIDER_LABELS)
                lines.append(
                    f"- `{provider_label}`: 会话 `{profile.get('session_count', 0)}` / "
                    f"已关联反馈 `{profile.get('feedback_session_count', 0)}` / "
                    f"未覆盖 `{profile.get('uncovered_session_count', 0)}` / "
                    f"唯一问题 `{profile.get('unique_question_count', 0)}`"
                )
        else:
            lines.append("- 暂无会话导出")
        lines.append("")

        result_quality_gap = payload.get("result_quality_review_gap", {})
        review_records = result_quality_gap.get("top_review_records", [])
        lines.extend(["## 结果质量复核记录", ""])
        if review_records:
            for item in review_records[:10]:
                runtime_backend = _display_label(
                    item.get("runtime_backend"), RUNTIME_FEEDBACK_PROVIDER_LABELS
                )
                provider = _display_label(item.get("provider"), RUNTIME_FEEDBACK_PROVIDER_LABELS)
                model = _display_model_label(item.get("model"))
                feedback_type = _display_label(
                    item.get("feedback_type"), RUNTIME_FEEDBACK_TYPE_LABELS
                )
                warning_text = " / ".join(
                    str(value)
                    for value in item.get("warning_labels", [])
                    if str(value or "").strip()
                )
                failed_stage_text = _display_label_list(
                    item.get("failed_trace_stages"),
                    FAILURE_STAGE_LABELS,
                    separator=" / ",
                )
                review_detail = " / ".join(
                    part for part in (warning_text, failed_stage_text) if part
                )
                lines.append(
                    f"- `{item.get('session_id')}` "
                    f"[{runtime_backend}/{provider}/{model}] "
                    f"{feedback_type}: "
                    f"{review_detail}: "
                    f"{item.get('question')}"
                )
        else:
            lines.append("- 无")
        lines.append("")

        trusted_observability_gap = payload.get("trusted_observability_gap", {})
        missing_records = trusted_observability_gap.get("top_missing_records", [])
        lines.extend(["## 可信观测缺失记录", ""])
        if missing_records:
            for item in missing_records[:10]:
                runtime_backend = _display_label(
                    item.get("runtime_backend"), RUNTIME_FEEDBACK_PROVIDER_LABELS
                )
                provider = _display_label(item.get("provider"), RUNTIME_FEEDBACK_PROVIDER_LABELS)
                model = _display_model_label(item.get("model"))
                feedback_type = _display_label(
                    item.get("feedback_type"), RUNTIME_FEEDBACK_TYPE_LABELS
                )
                lines.append(
                    f"- `{item.get('session_id')}` "
                    f"[{runtime_backend}/{provider}/{model}] "
                    f"{feedback_type}: {item.get('question')}"
                )
        else:
            lines.append("- 无")
        lines.append("")

        blockers = payload.get("blockers", [])
        lines.extend(["## 阻塞项", ""])
        if blockers:
            for item in blockers:
                lines.append(f"- {item}")
        else:
            lines.append("- 无")
        lines.append("")

        collection_plan = payload.get("collection_plan", {})
        lines.extend(["## 采集计划", ""])
        if isinstance(collection_plan, dict) and collection_plan:
            lines.extend(
                [
                    f"- 需要新增会话: `{format_boolean_label(collection_plan.get('requires_new_sessions', False))}`",
                    f"- 已排队会话候选: `{collection_plan.get('queued_session_candidate_count', 0)}`",
                    f"- 模型驱动排队会话: `{collection_plan.get('model_backed_queued_session_candidate_count', 0)}`",
                    f"- 非模型驱动排队会话: `{collection_plan.get('non_model_backed_queued_session_candidate_count', 0)}`",
                    f"- 最少新增会话: `{collection_plan.get('minimum_new_session_count', 0)}`",
                    f"- 需要新增模型驱动会话: `{format_boolean_label(collection_plan.get('requires_model_backed_sessions', False))}`",
                    f"- 最少新增模型驱动会话: `{collection_plan.get('minimum_new_model_backed_session_count', 0)}`",
                    f"- 剩余偏好标注: `{collection_plan.get('remaining_preference_count', 0)}`",
                    f"- 剩余修订标注: `{collection_plan.get('remaining_revision_count', 0)}`",
                ]
            )
        else:
            lines.append("- 无")
        lines.append("")

        queue = payload.get("collection_queue", {}).get("top_candidates", [])
        lines.extend(["## 待采集优先队列", ""])
        if queue:
            for item in queue[:10]:
                provider_label = _display_label(
                    item.get("provider"), RUNTIME_FEEDBACK_PROVIDER_LABELS
                )
                model_label = _display_model_label(item.get("model"))
                priority_label = _display_label(
                    item.get("priority_label"), QUEUE_PRIORITY_LABELS
                )
                lines.append(
                    f"- `{item.get('session_id')}` [{provider_label}/{model_label}] "
                    f"`{priority_label}`: {item.get('question')}"
                )
        else:
            lines.append("- 暂无未覆盖会话")
        lines.append("")
        return "\n".join(lines)

    def _extract_intent_type(self, row: dict[str, Any]) -> str:
        target_ir = row.get("target_ir", {}) if isinstance(row.get("target_ir"), dict) else {}
        return str(target_ir.get("intent_type", "unknown"))

    def _extract_metric_count(self, row: dict[str, Any]) -> int:
        target_ir = row.get("target_ir", {}) if isinstance(row.get("target_ir"), dict) else {}
        metrics = target_ir.get("metrics", [])
        return len(metrics) if isinstance(metrics, list) else 0

    def _extract_dimension_count(self, row: dict[str, Any]) -> int:
        target_ir = row.get("target_ir", {}) if isinstance(row.get("target_ir"), dict) else {}
        dimensions = target_ir.get("dimensions", [])
        return len(dimensions) if isinstance(dimensions, list) else 0

    def _build_priority_label(self, *, is_model_backed: bool, duplicate_question_count: int) -> str:
        if is_model_backed and duplicate_question_count <= 1:
            return "high"
        if is_model_backed:
            return "medium"
        return "low"

    def _priority_score(
        self, *, is_model_backed: bool, duplicate_question_count: int, created_at: str
    ) -> int:
        score = 0
        if is_model_backed:
            score += 100
        if duplicate_question_count <= 1:
            score += 20
        if created_at:
            score += 10
        return score

    def _build_trusted_observability_missing_record(
        self,
        row: dict[str, Any],
        *,
        session_by_id: dict[str, dict[str, Any]],
        evidence_type_distribution: dict[str, int],
        semantic_evidence_count_distribution: dict[str, int],
        missing_evidence: list[str] | None = None,
    ) -> dict[str, Any]:
        session_id = str(row.get("session_id", "")).strip()
        session = session_by_id.get(session_id, {})
        trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
        session_trace = (
            session.get("trace", {}) if isinstance(session.get("trace"), dict) else {}
        )
        understanding_trace = trace.get("understanding_trace", {})
        if not isinstance(understanding_trace, dict):
            understanding_trace = {}
        return {
            "session_id": session_id,
            "feedback_id": str(row.get("feedback_id", "") or ""),
            "feedback_type": str(row.get("feedback_type", "unknown") or "unknown"),
            "created_at": str(row.get("created_at", "") or ""),
            "runtime_backend": str(trace.get("runtime_backend", "unknown") or "unknown"),
            "provider": str(
                understanding_trace.get("provider")
                or session_trace.get("provider")
                or "unknown"
            ),
            "model": str(
                understanding_trace.get("model") or session_trace.get("model") or "unknown"
            ),
            "question": str(
                row.get("raw_question") or session.get("question") or ""
            ).strip(),
            "missing_evidence": missing_evidence
            if missing_evidence is not None
            else _trusted_observability_missing_evidence(
                row,
                evidence_type_distribution,
                semantic_evidence_count_distribution,
            ),
        }

    def _build_result_quality_review_record(
        self,
        row: dict[str, Any],
        *,
        session_by_id: dict[str, dict[str, Any]],
        warning_codes: list[str],
        failed_trace_stages: list[str],
    ) -> dict[str, Any]:
        session_id = str(row.get("session_id", "")).strip()
        session = session_by_id.get(session_id, {})
        trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
        session_trace = (
            session.get("trace", {}) if isinstance(session.get("trace"), dict) else {}
        )
        understanding_trace = trace.get("understanding_trace", {})
        if not isinstance(understanding_trace, dict):
            understanding_trace = {}
        ui_context = row.get("ui_context", {})
        if not isinstance(ui_context, dict):
            ui_context = {}
        review_action = ui_context.get("result_quality_review_action")
        review_action_key = ""
        if isinstance(review_action, dict):
            review_action_key = str(review_action.get("key", "") or "").strip()
        warning_labels = [
            RESULT_QUALITY_WARNING_LABELS.get(code, code)
            for code in warning_codes
        ]
        return {
            "session_id": session_id,
            "feedback_id": str(row.get("feedback_id", "") or ""),
            "feedback_type": str(row.get("feedback_type", "unknown") or "unknown"),
            "created_at": str(row.get("created_at", "") or ""),
            "runtime_backend": str(trace.get("runtime_backend", "unknown") or "unknown"),
            "provider": str(
                understanding_trace.get("provider")
                or session_trace.get("provider")
                or "unknown"
            ),
            "model": str(
                understanding_trace.get("model") or session_trace.get("model") or "unknown"
            ),
            "warning_codes": warning_codes,
            "warning_labels": warning_labels,
            "failed_trace_stages": failed_trace_stages,
            "review_action": review_action_key,
            "question": str(
                row.get("raw_question") or session.get("question") or ""
            ).strip(),
        }

    def _write_queue_csv(self, path: Path, queue: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "session_id",
                    "priority_label",
                    "provider",
                    "model",
                    "datasource_id",
                    "created_at",
                    "intent_type",
                    "metric_count",
                    "dimension_count",
                    "duplicate_question_count",
                    "question",
                ],
            )
            writer.writeheader()
            for item in queue:
                writer.writerow(
                    {
                        "session_id": item.get("session_id", ""),
                        "priority_label": item.get("priority_label", ""),
                        "provider": item.get("provider", ""),
                        "model": item.get("model", ""),
                        "datasource_id": item.get("datasource_id", ""),
                        "created_at": item.get("created_at", ""),
                        "intent_type": item.get("intent_type", ""),
                        "metric_count": item.get("metric_count", 0),
                        "dimension_count": item.get("dimension_count", 0),
                        "duplicate_question_count": item.get("duplicate_question_count", 0),
                        "question": item.get("question", ""),
                    }
                )

    def _write_trusted_observability_csv(
        self, path: Path, missing_records: list[dict[str, Any]]
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "session_id",
                    "feedback_id",
                    "feedback_type",
                    "created_at",
                    "runtime_backend",
                    "provider",
                    "model",
                    "missing_evidence",
                    "question",
                ],
            )
            writer.writeheader()
            for item in missing_records:
                writer.writerow(
                    {
                        "session_id": item.get("session_id", ""),
                        "feedback_id": item.get("feedback_id", ""),
                        "feedback_type": item.get("feedback_type", ""),
                        "created_at": item.get("created_at", ""),
                        "runtime_backend": item.get("runtime_backend", ""),
                        "provider": item.get("provider", ""),
                        "model": item.get("model", ""),
                        "missing_evidence": _display_label_list(
                            item.get("missing_evidence"),
                            TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
                            separator=",",
                        ),
                        "question": item.get("question", ""),
                    }
                )

    def _write_result_quality_csv(
        self, path: Path, review_records: list[dict[str, Any]]
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "session_id",
                    "feedback_id",
                    "feedback_type",
                    "created_at",
                    "runtime_backend",
                    "provider",
                    "model",
                    "warning_codes",
                    "warning_labels",
                    "failed_trace_stages",
                    "review_action",
                    "question",
                ],
            )
            writer.writeheader()
            for item in review_records:
                writer.writerow(
                    {
                        "session_id": item.get("session_id", ""),
                        "feedback_id": item.get("feedback_id", ""),
                        "feedback_type": item.get("feedback_type", ""),
                        "created_at": item.get("created_at", ""),
                        "runtime_backend": item.get("runtime_backend", ""),
                        "provider": item.get("provider", ""),
                        "model": item.get("model", ""),
                        "warning_codes": ",".join(
                            str(value) for value in item.get("warning_codes", [])
                        ),
                        "warning_labels": ",".join(
                            str(value) for value in item.get("warning_labels", [])
                        ),
                        "failed_trace_stages": ",".join(
                            str(value) for value in item.get("failed_trace_stages", [])
                        ),
                        "review_action": item.get("review_action", ""),
                        "question": item.get("question", ""),
                    }
                )


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Build a gap report for runtime feedback coverage and collection queue."
    )
    parser.add_argument(
        "--session-manifest",
        default=str(root / "modeling" / "exports" / "sessions" / "session_manifest.json"),
    )
    parser.add_argument(
        "--session-nl-ir",
        default=str(root / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl"),
    )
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
        "--output",
        default=str(root / "modeling" / "reports" / "runtime-feedback-gap-report-latest.json"),
    )
    args = parser.parse_args()

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=Path(args.session_manifest),
        session_nl_ir_path=Path(args.session_nl_ir),
        feedback_path=Path(args.feedback),
        feedback_manifest_path=Path(args.feedback_manifest),
        preference_manifest_path=Path(args.preference_manifest),
        revision_manifest_path=Path(args.revision_manifest),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
