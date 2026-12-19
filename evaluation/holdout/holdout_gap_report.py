from __future__ import annotations

import argparse
import json
import re
import shlex
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases
from evaluation.metrics.provider_classification import is_model_backed_provider
from evaluation.reporting.command_hints import api_python_module_command, api_python_script_command
from evaluation.reporting.display_labels import (
    format_boolean_label,
    format_model_backed_question_source_label,
)

PLACEHOLDER_PATTERN = re.compile(r"<[^<>]+>")
REAL_TARGET_COUNT = 40
DEMO_TARGET_COUNT = 20
SESSION_ONLY_SMOKE_TARGET_RECORD_COUNT = 10

PROVIDER_DISPLAY_LABELS: dict[str, str] = {
    "heuristic": "规则引擎",
    "heuristic_fast_path": "规则引擎快速路径",
    "fallback": "回退路径",
    "unknown": "未知",
    "": "未知",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _read_json_array(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    _meta, cases = load_evaluation_cases(path)
    return [item for item in cases if isinstance(item, dict)]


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


def _system_database_url_arg(database_url: str | None) -> str:
    value = str(database_url or "").strip()
    if not value.startswith("sqlite:///"):
        return ""
    return f"--system-database-url {shlex.quote(value)}"


def _provider_display_label(provider: str) -> str:
    return PROVIDER_DISPLAY_LABELS.get(provider, provider or "未知")


def _format_reason_distribution(distribution: dict[str, int]) -> str:
    if not distribution:
        return "无"
    return ", ".join(f"{reason}: {count}" for reason, count in distribution.items())


class HoldoutGapReportBuilder:
    def build(
        self,
        *,
        session_manifest_path: Path,
        session_nl_ir_path: Path,
        real_candidates_path: Path | None,
        real_reviewed_path: Path,
        demo_reviewed_path: Path,
        real_dataset_path: Path,
        demo_dataset_path: Path,
        session_export_database_url: str | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        session_manifest = _read_json(session_manifest_path)
        session_rows = _read_jsonl(session_nl_ir_path)
        real_candidates_payload = (
            _read_json(real_candidates_path) if real_candidates_path is not None else {}
        )
        real_reviewed = _read_json(real_reviewed_path)
        demo_reviewed = _read_json(demo_reviewed_path)
        real_dataset = _read_json_array(real_dataset_path)
        demo_dataset = _read_json_array(demo_dataset_path)

        provider_session_counts: Counter[str] = Counter()
        provider_unique_questions: defaultdict[str, set[str]] = defaultdict(set)
        model_backed_unique_questions: set[str] = set()
        for row in session_rows:
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            provider = str(trace.get("provider", "unknown"))
            question = str(row.get("question", "")).strip()
            if not question:
                continue
            normalized = _normalize_question(question)
            provider_session_counts[provider] += 1
            provider_unique_questions[provider].add(normalized)
            if is_model_backed_provider(provider):
                model_backed_unique_questions.add(normalized)

        real_reviewed_candidates = (
            real_reviewed.get("candidates", [])
            if isinstance(real_reviewed.get("candidates"), list)
            else []
        )
        demo_reviewed_candidates = (
            demo_reviewed.get("candidates", [])
            if isinstance(demo_reviewed.get("candidates"), list)
            else []
        )
        real_candidate_source_summary = (
            real_candidates_payload.get("source_summary", {})
            if isinstance(real_candidates_payload.get("source_summary"), dict)
            else {}
        )
        real_candidates = (
            real_candidates_payload.get("candidates", [])
            if isinstance(real_candidates_payload.get("candidates"), list)
            else []
        )
        real_approved_questions = [
            _normalize_question(str(item.get("question", "")))
            for item in real_dataset
            if isinstance(item, dict) and str(item.get("question", "")).strip()
        ]
        demo_approved_questions = [
            _normalize_question(str(item.get("question", "")))
            for item in demo_dataset
            if isinstance(item, dict) and str(item.get("question", "")).strip()
        ]
        real_approved_model_backed_questions = (
            self._approved_model_backed_unique_questions(real_dataset)
        )
        real_approved_standalone_ready_questions = (
            self._approved_standalone_ready_unique_questions(real_dataset)
        )
        real_approved_count = len(real_dataset)
        demo_approved_count = len(demo_dataset)
        real_approved_unique_question_count = len(set(real_approved_questions))
        demo_approved_unique_question_count = len(set(demo_approved_questions))
        real_approved_duplicate_question_count = max(
            0, len(real_approved_questions) - real_approved_unique_question_count
        )
        demo_approved_duplicate_question_count = max(
            0, len(demo_approved_questions) - demo_approved_unique_question_count
        )
        real_placeholder_count = sum(
            1 for item in real_dataset if self._placeholder_count(str(item.get("question", ""))) > 0
        )
        demo_placeholder_count = sum(
            1 for item in demo_dataset if self._placeholder_count(str(item.get("question", ""))) > 0
        )
        real_pending_resolution_count = self._count_pending_resolution(real_reviewed_candidates)
        candidate_model_backed_unique_question_count = self._model_backed_unique_question_count(
            session_rows=session_rows,
            source_summary=real_candidate_source_summary,
        )
        model_backed_unique_question_count = max(
            candidate_model_backed_unique_question_count,
            len(real_approved_model_backed_questions),
        )
        if candidate_model_backed_unique_question_count >= model_backed_unique_question_count:
            model_backed_unique_question_source = (
                "candidate_pool" if model_backed_unique_question_count > 0 else "none"
            )
        else:
            model_backed_unique_question_source = "approved_holdout_dataset"
        real_source_gap = max(0, REAL_TARGET_COUNT - model_backed_unique_question_count)
        demo_source_gap = max(0, DEMO_TARGET_COUNT - len(demo_reviewed_candidates))
        real_source_sufficient = model_backed_unique_question_count >= REAL_TARGET_COUNT
        demo_source_sufficient = len(demo_reviewed_candidates) >= DEMO_TARGET_COUNT
        real_context_bound_candidate_count = int(
            real_candidate_source_summary.get(
                "included_context_bound_candidate_count",
                real_candidate_source_summary.get("context_bound_candidate_count", 0),
            )
            or 0
        )
        real_context_bound_unique_question_count = int(
            real_candidate_source_summary.get(
                "included_context_bound_unique_question_count",
                real_candidate_source_summary.get("context_bound_unique_question_count", 0),
            )
            or 0
        )
        real_candidate_included_count = int(
            real_candidate_source_summary.get("included_candidate_count", len(real_candidates))
            or 0
        )
        real_candidate_included_unique_question_count = int(
            real_candidate_source_summary.get(
                "included_unique_question_count",
                len(
                    {
                        _normalize_question(str(self._effective_real_candidate_question(candidate)))
                        for candidate in real_candidates
                        if str(self._effective_real_candidate_question(candidate)).strip()
                    }
                ),
            )
            or 0
        )
        real_candidate_skipped_non_model_backed_count = int(
            real_candidate_source_summary.get("skipped_non_model_backed_count", 0) or 0
        )
        real_candidate_skipped_duplicate_count = int(
            real_candidate_source_summary.get("skipped_duplicate_candidate_count", 0) or 0
        )
        invalid_derived_candidates = [
            item
            for item in real_candidates_payload.get("invalid_derived_candidates", [])
            if isinstance(item, dict)
        ]
        real_invalid_derived_candidate_reason_distribution = (
            self._invalid_derived_candidate_reason_distribution(invalid_derived_candidates)
        )
        real_invalid_derived_candidate_count = int(
            real_candidate_source_summary.get(
                "invalid_derived_candidate_count",
                sum(real_invalid_derived_candidate_reason_distribution.values()),
            )
            or 0
        )
        if (
            real_invalid_derived_candidate_count > 0
            and not real_invalid_derived_candidate_reason_distribution
        ):
            real_invalid_derived_candidate_reason_distribution = {
                "未提供原因": real_invalid_derived_candidate_count
            }
        invalid_derived_reason_text = _format_reason_distribution(
            real_invalid_derived_candidate_reason_distribution
        )
        real_standalone_ready_questions = {
            _normalize_question(str(self._effective_real_candidate_question(candidate)))
            for candidate in real_candidates
            if self._is_standalone_ready_real_candidate(candidate)
            and str(self._effective_real_candidate_question(candidate)).strip()
        } | real_approved_standalone_ready_questions
        real_standalone_ready_unique_question_count = len(real_standalone_ready_questions)
        real_standalone_ready_source_gap = max(
            0, REAL_TARGET_COUNT - real_standalone_ready_unique_question_count
        )
        session_export_count = self._session_export_count(
            session_manifest=session_manifest,
            session_rows=session_rows,
            source_summary=real_candidate_source_summary,
        )
        session_unique_question_count = self._session_unique_question_count(
            session_rows=session_rows,
            source_summary=real_candidate_source_summary,
        )
        session_only_smoke_unique_question_upper_bound = min(
            SESSION_ONLY_SMOKE_TARGET_RECORD_COUNT,
            real_source_gap,
        )
        remaining_after_session_only_smoke_best_case_gap = max(
            0,
            real_source_gap - session_only_smoke_unique_question_upper_bound,
        )
        real_source_collection_plan = {
            "target_model_backed_unique_question_count": REAL_TARGET_COUNT,
            "current_model_backed_unique_question_count": model_backed_unique_question_count,
            "remaining_model_backed_unique_question_count": real_source_gap,
            "current_session_unique_question_count": session_unique_question_count,
            "skipped_non_model_backed_count": real_candidate_skipped_non_model_backed_count,
            "skipped_duplicate_candidate_count": real_candidate_skipped_duplicate_count,
            "session_only_smoke_target_record_count": SESSION_ONLY_SMOKE_TARGET_RECORD_COUNT,
            "session_only_smoke_unique_question_upper_bound": session_only_smoke_unique_question_upper_bound,
            "remaining_after_session_only_smoke_best_case_gap": remaining_after_session_only_smoke_best_case_gap,
            "requires_additional_question_collection_after_smoke": (
                remaining_after_session_only_smoke_best_case_gap > 0
            ),
            "requires_model_backed_session_exports": real_source_gap > 0,
            "candidate_refresh_can_clear_gap": (
                real_source_gap > 0
                and real_candidate_included_unique_question_count >= real_source_gap
            ),
        }
        real_pending_context_cleanup_count = sum(
            1
            for candidate in real_candidates
            if self._requires_context_cleanup(candidate)
            and not self._is_standalone_ready_real_candidate(candidate)
            and not self._is_excluded_context_candidate(candidate)
        )
        real_excluded_context_candidate_count = sum(
            1 for candidate in real_candidates if self._is_excluded_context_candidate(candidate)
        )
        missing_session_export_dirs = [
            str(item)
            for item in real_candidate_source_summary.get("missing_session_export_dirs", [])
            if str(item).strip()
        ]
        missing_session_export_dir_count = int(
            real_candidate_source_summary.get(
                "missing_session_export_dir_count",
                len(missing_session_export_dirs),
            )
            or 0
        )
        if missing_session_export_dir_count == 0 and missing_session_export_dirs:
            missing_session_export_dir_count = len(missing_session_export_dirs)

        provider_profiles = {
            provider: {
                "session_count": provider_session_counts[provider],
                "unique_question_count": len(provider_unique_questions[provider]),
                "model_backed": is_model_backed_provider(provider),
            }
            for provider in sorted(provider_unique_questions)
        }

        blockers: list[str] = []
        recommended_actions: list[dict[str, str]] = []
        session_export_database_arg = _system_database_url_arg(session_export_database_url)
        runtime_feedback_smoke_database_arg = _system_database_url_arg(
            session_export_database_url
        )

        if real_approved_count < REAL_TARGET_COUNT:
            blockers.append(
                f"真实留出集目标为 {REAL_TARGET_COUNT} 条，当前批准 {real_approved_count} 条，仍缺 {REAL_TARGET_COUNT - real_approved_count} 条。"
            )
        if model_backed_unique_question_count < REAL_TARGET_COUNT:
            blockers.append(
                f"当前真实留出集可用源池中仅有 {model_backed_unique_question_count} 条非规则引擎或明确标注真实派生的唯一问题，源池本身不足以支撑真实留出集达到 {REAL_TARGET_COUNT} 条。"
            )
        if missing_session_export_dir_count > 0:
            missing_detail = (
                "、".join(missing_session_export_dirs)
                if missing_session_export_dirs
                else "未记录具体路径"
            )
            blockers.append(
                f"当前真实留出集候选构建声明了 {missing_session_export_dir_count} 个会话导出目录缺失或未包含 session_nl_ir.jsonl：{missing_detail}，源池可能未完整刷新。"
            )
        if real_invalid_derived_candidate_count > 0:
            blockers.append(
                f"真实派生候选中有 {real_invalid_derived_candidate_count} 条未通过结构校验，需先修正真实来源、target_ir 或模型驱动来源标记后重建候选池；原因：{invalid_derived_reason_text}。"
            )
        if real_placeholder_count > 0:
            blockers.append(
                f"当前真实留出集批准集仍有 {real_placeholder_count} 条占位符问题，需先补具体化问题或澄清答案，才能解释规划/执行结果。"
            )
        if real_pending_resolution_count > 0:
            blockers.append(
                f"当前已复核真实留出集中仍有 {real_pending_resolution_count} 条已批准候选缺少问题具体化结果。"
            )
        if real_approved_duplicate_question_count > 0:
            blockers.append(
                f"当前真实留出集已批准集存在 {real_approved_duplicate_question_count} 条重复问题，批准计数与唯一问题数已脱钩。"
            )
        if real_context_bound_unique_question_count > 0:
            blockers.append(
                f"当前去重后的真实留出集候选中仍有 {real_context_bound_unique_question_count} 条问题携带问题文本之外的隐式过滤条件，需补全上下文或排除后再计入独立留出集。"
            )
        if real_standalone_ready_unique_question_count < REAL_TARGET_COUNT:
            blockers.append(
                f"当前可直接计入独立真实留出集的独立可用唯一问题仅 {real_standalone_ready_unique_question_count} 条，距离目标仍差 {real_standalone_ready_source_gap} 条。"
            )
        if demo_approved_count < DEMO_TARGET_COUNT:
            blockers.append(
                f"Demo 留出集目标为 {DEMO_TARGET_COUNT} 条，当前批准 {demo_approved_count} 条，仍缺 {DEMO_TARGET_COUNT - demo_approved_count} 条；当前源集不足。"
            )
        if demo_approved_duplicate_question_count > 0:
            blockers.append(
                f"当前 Demo 留出集已批准集存在 {demo_approved_duplicate_question_count} 条重复问题，需在扩容前先去重。"
            )

        real_blocked = bool(
            real_approved_count < REAL_TARGET_COUNT
            or model_backed_unique_question_count < REAL_TARGET_COUNT
            or missing_session_export_dir_count > 0
            or real_invalid_derived_candidate_count > 0
            or real_placeholder_count > 0
            or real_pending_resolution_count > 0
            or real_approved_duplicate_question_count > 0
            or real_context_bound_unique_question_count > 0
            or real_standalone_ready_unique_question_count < REAL_TARGET_COUNT
        )
        demo_blocked = bool(
            demo_approved_count < DEMO_TARGET_COUNT
            or demo_approved_duplicate_question_count > 0
        )

        if real_placeholder_count > 0 or real_pending_resolution_count > 0:
            recommended_actions.append(
                {
                    "label": "补录真实留出集具体化问题",
                    "command": api_python_module_command(
                        "evaluation.holdout.export_holdout_review_workbook",
                        "--reviewed configs/evaluation/real_holdout_candidates.reviewed.json "
                        "--output-dir datasets/labels/real_holdout",
                    ),
                    "reason": "导出包含 resolved_question / clarification_answers 的 workbook，补齐占位符问题的评测输入。",  # noqa: E501
                }
            )
        if real_invalid_derived_candidate_count > 0:
            recommended_actions.append(
                {
                    "label": "修正真实派生候选问题",
                    "command": "EDIT configs/evaluation/real_holdout_derived_candidates.json",
                    "reason": (
                        "修正未通过结构校验的真实派生候选后重新刷新候选池；"
                        f"当前原因：{invalid_derived_reason_text}。"
                    ),
                }
            )
        if real_source_collection_plan["requires_model_backed_session_exports"]:
            recommended_actions.append(
                {
                    "label": "采集模型驱动查询会话并刷新导出",
                    "command": api_python_script_command(
                        "tools/dev/run_runtime_feedback_smoke.py",
                        " ".join(
                            part
                            for part in [
                                f"--target-records {SESSION_ONLY_SMOKE_TARGET_RECORD_COUNT} "
                                "--negative-records 0 "
                                "--require-model-backed --session-only --refresh-assets",
                                runtime_feedback_smoke_database_arg,
                            ]
                            if part
                        ),
                        env_prefix="INSIGHTSQL_LLM_BACKEND=api",
                    ),
                    "reason": (
                        "先通过真实查询会话接口验证模型驱动服务可达，并刷新会话理解导出；"
                        "该仅采集会话的探测不写入运行反馈标签，"
                        f"最好也只能新增 {session_only_smoke_unique_question_upper_bound} 条唯一问题，"
                        f"预计仍缺 {remaining_after_session_only_smoke_best_case_gap} 条；"
                        "它不是完整 40 条唯一问题的替代，仍需补充不重复业务问题后重建候选池。"
                    ),
                }
            )
            recommended_actions.append(
                {
                    "label": "导出已有查询会话源",
                    "command": api_python_module_command(
                        "evaluation.training.session_training_export",
                        " ".join(
                            part
                            for part in [
                                "--output-dir modeling/exports/sessions-local",
                                session_export_database_arg,
                            ]
                            if part
                        ),
                    ),
                    "reason": (
                        "导出当前系统库中已经完成的查询会话；后续候选构建会只计入模型驱动样本，"
                        "可覆盖本地和远程 API 路由来源，且不会创建新的查询会话，执行后仍需重建候选池。"
                    ),
                }
            )
        if real_source_collection_plan["requires_additional_question_collection_after_smoke"]:
            recommended_actions.append(
                {
                    "label": "补录真实派生候选问题",
                    "command": "EDIT configs/evaluation/real_holdout_derived_candidates.json",
                    "reason": (
                        "会话采集探测后仍存在真实源池缺口；只能使用已完成真实查询会话的"
                        "显式改写或澄清回填，至少补充 "
                        f"{remaining_after_session_only_smoke_best_case_gap} 条不重复问题；"
                        "必须记录 metadata.derived_from_session_id、"
                        "metadata.derived_from_candidate_id 或 metadata.derived_from_question，"
                        "并标注 metadata.derivation_kind；同时 metadata.provider 或 "
                        "metadata.model_backed 必须能证明模型驱动或真实派生来源，否则不会计入真实源池，"
                        "禁止复制合成、回归或 Demo 样本。"
                    ),
                }
            )
        if (
            real_approved_count < REAL_TARGET_COUNT
            or model_backed_unique_question_count < REAL_TARGET_COUNT
        ):
            recommended_actions.append(
                {
                    "label": "刷新真实留出集候选池",
                    "command": api_python_module_command(
                        "evaluation.holdout.build_real_holdout_candidates",
                        "--session-exports-dir modeling/exports/sessions "
                        "--session-exports-dir modeling/exports/sessions-local "
                        "--derived-candidates configs/evaluation/real_holdout_derived_candidates.json "
                        "--only-model-backed --dedupe-by-question "
                        "--output configs/evaluation/real_holdout_candidates.json",
                    ),
                    "reason": "重新基于主会话导出、本地会话导出以及明确标注的真实派生问题生成去重后的模型驱动候选，并显式暴露当前真实源池上限。",  # noqa: E501
                }
            )
        if missing_session_export_dir_count > 0:
            output_dir = (
                missing_session_export_dirs[0]
                if missing_session_export_dirs
                else "modeling/exports/sessions-local"
            )
            recommended_actions.append(
                {
                    "label": "补齐真实留出集会话导出",
                    "command": api_python_module_command(
                        "evaluation.training.session_training_export",
                        " ".join(
                            part
                            for part in [
                                f"--output-dir {output_dir}",
                                session_export_database_arg,
                            ]
                            if part
                        ),
                    ),
                    "reason": (
                        "补齐候选构建已声明但缺失的会话导出目录；后续候选构建只计入模型驱动样本，"
                        "再重新构建真实留出集候选与缺口报告。"
                    ),
                }
            )
        if real_approved_duplicate_question_count > 0:
            recommended_actions.append(
                {
                    "label": "清理真实留出集已批准重复题",
                    "command": (
                        "人工复核 configs/evaluation/real_holdout_candidates.reviewed.json，"
                        "在计入发布目标前移除重复批准问题"
                    ),
                    "reason": "当前 approved_count 与唯一问题数已脱钩，继续扩容前应先清理重复题。",  # noqa: E501
                }
            )
        if real_context_bound_unique_question_count > 0:
            recommended_actions.append(
                {
                    "label": "清理真实留出集上下文继承题",
                    "command": api_python_module_command(
                        "evaluation.holdout.export_real_holdout_context_cleanup_queue",
                        "--candidates configs/evaluation/real_holdout_candidates.json "
                        "--output-dir datasets/labels/real_holdout",
                    ),
                    "reason": "先导出需要显式化或剔除的候选清单，再逐条补充问题文本或从独立 holdout 中移除。",  # noqa: E501
                }
            )
            recommended_actions.append(
                {
                    "label": "回填真实留出集上下文继承题",
                    "command": api_python_module_command(
                        "evaluation.holdout.apply_real_holdout_context_cleanup_queue",
                        "--candidates configs/evaluation/real_holdout_candidates.json "
                        "--queue datasets/labels/real_holdout/real_holdout_context_cleanup_queue.csv",
                    ),
                    "reason": "把清理队列中已完成的显式问题改写或剔除决策回填到候选池，再重新计算独立可用规模。",  # noqa: E501
                }
            )
        if demo_approved_count < DEMO_TARGET_COUNT:
            recommended_actions.append(
                {
                    "label": "扩充 Demo Enterprise 源题集",
                    "command": "当前仓库内暂无新增 Demo Enterprise 源题，需先补评测用例后再生成留出集。",
                    "reason": "当前 Demo 留出集只覆盖 9 条源题，源池未达到目标规模。",
                }
            )

        payload = {
            "summary": {
                "real_target_count": REAL_TARGET_COUNT,
                "real_approved_count": real_approved_count,
                "real_approved_unique_question_count": real_approved_unique_question_count,
                "real_approved_duplicate_question_count": real_approved_duplicate_question_count,
                "real_remaining_to_target": max(0, REAL_TARGET_COUNT - real_approved_count),
                "real_placeholder_count": real_placeholder_count,
                "real_pending_resolution_count": real_pending_resolution_count,
                "real_source_sufficient": real_source_sufficient,
                "real_source_gap": real_source_gap,
                "demo_target_count": DEMO_TARGET_COUNT,
                "demo_approved_count": demo_approved_count,
                "demo_approved_unique_question_count": demo_approved_unique_question_count,
                "demo_approved_duplicate_question_count": demo_approved_duplicate_question_count,
                "demo_remaining_to_target": max(0, DEMO_TARGET_COUNT - demo_approved_count),
                "demo_placeholder_count": demo_placeholder_count,
                "demo_source_sufficient": demo_source_sufficient,
                "demo_source_gap": demo_source_gap,
                "session_export_count": session_export_count,
                "session_unique_question_count": session_unique_question_count,
                "real_derived_candidate_count": self._derived_candidate_count(
                    source_summary=real_candidate_source_summary
                ),
                "real_derived_unique_question_count": self._derived_unique_question_count(
                    source_summary=real_candidate_source_summary
                ),
                "real_derived_model_backed_unique_question_count": self._derived_model_backed_unique_question_count(
                    source_summary=real_candidate_source_summary
                ),
                "real_approved_model_backed_unique_question_count": len(
                    real_approved_model_backed_questions
                ),
                "real_candidate_model_backed_unique_question_count": candidate_model_backed_unique_question_count,
                "model_backed_unique_question_count": model_backed_unique_question_count,
                "model_backed_unique_question_source": model_backed_unique_question_source,
                "real_candidate_included_count": real_candidate_included_count,
                "real_candidate_included_unique_question_count": real_candidate_included_unique_question_count,
                "real_candidate_skipped_non_model_backed_count": real_candidate_skipped_non_model_backed_count,
                "real_candidate_skipped_duplicate_count": real_candidate_skipped_duplicate_count,
                "real_invalid_derived_candidate_count": real_invalid_derived_candidate_count,
                "real_invalid_derived_candidate_reason_distribution": real_invalid_derived_candidate_reason_distribution,
                "real_context_bound_candidate_count": real_context_bound_candidate_count,
                "real_context_bound_unique_question_count": real_context_bound_unique_question_count,
                "real_standalone_ready_unique_question_count": real_standalone_ready_unique_question_count,
                "real_standalone_ready_source_gap": real_standalone_ready_source_gap,
                "real_pending_context_cleanup_count": real_pending_context_cleanup_count,
                "real_excluded_context_candidate_count": real_excluded_context_candidate_count,
                "missing_session_export_dir_count": missing_session_export_dir_count,
                "missing_session_export_dirs": missing_session_export_dirs,
                "provider_count": len(provider_profiles),
                "real_blocked": real_blocked,
                "demo_blocked": demo_blocked,
            },
            "provider_question_pool": provider_profiles,
            "real_source_collection_plan": real_source_collection_plan,
            "invalid_derived_candidates": invalid_derived_candidates,
            "reviewed_candidate_pool": {
                "real_reviewed_candidate_count": len(real_reviewed_candidates),
                "demo_reviewed_candidate_count": len(demo_reviewed_candidates),
            },
            "blockers": blockers,
            "recommended_actions": recommended_actions,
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
        model_backed_source_label = format_model_backed_question_source_label(
            str(summary.get("model_backed_unique_question_source") or "")
        )
        lines = [
            "# 留出集缺口报告",
            "",
            "## 摘要",
            "",
            f"- 真实留出集目标: `{summary['real_target_count']}` / 已批准: `{summary['real_approved_count']}` / 剩余: `{summary['real_remaining_to_target']}`",
            f"- 真实留出集已批准唯一问题: `{summary['real_approved_unique_question_count']}` / 重复问题: `{summary['real_approved_duplicate_question_count']}`",
            f"- 真实留出集源池充足: `{format_boolean_label(summary['real_source_sufficient'])}` / 源池缺口: `{summary['real_source_gap']}`",
            f"- 真实留出集上下文绑定候选: `{summary['real_context_bound_candidate_count']}` / 唯一问题: `{summary['real_context_bound_unique_question_count']}`",
            f"- 真实留出集独立可用唯一问题: `{summary['real_standalone_ready_unique_question_count']}` / 源池缺口: `{summary['real_standalone_ready_source_gap']}`",
            f"- 真实留出集待清理上下文: `{summary['real_pending_context_cleanup_count']}` / 已排除: `{summary['real_excluded_context_candidate_count']}`",
            f"- 真实留出集占位符问题: `{summary['real_placeholder_count']}` / 待具体化: `{summary['real_pending_resolution_count']}`",
            f"- Demo 留出集目标: `{summary['demo_target_count']}` / 已批准: `{summary['demo_approved_count']}` / 剩余: `{summary['demo_remaining_to_target']}`",
            f"- Demo 留出集已批准唯一问题: `{summary['demo_approved_unique_question_count']}` / 重复问题: `{summary['demo_approved_duplicate_question_count']}`",
            f"- Demo 留出集源池充足: `{format_boolean_label(summary['demo_source_sufficient'])}` / 源池缺口: `{summary['demo_source_gap']}`",
            f"- 会话导出: `{summary['session_export_count']}` / 唯一问题: `{summary['session_unique_question_count']}`",
            f"- 真实派生候选: `{summary['real_derived_candidate_count']}` / 唯一问题: `{summary['real_derived_unique_question_count']}` / 模型驱动唯一问题: `{summary['real_derived_model_backed_unique_question_count']}`",
            f"- 真实派生候选无效记录: `{summary['real_invalid_derived_candidate_count']}` / 原因: `{_format_reason_distribution(summary.get('real_invalid_derived_candidate_reason_distribution', {}))}`",
            f"- 当前候选池模型驱动唯一问题: `{summary['real_candidate_model_backed_unique_question_count']}` / 已批准评测集模型驱动唯一问题: `{summary['real_approved_model_backed_unique_question_count']}`",
            f"- 合并后模型驱动源问题: `{summary['model_backed_unique_question_count']}` / 来源: `{model_backed_source_label}`",
            f"- 候选过滤诊断: 已纳入 `{summary['real_candidate_included_count']}` / 唯一问题 `{summary['real_candidate_included_unique_question_count']}` / 跳过非模型驱动 `{summary['real_candidate_skipped_non_model_backed_count']}` / 跳过重复 `{summary['real_candidate_skipped_duplicate_count']}`",
            f"- 缺失会话导出目录: `{summary['missing_session_export_dir_count']}`",
            "",
            "## 供应商问题池",
            "",
        ]
        provider_pool = payload.get("provider_question_pool", {})
        if provider_pool:
            for provider, profile in provider_pool.items():
                lines.append(
                    f"- `{_provider_display_label(str(provider))}`: 会话 `{profile.get('session_count', 0)}` / 唯一问题 `{profile.get('unique_question_count', 0)}` / 模型驱动 `{format_boolean_label(profile.get('model_backed'))}`"
                )
        else:
            lines.append("- 暂无会话导出")
        lines.append("")

        source_plan = payload.get("real_source_collection_plan", {})
        lines.extend(["## 真实源池采集计划", ""])
        if isinstance(source_plan, dict) and source_plan:
            lines.extend(
                [
                    f"- 目标模型驱动唯一问题: `{source_plan.get('target_model_backed_unique_question_count', 0)}`",
                    f"- 当前模型驱动唯一问题: `{source_plan.get('current_model_backed_unique_question_count', 0)}`",
                    f"- 剩余模型驱动唯一问题: `{source_plan.get('remaining_model_backed_unique_question_count', 0)}`",
                    f"- 当前会话唯一问题: `{source_plan.get('current_session_unique_question_count', 0)}`",
                    f"- 跳过非模型驱动候选: `{source_plan.get('skipped_non_model_backed_count', 0)}`",
                    f"- 跳过重复候选: `{source_plan.get('skipped_duplicate_candidate_count', 0)}`",
                    f"- 会话采集探测目标会话: `{source_plan.get('session_only_smoke_target_record_count', 0)}`",
                    f"- 会话采集探测最多新增唯一问题: `{source_plan.get('session_only_smoke_unique_question_upper_bound', 0)}`",
                    f"- 会话采集探测后最好仍缺: `{source_plan.get('remaining_after_session_only_smoke_best_case_gap', 0)}`",
                    f"- 需要探测后继续补题: `{format_boolean_label(source_plan.get('requires_additional_question_collection_after_smoke', False))}`",
                    f"- 需要模型驱动会话导出: `{format_boolean_label(source_plan.get('requires_model_backed_session_exports', False))}`",
                    f"- 刷新候选可清除缺口: `{format_boolean_label(source_plan.get('candidate_refresh_can_clear_gap', False))}`",
                ]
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

        actions = payload.get("recommended_actions", [])
        lines.extend(["## 推荐动作", ""])
        if actions:
            for item in actions:
                lines.append(f"- {item['label']}: `{item['command']}`")
                lines.append(f"  - {item['reason']}")
        else:
            lines.append("- 无")
        lines.append("")
        return "\n".join(lines)

    def _placeholder_count(self, question: str) -> int:
        return len(PLACEHOLDER_PATTERN.findall(question.strip())) if question.strip() else 0

    def _count_pending_resolution(self, candidates: list[Any]) -> int:
        pending = 0
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = (
                candidate.get("review_template", {})
                if isinstance(candidate.get("review_template"), dict)
                else {}
            )
            if not bool(template.get("approved")):
                continue
            question = str(
                candidate.get(
                    "question_redacted" if template.get("question_use_redacted") else "question", ""
                )
            ).strip()
            if self._placeholder_count(question) == 0:
                continue
            question_resolution = candidate.get("question_resolution", {})
            if not isinstance(question_resolution, dict):
                question_resolution = {}
            resolved_question = str(question_resolution.get("resolved_question", "")).strip()
            clarification_answers = question_resolution.get("clarification_answers")
            if resolved_question and self._placeholder_count(resolved_question) == 0:
                continue
            if isinstance(clarification_answers, dict) and clarification_answers:
                continue
            pending += 1
        return pending

    def _requires_context_cleanup(self, candidate: Any) -> bool:
        if not isinstance(candidate, dict):
            return False
        metadata = (
            candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
        )
        return bool(metadata.get("requires_standalone_context_resolution"))

    def _is_excluded_context_candidate(self, candidate: Any) -> bool:
        if not isinstance(candidate, dict):
            return False
        resolution = candidate.get("standalone_context_resolution", {})
        if not isinstance(resolution, dict):
            return False
        return str(resolution.get("status", "")).strip().lower() == "excluded"

    def _is_standalone_ready_real_candidate(self, candidate: Any) -> bool:
        if not isinstance(candidate, dict):
            return False
        if not self._requires_context_cleanup(candidate):
            return True
        resolution = candidate.get("standalone_context_resolution", {})
        if not isinstance(resolution, dict):
            return False
        if str(resolution.get("status", "")).strip().lower() != "resolved":
            return False
        resolved_question = str(resolution.get("resolved_question", "")).strip()
        return bool(resolved_question)

    def _effective_real_candidate_question(self, candidate: Any) -> str:
        if not isinstance(candidate, dict):
            return ""
        resolution = candidate.get("standalone_context_resolution", {})
        if isinstance(resolution, dict):
            resolved_question = str(resolution.get("resolved_question", "")).strip()
            if (
                str(resolution.get("status", "")).strip().lower() == "resolved"
                and resolved_question
            ):
                return resolved_question
        return str(candidate.get("question", ""))

    def _session_export_count(
        self,
        *,
        session_manifest: dict[str, Any],
        session_rows: list[dict[str, Any]],
        source_summary: dict[str, Any],
    ) -> int:
        if "session_candidate_count" in source_summary:
            return int(source_summary.get("session_candidate_count", 0) or 0)
        if "raw_candidate_count" in source_summary:
            return int(source_summary.get("raw_candidate_count", 0) or 0)
        return int(session_manifest.get("session_count", len(session_rows)) or 0)

    def _session_unique_question_count(
        self, *, session_rows: list[dict[str, Any]], source_summary: dict[str, Any]
    ) -> int:
        if "session_unique_question_count" in source_summary:
            return int(source_summary.get("session_unique_question_count", 0) or 0)
        if "raw_unique_question_count" in source_summary:
            return int(source_summary.get("raw_unique_question_count", 0) or 0)
        return len(
            {
                _normalize_question(str(row.get("question", "")))
                for row in session_rows
                if str(row.get("question", "")).strip()
            }
        )

    def _model_backed_unique_question_count(
        self,
        *,
        session_rows: list[dict[str, Any]],
        source_summary: dict[str, Any],
    ) -> int:
        if "model_backed_unique_question_count" in source_summary:
            return int(source_summary.get("model_backed_unique_question_count", 0) or 0)
        model_backed_questions = {
            _normalize_question(str(row.get("question", "")))
            for row in session_rows
            if str(row.get("question", "")).strip()
            and is_model_backed_provider(str((row.get("trace") or {}).get("provider", "unknown")))
        }
        return len(model_backed_questions)

    def _approved_model_backed_unique_questions(self, dataset: list[dict[str, Any]]) -> set[str]:
        return {
            _normalize_question(str(item.get("question", "")))
            for item in dataset
            if isinstance(item, dict)
            and self._is_model_backed_approved_case(item)
            and str(item.get("question", "")).strip()
        }

    def _approved_standalone_ready_unique_questions(
        self, dataset: list[dict[str, Any]]
    ) -> set[str]:
        return {
            _normalize_question(str(item.get("question", "")))
            for item in dataset
            if isinstance(item, dict)
            and self._is_model_backed_approved_case(item)
            and str(item.get("question", "")).strip()
            and self._placeholder_count(str(item.get("question", ""))) == 0
        }

    def _is_model_backed_approved_case(self, item: dict[str, Any]) -> bool:
        metadata = item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}
        model_backed = metadata.get("model_backed")
        if isinstance(model_backed, bool):
            return model_backed
        provider = str(metadata.get("provider", "")).strip()
        if not provider:
            return False
        return is_model_backed_provider(provider)

    def _derived_candidate_count(self, *, source_summary: dict[str, Any]) -> int:
        return int(source_summary.get("derived_candidate_count", 0) or 0)

    def _derived_unique_question_count(self, *, source_summary: dict[str, Any]) -> int:
        return int(source_summary.get("derived_unique_question_count", 0) or 0)

    def _derived_model_backed_unique_question_count(self, *, source_summary: dict[str, Any]) -> int:
        return int(source_summary.get("derived_model_backed_unique_question_count", 0) or 0)

    def _invalid_derived_candidate_reason_distribution(
        self, invalid_derived_candidates: list[dict[str, Any]]
    ) -> dict[str, int]:
        distribution: Counter[str] = Counter()
        for item in invalid_derived_candidates:
            reason = self._display_invalid_derived_candidate_reason(
                str(item.get("reason", "")).strip()
            )
            distribution[reason] += 1
        return dict(distribution)

    def _display_invalid_derived_candidate_reason(self, reason: str) -> str:
        labels = {
            "candidate must be a JSON object": "记录不是 JSON 对象",
            "`question` is required": "缺少 question",
            "`target_ir` must be a JSON object": "target_ir 不是对象",
            "`metadata` must be a JSON object": "metadata 不是对象",
            "derived candidate must record at least one real provenance field": "缺少真实来源字段",
            "derived candidate must record metadata.provider or metadata.model_backed for source classification": "缺少来源分类字段",
            "derived candidate file must be a JSON object with `candidates` or a JSON array": "派生候选文件不是对象或数组",
            "`candidates` must be a JSON array": "candidates 不是数组",
        }
        return labels.get(reason, reason or "未提供原因")


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Build a gap report for holdout asset growth and placeholder resolution."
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
        "--real-candidates",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.json"),
    )
    parser.add_argument(
        "--real-reviewed",
        default=str(root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json"),
    )
    parser.add_argument(
        "--demo-reviewed",
        default=str(
            root / "configs" / "evaluation" / "demo_enterprise_holdout_candidates.reviewed.json"
        ),
    )
    parser.add_argument(
        "--real-dataset", default=str(root / "configs" / "evaluation" / "real_shadow_holdout.json")
    )
    parser.add_argument(
        "--demo-dataset",
        default=str(root / "configs" / "evaluation" / "demo_enterprise_shadow_holdout.json"),
    )
    parser.add_argument(
        "--output",
        default=str(root / "modeling" / "reports" / "holdout-gap-report-latest.json"),
    )
    parser.add_argument(
        "--session-export-database-url",
        default=None,
        help=(
            "Optional sqlite system DB URL to include in session export remediation "
            "commands."
        ),
    )
    args = parser.parse_args()

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=Path(args.session_manifest),
        session_nl_ir_path=Path(args.session_nl_ir),
        real_candidates_path=Path(args.real_candidates),
        real_reviewed_path=Path(args.real_reviewed),
        demo_reviewed_path=Path(args.demo_reviewed),
        real_dataset_path=Path(args.real_dataset),
        demo_dataset_path=Path(args.demo_dataset),
        session_export_database_url=args.session_export_database_url,
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
