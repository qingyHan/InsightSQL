"""Build training-ops summaries, briefings, handoff payloads, and archives."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from sqlalchemy.orm import Session

from app.application.governance_labels import (
    governance_status_label,
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.application.operations.command_hints import (
    api_python_module_command,
    api_python_script_command,
    normalize_api_python_command_hint,
)
from app.application.operations.report_metadata import stamp_report_metadata
from app.application.training_ops.dependencies import TrainingOpsBuilderDependencies
from app.application.training_ops.holdout_review_status import derive_real_holdout_review_status
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.db import AuditLogModel
from app.models.enums import AuditEntityType
from app.models.operation_schemas import (
    TrainingOpsBriefingRead,
    TrainingOpsHandoffEvidenceSummaryRead,
    TrainingOpsHandoffRead,
)
from app.query_runtime.failure_attribution import (
    failure_stage_catalog,
    normalize_failure_stage_distribution,
)

_TRAINING_OPS_ARCHIVE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)
_TRAINING_OPS_ARCHIVE_TEXT_SUFFIXES = {
    ".csv",
    ".json",
    ".jsonl",
    ".md",
    ".txt",
    ".yaml",
    ".yml",
}


def _redact_training_ops_archive_secret_text(value: Any) -> str:
    redacted = str(value or "")
    for pattern in _TRAINING_OPS_ARCHIVE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:training_ops_archive_secret]", redacted)
    return redacted


def _redact_training_ops_archive_secrets(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_training_ops_archive_secret_text(value)
    if isinstance(value, list):
        return [_redact_training_ops_archive_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_training_ops_archive_secrets(item) for item in value)
    if isinstance(value, dict):
        return {
            key: _redact_training_ops_archive_secrets(item)
            for key, item in value.items()
        }
    return value


def _training_ops_archive_json_bytes(payload: Any) -> str:
    payload = _redact_training_ops_archive_secrets(payload)
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def _training_ops_archive_text_bytes(text: str) -> bytes:
    return _redact_training_ops_archive_secret_text(text).encode("utf-8")


def _training_ops_archive_report_bytes(
    dependencies: TrainingOpsBuilderDependencies,
    path: Path,
) -> bytes:
    raw_bytes = dependencies.training_artifact_store.read_bytes(path)
    if path.suffix.lower() not in _TRAINING_OPS_ARCHIVE_TEXT_SUFFIXES:
        return raw_bytes
    try:
        return _training_ops_archive_text_bytes(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError:
        return raw_bytes


def persist_training_ops_refresh(
    dependencies: TrainingOpsBuilderDependencies,
    refresh_payload: dict[str, Any],
) -> None:
    report_path = dependencies.paths.training_ops_refresh_report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(refresh_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    stamp_report_metadata(report_path, report_kind="training_ops_refresh_report")


def _read_json(dependencies: TrainingOpsBuilderDependencies, path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], dependencies.training_artifact_store.read_json(path))


def _read_summary(dependencies: TrainingOpsBuilderDependencies, path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], dependencies.training_artifact_store.read_summary(path))


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_int_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        try:
            count = int(raw_count or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return dict(sorted(distribution.items()))


def _read_failure_stage_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    return normalize_failure_stage_distribution(payload.get(key, {}))


def _read_string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _read_guidance_commands(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    commands: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        command = normalize_api_python_command_hint(str(item.get("command") or ""))
        reason = str(item.get("reason") or "").strip()
        if label and command:
            commands.append({"label": label, "command": command, "reason": reason})
    return commands


def _label_distribution(
    distribution: dict[str, int],
    labels: dict[str, str],
) -> dict[str, int]:
    labeled: dict[str, int] = {}
    for key, count in distribution.items():
        label = labels.get(key, key)
        labeled[label] = labeled.get(label, 0) + count
    return dict(sorted(labeled.items()))


def _humanize_guidance_text(value: Any) -> str:
    text = str(value or "").strip()
    protected_metadata_fields: dict[str, str] = {}
    for index, field in enumerate(dict.fromkeys(re.findall(r"metadata\.[A-Za-z0-9_]+", text))):
        token = f"__INSIGHTSQL_METADATA_FIELD_{index}__"
        protected_metadata_fields[token] = field
        text = text.replace(field, token)
    replacements = (
        ("runtime feedback 目标", "运行反馈目标"),
        ("preference 目标", "偏好反馈目标"),
        ("revision 目标", "修订反馈目标"),
        ("model-backed query sessions", "模型驱动查询会话"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed provider", "模型驱动供应商"),
        ("model-backed backend", "模型驱动后端"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed", "模型驱动"),
        ("chat completions", "对话补全"),
        ("runtime feedback", "运行反馈"),
        ("training ops", "训练运营"),
        ("source pool", "源池"),
        ("standalone-ready", "独立可用"),
        ("real holdout cleanup queue", "真实留出集清理队列"),
        ("cleanup queue", "清理队列"),
        ("real holdout", "真实留出集"),
        ("demo holdout", "Demo 留出集"),
        ("sync conflict", "同步冲突"),
        ("approved_count", "批准计数"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("heuristic", "规则引擎"),
        ("workbook", "工作簿"),
        ("reviewed", "审核记录"),
        ("readiness", "就绪报告"),
        ("release scorecard", "发布评分卡"),
        ("demo regression", "Demo 回归"),
        ("synthetic regression", "合成回归"),
        ("statement-to-evidence", "陈述到证据"),
        ("route score", "路由评分"),
        ("fallback", "回退"),
        ("demo_enterprise", "Demo Enterprise"),
        ("resolved_question", "具体化问题"),
        ("clarification_answers", "澄清答案"),
        ("holdout", "留出集"),
        ("feedback", "反馈"),
        ("session", "会话"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = text.replace("非 规则引擎", "非规则引擎")
    text = text.replace("真实留出集 独立", "真实留出集独立")
    text = text.replace("真实留出集 候选", "真实留出集候选")
    text = text.replace("真实留出集 上下文", "真实留出集上下文")
    text = text.replace("真实留出集 当前", "真实留出集当前")
    text = text.replace("真实留出集 距离", "真实留出集距离")
    text = text.replace("真实留出集 还有", "真实留出集还有")
    text = text.replace("真实留出集 新候选", "真实留出集新候选")
    text = text.replace("真实留出集 中", "真实留出集中")
    text = text.replace("真实 留出集", "真实留出集")
    text = text.replace("模型驱动供应商 可达性", "模型驱动供应商可达性")
    text = text.replace("先修复 模型驱动供应商", "先修复模型驱动供应商")
    text = text.replace("修复 模型驱动运行 预检", "修复模型驱动运行预检")
    text = text.replace("模型驱动运行 预检", "模型驱动运行预检")
    text = text.replace("发布评分卡 预检证据", "发布评分卡预检证据")
    text = text.replace("模型驱动 采集", "模型驱动采集")
    text = text.replace("该 模型驱动采集", "该模型驱动采集")
    text = text.replace("刷新 运行反馈", "刷新运行反馈")
    text = text.replace("刷新 训练运营", "刷新训练运营")
    text = text.replace("训练运营 与", "训练运营与")
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("缺少 真实留出集", "缺少真实留出集")
    text = text.replace("运行 真实留出集", "运行真实留出集")
    text = text.replace("导出 真实留出集", "导出真实留出集")
    text = text.replace("清理 真实留出集", "清理真实留出集")
    text = text.replace("重建 真实留出集", "重建真实留出集")
    text = text.replace("缺少 Demo 留出集", "缺少 Demo 留出集")
    text = text.replace("缺少Demo 留出集", "缺少 Demo 留出集")
    text = text.replace("运行 Demo 留出集", "运行 Demo 留出集")
    text = text.replace("运行Demo 留出集", "运行 Demo 留出集")
    text = text.replace("Demo 留出集 独立", "Demo 留出集独立")
    text = text.replace("Demo 留出集 的", "Demo 留出集的")
    text = text.replace("独立 留出集", "独立留出集")
    text = text.replace("独立可用 规模", "独立可用规模")
    text = text.replace("发布评分卡 只能", "发布评分卡只能")
    text = text.replace("发布评分卡 分层", "发布评分卡分层")
    text = text.replace("审核记录 资产", "审核记录资产")
    text = text.replace("运行反馈 mix", "运行反馈混合")
    text = text.replace("反馈 / 会话", "反馈/会话")
    text = text.replace("当前 模型驱动 反馈", "当前模型驱动反馈")
    text = text.replace("模型驱动 反馈", "模型驱动反馈")
    text = text.replace("陈述到证据 校准", "陈述到证据校准")
    text = text.replace("路由评分 阈值", "路由评分阈值")
    text = text.replace("回退 行为", "回退行为")
    text = text.replace("真实留出集 评测", "真实留出集评测")
    text = text.replace("Demo 留出集 评测", "Demo 留出集评测")
    text = text.replace("真实留出集 的", "真实留出集的")
    text = text.replace("生成 路由评分 与 回退", "生成路由评分与回退")
    text = text.replace("路由评分和 回退", "路由评分和回退")
    text = text.replace("和 回退行为", "和回退行为")
    text = text.replace("路由评分与回退 决策", "路由评分与回退决策")
    text = text.replace("只依赖 合成回归", "只依赖合成回归")
    text = text.replace("纯 规则引擎", "纯规则引擎")
    text = text.replace("纯规则引擎 反馈", "纯规则引擎反馈")
    text = text.replace("洞察 陈述到证据", "洞察陈述到证据")
    text = text.replace("留出集 证据", "留出集证据")
    text = text.replace("让 发布评分卡", "让发布评分卡")
    text = text.replace("重导出 反馈", "重导出反馈")
    text = text.replace("纳入 就绪报告 的", "纳入就绪报告的")
    text = text.replace("治理和 就绪报告", "治理和就绪报告")
    text = text.replace("project 就绪报告", "项目就绪报告")
    text = text.replace("就绪报告 报告", "就绪报告")
    for token, field in protected_metadata_fields.items():
        text = text.replace(token, field)
    return text


def _build_release_trusted_observability_summary(
    release_scorecard: dict[str, Any],
) -> dict[str, Any]:
    release_summary = release_scorecard.get("summary", {})
    if not isinstance(release_summary, dict):
        release_summary = {}
    gates = release_scorecard.get("operational_gates", {})
    observability = gates.get("observability", {}) if isinstance(gates, dict) else {}
    if not isinstance(observability, dict):
        observability = {}

    summary: dict[str, Any] = {}
    review_count = 0
    for gate_name in (
        "trace_event_coverage",
        "safety_decision_coverage",
        "safety_block_explanation_coverage",
        "repair_attempt_contract_coverage",
    ):
        gate = observability.get(gate_name, {})
        if not isinstance(gate, dict):
            gate = {}
        status = str(gate.get("status") or "missing")
        if status == "review":
            review_count += 1
        prefix = f"release_scorecard_{gate_name}"
        summary[f"{prefix}_status"] = status
        summary[f"{prefix}_observed"] = _optional_float(gate.get("observed"))
        summary[f"{prefix}_threshold"] = gate.get("threshold")
        summary[f"{prefix}_message"] = str(gate.get("message") or gate.get("reason") or "")
    summary["release_scorecard_trusted_observability_review_count"] = review_count

    training_runtime_preflight_gate = (
        gates.get("training_runtime_preflight", {}) if isinstance(gates, dict) else {}
    )
    if not isinstance(training_runtime_preflight_gate, dict):
        training_runtime_preflight_gate = {}
    training_runtime_preflight_ok = (
        training_runtime_preflight_gate.get("ok")
        if "ok" in training_runtime_preflight_gate
        else release_summary.get("training_runtime_preflight_ok")
    )
    summary["release_scorecard_training_runtime_preflight_status"] = str(
        training_runtime_preflight_gate.get("status")
        or release_summary.get("training_runtime_preflight_status")
        or "not_evaluated"
    )
    summary["release_scorecard_training_runtime_preflight_ok"] = (
        training_runtime_preflight_ok
    )
    summary["release_scorecard_training_runtime_preflight_reason"] = str(
        training_runtime_preflight_gate.get("reason")
        or release_summary.get("training_runtime_preflight_reason")
        or ""
    )
    summary["release_scorecard_training_runtime_preflight_executable"] = str(
        training_runtime_preflight_gate.get("executable") or ""
    )
    summary["release_scorecard_training_runtime_preflight_message"] = str(
        training_runtime_preflight_gate.get("message")
        or release_summary.get("training_runtime_preflight_message")
        or ""
    )
    summary["release_scorecard_training_runtime_preflight_remediation_hint"] = str(
        training_runtime_preflight_gate.get("remediation_hint") or ""
    )

    model_backed_preflight_gate = (
        gates.get("runtime_feedback_model_backed_preflight", {})
        if isinstance(gates, dict)
        else {}
    )
    if not isinstance(model_backed_preflight_gate, dict):
        model_backed_preflight_gate = {}
    model_backed_preflight_ready = (
        model_backed_preflight_gate.get("ready")
        if "ready" in model_backed_preflight_gate
        else release_summary.get("runtime_feedback_model_backed_preflight_ready")
    )
    summary["release_scorecard_runtime_feedback_model_backed_preflight_ready"] = (
        model_backed_preflight_ready
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"
    ] = (
        model_backed_preflight_gate.get("backend_mode")
        or release_summary.get("runtime_feedback_model_backed_preflight_backend_mode")
    )
    summary["release_scorecard_runtime_feedback_model_backed_preflight_message"] = str(
        model_backed_preflight_gate.get("message")
        or release_summary.get("runtime_feedback_model_backed_preflight_message")
        or ""
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
    ] = str(
        model_backed_preflight_gate.get("remediation_hint")
        or release_summary.get(
            "runtime_feedback_model_backed_preflight_remediation_hint"
        )
        or ""
    )
    for local_key in (
        "local_model",
        "local_selected_model_available",
        "local_project_ready",
        "local_supports_chat_completions",
    ):
        summary[f"release_scorecard_runtime_feedback_model_backed_preflight_{local_key}"] = (
            model_backed_preflight_gate.get(local_key)
            if local_key in model_backed_preflight_gate
            else release_summary.get(f"runtime_feedback_model_backed_preflight_{local_key}")
        )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
    ] = (
        model_backed_preflight_gate.get("remote_api_configured")
        if "remote_api_configured" in model_backed_preflight_gate
        else release_summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_configured"
        )
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
    ] = (
        model_backed_preflight_gate.get("remote_api_reachable")
        if "remote_api_reachable" in model_backed_preflight_gate
        else release_summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_reachable"
        )
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
    ] = (
        model_backed_preflight_gate.get("remote_api_http_status_code")
        if "remote_api_http_status_code" in model_backed_preflight_gate
        else release_summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        )
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
    ] = (
        model_backed_preflight_gate.get("remote_api_error_code")
        if "remote_api_error_code" in model_backed_preflight_gate
        else release_summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        )
    )

    runtime_feedback_observability_gate = (
        gates.get("runtime_feedback_trusted_observability", {}) if isinstance(gates, dict) else {}
    )
    if not isinstance(runtime_feedback_observability_gate, dict):
        runtime_feedback_observability_gate = {}
    runtime_feedback_observability_status = str(
        runtime_feedback_observability_gate.get("status") or "missing"
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_status"] = (
        runtime_feedback_observability_status
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_observed"] = _optional_float(
        runtime_feedback_observability_gate.get("observed")
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_threshold"] = (
        runtime_feedback_observability_gate.get("threshold")
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_observed_count"] = int(
        runtime_feedback_observability_gate.get("observed_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_missing_record_count"] = int(
        runtime_feedback_observability_gate.get("missing_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_record_count"] = int(
        runtime_feedback_observability_gate.get("record_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_coverage_clear"] = (
        bool(runtime_feedback_observability_gate.get("coverage_clear"))
        if "coverage_clear" in runtime_feedback_observability_gate
        else summary[
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        ]
        == 0
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
    ] = _read_int_distribution(
        runtime_feedback_observability_gate,
        "evidence_type_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] = _read_int_distribution(
        runtime_feedback_observability_gate,
        "missing_evidence_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] = _read_int_distribution(
        runtime_feedback_observability_gate,
        "semantic_evidence_count_distribution",
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_message"] = str(
        runtime_feedback_observability_gate.get("message")
        or runtime_feedback_observability_gate.get("reason")
        or ""
    )

    training_pack_observability_gate = (
        gates.get("runtime_feedback_training_pack_trusted_observability", {})
        if isinstance(gates, dict)
        else {}
    )
    if not isinstance(training_pack_observability_gate, dict):
        training_pack_observability_gate = {}
    training_pack_missing_evidence_distribution = _read_int_distribution(
        training_pack_observability_gate,
        "missing_evidence_distribution",
    ) or _read_int_distribution(
        release_summary,
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
    )
    training_pack_missing_evidence_count = int(
        training_pack_observability_gate.get(
            "missing_evidence_count",
            release_summary.get(
                "runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
                sum(training_pack_missing_evidence_distribution.values()),
            ),
        )
        or 0
    )
    if (
        training_pack_missing_evidence_count == 0
        and training_pack_missing_evidence_distribution
    ):
        training_pack_missing_evidence_count = sum(
            training_pack_missing_evidence_distribution.values()
        )
    training_pack_coverage_clear = (
        bool(training_pack_observability_gate.get("coverage_clear"))
        if "coverage_clear" in training_pack_observability_gate
        else (
            bool(
                release_summary[
                    "runtime_feedback_training_pack_trusted_observability_coverage_clear"
                ]
            )
            if "runtime_feedback_training_pack_trusted_observability_coverage_clear"
            in release_summary
            else training_pack_missing_evidence_count == 0
        )
    )
    training_pack_status = str(
        training_pack_observability_gate.get("status")
        or release_summary.get(
            "runtime_feedback_training_pack_trusted_observability_status"
        )
        or ("ready" if training_pack_coverage_clear else "review")
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
    ] = training_pack_status
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] = _read_int_distribution(
        training_pack_observability_gate,
        "evidence_type_distribution",
    ) or _read_int_distribution(
        release_summary,
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] = training_pack_missing_evidence_distribution
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count"
    ] = training_pack_missing_evidence_count
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] = training_pack_coverage_clear
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] = _read_int_distribution(
        training_pack_observability_gate,
        "review_action_distribution",
    ) or _read_int_distribution(
        release_summary,
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] = _read_int_distribution(
        training_pack_observability_gate,
        "semantic_evidence_count_distribution",
    ) or _read_int_distribution(
        release_summary,
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] = int(
        training_pack_observability_gate.get(
            "trace_failure_record_count",
            release_summary.get(
                "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
                0,
            ),
        )
        or 0
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] = _read_string_list(
        training_pack_observability_gate,
        "trace_failure_samples",
    ) or _read_string_list(
        release_summary,
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
    ] = str(
        training_pack_observability_gate.get("message")
        or training_pack_observability_gate.get("reason")
        or release_summary.get(
            "runtime_feedback_training_pack_trusted_observability_message"
        )
        or ""
    )

    result_quality_gate = (
        gates.get("runtime_feedback_result_quality", {}) if isinstance(gates, dict) else {}
    )
    if not isinstance(result_quality_gate, dict):
        result_quality_gate = {}
    result_quality_status = str(result_quality_gate.get("status") or "missing")
    summary["release_scorecard_runtime_feedback_result_quality_status"] = result_quality_status
    summary["release_scorecard_runtime_feedback_result_quality_feedback_count"] = int(
        result_quality_gate.get("result_quality_feedback_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_result_quality_needs_review_count"] = int(
        result_quality_gate.get("result_quality_needs_review_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_result_quality_review_action_count"] = int(
        result_quality_gate.get("result_quality_review_action_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_result_quality_review_clear"] = bool(
        result_quality_gate.get("result_quality_review_clear")
    )
    summary["release_scorecard_runtime_feedback_quarantined_needs_review_count"] = int(
        result_quality_gate.get("quarantined_needs_review_count", 0) or 0
    )
    warning_code_distribution = _read_int_distribution(
        result_quality_gate,
        "warning_code_distribution",
    )
    warning_label_distribution = _read_int_distribution(
        result_quality_gate,
        "warning_label_distribution",
    )
    if not warning_label_distribution:
        warning_label_distribution = _label_distribution(
            warning_code_distribution,
            RESULT_QUALITY_WARNING_LABELS,
        )
    summary["release_scorecard_runtime_feedback_warning_code_distribution"] = (
        warning_code_distribution
    )
    summary["release_scorecard_runtime_feedback_warning_label_distribution"] = (
        warning_label_distribution
    )
    summary["release_scorecard_runtime_feedback_failed_trace_stage_distribution"] = (
        _read_failure_stage_distribution(result_quality_gate, "failed_trace_stage_distribution")
    )
    summary["release_scorecard_runtime_feedback_result_quality_quarantine_clear"] = bool(
        result_quality_gate.get("result_quality_quarantine_clear")
    )
    summary["release_scorecard_runtime_feedback_result_quality_message"] = str(
        result_quality_gate.get("message") or result_quality_gate.get("reason") or ""
    )
    summary["release_scorecard_runtime_feedback_result_quality_review_count"] = (
        1 if result_quality_status == "review" else 0
    )

    collection_gap_gate = (
        gates.get("runtime_feedback_collection_gap", {}) if isinstance(gates, dict) else {}
    )
    if not isinstance(collection_gap_gate, dict):
        collection_gap_gate = {}
    collection_gap_status = str(collection_gap_gate.get("status") or "missing")
    collection_gap_blockers = [
        _humanize_guidance_text(item)
        for item in _read_string_list(collection_gap_gate, "blockers")
    ]
    collection_gap_blocker_count = int(
        collection_gap_gate.get("blocker_count", 0) or 0
    )
    if collection_gap_blocker_count == 0 and collection_gap_blockers:
        collection_gap_blocker_count = len(collection_gap_blockers)
    summary["release_scorecard_runtime_feedback_collection_gap_status"] = (
        collection_gap_status
    )
    summary["release_scorecard_runtime_feedback_collection_gap_blocker_count"] = (
        collection_gap_blocker_count
    )
    summary["release_scorecard_runtime_feedback_collection_gap_blockers"] = (
        collection_gap_blockers
    )
    summary["release_scorecard_runtime_feedback_collection_gap_message"] = (
        _humanize_guidance_text(
            collection_gap_gate.get("message") or collection_gap_gate.get("reason") or ""
        )
    )
    summary["release_scorecard_runtime_feedback_collection_gap_clear"] = bool(
        collection_gap_blocker_count == 0
        and collection_gap_status not in {"review", "fail", "failed", "block", "blocked"}
    )
    return summary


def _build_llm_policy_hits_summary(
    dependencies: TrainingOpsBuilderDependencies,
    db: Session | None,
) -> dict[str, Any]:
    if db is None:
        return {
            "summary": {
                "audited_event_count": 0,
                "compliant_event_count": 0,
                "violation_count": 0,
                "warn_event_count": 0,
                "block_event_count": 0,
                "policy_hit_event_count": 0,
            },
            "stage_profiles": [],
        }
    logs = (
        db.query(AuditLogModel)
        .filter(AuditLogModel.entity_type == AuditEntityType.QUERY_SESSION.value)
        .order_by(AuditLogModel.created_at.desc())
        .limit(500)
        .all()
    )
    return cast(dict[str, Any], dependencies.llm_data_policy_service.build_access_summary(logs))


def _report_entry(
    dependencies: TrainingOpsBuilderDependencies,
    key: str,
    label: str,
    path: Path,
) -> dict[str, Any]:
    is_json_report = path.suffix == ".json"
    return cast(
        dict[str, Any],
        dependencies.training_artifact_store.snapshot_entry(
            key,
            label,
            path,
            kind="report" if is_json_report else "artifact",
            download_prefix="/api/training-ops/export",
            include_markdown_download=is_json_report,
        ),
    )


def build_reports_archive(
    dependencies: TrainingOpsBuilderDependencies,
    db: Session | None = None,
) -> bytes:
    payload = build_payload(dependencies, db)
    briefing = build_briefing(payload)
    handoff = build_handoff(payload, briefing)
    share_markdown = dependencies.operational_export_service.render_share_markdown(
        "training_ops", briefing, handoff
    )
    archive_manifest = dependencies.operational_export_service.build_archive_manifest(
        "training_ops", briefing, handoff
    )
    archive_readme = dependencies.operational_export_service.render_archive_readme(archive_manifest)
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", _training_ops_archive_text_bytes(archive_readme))
        archive.writestr(
            "training-ops-share-latest.md",
            _training_ops_archive_text_bytes(share_markdown),
        )
        archive.writestr(
            "training-ops-archive-manifest-latest.json",
            _training_ops_archive_json_bytes(archive_manifest),
        )
        archive.writestr(
            "training-ops-summary.json",
            _training_ops_archive_json_bytes(payload),
        )
        archive.writestr(
            "training-ops-briefing.md",
            _training_ops_archive_text_bytes(
                dependencies.operational_export_service.render_briefing_markdown(
                    "training_ops", briefing
                )
            ),
        )
        archive.writestr(
            "training-ops-handoff.json",
            _training_ops_archive_json_bytes(handoff.model_dump(mode="json")),
        )
        archive.writestr(
            "training-ops-handoff.md",
            _training_ops_archive_text_bytes(
                dependencies.operational_export_service.render_handoff_markdown(
                    "training_ops", handoff
                )
            ),
        )
        for key, (label, path) in dependencies.report_paths.items():
            if path.exists():
                archive.writestr(
                    path.name,
                    _training_ops_archive_report_bytes(dependencies, path),
                )
            markdown_path = dependencies.training_artifact_store.resolve_markdown_path(path)
            if markdown_path.exists():
                archive.writestr(
                    markdown_path.name,
                    _training_ops_archive_report_bytes(dependencies, markdown_path),
                )
            metadata = {
                "key": key,
                "label": label,
                "json_exists": path.exists(),
                "markdown_exists": markdown_path.exists(),
                "json_path": str(path),
                "markdown_path": str(markdown_path),
            }
            archive.writestr(
                f"{key}.meta.json",
                _training_ops_archive_json_bytes(metadata),
            )
    archive_buffer.seek(0)
    return archive_buffer.read()


def build_briefing(payload: dict[str, Any]) -> TrainingOpsBriefingRead:
    summary = payload.get("summary", {})
    guidance = payload.get("guidance", {})
    reports = payload.get("reports", {})
    real_holdout_pending_count = int(summary.get("real_holdout_pending_count", 0) or 0)
    real_holdout_historical_pending_count = int(
        summary.get("real_holdout_historical_pending_count", 0) or 0
    )
    real_holdout_current_review_pool_available = bool(
        summary.get("real_holdout_current_review_pool_available")
    )
    current_stage = "collecting"
    if bool(summary.get("ready_for_training")):
        current_stage = "ready_for_training"
    elif int(summary.get("combined_record_count", 0) or 0) > 0:
        current_stage = "warming_up"

    stage_summary = [
        {
            "key": "system_verify",
            "label": "系统验证",
            "detail": "主系统、前后端和训练运营链是否已经处于可运行状态。",
            "value": "通过" if bool(summary.get("system_verify_ok")) else "未通过",
        },
        {
            "key": "combined_assets",
            "label": "合并训练资产",
            "detail": "统一训练资产当前样本量。",
            "value": str(summary.get("combined_record_count", 0)),
        },
        {
            "key": "runtime_feedback",
            "label": "运行反馈",
            "detail": "真实使用反馈样本累计情况。",
            "value": str(summary.get("runtime_feedback_record_count", 0)),
        },
        {
            "key": "runtime_feedback_gap",
            "label": "反馈缺口",
            "detail": "距离运行反馈、偏好样本、修订样本和模型驱动样本目标还有多少，并优先关注真实模型链路覆盖率。",
            "value": (
                f"反馈记录 {summary.get('runtime_feedback_remaining_record_count', 0)} / "
                f"偏好样本 {summary.get('runtime_feedback_remaining_preference_count', 0)} / "
                f"修订样本 {summary.get('runtime_feedback_remaining_revision_count', 0)} / "
                f"模型驱动样本 {summary.get('runtime_feedback_remaining_model_backed_record_count', 0)}"
            ),
        },
        {
            "key": "holdout",
            "label": "留出集审核",
            "detail": "真实/Demo 两条审核链当前积压情况。",
            "value": (
                f"当前真实审核池 {real_holdout_pending_count} / Demo {summary.get('demo_holdout_pending_count', 0)}"
                if real_holdout_current_review_pool_available
                else f"真实 {real_holdout_pending_count} / Demo {summary.get('demo_holdout_pending_count', 0)}"
            )
            + (
                f" / 历史真实 {real_holdout_historical_pending_count}"
                if real_holdout_current_review_pool_available
                else ""
            ),
        },
        {
            "key": "holdout_gap",
            "label": "留出集缺口",
            "detail": "距离真实/Demo 目标规模、占位符补录和上下文继承题清理还有多远。",
            "value": (
                f"真实缺口 {summary.get('real_holdout_target_gap', 0)} / "
                f"Demo 缺口 {summary.get('demo_holdout_target_gap', 0)} / "
                f"来源缺口 {summary.get('real_holdout_source_gap', 0)} / "
                f"占位待处理 {summary.get('real_placeholder_resolution_pending_count', 0)} / "
                f"上下文依赖 {summary.get('real_holdout_context_bound_unique_question_count', 0)} / "
                f"独立可用 {summary.get('real_holdout_standalone_ready_unique_question_count', 0)} / "
                f"清理待处理 {summary.get('real_holdout_cleanup_queue_pending_count', 0)} / "
                f"同步冲突 {summary.get('real_holdout_sync_conflict_overlap_count', 0)}"
            ),
        },
        {
            "key": "training_execution",
            "label": "训练执行",
            "detail": "最近一次真实训练执行与适配器产物落盘情况。",
            "value": "已确认"
            if bool(summary.get("latest_training_execution_confirmed"))
            else "未确认",
        },
        {
            "key": "insight_evidence_calibration",
            "label": "洞察证据校准",
            "detail": "陈述到证据校准样本和证据降级规则的离线回归状态。",
            "value": (
                f"{summary.get('insight_evidence_calibration_case_count', 0)} 个样本 / "
                f"{summary.get('insight_evidence_calibration_pass_rate', 0):.0%} 通过"
            ),
        },
        {
            "key": "llm_data_policy",
            "label": "LLM 出站策略",
            "detail": "理解/洞察阶段载荷的放行、告警和阻断执行层命中情况。",
            "value": (
                f"告警 {summary.get('llm_policy_warn_event_count', 0)} / "
                f"阻断 {summary.get('llm_policy_block_event_count', 0)}"
            ),
        },
        {
            "key": "model_route_calibration",
            "label": "模型路由校准",
            "detail": "路由评分阈值与回退决策矩阵的离线报告状态。",
            "value": (
                f"{summary.get('model_route_calibration_case_count', 0)} 个样本 / "
                f"{summary.get('model_route_fallback_case_count', 0)} 条回退"
            ),
        },
    ]
    blockers = [
        {
            "key": f"blocker_{index}",
            "title": f"阻塞 {index + 1}",
            "level": str(guidance.get("severity", "info")),
            "description": _humanize_guidance_text(item),
        }
        for index, item in enumerate(guidance.get("blockers", []))
        if isinstance(item, str) and item.strip()
    ]
    next_actions = [
        {
            "key": f"action_{index}",
            "label": f"下一步 {index + 1}",
            "description": _humanize_guidance_text(item),
            "reason": _humanize_guidance_text(item),
        }
        for index, item in enumerate(guidance.get("next_steps", []))
        if isinstance(item, str) and item.strip()
    ]
    recommended_commands = [
        {
            "label": _humanize_guidance_text(item.get("label", "操作建议")),
            "command": str(item.get("command", "")),
            "reason": _humanize_guidance_text(item.get("reason", "")),
        }
        for item in guidance.get("recommended_commands", [])
        if isinstance(item, dict)
    ]
    report_targets = []
    for report in reports.values():
        if not isinstance(report, dict):
            continue
        report_targets.append(
            {
                "key": str(report.get("key", "report")),
                "label": str(report.get("label", "报告")),
                "path": str(report.get("path", "")),
                "download_path": str(report.get("download_path", "")),
                "filename": str(report.get("filename", "")),
                "markdown_filename": str(report.get("markdown_filename", "")),
            }
        )
    metrics = {
        "readiness_score": guidance.get("readiness_score", 0),
        "blocker_count": guidance.get("blocker_count", 0),
        "adapter_exact_match_rate": summary.get("adapter_exact_match_rate", 0),
        "adapter_fallback_case_count": summary.get("adapter_fallback_case_count", 0),
        "latest_training_global_step": summary.get("latest_training_global_step", 0),
        "runtime_feedback_instruction_mix_count": summary.get(
            "runtime_feedback_instruction_mix_count", 0
        ),
        "runtime_feedback_chat_mix_count": summary.get("runtime_feedback_chat_mix_count", 0),
        "runtime_feedback_consumed_record_count": summary.get(
            "runtime_feedback_consumed_record_count", 0
        ),
        "runtime_feedback_consumed_rate": summary.get("runtime_feedback_consumed_rate", 0.0),
        "runtime_feedback_understanding_consumed_record_count": summary.get(
            "runtime_feedback_understanding_consumed_record_count",
            0,
        ),
        "runtime_feedback_training_pack_ready_for_tuning": summary.get(
            "runtime_feedback_training_pack_ready_for_tuning", False
        ),
        "runtime_feedback_ready_for_tuning": summary.get(
            "runtime_feedback_ready_for_tuning", False
        ),
        "runtime_feedback_ready_for_operational_tuning": summary.get(
            "runtime_feedback_ready_for_operational_tuning", False
        ),
        "runtime_feedback_result_quality_feedback_record_count": summary.get(
            "runtime_feedback_result_quality_feedback_record_count", 0
        ),
        "runtime_feedback_result_quality_needs_review_record_count": summary.get(
            "runtime_feedback_result_quality_needs_review_record_count", 0
        ),
        "runtime_feedback_result_quality_review_action_record_count": summary.get(
            "runtime_feedback_result_quality_review_action_record_count", 0
        ),
        "runtime_feedback_trusted_observability_observed_record_count": summary.get(
            "runtime_feedback_trusted_observability_observed_record_count", 0
        ),
        "runtime_feedback_trusted_observability_missing_record_count": summary.get(
            "runtime_feedback_trusted_observability_missing_record_count", 0
        ),
        "runtime_feedback_trusted_observability_observed_rate": summary.get(
            "runtime_feedback_trusted_observability_observed_rate", 0.0
        ),
        "runtime_feedback_trusted_observability_coverage_clear": summary.get(
            "runtime_feedback_trusted_observability_coverage_clear", True
        ),
        "runtime_feedback_trusted_observability_evidence_type_distribution": summary.get(
            "runtime_feedback_trusted_observability_evidence_type_distribution", {}
        ),
        "runtime_feedback_trusted_observability_missing_evidence_distribution": summary.get(
            "runtime_feedback_trusted_observability_missing_evidence_distribution", {}
        ),
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_coverage_clear": summary.get(
            "runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ),
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": summary.get(
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
            0,
        ),
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": summary.get(
            "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
            [],
        ),
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            {},
        ),
        "runtime_feedback_result_quality_review_clear": summary.get(
            "runtime_feedback_result_quality_review_clear", False
        ),
        "runtime_feedback_preference_skipped_result_quality_needs_review_count": summary.get(
            "runtime_feedback_preference_skipped_result_quality_needs_review_count", 0
        ),
        "runtime_feedback_revision_skipped_result_quality_needs_review_count": summary.get(
            "runtime_feedback_revision_skipped_result_quality_needs_review_count", 0
        ),
        "runtime_feedback_skipped_result_quality_needs_review_count": summary.get(
            "runtime_feedback_skipped_result_quality_needs_review_count", 0
        ),
        "runtime_feedback_skipped_result_quality_warning_code_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_warning_code_distribution", {}
        ),
        "runtime_feedback_skipped_result_quality_warning_label_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_warning_label_distribution", {}
        ),
        "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution", {}
        ),
        "runtime_feedback_skipped_result_quality_trace_failure_record_count": summary.get(
            "runtime_feedback_skipped_result_quality_trace_failure_record_count", 0
        ),
        "runtime_feedback_skipped_result_quality_trace_failure_samples": summary.get(
            "runtime_feedback_skipped_result_quality_trace_failure_samples", []
        ),
        "runtime_feedback_result_quality_quarantine_clear": summary.get(
            "runtime_feedback_result_quality_quarantine_clear", False
        ),
        "runtime_feedback_remaining_record_count": summary.get(
            "runtime_feedback_remaining_record_count", 0
        ),
        "runtime_feedback_remaining_preference_count": summary.get(
            "runtime_feedback_remaining_preference_count", 0
        ),
        "runtime_feedback_remaining_revision_count": summary.get(
            "runtime_feedback_remaining_revision_count", 0
        ),
        "runtime_feedback_remaining_model_backed_record_count": summary.get(
            "runtime_feedback_remaining_model_backed_record_count",
            0,
        ),
        "runtime_feedback_target_model_backed_record_count": summary.get(
            "runtime_feedback_target_model_backed_record_count",
            0,
        ),
        "runtime_feedback_gap_blocker_count": summary.get(
            "runtime_feedback_gap_blocker_count", 0
        ),
        "runtime_feedback_gap_blockers": summary.get("runtime_feedback_gap_blockers", []),
        "runtime_feedback_coverage_rate": summary.get("runtime_feedback_coverage_rate", 0),
        "runtime_feedback_model_backed_uncovered_session_count": summary.get(
            "runtime_feedback_model_backed_uncovered_session_count",
            0,
        ),
        "runtime_feedback_model_backed_record_count": summary.get(
            "runtime_feedback_model_backed_record_count", 0
        ),
        "runtime_feedback_provider_mix_ready": summary.get(
            "runtime_feedback_provider_mix_ready", False
        ),
        "real_holdout_target_gap": summary.get("real_holdout_target_gap", 0),
        "demo_holdout_target_gap": summary.get("demo_holdout_target_gap", 0),
        "real_holdout_historical_pending_count": summary.get(
            "real_holdout_historical_pending_count", 0
        ),
        "real_holdout_current_review_pool_candidate_count": summary.get(
            "real_holdout_current_review_pool_candidate_count",
            0,
        ),
        "real_holdout_current_review_pool_pending_count": summary.get(
            "real_holdout_current_review_pool_pending_count",
            0,
        ),
        "real_holdout_current_review_pool_invalid_approved_count": summary.get(
            "real_holdout_current_review_pool_invalid_approved_count",
            0,
        ),
        "real_holdout_cleanup_queue_count": summary.get("real_holdout_cleanup_queue_count", 0),
        "real_holdout_cleanup_queue_pending_count": summary.get(
            "real_holdout_cleanup_queue_pending_count", 0
        ),
        "real_holdout_cleanup_queue_resolved_count": summary.get(
            "real_holdout_cleanup_queue_resolved_count", 0
        ),
        "real_holdout_cleanup_queue_excluded_count": summary.get(
            "real_holdout_cleanup_queue_excluded_count", 0
        ),
        "real_holdout_cleanup_suggested_resolved_count": summary.get(
            "real_holdout_cleanup_suggested_resolved_count",
            0,
        ),
        "real_holdout_cleanup_suggested_excluded_count": summary.get(
            "real_holdout_cleanup_suggested_excluded_count",
            0,
        ),
        "real_holdout_sync_conflict_overlap_count": summary.get(
            "real_holdout_sync_conflict_overlap_count", 0
        ),
        "real_holdout_sync_orphaned_review_count": summary.get(
            "real_holdout_sync_orphaned_review_count", 0
        ),
        "real_holdout_unarchived_orphaned_review_count": summary.get(
            "real_holdout_unarchived_orphaned_review_count", 0
        ),
        "real_holdout_orphaned_review_archive_clear": summary.get(
            "real_holdout_orphaned_review_archive_clear", True
        ),
        "real_holdout_source_gap": summary.get("real_holdout_source_gap", 0),
        "real_holdout_target_unique_question_count": summary.get(
            "real_holdout_target_unique_question_count",
            0,
        ),
        "real_holdout_source_sufficient": summary.get("real_holdout_source_sufficient"),
        "demo_holdout_source_gap": summary.get("demo_holdout_source_gap", 0),
        "demo_holdout_source_sufficient": summary.get("demo_holdout_source_sufficient"),
        "real_approved_model_backed_unique_question_count": summary.get(
            "real_approved_model_backed_unique_question_count",
            0,
        ),
        "real_candidate_model_backed_unique_question_count": summary.get(
            "real_candidate_model_backed_unique_question_count",
            0,
        ),
        "model_backed_unique_question_source": summary.get(
            "model_backed_unique_question_source",
            "",
        ),
        "real_holdout_duplicate_question_count": summary.get(
            "real_holdout_duplicate_question_count", 0
        ),
        "demo_holdout_duplicate_question_count": summary.get(
            "demo_holdout_duplicate_question_count", 0
        ),
        "real_holdout_context_bound_unique_question_count": summary.get(
            "real_holdout_context_bound_unique_question_count",
            0,
        ),
        "real_holdout_standalone_ready_unique_question_count": summary.get(
            "real_holdout_standalone_ready_unique_question_count",
            0,
        ),
        "real_holdout_standalone_ready_source_gap": summary.get(
            "real_holdout_standalone_ready_source_gap",
            0,
        ),
        "real_candidate_included_count": summary.get("real_candidate_included_count", 0),
        "real_candidate_included_unique_question_count": summary.get(
            "real_candidate_included_unique_question_count",
            0,
        ),
        "real_candidate_skipped_non_model_backed_count": summary.get(
            "real_candidate_skipped_non_model_backed_count",
            0,
        ),
        "real_candidate_skipped_duplicate_count": summary.get(
            "real_candidate_skipped_duplicate_count",
            0,
        ),
        "real_invalid_derived_candidate_count": summary.get(
            "real_invalid_derived_candidate_count",
            0,
        ),
        "real_invalid_derived_candidate_reason_distribution": summary.get(
            "real_invalid_derived_candidate_reason_distribution",
            {},
        ),
        "real_placeholder_resolution_pending_count": summary.get(
            "real_placeholder_resolution_pending_count", 0
        ),
        "insight_evidence_calibration_case_count": summary.get(
            "insight_evidence_calibration_case_count", 0
        ),
        "insight_evidence_calibration_pass_rate": summary.get(
            "insight_evidence_calibration_pass_rate", 0
        ),
        "insight_evidence_calibration_downgraded_item_count": summary.get(
            "insight_evidence_calibration_downgraded_item_count",
            0,
        ),
        "release_scorecard_trace_event_coverage_status": summary.get(
            "release_scorecard_trace_event_coverage_status", "missing"
        ),
        "release_scorecard_trace_event_coverage_observed": summary.get(
            "release_scorecard_trace_event_coverage_observed"
        ),
        "release_scorecard_trace_event_coverage_threshold": summary.get(
            "release_scorecard_trace_event_coverage_threshold"
        ),
        "release_scorecard_safety_decision_coverage_status": summary.get(
            "release_scorecard_safety_decision_coverage_status", "missing"
        ),
        "release_scorecard_safety_decision_coverage_observed": summary.get(
            "release_scorecard_safety_decision_coverage_observed"
        ),
        "release_scorecard_safety_decision_coverage_threshold": summary.get(
            "release_scorecard_safety_decision_coverage_threshold"
        ),
        "release_scorecard_safety_block_explanation_coverage_status": summary.get(
            "release_scorecard_safety_block_explanation_coverage_status", "missing"
        ),
        "release_scorecard_safety_block_explanation_coverage_observed": summary.get(
            "release_scorecard_safety_block_explanation_coverage_observed"
        ),
        "release_scorecard_safety_block_explanation_coverage_threshold": summary.get(
            "release_scorecard_safety_block_explanation_coverage_threshold"
        ),
        "release_scorecard_repair_attempt_contract_coverage_status": summary.get(
            "release_scorecard_repair_attempt_contract_coverage_status", "missing"
        ),
        "release_scorecard_repair_attempt_contract_coverage_observed": summary.get(
            "release_scorecard_repair_attempt_contract_coverage_observed"
        ),
        "release_scorecard_repair_attempt_contract_coverage_threshold": summary.get(
            "release_scorecard_repair_attempt_contract_coverage_threshold"
        ),
        "release_scorecard_trusted_observability_review_count": summary.get(
            "release_scorecard_trusted_observability_review_count", 0
        ),
        "release_scorecard_runtime_feedback_trusted_observability_status": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_status", "missing"
        ),
        "release_scorecard_runtime_feedback_collection_gap_status": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_status", "missing"
        ),
        "release_scorecard_runtime_feedback_collection_gap_blocker_count": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_blocker_count", 0
        ),
        "release_scorecard_runtime_feedback_collection_gap_blockers": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_blockers", []
        ),
        "release_scorecard_runtime_feedback_collection_gap_clear": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_clear", True
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_status": summary.get(
            "release_scorecard_runtime_feedback_result_quality_status", "missing"
        ),
        "release_scorecard_runtime_feedback_result_quality_feedback_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_feedback_count", 0
        ),
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_needs_review_count", 0
        ),
        "release_scorecard_runtime_feedback_result_quality_review_action_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_action_count", 0
        ),
        "release_scorecard_runtime_feedback_result_quality_review_clear": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_clear", False
        ),
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": summary.get(
            "release_scorecard_runtime_feedback_quarantined_needs_review_count", 0
        ),
        "release_scorecard_runtime_feedback_warning_code_distribution": summary.get(
            "release_scorecard_runtime_feedback_warning_code_distribution", {}
        ),
        "release_scorecard_runtime_feedback_warning_label_distribution": summary.get(
            "release_scorecard_runtime_feedback_warning_label_distribution", {}
        ),
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": summary.get(
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution", {}
        ),
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": summary.get(
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear", False
        ),
        "release_scorecard_runtime_feedback_result_quality_review_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_count", 0
        ),
        "llm_policy_audited_event_count": summary.get("llm_policy_audited_event_count", 0),
        "llm_policy_violation_count": summary.get("llm_policy_violation_count", 0),
        "llm_policy_warn_event_count": summary.get("llm_policy_warn_event_count", 0),
        "llm_policy_block_event_count": summary.get("llm_policy_block_event_count", 0),
        "llm_policy_hit_event_count": summary.get("llm_policy_hit_event_count", 0),
        "model_route_calibration_case_count": summary.get("model_route_calibration_case_count", 0),
        "model_route_fallback_case_count": summary.get("model_route_fallback_case_count", 0),
    }
    return TrainingOpsBriefingRead(
        exported_at=datetime.now(UTC),
        current_stage=current_stage,
        stage_summary=stage_summary,
        blockers=blockers,
        next_actions=next_actions,
        recommended_commands=recommended_commands,
        report_targets=report_targets,
        metrics=metrics,
    )


def build_handoff(
    payload: dict[str, Any], briefing: TrainingOpsBriefingRead
) -> TrainingOpsHandoffRead:
    summary = payload.get("summary", {})
    reports = payload.get("reports", {})
    guidance = payload.get("guidance", {})
    operational_highlights: list[dict[str, str]] = []
    if bool(summary.get("system_verify_ok")):
        operational_highlights.append(
            {
                "key": "system_verify",
                "title": "主系统链可运行",
                "detail": "当前系统验证通过，训练治理侧可以继续专注样本、回退和审核问题。",
                "target": "workbench",
            }
        )
    if int(summary.get("adapter_fallback_case_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "adapter_fallback",
                "title": "适配器仍有回退",
                "detail": f"当前仍有 {summary.get('adapter_fallback_case_count', 0)} 条回退，需要优先检查本地模型链和适配器评测。",
                "target": "local-llm",
            }
        )
    if bool(summary.get("latest_training_execution_confirmed")):
        operational_highlights.append(
            {
                "key": "training_execution_confirmed",
                "title": "DLCV 训练冒烟验证已完成",
                "detail": (
                    f"最近一次训练执行已确认落盘，运行标签={summary.get('latest_training_run_label', 'unknown')}，"
                    f"全局步数={summary.get('latest_training_global_step', 0)}。"
                ),
                "target": "training-ops",
            }
        )
    if int(summary.get("real_holdout_pending_count", 0) or 0) or int(
        summary.get("demo_holdout_pending_count", 0) or 0
    ):
        operational_highlights.append(
            {
                "key": "holdout_pending",
                "title": "留出集审核仍有积压",
                "detail": (
                    (
                        f"当前真实审核池 {summary.get('real_holdout_pending_count', 0)} / "
                        f"Demo {summary.get('demo_holdout_pending_count', 0)} 仍待审核。"
                    )
                    if bool(summary.get("real_holdout_current_review_pool_available"))
                    else (
                        f"真实 {summary.get('real_holdout_pending_count', 0)} / "
                        f"Demo {summary.get('demo_holdout_pending_count', 0)} 仍待审核。"
                    )
                ),
                "target": "training-ops",
            }
        )
    if int(summary.get("real_holdout_cleanup_queue_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "holdout_cleanup_queue",
                "title": "真实留出集仍需上下文清理",
                "detail": (
                    f"当前清理队列还有 {summary.get('real_holdout_cleanup_queue_count', 0)} 条，"
                    "这些题目仍依赖隐式过滤条件，不能直接算独立留出集。"
                ),
                "target": "training-ops",
            }
        )
    if int(summary.get("real_holdout_sync_conflict_overlap_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "holdout_sync_conflicts",
                "title": "历史审核不可直接继承",
                "detail": (
                    f"当前真实留出集新候选与历史审核仍有 "
                    f"{summary.get('real_holdout_sync_conflict_overlap_count', 0)} 条同步冲突。"
                ),
                "target": "training-ops",
            }
        )
    if int(summary.get("runtime_feedback_record_count", 0) or 0) < 10:
        operational_highlights.append(
            {
                "key": "feedback_gap",
                "title": "反馈样本仍偏少",
                "detail": f"当前运行反馈只有 {summary.get('runtime_feedback_record_count', 0)} 条，继续采集仍是高优先级动作。",
                "target": "runtime-feedback",
            }
        )
    if int(summary.get("runtime_feedback_skipped_result_quality_needs_review_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "runtime_feedback_quality_quarantine",
                "title": "结果质量反馈已被训练隔离",
                "detail": (
                    "当前有 "
                    f"{summary.get('runtime_feedback_skipped_result_quality_needs_review_count', 0)} "
                    "条结果质量待复核反馈被隔离，先处理告警代码与轨迹阶段分布再恢复训练。"
                ),
                "target": "runtime-feedback",
            }
        )
    if int(summary.get("runtime_feedback_trusted_observability_missing_record_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "runtime_feedback_trusted_observability_gap",
                "title": "运行反馈缺少可信观测证据",
                "detail": (
                    "当前有 "
                    f"{summary.get('runtime_feedback_trusted_observability_missing_record_count', 0)} "
                    "条反馈样本缺少轨迹事件、语义上下文、安全决策或修复证据，先补齐再进入训练。"
                ),
                "target": "runtime-feedback",
            }
        )
    if not bool(summary.get("runtime_feedback_training_pack_trusted_observability_coverage_clear", True)):
        operational_highlights.append(
            {
                "key": "runtime_feedback_training_pack_trusted_observability_gap",
                "title": "训练包缺少可信观测证据",
                "detail": (
                    "运行反馈训练包仍有可信观测证据缺口，"
                    "先补齐训练包缺失证据分布后再进入偏好学习或修订训练。"
                ),
                "target": "runtime-feedback",
            }
        )
    release_collection_gap_blocker_count = int(
        summary.get("release_scorecard_runtime_feedback_collection_gap_blocker_count", 0)
        or 0
    )
    if release_collection_gap_blocker_count > 0:
        operational_highlights.append(
            {
                "key": "release_scorecard_runtime_feedback_collection_gap",
                "title": "运行反馈采集缺口仍阻断发布",
                "detail": (
                    "发布评分卡当前仍有 "
                    f"{release_collection_gap_blocker_count} 项运行反馈采集缺口，"
                    "先补齐反馈、偏好与修订目标样本量。"
                ),
                "target": "runtime-feedback",
            }
        )
    release_feedback_quality_status = str(
        summary.get("release_scorecard_runtime_feedback_result_quality_status") or "missing"
    )
    release_feedback_quality_quarantined_count = int(
        summary.get("release_scorecard_runtime_feedback_quarantined_needs_review_count", 0) or 0
    )
    release_feedback_quality_review_count = int(
        summary.get("release_scorecard_runtime_feedback_result_quality_review_count", 0) or 0
    )
    release_feedback_quality_quarantine_clear = bool(
        summary.get("release_scorecard_runtime_feedback_result_quality_quarantine_clear")
    )
    if (
        release_feedback_quality_status == "review"
        or release_feedback_quality_quarantined_count > 0
        or release_feedback_quality_review_count > 0
        or (
            release_feedback_quality_status != "missing"
            and not release_feedback_quality_quarantine_clear
        )
    ):
        operational_highlights.append(
            {
                "key": "release_scorecard_runtime_feedback_quality_gate",
                "title": "发布反馈质量门禁未清除",
                "detail": (
                    f"发布评分卡反馈质量门禁为 {governance_status_label(release_feedback_quality_status)}，"
                    f"训练隔离 {release_feedback_quality_quarantined_count} 条，"
                    f"待复核门禁 {release_feedback_quality_review_count} 项。"
                ),
                "target": "training-ops",
            }
        )

    report_targets = [
        {
            "key": str(item.get("key", "report")),
            "label": str(item.get("label", "报告")),
            "path": str(item.get("path", "")),
            "download_path": str(item.get("download_path", "")),
            "filename": str(item.get("filename", "")),
            "markdown_filename": str(item.get("markdown_filename", "")),
        }
        for item in reports.values()
        if isinstance(item, dict)
    ]
    export_targets = [
        {
            "key": "share_md",
            "label": "训练运营分享摘要",
            "path": "/api/training-ops/export/share.md",
            "filename": "training-ops-share-latest.md",
            "description": "适合作为 readiness、治理和阶段答辩的一页同步摘要。",
            "recommended_for": "status_sync,handoff",
        },
        {
            "key": "briefing_md",
            "label": "训练运营简报 MD",
            "path": "/api/training-ops/export/briefing.md",
            "filename": "training-ops-briefing-latest.md",
            "description": "聚焦阶段摘要、阻塞项、下一步动作和推荐命令。",
            "recommended_for": "operations,review",
        },
        {
            "key": "handoff_json",
            "label": "训练运营交接 JSON",
            "path": "/api/training-ops/export/handoff",
            "filename": "training-ops-handoff-latest.json",
            "description": "结构化训练运营交接数据，适合自动化读取和归档。",
            "recommended_for": "integration,archive",
        },
        {
            "key": "handoff_md",
            "label": "训练运营交接 MD",
            "path": "/api/training-ops/export/handoff.md",
            "filename": "training-ops-handoff-latest.md",
            "description": "适合交接给训练、治理或答辩同学继续推进。",
            "recommended_for": "handoff,operations",
        },
        {
            "key": "archive_manifest",
            "label": "训练运营归档清单",
            "path": "/api/training-ops/export/archive-manifest",
            "filename": "training-ops-archive-manifest-latest.json",
            "description": "说明归档包里 summary、交接单和核心报告的用途与阅读顺序。",
            "recommended_for": "handoff,archive",
        },
        {
            "key": "archive_zip",
            "label": "训练运营归档 ZIP",
            "path": "/api/training-ops/export/archive.zip",
            "filename": "training-ops-reports-latest.zip",
            "description": "打包分享摘要、summary、交接单、归档清单与核心报告。",
            "recommended_for": "archive,handoff",
        },
    ]
    evidence_summary = {
        "readiness_score": guidance.get("readiness_score", 0),
        "blocker_count": guidance.get("blocker_count", 0),
        "combined_record_count": summary.get("combined_record_count", 0),
        "runtime_feedback_record_count": summary.get("runtime_feedback_record_count", 0),
        "runtime_feedback_result_quality_quarantine_clear": summary.get(
            "runtime_feedback_result_quality_quarantine_clear",
            False,
        ),
        "runtime_feedback_skipped_result_quality_needs_review_count": summary.get(
            "runtime_feedback_skipped_result_quality_needs_review_count",
            0,
        ),
        "runtime_feedback_skipped_result_quality_warning_code_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_warning_code_distribution",
            {},
        ),
        "runtime_feedback_skipped_result_quality_warning_label_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_warning_label_distribution",
            {},
        ),
        "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": summary.get(
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
            {},
        ),
        "runtime_feedback_trusted_observability_evidence_type_distribution": summary.get(
            "runtime_feedback_trusted_observability_evidence_type_distribution",
            {},
        ),
        "runtime_feedback_trusted_observability_missing_evidence_distribution": summary.get(
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "runtime_feedback_trusted_observability_missing_record_count": summary.get(
            "runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        "runtime_feedback_trusted_observability_coverage_clear": summary.get(
            "runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_coverage_clear": summary.get(
            "runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ),
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": summary.get(
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
            0,
        ),
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": summary.get(
            "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
            [],
        ),
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution": summary.get(
            "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
            {},
        ),
        "runtime_feedback_skipped_result_quality_trace_failure_record_count": summary.get(
            "runtime_feedback_skipped_result_quality_trace_failure_record_count",
            0,
        ),
        "runtime_feedback_skipped_result_quality_trace_failure_samples": summary.get(
            "runtime_feedback_skipped_result_quality_trace_failure_samples",
            [],
        ),
        "release_scorecard_runtime_feedback_collection_gap_status": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_collection_gap_blocker_count": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_blocker_count",
            0,
        ),
        "release_scorecard_runtime_feedback_collection_gap_blockers": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_blockers",
            [],
        ),
        "release_scorecard_runtime_feedback_collection_gap_clear": summary.get(
            "release_scorecard_runtime_feedback_collection_gap_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_result_quality_status": summary.get(
            "release_scorecard_runtime_feedback_result_quality_status",
            "missing",
        ),
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count",
            0,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear",
            True,
        ),
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": summary.get(
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_feedback_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_feedback_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_needs_review_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_action_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_action_count",
            0,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_clear": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_clear",
            False,
        ),
        "release_scorecard_runtime_feedback_quarantined_needs_review_count": summary.get(
            "release_scorecard_runtime_feedback_quarantined_needs_review_count",
            0,
        ),
        "release_scorecard_runtime_feedback_warning_code_distribution": summary.get(
            "release_scorecard_runtime_feedback_warning_code_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_warning_label_distribution": summary.get(
            "release_scorecard_runtime_feedback_warning_label_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution": summary.get(
            "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
            {},
        ),
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear": summary.get(
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear",
            False,
        ),
        "release_scorecard_runtime_feedback_result_quality_review_count": summary.get(
            "release_scorecard_runtime_feedback_result_quality_review_count",
            0,
        ),
        "adapter_exact_match_rate": summary.get("adapter_exact_match_rate", 0),
        "adapter_fallback_case_count": summary.get("adapter_fallback_case_count", 0),
        "latest_training_execution_confirmed": summary.get(
            "latest_training_execution_confirmed", False
        ),
        "latest_training_global_step": summary.get("latest_training_global_step", 0),
        "real_holdout_pending_count": summary.get("real_holdout_pending_count", 0),
        "real_holdout_historical_pending_count": summary.get(
            "real_holdout_historical_pending_count", 0
        ),
        "real_holdout_current_review_pool_candidate_count": summary.get(
            "real_holdout_current_review_pool_candidate_count",
            0,
        ),
        "real_holdout_cleanup_queue_count": summary.get("real_holdout_cleanup_queue_count", 0),
        "real_holdout_cleanup_queue_pending_count": summary.get(
            "real_holdout_cleanup_queue_pending_count", 0
        ),
        "real_holdout_cleanup_suggested_resolved_count": summary.get(
            "real_holdout_cleanup_suggested_resolved_count",
            0,
        ),
        "real_holdout_cleanup_suggested_excluded_count": summary.get(
            "real_holdout_cleanup_suggested_excluded_count",
            0,
        ),
        "real_holdout_sync_conflict_overlap_count": summary.get(
            "real_holdout_sync_conflict_overlap_count", 0
        ),
        "insight_evidence_calibration_case_count": summary.get(
            "insight_evidence_calibration_case_count", 0
        ),
        "insight_evidence_calibration_pass_rate": summary.get(
            "insight_evidence_calibration_pass_rate", 0
        ),
        "insight_evidence_calibration_downgraded_item_count": summary.get(
            "insight_evidence_calibration_downgraded_item_count",
            0,
        ),
        "llm_policy_audited_event_count": summary.get("llm_policy_audited_event_count", 0),
        "llm_policy_violation_count": summary.get("llm_policy_violation_count", 0),
        "llm_policy_warn_event_count": summary.get("llm_policy_warn_event_count", 0),
        "llm_policy_block_event_count": summary.get("llm_policy_block_event_count", 0),
        "llm_policy_hit_event_count": summary.get("llm_policy_hit_event_count", 0),
        "model_route_calibration_case_count": summary.get("model_route_calibration_case_count", 0),
        "model_route_fallback_case_count": summary.get("model_route_fallback_case_count", 0),
    }
    return TrainingOpsHandoffRead(
        exported_at=datetime.now(UTC),
        briefing=briefing,
        operational_highlights=operational_highlights,
        report_targets=report_targets,
        export_targets=export_targets,
        evidence_summary=TrainingOpsHandoffEvidenceSummaryRead.model_validate(evidence_summary),
    )


def _derive_guidance(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary", {})
    blockers: list[str] = []
    next_steps: list[str] = []
    recommended_commands: list[dict[str, str]] = []
    release_scorecard_recommended_actions = _read_guidance_commands(
        payload.get("release_scorecard_recommended_actions")
    )

    missing_modules = [
        str(item) for item in summary.get("missing_required_modules", []) if str(item).strip()
    ]
    if not bool(summary.get("system_verify_ok")):
        blockers.append("系统全链验收尚未通过，先修复运行栈、接口或前端构建问题。")
        recommended_commands.append(
            {
                "label": "全链验收",
                "command": api_python_script_command("tools/dev/full_verify.py"),
                "reason": "先确认主系统、前后端和 Docker 链路健康。",
            }
        )
    if missing_modules:
        blockers.append(f"训练依赖未安装完整：{', '.join(missing_modules)}。")
        recommended_commands.append(
            {
                "label": "安装训练依赖",
                "command": "cd apps/api && uv sync --extra train",
                "reason": "补齐 torch、datasets、peft、accelerate 等训练必需依赖。",
            }
        )
    adapter_fallback = int(summary.get("adapter_fallback_case_count", 0) or 0)
    if adapter_fallback > 0:
        blockers.append(
            f"adapter 专项评测仍有 {adapter_fallback} 条 fallback，训练后模型还未稳定接管理解主链。"
        )
        recommended_commands.append(
            {
                "label": "重跑 adapter 评测",
                "command": "make evaluate-combined-understanding-adapter",
                "reason": "确认当前 handoff 模型是否仍然回退到 heuristic 或 fallback。",
            }
        )
    if not bool(summary.get("latest_training_execution_confirmed")):
        if summary.get("latest_training_execution_state_observed") is False:
            blockers.append(
                "当前 readiness 未记录真实训练执行证据状态，需先刷新训练执行报告与 project readiness。"
            )
        else:
            blockers.append(
                "当前还没有纳入 readiness 的真实训练执行证据，需在 dlcv 环境补齐 smoke 或正式训练报告。"
            )
        recommended_commands.append(
            {
                "label": "dlcv 训练 smoke",
                "command": "make train-combined-nl-ir-pipeline-smoke-dlcv",
                "reason": "在指定的 dlcv 环境里补齐真实训练执行证据与 adapter 产物。",
            }
        )
        recommended_commands.append(
            {
                "label": "训练执行报告",
                "command": "make build-combined-training-execution-report",
                "reason": "把 pipeline manifest、trainer_state 和 adapter handoff 收束成正式报告。",
            }
        )
    real_pending = int(summary.get("real_holdout_pending_count", 0) or 0)
    real_historical_pending = int(summary.get("real_holdout_historical_pending_count", 0) or 0)
    real_current_review_pool_available = bool(
        summary.get("real_holdout_current_review_pool_available")
    )
    demo_pending = int(summary.get("demo_holdout_pending_count", 0) or 0)
    if real_pending or demo_pending:
        if real_current_review_pool_available:
            blockers.append(
                "holdout 审核仍有待办："
                f"real 当前审核池 {real_pending} 条，demo {demo_pending} 条；"
                f"历史 real reviewed 池中另有 {real_historical_pending} 条历史待办，仅可作为历史资产参考。"
            )
        else:
            blockers.append(
                f"holdout 审核仍有待办：real {real_pending} 条，demo {demo_pending} 条。"
            )
        recommended_commands.append(
            {
                "label": "刷新 holdout 审核摘要",
                "command": "make holdout-review-dashboard",
                "reason": "先看清 real/demo 审核进度与 workbook 状态，再继续人工复核。",
            }
        )
    if not bool(summary.get("real_holdout_performance_available")):
        blockers.append(
            "当前仍缺少 real holdout 独立性能评测，release scorecard 只能说明资产已就绪，不能说明真实泛化表现。"
        )
        recommended_commands.append(
            {
                "label": "运行 real holdout 评测",
                "command": api_python_module_command(
                    "evaluation.runners.run",
                    "--dataset configs/evaluation/real_shadow_holdout.json "
                    "--output evaluation/reports/real-holdout-eval-latest.json",
                ),
                "reason": "补齐真实 holdout 的独立性能证据，避免继续只依赖 synthetic regression。",
            }
        )
    if not bool(summary.get("demo_holdout_performance_available")):
        blockers.append(
            "当前仍缺少 demo holdout 独立性能评测，demo regression 还不能替代 holdout 证据。"
        )
        recommended_commands.append(
            {
                "label": "运行 demo holdout 评测",
                "command": api_python_module_command(
                    "evaluation.runners.run",
                    "--dataset configs/evaluation/demo_enterprise_shadow_holdout.json "
                    "--output evaluation/reports/demo-enterprise-holdout-eval-latest.json",
                ),
                "reason": "补齐 demo holdout 的独立性能证据，让 release scorecard 分层证据闭环完整。",
            }
        )
    real_holdout_target_gap = int(summary.get("real_holdout_target_gap", 0) or 0)
    demo_holdout_target_gap = int(summary.get("demo_holdout_target_gap", 0) or 0)
    real_holdout_source_gap = int(summary.get("real_holdout_source_gap", 0) or 0)
    real_holdout_target_unique_question_count = int(
        summary.get("real_holdout_target_unique_question_count", 0) or 0
    )
    demo_holdout_source_gap = int(summary.get("demo_holdout_source_gap", 0) or 0)
    real_holdout_source_sufficient = summary.get("real_holdout_source_sufficient")
    demo_holdout_source_sufficient = summary.get("demo_holdout_source_sufficient")
    real_holdout_duplicate_question_count = int(
        summary.get("real_holdout_duplicate_question_count", 0) or 0
    )
    demo_holdout_duplicate_question_count = int(
        summary.get("demo_holdout_duplicate_question_count", 0) or 0
    )
    real_holdout_context_bound_unique_question_count = int(
        summary.get("real_holdout_context_bound_unique_question_count", 0) or 0
    )
    real_holdout_standalone_ready_unique_question_count = int(
        summary.get("real_holdout_standalone_ready_unique_question_count", 0) or 0
    )
    real_holdout_standalone_ready_source_gap = int(
        summary.get("real_holdout_standalone_ready_source_gap", 0) or 0
    )
    real_holdout_cleanup_queue_pending_count = int(
        summary.get("real_holdout_cleanup_queue_pending_count", 0) or 0
    )
    real_holdout_cleanup_suggested_resolved_count = int(
        summary.get("real_holdout_cleanup_suggested_resolved_count", 0) or 0
    )
    real_holdout_cleanup_suggested_excluded_count = int(
        summary.get("real_holdout_cleanup_suggested_excluded_count", 0) or 0
    )
    real_holdout_sync_conflict_overlap_count = int(
        summary.get("real_holdout_sync_conflict_overlap_count", 0) or 0
    )
    real_holdout_sync_orphaned_review_count = int(
        summary.get("real_holdout_sync_orphaned_review_count", 0) or 0
    )
    real_holdout_unarchived_orphaned_review_count = int(
        summary.get(
            "real_holdout_unarchived_orphaned_review_count",
            real_holdout_sync_orphaned_review_count,
        )
        or 0
    )
    placeholder_resolution_pending = int(
        summary.get("real_placeholder_resolution_pending_count", 0) or 0
    )
    model_backed_unique_question_count = int(
        summary.get("model_backed_unique_question_count", 0) or 0
    )
    if placeholder_resolution_pending > 0:
        blockers.append(
            f"real holdout 仍有 {placeholder_resolution_pending} 条占位符问题未补录具体化输入，当前评测结果还不能直接解释为模型规划能力。"
        )
        recommended_commands.append(
            {
                "label": "导出 real holdout 补录 workbook",
                "command": api_python_module_command(
                    "evaluation.holdout.export_holdout_review_workbook",
                    "--reviewed configs/evaluation/real_holdout_candidates.reviewed.json "
                    "--output-dir datasets/labels/real_holdout",
                ),
                "reason": "补录 resolved_question 或 clarification_answers，消除 `<NUM>` / `<ENTITY>` 占位符污染。",
            }
        )
    if real_holdout_target_gap > 0:
        if real_holdout_source_sufficient is False:
            target_suffix = (
                f"/{real_holdout_target_unique_question_count}"
                if real_holdout_target_unique_question_count > 0
                else ""
            )
            blockers.append(
                f"real holdout 当前主要卡在源池：非 heuristic 唯一问题只有 {model_backed_unique_question_count}{target_suffix} 条，距离目标仍差 {real_holdout_source_gap} 条。"
            )
        else:
            blockers.append(
                f"real holdout 距离目标还差 {real_holdout_target_gap} 条；当前源池已具备继续审核的条件。"
            )
        recommended_commands.append(
            {
                "label": "查看 holdout 缺口报告",
                "command": "GET /api/training-ops/export/holdout_gap_report",
                "reason": "先确认当前 source pool 上限、provider 结构和占位符补录缺口，再决定是否需要新的真实试点。",  # noqa: E501
            }
        )
    if demo_holdout_target_gap > 0:
        if demo_holdout_source_sufficient is False:
            blockers.append(
                f"demo holdout 当前主要卡在源题池，距离目标仍差 {demo_holdout_source_gap} 条。"
            )
        else:
            blockers.append(
                f"demo holdout 距离目标还差 {demo_holdout_target_gap} 条，当前可继续推进审核与分层。"
            )
    if real_holdout_duplicate_question_count > 0:
        blockers.append(
            f"real holdout 当前还有 {real_holdout_duplicate_question_count} 条重复问题，approved_count 不能直接等同于有效多样本数。"
        )
    if real_holdout_context_bound_unique_question_count > 0:
        blockers.append(
            f"real holdout 当前还有 {real_holdout_context_bound_unique_question_count} 条上下文继承题，问题文本未显式包含过滤条件，不能直接计入独立 holdout。"
        )
        recommended_commands.append(
            {
                "label": "清理 real holdout 上下文继承题",
                "command": "GET /api/training-ops/export/holdout_gap_report",
                "reason": "先识别需要补全显式问题文本的候选，再决定是改写问题还是从独立 holdout 中移除。",
            }
        )
    if real_holdout_cleanup_queue_pending_count > 0:
        blockers.append(
            f"real holdout cleanup queue 当前还有 {real_holdout_cleanup_queue_pending_count} 条待确认，需要先做显式问题改写或剔除，再重新计算 standalone-ready 规模。"
        )
        recommended_commands.append(
            {
                "label": "导出 real holdout cleanup queue",
                "command": api_python_module_command(
                    "evaluation.holdout.export_real_holdout_context_cleanup_queue",
                    "--candidates configs/evaluation/real_holdout_candidates.json "
                    "--output-dir datasets/labels/real_holdout",
                ),
                "reason": "按最新候选池刷新上下文继承题队列，给人工改写/剔除提供固定输入。",
            }
        )
        if (
            real_holdout_cleanup_suggested_resolved_count
            or real_holdout_cleanup_suggested_excluded_count
        ):
            blockers.append(
                "cleanup suggestion preview 已生成："
                f"建议改写 {real_holdout_cleanup_suggested_resolved_count} 条，"
                f"建议排除 {real_holdout_cleanup_suggested_excluded_count} 条；仍需人工确认后才能回填。"
            )
            recommended_commands.append(
                {
                    "label": "生成 cleanup suggestions",
                    "command": api_python_module_command(
                        "evaluation.holdout.suggest_real_holdout_context_cleanup_actions",
                        "--queue datasets/labels/real_holdout/real_holdout_context_cleanup_queue.csv "
                        "--output-dir datasets/labels/real_holdout",
                    ),
                    "reason": "基于当前 cleanup queue 产出建议改写/排除 preview，减少后续人工处理的随意性。",
                }
            )
    if real_holdout_sync_conflict_overlap_count > 0:
        blockers.append(
            f"real holdout 新候选与历史审核仍有 {real_holdout_sync_conflict_overlap_count} 条 sync conflict，历史 approved 结果不能直接继承。"
        )
        recommended_commands.append(
            {
                "label": "重建 real holdout 当前审核池",
                "command": api_python_module_command(
                    "evaluation.holdout.rebuild_real_holdout_review_pool",
                    "--sync-preview configs/evaluation/real_holdout_candidates.reviewed.sync-preview.json "
                    "--output configs/evaluation/real_holdout_candidates.reviewed.rebased-preview.json",
                ),
                "reason": "先把历史 reviewed 资产和当前可继续审核的候选池拆开，再做后续审核决策。",
            }
        )
    if real_holdout_unarchived_orphaned_review_count > 0:
        blockers.append(
            f"real holdout 还有 {real_holdout_unarchived_orphaned_review_count} 条历史审核记录已脱离当前候选池且尚未归档，不能再拿来充当当前进度。"
        )
        recommended_commands.append(
            {
                "label": "重建 real holdout 当前审核池",
                "command": api_python_module_command(
                    "evaluation.holdout.rebuild_real_holdout_review_pool",
                    "--sync-preview configs/evaluation/real_holdout_candidates.reviewed.sync-preview.json "
                    "--output configs/evaluation/real_holdout_candidates.reviewed.rebased-preview.json",
                ),
                "reason": "把已脱离当前候选池的历史审核记录归档到 historical_review_archive，再刷新 project readiness 与 release scorecard。",
            }
        )
    if real_holdout_standalone_ready_unique_question_count == 0 and real_holdout_target_gap > 0:
        blockers.append(
            f"当前 standalone-ready 的 real holdout 唯一问题为 0 条，距离目标仍差 {real_holdout_standalone_ready_source_gap} 条。"
        )
    if demo_holdout_duplicate_question_count > 0:
        blockers.append(
            f"demo holdout 当前还有 {demo_holdout_duplicate_question_count} 条重复问题，需先去重后再计算有效规模。"
        )
    insight_calibration_case_count = int(
        summary.get("insight_evidence_calibration_case_count", 0) or 0
    )
    insight_calibration_pass_rate = float(
        summary.get("insight_evidence_calibration_pass_rate", 0.0) or 0.0
    )
    if insight_calibration_case_count == 0:
        blockers.append(
            "当前还没有洞察 statement-to-evidence 校准样本，洞察证据等级仍缺少离线回归锚点。"
        )
    elif insight_calibration_pass_rate < 0.8:
        blockers.append(
            f"洞察证据校准通过率仅 {insight_calibration_pass_rate:.0%}，说明 statement-to-evidence 校验规则还不够稳定。"
        )
        recommended_commands.append(
            {
                "label": "刷新洞察证据校准",
                "command": api_python_module_command(
                    "evaluation.reporting.insight_evidence_calibration",
                    "--dataset configs/evaluation/insight_evidence_calibration.json "
                    "--output modeling/reports/insight-evidence-calibration-latest.json",
                ),
                "reason": "先刷新洞察证据校准报告，再复盘哪些 statement 被降级或丢证据引用。",
            }
        )
    llm_policy_block_count = int(summary.get("llm_policy_block_event_count", 0) or 0)
    llm_policy_warn_count = int(summary.get("llm_policy_warn_event_count", 0) or 0)
    if llm_policy_block_count > 0:
        blockers.append(
            f"LLM 出站策略已阻断 {llm_policy_block_count} 次调用，需要优先复核最近 payload 和策略命中路径。"
        )
        recommended_commands.append(
            {
                "label": "查看访问控制摘要",
                "command": "GET /api/access-control/summary",
                "reason": "复核 LLM 出站策略命中的阶段、禁止路径和最近审计记录。",
            }
        )
    elif llm_policy_warn_count > 0:
        recommended_commands.append(
            {
                "label": "复核 LLM 出站警告",
                "command": "GET /api/access-control/summary",
                "reason": "当前存在 warn 级策略命中，需要确认额外顶层变量是否为预期上下文。",
            }
        )
    if int(summary.get("model_route_calibration_case_count", 0) or 0) == 0:
        blockers.append(
            "当前还没有模型路由校准报告，route score 阈值和 fallback 行为缺少离线可见化证据。"
        )
        recommended_commands.append(
            {
                "label": "刷新模型路由校准",
                "command": api_python_module_command(
                    "evaluation.reporting.model_route_calibration",
                    "--dataset configs/evaluation/model_route_calibration.json "
                    "--output modeling/reports/model-route-calibration-latest.json",
                ),
                "reason": "生成 route score 与 fallback 决策矩阵，便于复核模型路由阈值。",
            }
        )
    runtime_feedback_count = int(summary.get("runtime_feedback_record_count", 0) or 0)
    if runtime_feedback_count < 10:
        blockers.append(f"运行期反馈样本仍偏少，当前仅 {runtime_feedback_count} 条。")
        recommended_commands.append(
            {
                "label": "运行反馈 smoke",
                "command": "make runtime-feedback-smoke",
                "reason": "先验证真实运行链路会持续沉淀反馈样本。",
            }
        )
    runtime_feedback_remaining_record_count = int(
        summary.get("runtime_feedback_remaining_record_count", 0) or 0
    )
    runtime_feedback_remaining_preference_count = int(
        summary.get("runtime_feedback_remaining_preference_count", 0) or 0
    )
    runtime_feedback_remaining_revision_count = int(
        summary.get("runtime_feedback_remaining_revision_count", 0) or 0
    )
    runtime_feedback_remaining_model_backed_record_count = int(
        summary.get("runtime_feedback_remaining_model_backed_record_count", 0) or 0
    )
    runtime_feedback_gap_blockers = _read_string_list(summary, "runtime_feedback_gap_blockers")
    runtime_feedback_coverage_rate = float(
        summary.get("runtime_feedback_coverage_rate", 0.0) or 0.0
    )
    runtime_feedback_model_backed_uncovered_session_count = int(
        summary.get("runtime_feedback_model_backed_uncovered_session_count", 0) or 0
    )
    runtime_feedback_model_backed_record_count = int(
        summary.get("runtime_feedback_model_backed_record_count", 0) or 0
    )
    runtime_feedback_provider_mix_ready = bool(summary.get("runtime_feedback_provider_mix_ready"))
    runtime_feedback_result_quality_needs_review_count = int(
        summary.get("runtime_feedback_result_quality_needs_review_record_count", 0) or 0
    )
    runtime_feedback_result_quality_review_action_count = int(
        summary.get("runtime_feedback_result_quality_review_action_record_count", 0) or 0
    )
    runtime_feedback_skipped_result_quality_needs_review_count = int(
        summary.get("runtime_feedback_skipped_result_quality_needs_review_count", 0) or 0
    )
    runtime_feedback_trusted_observability_missing_count = int(
        summary.get("runtime_feedback_trusted_observability_missing_record_count", 0) or 0
    )
    runtime_feedback_trusted_observability_coverage_clear = bool(
        summary.get("runtime_feedback_trusted_observability_coverage_clear", True)
    )
    runtime_feedback_training_pack_trusted_observability_missing_distribution = (
        _read_int_distribution(
            summary,
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
        )
    )
    runtime_feedback_training_pack_trusted_observability_missing_count = sum(
        runtime_feedback_training_pack_trusted_observability_missing_distribution.values()
    )
    runtime_feedback_training_pack_trusted_observability_coverage_clear = bool(
        summary.get("runtime_feedback_training_pack_trusted_observability_coverage_clear", True)
    )
    if (
        runtime_feedback_remaining_record_count > 0
        or runtime_feedback_remaining_preference_count > 0
        or runtime_feedback_remaining_revision_count > 0
    ):
        blockers.append(
            "运行反馈尚未达到正式训练闭环门槛："
            f"反馈记录还差 {runtime_feedback_remaining_record_count}，"
            f"偏好反馈还差 {runtime_feedback_remaining_preference_count}，"
            f"修订反馈还差 {runtime_feedback_remaining_revision_count}。"
        )
        recommended_commands.append(
            {
                "label": "查看运行反馈缺口报告",
                "command": "GET /api/training-ops/export/runtime_feedback_gap_report",
                "reason": "先看清反馈覆盖率、模型驱动未覆盖会话和优先采集队列，再安排真实试点采样。",
            }
        )
    if runtime_feedback_gap_blockers:
        blockers.extend(f"运行反馈采集缺口：{item}" for item in runtime_feedback_gap_blockers)
        recommended_commands.append(
            {
                "label": "查看运行反馈缺口报告",
                "command": "GET /api/training-ops/export/runtime_feedback_gap_report",
                "reason": "先补足运行反馈、偏好反馈与修订反馈的目标样本量，再重新刷新发布评分卡。",
            }
        )
    if runtime_feedback_coverage_rate < 0.2:
        blockers.append(
            f"运行反馈会话覆盖率仅 {runtime_feedback_coverage_rate:.0%}，当前样本仍明显偏窄。"
        )
    if (
        runtime_feedback_model_backed_uncovered_session_count > 0
        and runtime_feedback_remaining_model_backed_record_count > 0
    ):
        blockers.append(
            f"仍有 {runtime_feedback_model_backed_uncovered_session_count} 条模型驱动会话没有反馈，真实模型链路证据不足。"
        )
    if not runtime_feedback_provider_mix_ready:
        blockers.append(
            f"当前模型驱动反馈仅 {runtime_feedback_model_backed_record_count} 条，距离门槛还差 {runtime_feedback_remaining_model_backed_record_count} 条，不能把纯规则引擎反馈当成训练闭环成熟证据。"
        )
    if runtime_feedback_result_quality_needs_review_count > 0:
        blockers.append(
            f"运行反馈中仍有 {runtime_feedback_result_quality_needs_review_count} 条结果质量待复核，不能直接把这些反馈当成偏好学习或发布依据。"
        )
        next_steps.append(
            f"先处理 {runtime_feedback_result_quality_needs_review_count} 条结果质量复核信号，再推进训练或发布决策。"
        )
        recommended_commands.append(
            {
                "label": "查看结果质量反馈分布",
                "command": "GET /api/runtime-feedback/dashboard",
                "reason": (
                    "复核结果质量 warning code 和 "
                    f"{runtime_feedback_result_quality_review_action_count} 条复核行动，"
                    "确认图表、洞察和证据引用是否可信。"
                ),
            }
        )
    if runtime_feedback_skipped_result_quality_needs_review_count > 0:
        blockers.append(
            "运行反馈结果质量有 "
            f"{runtime_feedback_skipped_result_quality_needs_review_count} 条待复核样本"
            "已被训练导出隔离，不能直接进入训练或发布依据。"
        )
        next_steps.append("先复核被训练隔离的结果质量反馈，再刷新运行反馈训练包和 readiness 报告。")
        recommended_commands.append(
            {
                "label": "查看被隔离的结果质量反馈",
                "command": "GET /api/training-ops/summary",
                "reason": "确认 warning code 与失败 trace stage 分布，再决定是否恢复进训练包。",
            }
        )
    if (
        runtime_feedback_trusted_observability_missing_count > 0
        or not runtime_feedback_trusted_observability_coverage_clear
    ):
        blockers.append(
            "运行反馈可信观测证据仍未补齐："
            f"{runtime_feedback_trusted_observability_missing_count} 条反馈样本缺少可追溯证据，"
            "不能直接进入训练或运营调优。"
        )
        next_steps.append(
            "先补齐运行反馈缺口报告中缺失的可信观测证据，再刷新训练运营摘要。"
        )
        recommended_commands.append(
            {
                "label": "查看运行反馈可信观测缺口",
                "command": "GET /api/training-ops/export/runtime_feedback_gap_report",
                "reason": "确认哪些反馈样本缺少轨迹事件、语义上下文、安全决策或修复证据。",
            }
        )
    if (
        runtime_feedback_training_pack_trusted_observability_missing_count > 0
        or not runtime_feedback_training_pack_trusted_observability_coverage_clear
    ):
        blockers.append(
            "运行反馈训练包可信观测证据仍未补齐："
            f"缺失证据类型 {runtime_feedback_training_pack_trusted_observability_missing_distribution}，"
            "不能直接进入偏好学习、修订训练或监督混合训练。"
        )
        next_steps.append("先刷新运行反馈训练包，确保训练包级可信观测证据分布无缺失。")
        recommended_commands.append(
            {
                "label": "刷新运行反馈训练包",
                "command": api_python_module_command(
                    "modeling.training.package_runtime_feedback_training_pack"
                ),
                "reason": "重新汇总偏好和修订样本的可信观测证据，确认训练包已清除缺失类型。",
            }
        )
    combined_record_count = int(summary.get("combined_record_count", 0) or 0)
    if combined_record_count < 30:
        blockers.append(f"combined 训练资产仍偏小，当前仅 {combined_record_count} 条。")
        recommended_commands.append(
            {
                "label": "刷新 combined 导出",
                "command": "make build-combined-training-exports",
                "reason": "把 SME、Demo Enterprise 和运行反馈混合重新并入统一训练资产。",
            }
        )
    recommended_commands.extend(release_scorecard_recommended_actions)

    next_steps.extend(
        [
            "先把训练依赖、合并训练样本量和适配器回退三个硬阻塞压下去，再进入正式微调。",
            "保持运行中的查询与反馈采集，定期刷新训练/治理摘要，持续沉淀真实使用样本。",
            "并行推进 holdout 审核，避免训练与评测都只停留在合成样本上。",
        ]
    )
    recommended_commands.extend(
        [
            {
                "label": "离线刷新训练运营资产",
                "command": "powershell -ExecutionPolicy Bypass -File tools/dev/run_runtime_feedback_refresh.ps1 -UseDlcv",
                "reason": "按当前系统库重导出 feedback / session，再联动刷新训练、治理和 readiness 报告。",
            },
            {
                "label": "combined 训练前预检",
                "command": "make train-combined-nl-ir-preflight",
                "reason": "查看是否已经满足正式训练的依赖、GPU 和样本规模条件。",
            },
        ]
    )

    score = 100
    if not bool(summary.get("system_verify_ok")):
        score -= 30
    if missing_modules:
        score -= min(25, 5 * len(missing_modules))
    if adapter_fallback > 0:
        score -= min(20, adapter_fallback * 2)
    if runtime_feedback_count < 10:
        score -= 10
    if combined_record_count < 30:
        score -= 10
    if not bool(summary.get("latest_training_execution_confirmed")):
        score -= 10
    if real_pending or demo_pending:
        score -= 10
    if real_holdout_cleanup_queue_pending_count > 0:
        score -= 5
    if real_holdout_sync_conflict_overlap_count > 0:
        score -= 5
    if int(summary.get("llm_policy_block_event_count", 0) or 0) > 0:
        score -= 10
    if bool(summary.get("ready_for_training")):
        score = max(score, 85)
    if runtime_feedback_result_quality_needs_review_count > 0:
        score -= min(15, runtime_feedback_result_quality_needs_review_count * 3)
    if runtime_feedback_skipped_result_quality_needs_review_count > 0:
        score -= min(15, runtime_feedback_skipped_result_quality_needs_review_count * 3)
    if (
        runtime_feedback_trusted_observability_missing_count > 0
        or not runtime_feedback_trusted_observability_coverage_clear
    ):
        score -= min(15, max(1, runtime_feedback_trusted_observability_missing_count) * 3)
    if (
        runtime_feedback_training_pack_trusted_observability_missing_count > 0
        or not runtime_feedback_training_pack_trusted_observability_coverage_clear
    ):
        score -= min(
            15,
            max(1, runtime_feedback_training_pack_trusted_observability_missing_count) * 3,
        )
    score = max(0, min(100, score))

    severity = "low"
    if score < 40 or len(blockers) >= 4:
        severity = "high"
    elif score < 70 or len(blockers) >= 2:
        severity = "medium"

    unique_commands: list[dict[str, str]] = []
    seen = set()
    for item in recommended_commands:
        item = {**item, "command": normalize_api_python_command_hint(item["command"])}
        key = item["command"]
        if key in seen:
            continue
        seen.add(key)
        unique_commands.append(
            {
                **item,
                "label": _humanize_guidance_text(item.get("label")),
                "reason": _humanize_guidance_text(item.get("reason")),
            }
        )

    return {
        "readiness_score": score,
        "severity": severity,
        "blocker_count": len(blockers),
        "blockers": [_humanize_guidance_text(item) for item in blockers],
        "next_steps": [_humanize_guidance_text(item) for item in next_steps],
        "recommended_commands": unique_commands,
    }


def build_payload(
    dependencies: TrainingOpsBuilderDependencies,
    db: Session | None = None,
) -> dict[str, Any]:
    report_paths = dependencies.report_paths
    training_data = _read_json(dependencies, report_paths["training_data_report"][1])
    training_readiness = _read_json(dependencies, report_paths["training_readiness_report"][1])
    project_readiness = _read_json(dependencies, report_paths["project_readiness_report"][1])
    runtime_feedback = _read_json(dependencies, report_paths["runtime_feedback_dashboard"][1])
    runtime_feedback_gap = _read_json(dependencies, report_paths["runtime_feedback_gap_report"][1])
    runtime_feedback_collection_workbook = _read_json(
        dependencies, report_paths["runtime_feedback_collection_workbook_manifest"][1]
    )
    data_governance = _read_json(dependencies, report_paths["data_governance_report"][1])
    holdout_review = _read_json(dependencies, report_paths["holdout_review_dashboard"][1])
    holdout_gap = _read_json(dependencies, report_paths["holdout_gap_report"][1])
    release_scorecard = _read_json(dependencies, report_paths["release_scorecard_report"][1])
    insight_evidence_calibration = _read_json(
        dependencies, report_paths["insight_evidence_calibration_report"][1]
    )
    model_route_calibration = _read_json(
        dependencies, report_paths["model_route_calibration_report"][1]
    )
    holdout_review_summary = holdout_review.get("summary", {})
    real_holdout_review_status = derive_real_holdout_review_status(holdout_review_summary)
    llm_policy_hits = _build_llm_policy_hits_summary(dependencies, db)
    llm_policy_hits_summary = llm_policy_hits.get("summary", {})
    training_summary = training_readiness.get("summary", {})
    runtime_feedback_summary = runtime_feedback.get("summary", {})
    runtime_feedback_gap_summary = runtime_feedback_gap.get("summary", {})
    if not isinstance(runtime_feedback_gap_summary, dict):
        runtime_feedback_gap_summary = {}
    holdout_gap_summary = holdout_gap.get("summary", {})
    if not isinstance(holdout_gap_summary, dict):
        holdout_gap_summary = {}
    holdout_gap_summary = dict(holdout_gap_summary)
    real_source_collection_plan = holdout_gap.get("real_source_collection_plan", {})
    if isinstance(real_source_collection_plan, dict):
        holdout_gap_summary["real_source_collection_plan"] = dict(real_source_collection_plan)
    runtime_feedback_gap_blockers = [
        _humanize_guidance_text(item)
        for item in _read_string_list(runtime_feedback_gap, "blockers")
    ]
    runtime_feedback_distributions = runtime_feedback.get("distributions", {})
    if not isinstance(runtime_feedback_distributions, dict):
        runtime_feedback_distributions = {}
    runtime_feedback_training_pack_ready = bool(
        training_summary.get("runtime_feedback_ready_for_tuning")
    )
    runtime_feedback_provider_mix_ready = bool(runtime_feedback_summary.get("provider_mix_ready"))
    runtime_feedback_result_quality_feedback_count = int(
        runtime_feedback_summary.get("result_quality_feedback_record_count", 0) or 0
    )
    runtime_feedback_result_quality_needs_review_count = int(
        runtime_feedback_summary.get("result_quality_needs_review_record_count", 0) or 0
    )
    runtime_feedback_result_quality_review_action_count = int(
        runtime_feedback_summary.get("result_quality_review_action_record_count", 0) or 0
    )
    runtime_feedback_trusted_observability_observed_count = int(
        (
            runtime_feedback_gap_summary
            if "trusted_observability_observed_record_count" in runtime_feedback_gap_summary
            else runtime_feedback_summary
        ).get("trusted_observability_observed_record_count", 0)
        or 0
    )
    runtime_feedback_trusted_observability_observed_rate = float(
        (
            runtime_feedback_gap_summary
            if "trusted_observability_observed_rate" in runtime_feedback_gap_summary
            else runtime_feedback_summary
        ).get("trusted_observability_observed_rate", 0.0)
        or 0.0
    )
    runtime_feedback_trusted_observability_missing_count = int(
        runtime_feedback_gap_summary.get("trusted_observability_missing_record_count", 0) or 0
    )
    runtime_feedback_trusted_observability_coverage_clear = (
        bool(runtime_feedback_gap_summary.get("trusted_observability_coverage_clear"))
        if "trusted_observability_coverage_clear" in runtime_feedback_gap_summary
        else runtime_feedback_trusted_observability_missing_count == 0
    )
    runtime_feedback_trusted_observability_evidence_type_distribution = _read_int_distribution(
        runtime_feedback_gap_summary,
        "trusted_observability_evidence_type_distribution",
    )
    if not runtime_feedback_trusted_observability_evidence_type_distribution:
        runtime_feedback_trusted_observability_evidence_type_distribution = _read_int_distribution(
            runtime_feedback_distributions,
            "trusted_observability_evidence_type_distribution",
        )
    runtime_feedback_trusted_observability_missing_evidence_distribution = (
        _read_int_distribution(
            runtime_feedback_gap_summary,
            "trusted_observability_missing_evidence_distribution",
        )
    )
    if not runtime_feedback_trusted_observability_missing_evidence_distribution:
        runtime_feedback_trusted_observability_missing_evidence_distribution = (
            _read_int_distribution(
                runtime_feedback_distributions,
                "trusted_observability_missing_evidence_distribution",
            )
        )
    runtime_feedback_trusted_observability_semantic_evidence_count_distribution = (
        _read_int_distribution(
            runtime_feedback_gap_summary,
            "trusted_observability_semantic_evidence_count_distribution",
        )
    )
    if not runtime_feedback_trusted_observability_semantic_evidence_count_distribution:
        runtime_feedback_trusted_observability_semantic_evidence_count_distribution = (
            _read_int_distribution(
                runtime_feedback_distributions,
                "trusted_observability_semantic_evidence_count_distribution",
            )
        )
    runtime_feedback_result_quality_review_clear = (
        runtime_feedback_result_quality_needs_review_count == 0
    )
    runtime_feedback_preference_skipped_result_quality_needs_review_count = int(
        training_summary.get(
            "runtime_feedback_preference_skipped_result_quality_needs_review_count",
            0,
        )
        or 0
    )
    runtime_feedback_revision_skipped_result_quality_needs_review_count = int(
        training_summary.get(
            "runtime_feedback_revision_skipped_result_quality_needs_review_count",
            0,
        )
        or 0
    )
    runtime_feedback_skipped_result_quality_needs_review_count = int(
        training_summary.get("runtime_feedback_skipped_result_quality_needs_review_count", 0) or 0
    )
    if runtime_feedback_skipped_result_quality_needs_review_count == 0:
        runtime_feedback_skipped_result_quality_needs_review_count = (
            runtime_feedback_preference_skipped_result_quality_needs_review_count
            + runtime_feedback_revision_skipped_result_quality_needs_review_count
        )
    runtime_feedback_result_quality_quarantine_clear = (
        runtime_feedback_skipped_result_quality_needs_review_count == 0
    )
    runtime_feedback_skipped_result_quality_warning_code_distribution = _read_int_distribution(
        training_summary,
        "runtime_feedback_skipped_result_quality_warning_code_distribution",
    )
    runtime_feedback_skipped_result_quality_warning_label_distribution = _read_int_distribution(
        training_summary,
        "runtime_feedback_skipped_result_quality_warning_label_distribution",
    )
    if not runtime_feedback_skipped_result_quality_warning_label_distribution:
        runtime_feedback_skipped_result_quality_warning_label_distribution = _label_distribution(
            runtime_feedback_skipped_result_quality_warning_code_distribution,
            RESULT_QUALITY_WARNING_LABELS,
        )
    runtime_feedback_skipped_result_quality_failed_trace_stage_distribution = (
        _read_failure_stage_distribution(
            training_summary,
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
        )
    )
    runtime_feedback_skipped_result_quality_trace_failure_record_count = int(
        training_summary.get(
            "runtime_feedback_skipped_result_quality_trace_failure_record_count",
            0,
        )
        or 0
    )
    runtime_feedback_skipped_result_quality_trace_failure_samples = _read_string_list(
        training_summary,
        "runtime_feedback_skipped_result_quality_trace_failure_samples",
    )
    runtime_feedback_training_pack_trusted_observability_evidence_type_distribution = (
        _read_int_distribution(
            training_summary,
            "runtime_feedback_trusted_observability_evidence_type_distribution",
        )
    )
    runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution = (
        _read_int_distribution(
            training_summary,
            "runtime_feedback_trusted_observability_missing_evidence_distribution",
        )
    )
    runtime_feedback_training_pack_trusted_observability_coverage_clear = (
        bool(training_summary.get("runtime_feedback_trusted_observability_coverage_clear", True))
        and not runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution
    )
    runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution = (
        _read_int_distribution(
            training_summary,
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution",
        )
    )
    runtime_feedback_training_pack_trusted_observability_trace_failure_record_count = int(
        training_summary.get(
            "runtime_feedback_trusted_observability_trace_failure_record_count",
            0,
        )
        or 0
    )
    runtime_feedback_training_pack_trusted_observability_trace_failure_samples = _read_string_list(
        training_summary,
        "runtime_feedback_trusted_observability_trace_failure_samples",
    )
    runtime_feedback_training_pack_trusted_observability_review_action_distribution = (
        _read_int_distribution(
            training_summary,
            "runtime_feedback_trusted_observability_review_action_distribution",
        )
    )
    runtime_feedback_ready_for_operational_tuning = bool(
        runtime_feedback_summary.get("ready_for_operational_tuning")
        and runtime_feedback_result_quality_review_clear
        and runtime_feedback_result_quality_quarantine_clear
        and runtime_feedback_trusted_observability_coverage_clear
        and not runtime_feedback_gap_blockers
    )
    runtime_feedback_ready_for_tuning = bool(
        runtime_feedback_training_pack_ready
        and runtime_feedback_provider_mix_ready
        and runtime_feedback_result_quality_review_clear
        and runtime_feedback_result_quality_quarantine_clear
        and runtime_feedback_trusted_observability_coverage_clear
        and runtime_feedback_training_pack_trusted_observability_coverage_clear
        and not runtime_feedback_gap_blockers
    )
    release_observability_summary = _build_release_trusted_observability_summary(release_scorecard)
    release_scorecard_summary = release_scorecard.get("summary", {})
    if not isinstance(release_scorecard_summary, dict):
        release_scorecard_summary = {}
    latest_training_execution_state_observed = (
        bool(release_scorecard_summary["latest_training_execution_state_observed"])
        if "latest_training_execution_state_observed" in release_scorecard_summary
        else (
            "latest_training_execution_confirmed" in release_scorecard_summary
            or "latest_training_execution_confirmed" in training_summary
        )
    )
    latest_training_execution_confirmed = bool(
        training_readiness.get("summary", {}).get(
            "latest_training_execution_confirmed",
            release_scorecard_summary.get("latest_training_execution_confirmed", False),
        )
    )
    latest_training_execution_evidence_observed = (
        bool(release_scorecard_summary["latest_training_execution_evidence_observed"])
        if "latest_training_execution_evidence_observed" in release_scorecard_summary
        else latest_training_execution_confirmed
    )
    payload = {
        "summary": {
            "combined_record_count": int(
                training_data.get("summary", {}).get("combined_record_count", 0) or 0
            ),
            "runtime_feedback_instruction_mix_count": int(
                training_data.get("summary", {}).get("runtime_feedback_instruction_mix_count", 0)
                or 0
            ),
            "runtime_feedback_chat_mix_count": int(
                training_data.get("summary", {}).get("runtime_feedback_chat_mix_count", 0) or 0
            ),
            "runtime_feedback_supervised_mix_count": int(
                training_data.get("summary", {}).get("runtime_feedback_supervised_mix_count", 0)
                or 0
            ),
            "train_count": int(training_readiness.get("summary", {}).get("train_count", 0) or 0),
            "valid_count": int(training_readiness.get("summary", {}).get("valid_count", 0) or 0),
            "test_count": int(training_readiness.get("summary", {}).get("test_count", 0) or 0),
            "ready_for_training": bool(
                training_readiness.get("summary", {}).get("ready_for_training")
            ),
            "runtime_feedback_training_pack_ready_for_tuning": runtime_feedback_training_pack_ready,
            "runtime_feedback_ready_for_tuning": runtime_feedback_ready_for_tuning,
            "runtime_feedback_ready_for_revision_tuning": bool(
                training_readiness.get("summary", {}).get(
                    "runtime_feedback_ready_for_revision_tuning"
                )
            )
            and runtime_feedback_training_pack_trusted_observability_coverage_clear
            and not runtime_feedback_gap_blockers,
            "runtime_feedback_ready_for_supervised_mix_tuning": bool(
                training_readiness.get("summary", {}).get(
                    "runtime_feedback_ready_for_supervised_mix_tuning"
                )
            )
            and runtime_feedback_training_pack_trusted_observability_coverage_clear
            and not runtime_feedback_gap_blockers,
            "system_verify_ok": bool(project_readiness.get("summary", {}).get("system_verify_ok")),
            "adapter_exact_match_rate": float(
                training_readiness.get("summary", {}).get("adapter_exact_match_rate", 0.0) or 0.0
            ),
            "adapter_fallback_case_count": int(
                training_readiness.get("summary", {}).get("adapter_fallback_case_count", 0) or 0
            ),
            "missing_required_modules": list(
                training_readiness.get("summary", {}).get("missing_required_modules", [])
            ),
            "runtime_feedback_record_count": int(
                runtime_feedback.get("summary", {}).get("record_count", 0) or 0
            ),
            "runtime_feedback_helpful_rate": float(
                runtime_feedback.get("summary", {}).get("helpful_rate", 0.0) or 0.0
            ),
            "runtime_feedback_consumed_record_count": int(
                runtime_feedback.get("summary", {}).get("feedback_consumed_record_count", 0) or 0
            ),
            "runtime_feedback_consumed_rate": float(
                runtime_feedback.get("summary", {}).get("feedback_consumed_rate", 0.0) or 0.0
            ),
            "runtime_feedback_understanding_consumed_record_count": int(
                runtime_feedback.get("summary", {}).get(
                    "understanding_feedback_consumed_record_count", 0
                )
                or 0
            ),
            "runtime_feedback_result_quality_feedback_record_count": runtime_feedback_result_quality_feedback_count,
            "runtime_feedback_result_quality_needs_review_record_count": runtime_feedback_result_quality_needs_review_count,
            "runtime_feedback_result_quality_review_action_record_count": runtime_feedback_result_quality_review_action_count,
            "runtime_feedback_trusted_observability_observed_record_count": runtime_feedback_trusted_observability_observed_count,
            "runtime_feedback_trusted_observability_missing_record_count": runtime_feedback_trusted_observability_missing_count,
            "runtime_feedback_trusted_observability_observed_rate": runtime_feedback_trusted_observability_observed_rate,
            "runtime_feedback_trusted_observability_coverage_clear": runtime_feedback_trusted_observability_coverage_clear,
            "runtime_feedback_trusted_observability_evidence_type_distribution": runtime_feedback_trusted_observability_evidence_type_distribution,
            "runtime_feedback_trusted_observability_missing_evidence_distribution": runtime_feedback_trusted_observability_missing_evidence_distribution,
            "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
            "runtime_feedback_result_quality_review_clear": runtime_feedback_result_quality_review_clear,
            "runtime_feedback_preference_skipped_result_quality_needs_review_count": runtime_feedback_preference_skipped_result_quality_needs_review_count,
            "runtime_feedback_revision_skipped_result_quality_needs_review_count": runtime_feedback_revision_skipped_result_quality_needs_review_count,
            "runtime_feedback_skipped_result_quality_needs_review_count": runtime_feedback_skipped_result_quality_needs_review_count,
            "runtime_feedback_skipped_result_quality_warning_code_distribution": runtime_feedback_skipped_result_quality_warning_code_distribution,
            "runtime_feedback_skipped_result_quality_warning_label_distribution": runtime_feedback_skipped_result_quality_warning_label_distribution,
            "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
            "runtime_feedback_skipped_result_quality_trace_failure_record_count": runtime_feedback_skipped_result_quality_trace_failure_record_count,
            "runtime_feedback_skipped_result_quality_trace_failure_samples": runtime_feedback_skipped_result_quality_trace_failure_samples,
            "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
            "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
            "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
            "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
            "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
            "runtime_feedback_training_pack_trusted_observability_review_action_distribution": runtime_feedback_training_pack_trusted_observability_review_action_distribution,
            "runtime_feedback_training_pack_trusted_observability_coverage_clear": runtime_feedback_training_pack_trusted_observability_coverage_clear,
            "runtime_feedback_result_quality_quarantine_clear": runtime_feedback_result_quality_quarantine_clear,
            "runtime_feedback_coverage_rate": float(
                runtime_feedback_gap.get("summary", {}).get("feedback_coverage_rate", 0.0) or 0.0
            ),
            "runtime_feedback_model_backed_uncovered_session_count": int(
                runtime_feedback_gap.get("summary", {}).get(
                    "model_backed_uncovered_session_count", 0
                )
                or 0
            ),
            "runtime_feedback_remaining_record_count": int(
                runtime_feedback.get("summary", {}).get("remaining_record_count", 0) or 0
            ),
            "runtime_feedback_remaining_preference_count": int(
                runtime_feedback.get("summary", {}).get("remaining_preference_count", 0) or 0
            ),
            "runtime_feedback_remaining_revision_count": int(
                runtime_feedback.get("summary", {}).get("remaining_revision_count", 0) or 0
            ),
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count": int(
                runtime_feedback_collection_workbook.get("planned_feedback_record_count", 0)
                or 0
            ),
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count": int(
                runtime_feedback_collection_workbook.get("planned_preference_label_count", 0)
                or 0
            ),
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count": int(
                runtime_feedback_collection_workbook.get("planned_revision_label_count", 0)
                or 0
            ),
            "runtime_feedback_remaining_model_backed_record_count": int(
                runtime_feedback.get("summary", {}).get("remaining_model_backed_record_count", 0)
                or 0
            ),
            "runtime_feedback_target_model_backed_record_count": int(
                runtime_feedback.get("summary", {}).get("target_model_backed_record_count", 0)
                or 0
            ),
            "runtime_feedback_gap_blocker_count": len(runtime_feedback_gap_blockers),
            "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
            "runtime_feedback_model_backed_record_count": int(
                runtime_feedback.get("summary", {}).get("model_backed_feedback_record_count", 0)
                or 0
            ),
            "runtime_feedback_provider_mix_ready": runtime_feedback_provider_mix_ready,
            "runtime_feedback_ready_for_operational_tuning": runtime_feedback_ready_for_operational_tuning,
            "latest_training_execution_state_observed": latest_training_execution_state_observed,
            "latest_training_execution_evidence_observed": latest_training_execution_evidence_observed,
            "latest_training_execution_confirmed": latest_training_execution_confirmed,
            "latest_training_run_label": training_readiness.get("summary", {}).get(
                "latest_training_run_label"
            ),
            "latest_training_global_step": int(
                training_readiness.get("summary", {}).get("latest_training_global_step", 0) or 0
            ),
            "real_holdout_pending_count": int(
                real_holdout_review_status["effective_pending_count"] or 0
            ),
            "real_holdout_historical_pending_count": int(
                real_holdout_review_status["historical_pending_count"] or 0
            ),
            "real_holdout_current_review_pool_available": bool(
                real_holdout_review_status["current_review_pool_available"]
            ),
            "real_holdout_current_review_pool_candidate_count": int(
                real_holdout_review_status["current_candidate_count"] or 0
            ),
            "real_holdout_current_review_pool_pending_count": int(
                real_holdout_review_status["current_pending_count"] or 0
            ),
            "real_holdout_current_review_pool_invalid_approved_count": int(
                real_holdout_review_status["current_invalid_approved_count"] or 0
            ),
            "real_holdout_current_review_pool_evaluation_ready": bool(
                real_holdout_review_status["current_evaluation_ready"]
            ),
            "real_holdout_cleanup_queue_count": int(
                real_holdout_review_status["cleanup_queue_count"] or 0
            ),
            "real_holdout_cleanup_queue_unique_question_count": int(
                real_holdout_review_status["cleanup_queue_unique_question_count"] or 0
            ),
            "real_holdout_cleanup_queue_pending_count": int(
                real_holdout_review_status["cleanup_queue_pending_count"] or 0
            ),
            "real_holdout_cleanup_queue_resolved_count": int(
                real_holdout_review_status["cleanup_queue_resolved_count"] or 0
            ),
            "real_holdout_cleanup_queue_excluded_count": int(
                real_holdout_review_status["cleanup_queue_excluded_count"] or 0
            ),
            "real_holdout_cleanup_suggested_resolved_count": int(
                holdout_review_summary.get("real_cleanup_suggested_resolved_count", 0) or 0
            ),
            "real_holdout_cleanup_suggested_excluded_count": int(
                holdout_review_summary.get("real_cleanup_suggested_excluded_count", 0) or 0
            ),
            "real_holdout_sync_conflict_overlap_count": int(
                real_holdout_review_status["sync_conflict_overlap_count"] or 0
            ),
            "real_holdout_sync_orphaned_review_count": int(
                real_holdout_review_status["sync_orphaned_review_count"] or 0
            ),
            "real_holdout_unarchived_orphaned_review_count": int(
                real_holdout_review_status["unarchived_orphaned_review_count"] or 0
            ),
            "real_holdout_orphaned_review_archive_clear": bool(
                real_holdout_review_status["orphaned_review_archive_clear"]
            ),
            "demo_holdout_pending_count": int(
                holdout_review_summary.get("demo_pending_count", 0) or 0
            ),
            "real_placeholder_resolution_pending_count": int(
                holdout_review_summary.get("real_placeholder_resolution_pending_count", 0) or 0
            ),
            "real_holdout_target_gap": int(
                holdout_gap.get("summary", {}).get("real_remaining_to_target", 0) or 0
            ),
            "demo_holdout_target_gap": int(
                holdout_gap.get("summary", {}).get("demo_remaining_to_target", 0) or 0
            ),
            "real_holdout_source_sufficient": holdout_gap.get("summary", {}).get(
                "real_source_sufficient"
            ),
            "real_holdout_target_unique_question_count": int(
                holdout_gap.get("summary", {}).get("real_target_count", 0) or 0
            ),
            "real_holdout_source_gap": int(
                holdout_gap.get("summary", {}).get("real_source_gap", 0) or 0
            ),
            "demo_holdout_source_sufficient": holdout_gap.get("summary", {}).get(
                "demo_source_sufficient"
            ),
            "demo_holdout_source_gap": int(
                holdout_gap.get("summary", {}).get("demo_source_gap", 0) or 0
            ),
            "real_approved_model_backed_unique_question_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_approved_model_backed_unique_question_count",
                    0,
                )
                or 0
            ),
            "real_holdout_duplicate_question_count": int(
                holdout_gap.get("summary", {}).get("real_approved_duplicate_question_count", 0) or 0
            ),
            "demo_holdout_duplicate_question_count": int(
                holdout_gap.get("summary", {}).get("demo_approved_duplicate_question_count", 0) or 0
            ),
            "real_holdout_context_bound_unique_question_count": int(
                holdout_gap.get("summary", {}).get("real_context_bound_unique_question_count", 0)
                or 0
            ),
            "real_holdout_standalone_ready_unique_question_count": int(
                holdout_gap.get("summary", {}).get("real_standalone_ready_unique_question_count", 0)
                or 0
            ),
            "real_holdout_standalone_ready_source_gap": int(
                holdout_gap.get("summary", {}).get("real_standalone_ready_source_gap", 0) or 0
            ),
            "model_backed_unique_question_count": int(
                holdout_gap.get("summary", {}).get("model_backed_unique_question_count", 0) or 0
            ),
            "model_backed_unique_question_source": str(
                holdout_gap.get("summary", {}).get("model_backed_unique_question_source") or ""
            ),
            "real_candidate_model_backed_unique_question_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_candidate_model_backed_unique_question_count",
                    0,
                )
                or 0
            ),
            "real_candidate_included_count": int(
                holdout_gap.get("summary", {}).get("real_candidate_included_count", 0) or 0
            ),
            "real_candidate_included_unique_question_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_candidate_included_unique_question_count",
                    0,
                )
                or 0
            ),
            "real_candidate_skipped_non_model_backed_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_candidate_skipped_non_model_backed_count",
                    0,
                )
                or 0
            ),
            "real_candidate_skipped_duplicate_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_candidate_skipped_duplicate_count",
                    0,
                )
                or 0
            ),
            "real_invalid_derived_candidate_count": int(
                holdout_gap.get("summary", {}).get(
                    "real_invalid_derived_candidate_count",
                    0,
                )
                or 0
            ),
            "real_invalid_derived_candidate_reason_distribution": (
                _read_int_distribution(
                    holdout_gap.get("summary", {}),
                    "real_invalid_derived_candidate_reason_distribution",
                )
            ),
            "missing_session_export_dir_count": int(
                holdout_gap.get("summary", {}).get("missing_session_export_dir_count", 0)
                or 0
            ),
            "missing_session_export_dirs": _read_string_list(
                holdout_gap.get("summary", {}),
                "missing_session_export_dirs",
            ),
            "real_holdout_invalid_approved_count": int(
                data_governance.get("summary", {}).get("real_holdout_invalid_approved_count", 0)
                or 0
            ),
            "demo_holdout_invalid_approved_count": int(
                data_governance.get("summary", {}).get("demo_holdout_invalid_approved_count", 0)
                or 0
            ),
            "contract_count": int(data_governance.get("summary", {}).get("contract_count", 0) or 0),
            "release_scorecard_status": release_scorecard.get("summary", {}).get(
                "scorecard_status", "review"
            ),
            "release_scorecard_blocker_count": int(
                release_scorecard.get("summary", {}).get("blocker_count", 0) or 0
            ),
            "release_scorecard_review_note_count": int(
                release_scorecard.get("summary", {}).get("review_note_count", 0) or 0
            ),
            **release_observability_summary,
            "real_holdout_performance_available": bool(
                release_scorecard.get("summary", {}).get("real_holdout_performance_available")
            ),
            "demo_holdout_performance_available": bool(
                release_scorecard.get("summary", {}).get("demo_holdout_performance_available")
            ),
            "insight_evidence_calibration_case_count": int(
                insight_evidence_calibration.get("summary", {}).get("case_count", 0) or 0
            ),
            "insight_evidence_calibration_pass_rate": float(
                insight_evidence_calibration.get("summary", {}).get("pass_rate", 0.0) or 0.0
            ),
            "insight_evidence_calibration_downgraded_item_count": int(
                insight_evidence_calibration.get("summary", {}).get("downgraded_item_count", 0) or 0
            ),
            "llm_policy_audited_event_count": int(
                llm_policy_hits_summary.get("audited_event_count", 0) or 0
            ),
            "llm_policy_violation_count": int(
                llm_policy_hits_summary.get("violation_count", 0) or 0
            ),
            "llm_policy_warn_event_count": int(
                llm_policy_hits_summary.get("warn_event_count", 0) or 0
            ),
            "llm_policy_block_event_count": int(
                llm_policy_hits_summary.get("block_event_count", 0) or 0
            ),
            "llm_policy_hit_event_count": int(
                llm_policy_hits_summary.get("policy_hit_event_count", 0) or 0
            ),
            "model_route_calibration_case_count": int(
                model_route_calibration.get("summary", {}).get("case_count", 0) or 0
            ),
            "model_route_fallback_case_count": int(
                model_route_calibration.get("summary", {}).get("fallback_case_count", 0) or 0
            ),
        },
        "training_data_summary": training_data.get("summary", {}),
        "training_readiness_summary": training_readiness.get("summary", {}),
        "project_readiness_summary": project_readiness.get("summary", {}),
        "runtime_feedback_summary": runtime_feedback.get("summary", {}),
        "runtime_feedback_gap_summary": runtime_feedback_gap.get("summary", {}),
        "runtime_feedback_collection_workbook_summary": runtime_feedback_collection_workbook,
        "data_governance_summary": data_governance.get("summary", {}),
        "holdout_review_summary": holdout_review_summary,
        "holdout_gap_summary": holdout_gap_summary,
        "insight_evidence_calibration_summary": insight_evidence_calibration.get("summary", {}),
        "model_route_calibration_summary": model_route_calibration.get("summary", {}),
        "llm_data_policy_summary": llm_policy_hits_summary,
        "release_scorecard_recommended_actions": _read_guidance_commands(
            release_scorecard.get("recommended_actions")
        ),
        "result_quality_warning_labels": dict(RESULT_QUALITY_WARNING_LABELS),
        "failure_attribution_stage_catalog": failure_stage_catalog(),
        "trusted_observability_evidence_type_labels": (
            trusted_observability_evidence_type_labels()
        ),
        "trusted_observability_review_action_labels": (
            trusted_observability_review_action_labels()
        ),
        "trusted_observability_semantic_evidence_labels": (
            trusted_observability_semantic_evidence_labels()
        ),
        "reports": {
            key: _report_entry(dependencies, key, label, path)
            for key, (label, path) in report_paths.items()
        },
    }
    payload["guidance"] = _derive_guidance(payload)
    return payload
