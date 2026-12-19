from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path
from typing import Any

from app.application.governance_labels import (
    governance_status_label,
    runtime_feedback_provider_label,
)
from app.query_runtime.failure_attribution import (
    normalize_failure_stage,
    normalize_failure_stage_distribution,
)
from evaluation.metrics.case_classification import is_complex_gate_case, is_l1_case
from evaluation.metrics.observability import (
    summarize_grounding_repair_cases,
    summarize_trusted_query_observability_cases,
)
from evaluation.metrics.result_quality import summarize_result_quality_cases
from evaluation.metrics.result_validation import summarize_result_validation_cases
from evaluation.metrics.slot_level import (
    summarize_arbitration_rejection_cases,
    summarize_native_slot_decision_consistency_cases,
    summarize_slot_decision_cases,
    summarize_slot_level_cases,
)
from evaluation.metrics.sql_generation_provenance import (
    summarize_sql_generation_provenance_cases,
)
from evaluation.metrics.sql_ir_preview import summarize_sql_ir_preview_cases
from evaluation.reporting.command_hints import (
    api_python_module_command,
    api_python_script_command,
    normalize_api_python_command_hint,
)
from evaluation.reporting.display_labels import (
    format_arbitration_rejection_reason_distribution,
    format_boolean_label,
    format_evaluation_evidence_tier_label,
    format_evaluation_layer_label,
    format_evaluation_stage_success_funnel,
    format_failure_root_cause_rate_distribution,
    format_failure_stage_distribution,
    format_first_blocking_stage_rate_distribution,
    format_grounding_evidence_status_distribution,
    format_model_backed_question_source_label,
    format_repair_category_distribution,
    format_repair_failure_family_distribution,
    format_repair_layer_distribution,
    format_result_quality_warning_distribution,
    format_slot_decision_source_distribution,
    format_sql_join_bucket_rate_distribution,
    format_sql_nested_bucket_rate_distribution,
    format_sql_operator_bucket_rate_distribution,
    format_trusted_observability_evidence_distribution,
    format_trusted_observability_review_action_distribution,
    format_trusted_observability_semantic_evidence_distribution,
)
from evaluation.reporting.full_verify_status import full_verify_system_ok
from evaluation.reporting.report_metadata import stamp_report_metadata

ROOT = Path(__file__).resolve().parents[2]

OBSERVABILITY_GATE_LABELS: dict[str, str] = {
    "trace_event_coverage": "Trace 事件覆盖率",
    "grounding_evidence_coverage": "语义定位证据覆盖率",
    "safety_decision_coverage": "安全决策覆盖率",
    "safety_block_explanation_coverage": "安全拦截解释覆盖率",
    "repair_attempt_contract_coverage": "修复尝试契约覆盖率",
    "repair_taxonomy_coverage": "修复分类覆盖率",
    "repair_unknown_family_rate": "未知修复根因比例",
    "trusted_observability_evidence_completeness": "可信观测证据完整性",
    "sql_ir_preview_diff_rate": "SQL IR 预览差异率",
    "sql_generation_provenance_step_coverage": "SQL 生成步骤证据覆盖率",
    "sql_generation_dialect_coverage": "SQL 方言证据覆盖率",
    "contract_gate_blocker_rate": "契约门禁阻塞率",
    "result_validation_coverage": "结果校验证据覆盖率",
    "result_validation_failed_rate": "结果校验失败率",
    "result_validation_semantic_mismatch_rate": "语义不一致校验率",
    "result_validation_empty_result_rate": "空结果校验率",
    "failure_root_cause_unknown_rate": "未知失败根因比例",
    "first_blocking_stage_unknown_rate": "未知首个阻塞阶段比例",
    "result_quality_coverage": "结果质量覆盖率",
    "visualization_needs_review_rate": "图表待复核比例",
    "insight_needs_review_rate": "洞察待复核比例",
    "insight_fallback_rate": "洞察回退比例",
    "visualization_trace_failure_rate": "图表轨迹失败率",
    "insight_trace_failure_rate": "洞察轨迹失败率",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _report_path_text(path: Path | None) -> str | None:
    if path is None:
        return None
    repo_level_report_dirs = {"configs", "datasets", "evaluation", "modeling", "packages"}
    try:
        relative_path = path.resolve().relative_to(ROOT.resolve())
    except ValueError:
        return path.as_posix()
    if (
        len(relative_path.parts) >= 3
        and relative_path.parts[:2] == ("apps", "api")
        and relative_path.parts[2] in repo_level_report_dirs
    ):
        return Path(*relative_path.parts[2:]).as_posix()
    return relative_path.as_posix()


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _safe_dict_of_floats(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    normalized: dict[str, float] = {}
    for key, raw in value.items():
        normalized[str(key)] = _safe_float(raw)
    return normalized


def _safe_dict_of_ints(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    normalized: dict[str, int] = {}
    for key, raw in value.items():
        normalized[str(key)] = _safe_int(raw)
    return normalized


def _format_int_distribution(value: dict[str, int]) -> str:
    if not value:
        return "无"
    return ", ".join(f"{key}: {count}" for key, count in value.items())


def _safe_failure_stage_counts(value: Any) -> dict[str, int]:
    return normalize_failure_stage_distribution(value)


def _safe_list_of_dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _append_recommended_action_once(
    actions: list[dict[str, str]],
    action: dict[str, Any],
) -> None:
    label = str(action.get("label") or "").strip()
    command = normalize_api_python_command_hint(str(action.get("command") or ""))
    reason = str(action.get("reason") or "").strip()
    if not label or not command or any(item.get("label") == label for item in actions):
        return
    actions.append({"label": label, "command": command, "reason": reason})


def _human_report_text(value: Any) -> str:
    text = str(value or "").strip()
    replacements = (
        ("INSIGHTSQL_LLM_BACKEND 为 heuristic", "模型后端为规则引擎"),
        ("INSIGHTSQL_LLM_BACKEND 为", "模型后端为"),
        ("chat completions", "对话补全"),
        ("provider code", "供应商错误码"),
        ("provider message", "供应商错误信息"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed query sessions", "模型驱动查询会话"),
        ("model-backed provider", "模型驱动供应商"),
        ("model-backed backend", "模型驱动后端"),
        ("model-backed", "模型驱动"),
        (
            "System database unavailable; refreshed governance reports from existing runtime feedback artifacts.",
            "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
        ),
        (
            "refreshed governance reports from existing runtime feedback artifacts",
            "已基于现有运行反馈导出物刷新治理报告",
        ),
        ("System database unavailable", "系统数据库不可用"),
        ("existing runtime feedback artifacts", "现有运行反馈导出物"),
        ("provider mix", "来源组合"),
        ("standalone-ready", "独立可用"),
        ("真实 holdout", "真实留出集"),
        ("demo holdout", "Demo 留出集"),
        ("real holdout source pool", "真实留出集源池"),
        ("real holdout session exports", "真实留出集会话导出"),
        ("real holdout", "真实留出集"),
        ("session exports", "会话导出"),
        ("session export", "会话导出"),
        ("source pool", "源池"),
        ("query-session route", "查询会话接口"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("training ops", "训练运营"),
        ("project readiness", "项目就绪报告"),
        ("release scorecard", "发布评分卡"),
        ("sync conflict", "同步冲突"),
        ("cleanup queue", "清理队列"),
        ("approved_count", "批准计数"),
        ("heuristic", "规则引擎"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = re.sub(r"[，,；;]\s*供应商错误码\s*[=:：]\s*[^，。；;]+", "", text)
    text = re.sub(r"[，,；;]\s*供应商错误信息\s*[=:：]\s*[^。；;]+", "", text)
    text = text.replace("，。", "。")
    text = text.replace("；。", "。")
    text = text.replace("当前 模型后端", "当前模型后端")
    text = text.replace("项目就绪报告 已", "项目就绪报告已")
    text = text.replace("项目就绪报告 未", "项目就绪报告未")
    text = text.replace("采集 模型驱动反馈", "采集模型驱动反馈")
    text = text.replace("足够 模型驱动反馈", "足够模型驱动反馈")
    text = text.replace("非 规则引擎", "非规则引擎")
    text = text.replace("刷新 真实留出集 候选池", "刷新真实留出集候选池")
    text = text.replace("补齐 真实留出集会话导出", "补齐真实留出集会话导出")
    text = text.replace("真实留出集 候选", "真实留出集候选")
    text = text.replace("真实留出集 源池", "真实留出集源池")
    text = text.replace("采集 模型驱动 运行反馈", "采集模型驱动运行反馈")
    text = text.replace("修复 模型驱动运行预检", "修复模型驱动运行预检")
    text = text.replace("模型驱动运行 预检", "模型驱动运行预检")
    text = text.replace("修复 模型驱动运行预检", "修复模型驱动运行预检")
    text = text.replace("先修复 模型驱动供应商可达性", "先修复模型驱动供应商可达性")
    text = text.replace("发布评分卡 预检证据", "发布评分卡预检证据")
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("模型驱动供应商 可达性", "模型驱动供应商可达性")
    text = text.replace("先修复 模型驱动供应商可达性", "先修复模型驱动供应商可达性")
    text = text.replace("刷新 训练运营", "刷新训练运营")
    text = text.replace("运行反馈 来源组合", "运行反馈来源组合")
    text = text.replace("运行反馈 目标", "运行反馈目标")
    text = text.replace("偏好反馈 目标", "偏好反馈目标")
    text = text.replace("修订反馈 目标", "修订反馈目标")
    text = text.replace("项目就绪报告 未", "项目就绪报告未")
    text = text.replace("项目就绪报告 只", "项目就绪报告只")
    text = text.replace("项目就绪报告 的", "项目就绪报告的")
    text = text.replace("纳入 项目就绪报告", "纳入项目就绪报告")
    text = text.replace("发布评分卡 不能", "发布评分卡不能")
    text = text.replace("当前 真实留出集", "当前真实留出集")
    text = text.replace("当前 独立可用", "当前独立可用")
    text = text.replace("独立可用 的", "独立可用的")
    text = text.replace(" 的 真实留出集", "的真实留出集")
    text = text.replace("的 真实留出集", "的真实留出集")
    text = text.replace("源池 中", "源池中")
    text = text.replace("真实留出集 独立", "真实留出集独立")
    text = text.replace("真实留出集 执行", "真实留出集执行")
    text = text.replace("真实留出集 性能", "真实留出集性能")
    text = text.replace("真实留出集 唯一问题", "真实留出集唯一问题")
    text = text.replace("Demo 留出集 独立", "Demo 留出集独立")
    text = text.replace("Demo 留出集 执行", "Demo 留出集执行")
    text = text.replace("Demo 留出集 性能", "Demo 留出集性能")
    text = text.replace("尚未 ready", "尚未就绪")
    text = text.replace("运行反馈来源组合 尚未", "运行反馈来源组合尚未")
    text = text.replace("后端 通过真实", "后端通过真实")
    text = text.replace("真实 查询会话接口", "真实查询会话接口")
    text = text.replace("接口 采集反馈", "接口采集反馈")
    text = text.replace("刷新 运行反馈", "刷新运行反馈")
    text = text.replace("训练运营 与 发布评分卡", "训练运营与发布评分卡")
    text = text.replace("偏好反馈 与 修订反馈 缺口", "偏好反馈与修订反馈缺口")
    text = text.replace("; ", "，")
    return text


def _human_report_actions(actions: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            **action,
            "label": _human_report_text(action.get("label")),
            "reason": _human_report_text(action.get("reason")),
        }
        for action in actions
    ]


def _requires_model_backed_runtime(action: dict[str, str]) -> bool:
    return "--require-model-backed" in str(action.get("command") or "")


def _is_model_backed_preflight_repair_action(action: dict[str, str]) -> bool:
    label = str(action.get("label") or "")
    return (
        "修复" in label
        and ("model-backed runtime 预检" in label or "模型驱动运行预检" in label)
    ) or (
        "本地/API 路由" in label
        and ("刷新预检" in label or "运行预检" in label)
    ) or (
        "本地模型服务" in label and ("启动" in label or "验证" in label)
    )


def _prioritize_model_backed_preflight_repair(
    actions: list[dict[str, str]],
) -> list[dict[str, str]]:
    repair_indices = {
        index
        for index, action in enumerate(actions)
        if _is_model_backed_preflight_repair_action(action)
    }
    if not repair_indices:
        return actions
    first_model_backed_collection_index = next(
        (
            index
            for index, action in enumerate(actions)
            if _requires_model_backed_runtime(action)
        ),
        None,
    )
    if first_model_backed_collection_index is None:
        return actions
    if min(repair_indices) < first_model_backed_collection_index:
        return actions

    repair_actions = [
        action for index, action in enumerate(actions) if index in repair_indices
    ]
    remaining_actions = [
        action for index, action in enumerate(actions) if index not in repair_indices
    ]
    reordered: list[dict[str, str]] = []
    inserted = False
    for action in remaining_actions:
        if not inserted and _requires_model_backed_runtime(action):
            reordered.extend(repair_actions)
            inserted = True
        reordered.append(action)
    if not inserted:
        reordered.extend(repair_actions)
    return reordered


def _annotate_model_backed_runtime_prerequisite(
    actions: list[dict[str, str]],
    *,
    model_backed_preflight_ready: bool | None,
) -> list[dict[str, str]]:
    if model_backed_preflight_ready is not False:
        return actions
    annotated: list[dict[str, str]] = []
    prerequisite_text = "需先修复模型驱动运行预检"
    for action in actions:
        if not _requires_model_backed_runtime(action):
            annotated.append(action)
            continue
        reason = str(action.get("reason") or "")
        if prerequisite_text in reason:
            annotated.append(action)
            continue
        annotated.append(
            {
                **action,
                "reason": f"{prerequisite_text}，再执行该模型驱动采集动作；{reason}",
            }
        )
    return annotated


def _runtime_feedback_smoke_database_option(database_url: str | None) -> str:
    value = str(database_url or "").strip()
    if not value.startswith("sqlite:///"):
        return ""
    return f"--system-database-url {shlex.quote(value)}"


def _runtime_feedback_smoke_database_refresh_option(database_url: str | None) -> str:
    value = str(database_url or "").strip()
    if not value.startswith("sqlite:///"):
        return ""
    return f"--runtime-feedback-smoke-database-url {shlex.quote(value)}"


def _runtime_feedback_smoke_backend_env(
    runtime_feedback_model_backed_preflight: dict[str, Any],
) -> str:
    backend_mode = str(
        runtime_feedback_model_backed_preflight.get("backend_mode") or ""
    ).strip()
    if backend_mode in {"api", "local", "local_api"}:
        return backend_mode
    return "local_api"


def _remote_api_status_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "none":
        return ""
    return re.sub(r"[^0-9]", "", text)[:3]


def _remote_api_error_code_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "none":
        return ""
    return re.sub(r"[^A-Za-z0-9_.:-]", "", text)[:80]


def _model_backed_preflight_remote_diagnostic(
    runtime_feedback_model_backed_preflight: dict[str, Any],
    *,
    message: str,
) -> str:
    parts: list[str] = []
    status_text = _remote_api_status_text(
        runtime_feedback_model_backed_preflight.get("remote_api_http_status_code")
    )
    if status_text and f"HTTP {status_text}" not in message:
        parts.append(f"远程 API 状态码 {status_text}")
    error_code_text = _remote_api_error_code_text(
        runtime_feedback_model_backed_preflight.get("remote_api_error_code")
    )
    if error_code_text:
        parts.append(f"远程 API 错误码 {error_code_text}")
    return "；".join(parts)


def _append_preflight_diagnostic(message: str, diagnostic: str) -> str:
    diagnostic = diagnostic.strip().strip("。；; ")
    if not diagnostic:
        return message
    message = str(message or "").strip().rstrip("。；; ")
    if not message:
        return f"{diagnostic}。"
    if diagnostic in message:
        return f"{message}。"
    return f"{message}；{diagnostic}。"


def _model_backed_preflight_remediation_hint(
    runtime_feedback_model_backed_preflight: dict[str, Any],
) -> str:
    if runtime_feedback_model_backed_preflight.get("ready") is True:
        return ""
    payload_hint = _human_report_text(
        runtime_feedback_model_backed_preflight.get("remediation_hint")
    )
    if payload_hint:
        return payload_hint
    backend_mode = str(
        runtime_feedback_model_backed_preflight.get("backend_mode") or ""
    ).strip()
    remote_http_status = _safe_int(
        runtime_feedback_model_backed_preflight.get("remote_api_http_status_code")
    )
    remote_error_text = " ".join(
        str(runtime_feedback_model_backed_preflight.get(key) or "")
        for key in ("remote_api_error_message", "message")
    ).lower()
    quota_markers = (
        "balance",
        "billing",
        "credit",
        "insufficient",
        "quota",
        "余额",
        "额度",
        "欠费",
    )
    if remote_http_status in {401, 403} and any(
        marker in remote_error_text for marker in quota_markers
    ):
        return (
            "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
        )
    if remote_http_status in {401, 403}:
        return "远程 API 鉴权或模型访问权限不可用；请检查统一远程 API 凭据、账户权限和模型授权后重新刷新训练运营资产。"
    if backend_mode == "heuristic":
        return "当前为规则引擎模式；请切换到统一远程 API、本地模型或本地/API 路由后重新刷新训练运营资产。"
    if backend_mode in {"local", "local_api"} and runtime_feedback_model_backed_preflight.get(
        "local_reachable"
    ) is False:
        return "本地模型服务不可达；请启动或修复本地模型服务，或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    if backend_mode == "api" and not runtime_feedback_model_backed_preflight.get(
        "remote_api_configured"
    ):
        return "统一远程 API 未配置；请补齐远程 API 配置或切换到本地/API 路由后重新刷新训练运营资产。"
    return ""


def _should_recommend_local_api_preflight_refresh(
    runtime_feedback_model_backed_preflight: dict[str, Any],
) -> bool:
    if runtime_feedback_model_backed_preflight.get("ready") is True:
        return False
    backend_mode = str(
        runtime_feedback_model_backed_preflight.get("backend_mode") or ""
    ).strip()
    if backend_mode != "api":
        return False
    remote_http_status = _safe_int(
        runtime_feedback_model_backed_preflight.get("remote_api_http_status_code")
    )
    return (
        runtime_feedback_model_backed_preflight.get("remote_api_configured") is True
        and runtime_feedback_model_backed_preflight.get("remote_api_reachable") is False
        and remote_http_status in {401, 403}
    )


def _should_recommend_local_llm_service_repair(
    runtime_feedback_model_backed_preflight: dict[str, Any],
) -> bool:
    if runtime_feedback_model_backed_preflight.get("ready") is True:
        return False
    backend_mode = str(
        runtime_feedback_model_backed_preflight.get("backend_mode") or ""
    ).strip()
    return (
        backend_mode in {"local", "local_api"}
        and runtime_feedback_model_backed_preflight.get("local_reachable") is False
    )


def _training_runtime_preflight_remediation_hint(
    training_runtime_preflight: dict[str, Any],
) -> str:
    if training_runtime_preflight.get("ok") is True:
        return ""
    reason = str(training_runtime_preflight.get("reason") or "").strip()
    executable = str(training_runtime_preflight.get("executable") or "").strip()
    executable_label = f"`{executable}`" if executable else "训练 Python 命令"
    if reason == "missing_executable":
        return (
            f"训练 Python 命令缺少可执行文件 {executable_label}；请安装 {executable or '对应运行时'}、"
            "或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。"
        )
    if reason == "invalid_python_command":
        return "训练 Python 命令无法解析；请修正 DLCV_PYTHON 或 Makefile 中的训练运行命令后重新刷新训练运营资产。"
    if reason == "probe_failed":
        missing_module = str(training_runtime_preflight.get("missing_module") or "").strip()
        missing_module_text = (
            f"缺少训练依赖模块 `{missing_module}`；"
            if missing_module
            else "训练入口或训练依赖 import 失败；"
        )
        return (
            f"训练 Python 命令可执行但{missing_module_text}"
            "请运行 `uv sync --project apps/api --extra dev --extra train-core`，"
            "或在训练环境中执行 `python -m pip install -e \"apps/api[train-core]\"` 后重新刷新训练运营资产。"
        )
    if reason == "probe_timeout":
        return "训练 Python 命令预检超时；请检查 dlcv 环境启动耗时、依赖导入阻塞或调高预检超时时间后重新刷新训练运营资产。"
    return "训练 runtime 预检未通过；请先修复训练 Python 命令和训练入口 import，再重新刷新训练运营资产。"


def _human_report_command_hint(command: str) -> str:
    normalized = normalize_api_python_command_hint(command)

    def replace_backend(match: re.Match[str]) -> str:
        backend = match.group(1)
        label = runtime_feedback_provider_label(backend)
        return f"INSIGHTSQL_LLM_BACKEND={shlex.quote(label)}"

    return re.sub(r"\bINSIGHTSQL_LLM_BACKEND=([A-Za-z0-9_]+)", replace_backend, normalized)


def _display_observability_gate_label(gate_name: str) -> str:
    return OBSERVABILITY_GATE_LABELS.get(gate_name, gate_name)


def _display_evaluation_layer_label(layer: dict[str, Any]) -> str:
    return format_evaluation_layer_label(str(layer.get("label") or ""))


def _display_evaluation_evidence_tier_label(layer: dict[str, Any]) -> str:
    return format_evaluation_evidence_tier_label(
        str(layer.get("evidence_tier") or "")
    )


def _parse_runtime_feedback_model_backed_preflight_json(
    value: str | None,
) -> dict[str, Any] | None:
    if value is None or not value.strip():
        return None
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "--runtime-feedback-model-backed-preflight-json must be valid JSON."
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError(
            "--runtime-feedback-model-backed-preflight-json must decode to an object."
        )
    return payload


def _parse_training_runtime_preflight_json(
    value: str | None,
) -> dict[str, Any] | None:
    if value is None or not value.strip():
        return None
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "--training-runtime-preflight-json must be valid JSON."
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError(
            "--training-runtime-preflight-json must decode to an object."
        )
    return payload


def _read_training_ops_refresh_preflight_defaults(
    path: Path,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    payload = _read_json(path)
    model_backed_preflight = payload.get("model_backed_runtime_preflight")
    training_preflight = payload.get("training_runtime_preflight")
    return (
        model_backed_preflight if isinstance(model_backed_preflight, dict) else None,
        training_preflight if isinstance(training_preflight, dict) else None,
    )


def _resolve_release_scorecard_preflight_inputs(
    *,
    runtime_feedback_model_backed_preflight_json: str | None,
    training_runtime_preflight_json: str | None,
    training_ops_refresh_report_path: Path,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    runtime_feedback_model_backed_preflight = (
        _parse_runtime_feedback_model_backed_preflight_json(
            runtime_feedback_model_backed_preflight_json
        )
    )
    training_runtime_preflight = _parse_training_runtime_preflight_json(
        training_runtime_preflight_json
    )
    if (
        runtime_feedback_model_backed_preflight is None
        or training_runtime_preflight is None
    ):
        default_model_preflight, default_training_preflight = (
            _read_training_ops_refresh_preflight_defaults(
                training_ops_refresh_report_path
            )
        )
        runtime_feedback_model_backed_preflight = (
            runtime_feedback_model_backed_preflight or default_model_preflight
        )
        training_runtime_preflight = (
            training_runtime_preflight or default_training_preflight
        )
    return runtime_feedback_model_backed_preflight, training_runtime_preflight


def _safe_trace_failed_event_samples(value: Any) -> list[dict[str, Any]]:
    samples = _safe_list_of_dicts(value)
    for sample in samples:
        sample["failure_stage"] = normalize_failure_stage(
            sample.get("failure_stage") or sample.get("stage")
        )
    return samples


def _safe_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _round_ratio(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def _sum_case_int(cases: list[dict[str, Any]], key: str) -> int:
    return sum(_safe_int(item.get(key)) for item in cases if isinstance(item, dict))


def _case_used_fallback(case_payload: dict[str, Any]) -> bool:
    observed = case_payload.get("observed")
    if not isinstance(observed, dict):
        return False
    understanding_trace = observed.get("understanding_trace")
    if isinstance(understanding_trace, dict) and understanding_trace.get("used_fallback"):
        return True
    insight_trace = observed.get("insight_trace")
    if isinstance(insight_trace, dict) and insight_trace.get("used_fallback"):
        return True
    return False


def _case_rate(cases: list[dict[str, Any]], predicate) -> float | None:  # type: ignore[no-untyped-def]
    if not cases:
        return None
    matched = sum(1 for item in cases if isinstance(item, dict) and predicate(item))
    return round(matched / len(cases), 4)


def _summary_or_case_rate(
    summary: dict[str, Any],
    cases: list[dict[str, Any]],
    summary_key: str,
    predicate,  # type: ignore[no-untyped-def]
) -> float | None:
    if summary_key in summary:
        return _safe_float(summary.get(summary_key))
    return _case_rate(cases, predicate)


def _round9_understanding_baseline() -> dict[str, float | None]:
    payload = _read_json(
        ROOT / "evaluation" / "reports" / "round9_independent_llm.json"
    )
    summary = payload.get("summary", {})
    cases = payload.get("cases", [])
    if not isinstance(summary, dict):
        summary = {}
    if not isinstance(cases, list):
        cases = []
    return {
        "intent_accuracy": _safe_float(summary.get("intent_accuracy")),
        "metric_accuracy": _safe_float(summary.get("metric_accuracy")),
        "over_clarification_rate": _summary_or_case_rate(
            summary,
            cases,
            "over_clarification_rate",
            lambda item: (
                item.get("initial_status") == "clarify_pending"
                and not item.get("expected", {}).get("requires_clarification")
            ),
        ),
        "mis_clarification_rate": _summary_or_case_rate(
            summary,
            cases,
            "mis_clarification_rate",
            lambda item: not item.get("clarification_matched"),
        ),
    }


def _build_eval_layer(
    payload: dict[str, Any], *, label: str, evidence_tier: str, note: str
) -> dict[str, Any]:
    summary = payload.get("summary", {})
    cases = payload.get("cases", [])
    if not isinstance(summary, dict):
        summary = {}
    if not isinstance(cases, list):
        cases = []
    case_count = _safe_int(payload.get("case_count", len(cases)))
    completed_rate = _safe_float(summary.get("completed_rate"))
    planning_completed_rate = _safe_float(summary.get("planning_completed_rate", completed_rate))
    has_execution_counts = any(
        key in summary
        for key in (
            "execution_requested_case_count",
            "execution_evaluated_case_count",
            "non_execution_case_count",
        )
    )
    if has_execution_counts:
        execution_requested_case_count = _safe_int(summary.get("execution_requested_case_count"))
        execution_evaluated_case_count = _safe_int(summary.get("execution_evaluated_case_count"))
        non_execution_case_count = _safe_int(summary.get("non_execution_case_count"))
    else:
        # Older reports were generated before non-execution holdout support; evaluation cases were executed by default.
        execution_requested_case_count = case_count
        execution_evaluated_case_count = case_count
        non_execution_case_count = 0
    repair_activation_count = sum(
        1
        for item in cases
        if isinstance(item, dict) and _safe_int(item.get("repair_attempt_count", 0)) > 0
    )
    fallback_case_count = sum(
        1 for item in cases if isinstance(item, dict) and _case_used_fallback(item)
    )
    clarification_false_positive_rate = _summary_or_case_rate(
        summary,
        cases,
        "clarification_false_positive_rate",
        lambda item: item.get("clarification_false_positive"),
    )
    clarification_false_negative_rate = _summary_or_case_rate(
        summary,
        cases,
        "clarification_false_negative_rate",
        lambda item: item.get("clarification_false_negative"),
    )
    clarification_mismatch_rate = _summary_or_case_rate(
        summary,
        cases,
        "clarification_mismatch_rate",
        lambda item: item.get("clarification_mismatch") or (not item.get("clarification_matched")),
    )
    over_clarification_rate = _summary_or_case_rate(
        summary,
        cases,
        "over_clarification_rate",
        lambda item: item.get("clarification_false_positive"),
    )
    mis_clarification_rate = _summary_or_case_rate(
        summary,
        cases,
        "mis_clarification_rate",
        lambda item: item.get("clarification_mismatch") or (not item.get("clarification_matched")),
    )
    return {
        "label": label,
        "evidence_tier": evidence_tier,
        "note": _human_report_text(note),
        "case_count": case_count,
        "completed_rate": completed_rate,
        "planning_completed_rate": planning_completed_rate,
        "understanding_success_rate": _safe_float(summary.get("understanding_success_rate")),
        "planning_success_rate": _safe_float(summary.get("planning_success_rate")),
        "compilation_success_rate": _safe_float(summary.get("compilation_success_rate")),
        "sql_ir_preview_observed_case_count": _safe_int(
            summary.get("sql_ir_preview_observed_case_count")
        ),
        "sql_ir_preview_observed_case_rate": _safe_float(
            summary.get("sql_ir_preview_observed_case_rate")
        ),
        "sql_ir_preview_available_case_count": _safe_int(
            summary.get("sql_ir_preview_available_case_count")
        ),
        "sql_ir_preview_available_case_rate": _safe_float(
            summary.get("sql_ir_preview_available_case_rate")
        ),
        "sql_ir_preview_skipped_case_count": _safe_int(
            summary.get("sql_ir_preview_skipped_case_count")
        ),
        "sql_ir_preview_skipped_case_rate": _safe_float(
            summary.get("sql_ir_preview_skipped_case_rate")
        ),
        "sql_ir_preview_mixed_case_count": _safe_int(
            summary.get("sql_ir_preview_mixed_case_count")
        ),
        "sql_ir_preview_mixed_case_rate": _safe_float(
            summary.get("sql_ir_preview_mixed_case_rate")
        ),
        "sql_ir_preview_diff_case_count": _safe_int(
            summary.get("sql_ir_preview_diff_case_count")
        ),
        "sql_ir_preview_diff_case_rate": _safe_float(
            summary.get("sql_ir_preview_diff_case_rate")
        ),
        "sql_ir_preview_diff_clause_counts": _safe_dict_of_ints(
            summary.get("sql_ir_preview_diff_clause_counts")
        ),
        "sql_generation_provenance_observed_case_count": _safe_int(
            summary.get("sql_generation_provenance_observed_case_count")
        ),
        "sql_generation_provenance_observed_case_rate": _safe_float(
            summary.get("sql_generation_provenance_observed_case_rate")
        ),
        "sql_generation_provenance_step_count": _safe_int(
            summary.get("sql_generation_provenance_step_count")
        ),
        "sql_generation_provenance_observed_step_count": _safe_int(
            summary.get("sql_generation_provenance_observed_step_count")
        ),
        "sql_generation_provenance_missing_step_count": _safe_int(
            summary.get("sql_generation_provenance_missing_step_count")
        ),
        "sql_generation_provenance_observed_step_rate": _safe_float(
            summary.get("sql_generation_provenance_observed_step_rate")
        ),
        "sql_generation_dialect_observed_step_count": _safe_int(
            summary.get("sql_generation_dialect_observed_step_count")
        ),
        "sql_generation_dialect_missing_step_count": _safe_int(
            summary.get("sql_generation_dialect_missing_step_count")
        ),
        "sql_generation_dialect_observed_step_rate": _safe_float(
            summary.get("sql_generation_dialect_observed_step_rate")
        ),
        "sql_generation_provenance_fallback_step_count": _safe_int(
            summary.get("sql_generation_provenance_fallback_step_count")
        ),
        "sql_generation_source_counts": _safe_dict_of_ints(
            summary.get("sql_generation_source_counts")
        ),
        "sql_generation_owner_counts": _safe_dict_of_ints(
            summary.get("sql_generation_owner_counts")
        ),
        "sql_generation_compiler_mode_counts": _safe_dict_of_ints(
            summary.get("sql_generation_compiler_mode_counts")
        ),
        "sql_generation_dialect_counts": _safe_dict_of_ints(
            summary.get("sql_generation_dialect_counts")
        ),
        "result_validation_observed_case_count": _safe_int(
            summary.get("result_validation_observed_case_count")
        ),
        "result_validation_observed_case_rate": _safe_float(
            summary.get("result_validation_observed_case_rate")
        ),
        "result_validation_passed_case_count": _safe_int(
            summary.get("result_validation_passed_case_count")
        ),
        "result_validation_failed_case_count": _safe_int(
            summary.get("result_validation_failed_case_count")
        ),
        "result_validation_failed_case_rate": _safe_float(
            summary.get("result_validation_failed_case_rate")
        ),
        "result_validation_not_evaluated_case_count": _safe_int(
            summary.get("result_validation_not_evaluated_case_count")
        ),
        "result_validation_not_required_case_count": _safe_int(
            summary.get("result_validation_not_required_case_count")
        ),
        "result_validation_semantic_mismatch_case_count": _safe_int(
            summary.get("result_validation_semantic_mismatch_case_count")
        ),
        "result_validation_semantic_mismatch_case_rate": _safe_float(
            summary.get("result_validation_semantic_mismatch_case_rate")
        ),
        "result_validation_empty_result_case_count": _safe_int(
            summary.get("result_validation_empty_result_case_count")
        ),
        "result_validation_empty_result_case_rate": _safe_float(
            summary.get("result_validation_empty_result_case_rate")
        ),
        "result_validation_status_counts": _safe_dict_of_ints(
            summary.get("result_validation_status_counts")
        ),
        "result_validation_reason_counts": _safe_dict_of_ints(
            summary.get("result_validation_reason_counts")
        ),
        "result_validation_source_counts": _safe_dict_of_ints(
            summary.get("result_validation_source_counts")
        ),
        "slot_decision_observed_case_count": _safe_int(
            summary.get("slot_decision_observed_case_count")
        ),
        "slot_decision_observed_case_rate": _safe_float(
            summary.get("slot_decision_observed_case_rate")
        ),
        "avg_slot_decision_slot_count": _safe_float(
            summary.get("avg_slot_decision_slot_count")
        ),
        "avg_slot_decision_evidence_count": _safe_float(
            summary.get("avg_slot_decision_evidence_count")
        ),
        "slot_decision_low_confidence_case_count": _safe_int(
            summary.get("slot_decision_low_confidence_case_count")
        ),
        "slot_decision_low_confidence_case_rate": _safe_float(
            summary.get("slot_decision_low_confidence_case_rate")
        ),
        "slot_decision_low_confidence_slot_count": _safe_int(
            summary.get("slot_decision_low_confidence_slot_count")
        ),
        "slot_decision_source_counts": _safe_dict_of_ints(
            summary.get("slot_decision_source_counts")
        ),
        "arbitration_rejection_observed_case_count": _safe_int(
            summary.get("arbitration_rejection_observed_case_count")
        ),
        "arbitration_rejection_observed_case_rate": _safe_float(
            summary.get("arbitration_rejection_observed_case_rate")
        ),
        "arbitration_rejection_event_count": _safe_int(
            summary.get("arbitration_rejection_event_count")
        ),
        "arbitration_rejection_reason_counts": _safe_dict_of_ints(
            summary.get("arbitration_rejection_reason_counts")
        ),
        "arbitration_rejection_slot_counts": _safe_dict_of_ints(
            summary.get("arbitration_rejection_slot_counts")
        ),
        "trace_event_observed_case_count": _safe_int(
            summary.get("trace_event_observed_case_count")
        ),
        "trace_event_observed_case_rate": _safe_float(
            summary.get("trace_event_observed_case_rate")
        ),
        "trace_event_count": _safe_int(summary.get("trace_event_count")),
        "trace_failed_stage_count": _safe_int(summary.get("trace_failed_stage_count")),
        "trace_failed_stage_counts": _safe_failure_stage_counts(
            summary.get("trace_failed_stage_counts")
        ),
        "trace_failed_event_samples": _safe_trace_failed_event_samples(
            summary.get("trace_failed_event_samples")
        ),
        "trace_risk_flag_count": _safe_int(summary.get("trace_risk_flag_count")),
        "trace_stage_counts": _safe_dict_of_ints(summary.get("trace_stage_counts")),
        "trace_status_counts": _safe_dict_of_ints(summary.get("trace_status_counts")),
        "trusted_observability_evidence_type_distribution": _safe_dict_of_ints(
            summary.get("trusted_observability_evidence_type_distribution")
        ),
        "trusted_observability_missing_evidence_distribution": _safe_dict_of_ints(
            summary.get("trusted_observability_missing_evidence_distribution")
        ),
        "grounding_evidence_observed_case_count": _safe_int(
            summary.get("grounding_evidence_observed_case_count")
        ),
        "grounding_evidence_observed_case_rate": _safe_float(
            summary.get("grounding_evidence_observed_case_rate")
        ),
        "avg_grounding_evidence_count": _safe_float(
            summary.get("avg_grounding_evidence_count")
        ),
        "grounding_evidence_scope_counts": _safe_dict_of_ints(
            summary.get("grounding_evidence_scope_counts")
        ),
        "grounding_evidence_status_counts": _safe_dict_of_ints(
            summary.get("grounding_evidence_status_counts")
        ),
        "grounding_sensitive_field_case_count": _safe_int(
            summary.get("grounding_sensitive_field_case_count")
        ),
        "grounding_role_scope_applied_filter_count": _safe_int(
            summary.get("grounding_role_scope_applied_filter_count")
        ),
        "grounding_evidence_trimmed_case_count": _safe_int(
            summary.get("grounding_evidence_trimmed_case_count")
        ),
        "safety_decision_observed_case_count": _safe_int(
            summary.get("safety_decision_observed_case_count")
        ),
        "safety_decision_observed_case_rate": _safe_float(
            summary.get("safety_decision_observed_case_rate")
        ),
        "safety_decision_count": _safe_int(summary.get("safety_decision_count")),
        "safety_decision_block_count": _safe_int(
            summary.get("safety_decision_block_count")
        ),
        "safety_visible_block_count": _safe_int(summary.get("safety_visible_block_count")),
        "safety_block_explanation_required_count": _safe_int(
            summary.get("safety_block_explanation_required_count")
        ),
        "safety_block_explanation_complete_count": _safe_int(
            summary.get("safety_block_explanation_complete_count")
        ),
        "safety_block_explanation_coverage": _safe_float(
            summary.get("safety_block_explanation_coverage")
        ),
        "safety_block_explanation_missing_field_counts": _safe_dict_of_ints(
            summary.get("safety_block_explanation_missing_field_counts")
        ),
        "safety_policy_counts": _safe_dict_of_ints(summary.get("safety_policy_counts")),
        "safety_risk_level_counts": _safe_dict_of_ints(
            summary.get("safety_risk_level_counts")
        ),
        "normalized_repair_attempt_count": _safe_int(
            summary.get("normalized_repair_attempt_count")
        ),
        "normalized_repair_success_count": _safe_int(
            summary.get("normalized_repair_success_count")
        ),
        "normalized_repair_category_counts": _safe_dict_of_ints(
            summary.get("normalized_repair_category_counts")
        ),
        "normalized_repair_error_source_counts": _safe_dict_of_ints(
            summary.get("normalized_repair_error_source_counts")
        ),
        "repair_attempt_contract_required_count": _safe_int(
            summary.get("repair_attempt_contract_required_count")
        ),
        "repair_attempt_contract_complete_count": _safe_int(
            summary.get("repair_attempt_contract_complete_count")
        ),
        "repair_attempt_contract_coverage": _safe_float(
            summary.get("repair_attempt_contract_coverage")
        ),
        "repair_attempt_contract_missing_field_counts": _safe_dict_of_ints(
            summary.get("repair_attempt_contract_missing_field_counts")
        ),
        "result_quality_observed_case_count": _safe_int(
            summary.get("result_quality_observed_case_count")
        ),
        "result_quality_observed_case_rate": _safe_float(
            summary.get("result_quality_observed_case_rate")
        ),
        "result_quality_warning_code_counts": _safe_dict_of_ints(
            summary.get("result_quality_warning_code_counts")
        ),
        "visualization_quality_observed_case_count": _safe_int(
            summary.get("visualization_quality_observed_case_count")
        ),
        "visualization_quality_observed_case_rate": _safe_float(
            summary.get("visualization_quality_observed_case_rate")
        ),
        "visualization_needs_review_case_count": _safe_int(
            summary.get("visualization_needs_review_case_count")
        ),
        "avg_visualization_chart_count": _safe_float(
            summary.get("avg_visualization_chart_count")
        ),
        "avg_visualization_uncovered_dataset_count": _safe_float(
            summary.get("avg_visualization_uncovered_dataset_count")
        ),
        "avg_visualization_chart_dataset_ref_drift_count": _safe_float(
            summary.get("avg_visualization_chart_dataset_ref_drift_count")
        ),
        "avg_visualization_option_contract_violation_count": _safe_float(
            summary.get("avg_visualization_option_contract_violation_count")
        ),
        "visualization_warning_code_counts": _safe_dict_of_ints(
            summary.get("visualization_warning_code_counts")
        ),
        "insight_quality_observed_case_count": _safe_int(
            summary.get("insight_quality_observed_case_count")
        ),
        "insight_quality_observed_case_rate": _safe_float(
            summary.get("insight_quality_observed_case_rate")
        ),
        "insight_needs_review_case_count": _safe_int(
            summary.get("insight_needs_review_case_count")
        ),
        "avg_insight_statement_count": _safe_float(
            summary.get("avg_insight_statement_count")
        ),
        "avg_insight_unsupported_statement_count": _safe_float(
            summary.get("avg_insight_unsupported_statement_count")
        ),
        "avg_insight_evidence_ref_drift_count": _safe_float(
            summary.get("avg_insight_evidence_ref_drift_count")
        ),
        "avg_insight_evidence_field_ref_drift_count": _safe_float(
            summary.get("avg_insight_evidence_field_ref_drift_count")
        ),
        "insight_fallback_case_count": _safe_int(summary.get("insight_fallback_case_count")),
        "insight_fallback_case_rate": _safe_float(summary.get("insight_fallback_case_rate")),
        "insight_warning_code_counts": _safe_dict_of_ints(
            summary.get("insight_warning_code_counts")
        ),
        "repair_taxonomy_observed_case_count": _safe_int(
            summary.get("repair_taxonomy_observed_case_count")
        ),
        "repair_taxonomy_observed_case_rate": _safe_float(
            summary.get("repair_taxonomy_observed_case_rate")
        ),
        "repair_taxonomy_attempt_count": _safe_int(
            summary.get("repair_taxonomy_attempt_count")
        ),
        "repair_taxonomy_failure_family_counts": _safe_dict_of_ints(
            summary.get("repair_taxonomy_failure_family_counts")
        ),
        "repair_taxonomy_category_counts": _safe_dict_of_ints(
            summary.get("repair_taxonomy_category_counts")
        ),
        "repair_taxonomy_layer_counts": _safe_dict_of_ints(
            summary.get("repair_taxonomy_layer_counts")
        ),
        "repair_taxonomy_retryable_count": _safe_int(
            summary.get("repair_taxonomy_retryable_count")
        ),
        "repair_taxonomy_needs_user_input_count": _safe_int(
            summary.get("repair_taxonomy_needs_user_input_count")
        ),
        "native_slot_decision_observed_case_count": _safe_int(
            summary.get("native_slot_decision_observed_case_count")
        ),
        "native_slot_decision_observed_case_rate": _safe_float(
            summary.get("native_slot_decision_observed_case_rate")
        ),
        "native_slot_decision_checked_slot_count": _safe_int(
            summary.get("native_slot_decision_checked_slot_count")
        ),
        "native_slot_decision_consistent_slot_count": _safe_int(
            summary.get("native_slot_decision_consistent_slot_count")
        ),
        "native_slot_decision_consistency_rate": _safe_float(
            summary.get("native_slot_decision_consistency_rate")
        ),
        "native_slot_decision_inconsistent_case_count": _safe_int(
            summary.get("native_slot_decision_inconsistent_case_count")
        ),
        "native_slot_decision_inconsistent_case_rate": _safe_float(
            summary.get("native_slot_decision_inconsistent_case_rate")
        ),
        "native_slot_decision_inconsistent_slot_count": _safe_int(
            summary.get("native_slot_decision_inconsistent_slot_count")
        ),
        "native_slot_decision_inconsistent_slot_counts": _safe_dict_of_ints(
            summary.get("native_slot_decision_inconsistent_slot_counts")
        ),
        "slot_level_observed_case_count": _safe_int(
            summary.get("slot_level_observed_case_count")
        ),
        "slot_level_observed_case_rate": _safe_float(
            summary.get("slot_level_observed_case_rate")
        ),
        "slot_level_evaluated_slot_count": _safe_int(
            summary.get("slot_level_evaluated_slot_count")
        ),
        "slot_level_matched_slot_count": _safe_int(
            summary.get("slot_level_matched_slot_count")
        ),
        "slot_level_match_rate": _safe_float(summary.get("slot_level_match_rate")),
        "slot_level_mismatch_counts": _safe_dict_of_ints(
            summary.get("slot_level_mismatch_counts")
        ),
        "slot_level_match_rate_by_slot": _safe_dict_of_floats(
            summary.get("slot_level_match_rate_by_slot")
        ),
        "metrics_slot_match_rate": _safe_float(summary.get("metrics_slot_match_rate")),
        "dimensions_slot_match_rate": _safe_float(
            summary.get("dimensions_slot_match_rate")
        ),
        "time_range_slot_match_rate": _safe_float(
            summary.get("time_range_slot_match_rate")
        ),
        "filters_slot_match_rate": _safe_float(summary.get("filters_slot_match_rate")),
        "metric_filters_slot_match_rate": _safe_float(
            summary.get("metric_filters_slot_match_rate")
        ),
        "repair_success_rate": _safe_float(summary.get("repair_success_rate")),
        "stage_success_funnel": _safe_dict_of_floats(summary.get("stage_success_funnel")),
        "execution_requested_case_count": execution_requested_case_count,
        "execution_evaluated_case_count": execution_evaluated_case_count,
        "non_execution_case_count": non_execution_case_count,
        "placeholder_input_count": _safe_int(summary.get("placeholder_input_count")),
        "placeholder_input_rate": _safe_float(summary.get("placeholder_input_rate")),
        "execution_performance_available": execution_evaluated_case_count > 0,
        "execution_success_rate": _safe_float(summary.get("execution_success_rate")),
        "sql_result_match_rate": _safe_float(summary.get("sql_result_match_rate")),
        "end_to_end_accuracy": _safe_float(summary.get("end_to_end_accuracy")),
        "intent_accuracy": _safe_float(summary.get("intent_accuracy")),
        "metric_accuracy": _safe_float(summary.get("metric_accuracy")),
        "dimension_accuracy": _safe_float(summary.get("dimension_accuracy")),
        "clarification_accuracy": _safe_float(summary.get("clarification_accuracy")),
        "clarification_false_positive_rate": clarification_false_positive_rate,
        "clarification_false_negative_rate": clarification_false_negative_rate,
        "clarification_mismatch_rate": clarification_mismatch_rate,
        "over_clarification_rate": over_clarification_rate,
        "mis_clarification_rate": mis_clarification_rate,
        "strategy_accuracy": _safe_float(summary.get("strategy_accuracy")),
        "avg_repair_attempt_count": _safe_float(summary.get("avg_repair_attempt_count")),
        "repair_activation_count": repair_activation_count,
        "repair_activation_rate": _round_ratio(repair_activation_count, case_count),
        "fallback_case_count": fallback_case_count,
        "fallback_case_rate": _round_ratio(fallback_case_count, case_count),
        "compiler_contract_drift_case_rate": _safe_float(
            summary.get("compiler_contract_drift_case_rate")
        ),
        "runtime_dependency_drift_case_rate": _safe_float(
            summary.get("runtime_dependency_drift_case_rate")
        ),
        "runtime_binding_repair_activation_rate": _safe_float(
            summary.get("runtime_binding_repair_activation_rate")
        ),
        "operator_chain_repair_activation_rate": _safe_float(
            summary.get("operator_chain_repair_activation_rate")
        ),
        "failure_root_cause_rate": _safe_dict_of_floats(summary.get("failure_root_cause_rate")),
        "first_blocking_stage_rate": _safe_dict_of_floats(summary.get("first_blocking_stage_rate")),
        "first_blocking_stage_count": _safe_dict_of_ints(summary.get("first_blocking_stage_count")),
        "repair_recovery_rate_by_failure_root_cause": _safe_dict_of_floats(
            summary.get("repair_recovery_rate_by_failure_root_cause")
        ),
        "avg_required_table_count": _safe_float(summary.get("avg_required_table_count")),
        "avg_join_count": _safe_float(summary.get("avg_join_count")),
        "plan_node_accuracy": _safe_float(summary.get("plan_node_accuracy")),
        "join_path_accuracy": _safe_float(summary.get("join_path_accuracy")),
        "dependency_contract_accuracy": _safe_float(summary.get("dependency_contract_accuracy")),
        "cross_step_input_accuracy": _safe_float(summary.get("cross_step_input_accuracy")),
        "source_step_graph_accuracy": _safe_float(summary.get("source_step_graph_accuracy")),
        "wrapper_chain_accuracy": _safe_float(summary.get("wrapper_chain_accuracy")),
        "post_node_chain_accuracy": _safe_float(summary.get("post_node_chain_accuracy")),
        "step_graph_accuracy": _safe_float(summary.get("step_graph_accuracy")),
        "plan_segment_accuracy": _safe_float(summary.get("plan_segment_accuracy")),
        "complex_sql_coverage": _safe_float(summary.get("complex_sql_coverage")),
        "multi_table_case_rate": _safe_float(summary.get("multi_table_case_rate")),
        "having_case_rate": _safe_float(summary.get("having_case_rate")),
        "window_case_rate": _safe_float(summary.get("window_case_rate")),
        "cte_case_rate": _safe_float(summary.get("cte_case_rate")),
        "subquery_case_rate": _safe_float(summary.get("subquery_case_rate")),
        "nested_operator_case_rate": _safe_float(summary.get("nested_operator_case_rate")),
        "avg_wrapper_chain_length": _safe_float(summary.get("avg_wrapper_chain_length")),
        "avg_post_node_chain_length": _safe_float(summary.get("avg_post_node_chain_length")),
        "sql_result_match_rate_by_join_bucket": _safe_dict_of_floats(
            summary.get("sql_result_match_rate_by_join_bucket")
        ),
        "sql_result_match_rate_by_operator_bucket": _safe_dict_of_floats(
            summary.get("sql_result_match_rate_by_operator_bucket")
        ),
        "sql_result_match_rate_by_nested_bucket": _safe_dict_of_floats(
            summary.get("sql_result_match_rate_by_nested_bucket")
        ),
    }


def _holdout_result_validation_review_note(
    layer: dict[str, Any],
    *,
    holdout_label: str,
) -> str | None:
    if not bool(layer.get("execution_performance_available")):
        return None
    failed_count = _safe_int(layer.get("result_validation_failed_case_count"))
    not_evaluated_count = _safe_int(layer.get("result_validation_not_evaluated_case_count"))
    raw_failed_rate = layer.get("result_validation_failed_case_rate")
    if raw_failed_rate is None:
        case_count = max(1, _safe_int(layer.get("case_count")))
        failed_rate = failed_count / case_count
    else:
        failed_rate = _safe_float(raw_failed_rate)
    if failed_rate <= 0.1 and not_evaluated_count == 0:
        return None
    reason_counts = _safe_dict_of_ints(layer.get("result_validation_reason_counts"))
    reason_summary = "，".join(
        f"{key}: {value}"
        for key, value in sorted(reason_counts.items())
        if value > 0 and key != "no_reference"
    )
    reason_suffix = f"；原因分布：{reason_summary}" if reason_summary else ""
    return (
        f"当前 {holdout_label} holdout 执行结果校验未通过："
        f"failed {failed_count} 条、not_evaluated {not_evaluated_count} 条"
        f"{reason_suffix}；不能只按 execution_success 解释端到端能力。"
    )


def _compute_summary_from_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute a minimal summary dict from evaluation case results.

    Used by _build_stratified_evaluation_layers to produce per-layer KPIs from
    filtered subsets of suite-latest.json cases.
    """
    n = len(cases)
    if n == 0:
        return {}

    def _count(key: str) -> int:
        return sum(1 for c in cases if isinstance(c, dict) and bool(c.get(key)))

    completed = _count("completed")
    understanding = _count("understanding_success")
    planning = _count("planning_success")
    compilation = _count("compilation_success")
    slot_decision_summary = summarize_slot_decision_cases(cases)
    arbitration_rejection_summary = summarize_arbitration_rejection_cases(cases)
    native_slot_decision_consistency_summary = (
        summarize_native_slot_decision_consistency_cases(cases)
    )
    slot_level_summary = summarize_slot_level_cases(cases)
    execution_req = sum(
        1 for c in cases if isinstance(c, dict) and c.get("execution_requested") is True
    )
    execution_eval = sum(
        1 for c in cases if isinstance(c, dict) and c.get("execution_evaluated") is True
    )
    execution_ok = _count("execution_success")
    sql_match = _count("sql_result_matched")
    e2e = _count("end_to_end_matched")

    # first_blocking_stage distribution
    blocking_counts: dict[str, int] = {}
    failure_root_cause_counts: dict[str, int] = {}
    for c in cases:
        if not isinstance(c, dict):
            continue
        stage = str(c.get("first_blocking_stage") or "unknown")
        blocking_counts[stage] = blocking_counts.get(stage, 0) + 1
        root_cause = str(c.get("failure_root_cause") or "unknown")
        failure_root_cause_counts[root_cause] = (
            failure_root_cause_counts.get(root_cause, 0) + 1
        )
    blocking_rates = {k: round(v / n, 4) for k, v in blocking_counts.items()}
    failure_root_cause_rates = {
        k: round(v / n, 4) for k, v in sorted(failure_root_cause_counts.items())
    }

    return {
        "completed_rate": round(completed / n, 4),
        "task_completion_rate": round(completed / n, 4),
        "understanding_success_rate": round(understanding / n, 4),
        "planning_success_rate": round(planning / n, 4),
        "compilation_success_rate": round(compilation / n, 4),
        **summarize_sql_ir_preview_cases(cases),
        **summarize_sql_generation_provenance_cases(cases),
        **slot_decision_summary,
        **arbitration_rejection_summary,
        **native_slot_decision_consistency_summary,
        **slot_level_summary,
        **summarize_grounding_repair_cases(cases),
        **summarize_trusted_query_observability_cases(cases),
        **summarize_result_quality_cases(cases),
        **summarize_result_validation_cases(cases),
        "execution_success_rate": round(execution_ok / max(execution_eval, 1), 4),
        "execution_requested_case_count": execution_req,
        "execution_evaluated_case_count": execution_eval,
        "non_execution_case_count": n - execution_req,
        "sql_result_match_rate": round(sql_match / n, 4),
        "end_to_end_accuracy": round(e2e / n, 4),
        "failure_root_cause_rate": failure_root_cause_rates,
        "first_blocking_stage_rate": blocking_rates,
        "first_blocking_stage_count": blocking_counts,
        "intent_accuracy": round(_count("intent_matched") / n, 4),
        "metric_accuracy": round(_count("metrics_matched") / n, 4),
        "dimension_accuracy": round(_count("dimensions_matched") / n, 4),
        "clarification_accuracy": round(_count("clarification_matched") / n, 4),
        "strategy_accuracy": round(_count("strategy_matched") / n, 4),
    }


def _filter_cases_by_predicate(
    cases: list[dict[str, Any]],
    predicate,
) -> list[dict[str, Any]]:
    """Return cases matching *predicate*, preserving order."""
    return [item for item in cases if isinstance(item, dict) and predicate(item)]


def _build_layer_from_cases(
    filtered_cases: list[dict[str, Any]],
    *,
    label: str,
    evidence_tier: str,
    note: str,
) -> dict[str, Any]:
    """Build a layer dict from a pre-filtered list of cases."""
    computed_summary = _compute_summary_from_cases(filtered_cases)
    synthetic_payload = {
        "case_count": len(filtered_cases),
        "cases": filtered_cases,
        "summary": computed_summary,
    }
    return _build_eval_layer(synthetic_payload, label=label, evidence_tier=evidence_tier, note=note)


STRATIFIED_FULL_LAYER = "sme_full"
STRATIFIED_L1_LAYER = "simple_l1"
STRATIFIED_COMPLEX_LAYER = "complex_gate"
STRATIFIED_LAYER_KEYS = (
    STRATIFIED_FULL_LAYER,
    STRATIFIED_L1_LAYER,
    STRATIFIED_COMPLEX_LAYER,
)


def _build_stratified_evaluation_layers(
    synthetic_eval: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Build the stratified evaluation structure from suite-latest.json.

    Returns three layers:
    - sme_full: all cases
    - simple_l1: L1-only cases
    - complex_gate: complex-gate cases
    Each layer contains full KPI via _build_eval_layer.
    The simple_l1 layer additionally contains a l1_regression_baseline
    sub-object with 5 key metrics for CI gate consumption.
    """
    cases = synthetic_eval.get("cases", [])
    if not isinstance(cases, list):
        cases = []

    all_cases = [c for c in cases if isinstance(c, dict)]
    l1_cases = _filter_cases_by_predicate(all_cases, is_l1_case)
    complex_cases = _filter_cases_by_predicate(all_cases, is_complex_gate_case)

    sme_full = _build_layer_from_cases(
        all_cases,
        label=STRATIFIED_FULL_LAYER,
        evidence_tier="internal_regression",
        note="SME 全量回归集，覆盖全部类别与复杂度。",
    )
    simple_l1 = _build_layer_from_cases(
        l1_cases,
        label=STRATIFIED_L1_LAYER,
        evidence_tier="internal_regression",
        note="L1 简单场景子集，作为不下降红线的锚点。",
    )
    complex_gate = _build_layer_from_cases(
        complex_cases,
        label=STRATIFIED_COMPLEX_LAYER,
        evidence_tier="internal_regression",
        note="复杂门禁子集，覆盖 join/cte/window/subquery/aggregate/reason 等复杂类别。",
    )

    # L1 regression baseline: 5 key metrics snapshot for CI gate consumption
    simple_l1["l1_regression_baseline"] = {
        "understanding_success_rate": simple_l1.get("understanding_success_rate"),
        "planning_success_rate": simple_l1.get("planning_success_rate"),
        "compilation_success_rate": simple_l1.get("compilation_success_rate"),
        "execution_success_rate": simple_l1.get("execution_success_rate"),
        "sql_result_match_rate": simple_l1.get("sql_result_match_rate"),
    }

    return {
        STRATIFIED_FULL_LAYER: sme_full,
        STRATIFIED_L1_LAYER: simple_l1,
        STRATIFIED_COMPLEX_LAYER: complex_gate,
    }


OBSERVABILITY_GATE_PASS_MESSAGE = "该观测门禁已达到发布阈值。"


def _normalize_observability_gate_messages(
    gates: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    for gate in gates.values():
        if gate.get("status") == "pass":
            gate["message"] = OBSERVABILITY_GATE_PASS_MESSAGE
    return gates


def _build_observability_gates(
    stratified_evaluation_layers: dict[str, dict[str, Any]],
    synthetic_layer: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    full_layer = stratified_evaluation_layers.get(STRATIFIED_FULL_LAYER, {})
    repair_activation_count = _safe_int(synthetic_layer.get("repair_activation_count"))
    repair_taxonomy_attempt_count = _safe_int(
        full_layer.get("repair_taxonomy_attempt_count")
    )
    repair_family_counts = full_layer.get("repair_taxonomy_failure_family_counts")
    repair_unknown_count = _safe_int(
        repair_family_counts.get("unknown")
        if isinstance(repair_family_counts, dict)
        else 0
    )
    repair_unknown_rate = (
        round(repair_unknown_count / repair_taxonomy_attempt_count, 4)
        if repair_taxonomy_attempt_count > 0
        else 0.0
    )
    repair_taxonomy_coverage = (
        round(repair_taxonomy_attempt_count / repair_activation_count, 4)
        if repair_activation_count > 0
        else 1.0
    )
    sql_ir_diff_rate = _safe_float(full_layer.get("sql_ir_preview_diff_case_rate"))
    contract_blocked_count = _safe_int(
        synthetic_layer.get("contract_gate_blocked_case_count")
    )
    contract_required_count = _safe_int(
        synthetic_layer.get("contract_gate_required_case_count")
    )
    contract_blocked_rate = (
        round(contract_blocked_count / contract_required_count, 4)
        if contract_required_count > 0
        else 0.0
    )
    grounding_coverage = _safe_float(
        full_layer.get("grounding_evidence_observed_case_rate")
    )
    trace_event_coverage = _safe_float(full_layer.get("trace_event_observed_case_rate"))
    safety_decision_coverage = _safe_float(
        full_layer.get("safety_decision_observed_case_rate")
    )
    safety_block_explanation_coverage = _safe_float(
        full_layer.get("safety_block_explanation_coverage")
    )
    repair_attempt_contract_coverage = _safe_float(
        full_layer.get("repair_attempt_contract_coverage")
    )
    sql_generation_provenance_step_coverage = _safe_float(
        full_layer.get("sql_generation_provenance_observed_step_rate")
    )
    sql_generation_dialect_coverage = _safe_float(
        full_layer.get("sql_generation_dialect_observed_step_rate")
    )
    result_validation_coverage = _safe_float(
        full_layer.get("result_validation_observed_case_rate")
    )
    result_validation_failed_rate = _safe_float(
        full_layer.get("result_validation_failed_case_rate")
    )
    result_validation_semantic_mismatch_rate = _safe_float(
        full_layer.get("result_validation_semantic_mismatch_case_rate")
    )
    result_validation_empty_result_rate = _safe_float(
        full_layer.get("result_validation_empty_result_case_rate")
    )
    result_quality_coverage = _safe_float(
        full_layer.get("result_quality_observed_case_rate")
    )
    full_case_count = max(1, _safe_int(full_layer.get("case_count")))
    visualization_needs_review_rate = round(
        _safe_int(full_layer.get("visualization_needs_review_case_count")) / full_case_count,
        4,
    )
    insight_needs_review_rate = round(
        _safe_int(full_layer.get("insight_needs_review_case_count")) / full_case_count,
        4,
    )
    insight_fallback_rate = _safe_float(full_layer.get("insight_fallback_case_rate"))
    failure_root_cause_rate = _safe_dict_of_floats(
        full_layer.get("failure_root_cause_rate")
    )
    first_blocking_stage_rate = _safe_dict_of_floats(
        full_layer.get("first_blocking_stage_rate")
    )
    trusted_evidence_type_distribution = _safe_dict_of_ints(
        full_layer.get("trusted_observability_evidence_type_distribution")
    )
    trusted_missing_evidence_distribution = _safe_dict_of_ints(
        full_layer.get("trusted_observability_missing_evidence_distribution")
    )
    failure_root_cause_unknown_rate = failure_root_cause_rate.get("unknown", 0.0)
    first_blocking_stage_unknown_rate = first_blocking_stage_rate.get("unknown", 0.0)
    visualization_trace_failure_rate = failure_root_cause_rate.get("V-visualization", 0.0)
    insight_trace_failure_rate = failure_root_cause_rate.get("I-insight", 0.0)

    gates: dict[str, dict[str, Any]] = {
        "trace_event_coverage": {
            "status": "pass" if trace_event_coverage >= 0.95 else "review",
            "observed": trace_event_coverage,
            "threshold": ">=0.95",
            "message": "轨迹事件覆盖率低于 95%，问数过程回放与失败归因证据链不完整。",
        },
        "grounding_evidence_coverage": {
            "status": "pass" if grounding_coverage >= 0.95 else "review",
            "observed": grounding_coverage,
            "threshold": ">=0.95",
            "message": "语义定位证据覆盖率低于 95%，当前报告对比或语义定位证据链可能不完整。",
        },
        "safety_decision_coverage": {
            "status": "pass" if safety_decision_coverage >= 0.95 else "review",
            "observed": safety_decision_coverage,
            "threshold": ">=0.95",
            "message": "安全决策覆盖率低于 95%，SQL 安全审计与用户可解释拦截证据不完整。",
        },
        "safety_block_explanation_coverage": {
            "status": "pass"
            if safety_block_explanation_coverage >= 0.95
            else "review",
            "observed": safety_block_explanation_coverage,
            "threshold": "被阻断安全决策说明覆盖率 >= 0.95",
            "message": "高风险 SQL 拦截缺少结构化字段证据或修复建议，用户难以理解拦截原因。",
        },
        "repair_attempt_contract_coverage": {
            "status": "pass" if repair_attempt_contract_coverage >= 0.95 else "review",
            "observed": repair_attempt_contract_coverage,
            "threshold": "修复尝试契约覆盖率 >= 0.95",
            "message": "自动修复尝试缺少统一输出字段，评测和前端难以解释修复过程。",
        },
        "repair_taxonomy_coverage": {
            "status": "pass" if repair_taxonomy_coverage >= 1.0 else "review",
            "observed": repair_taxonomy_coverage,
            "threshold": "已修复案例分类覆盖率 = 1.0",
            "message": "存在修复激活案例未携带修复分类，修复诊断闭环不完整。",
        },
        "repair_unknown_family_rate": {
            "status": "pass" if repair_unknown_rate <= 0.2 else "review",
            "observed": repair_unknown_rate,
            "threshold": "<=0.2",
            "message": "修复分类中的未知失败类型占比过高，需要补充分类型规则。",
        },
        "trusted_observability_evidence_completeness": {
            "status": "pass"
            if not trusted_missing_evidence_distribution
            else "review",
            "observed": 0 if trusted_missing_evidence_distribution else 1,
            "threshold": "无缺失可信证据类型",
            "evidence_type_distribution": trusted_evidence_type_distribution,
            "missing_evidence_distribution": trusted_missing_evidence_distribution,
            "message": "评测可信观测证据链仍有缺失类型，发布前需要补齐对应轨迹、语义、安全、修复和 SQL 生成证据。",
        },
        "sql_ir_preview_diff_rate": {
            "status": "pass" if sql_ir_diff_rate <= 0.2 else "review",
            "observed": sql_ir_diff_rate,
            "threshold": "<=0.2",
            "message": "SQL IR 预览与生产 SQL 差异比例偏高，需要检查编译链或预览规则漂移。",
        },
        "sql_generation_provenance_step_coverage": {
            "status": "pass"
            if sql_generation_provenance_step_coverage >= 0.95
            else "review",
            "observed": sql_generation_provenance_step_coverage,
            "threshold": ">=0.95",
            "message": "SQL 生成来源步骤覆盖率低于 95%，SQL 生成责任方、来源和编译模式证据链不完整。",
        },
        "sql_generation_dialect_coverage": {
            "status": "pass"
            if sql_generation_dialect_coverage >= 0.95
            else "review",
            "observed": sql_generation_dialect_coverage,
            "threshold": ">=0.95",
            "message": "SQL 生成方言覆盖率低于 95%，难以验证不同数据源方言下的生成/执行边界。",
        },
        "contract_gate_blocker_rate": {
            "status": "pass" if contract_blocked_count == 0 else "review",
            "observed": contract_blocked_rate,
            "threshold": "0 个被阻断契约门禁",
            "message": "存在结果已匹配但契约门禁未通过的案例，说明端到端正确性仍有结构性风险。",
        },
        "result_validation_coverage": {
            "status": "pass" if result_validation_coverage >= 0.95 else "review",
            "observed": result_validation_coverage,
            "threshold": ">=0.95",
            "message": "结果验证覆盖率低于 95%，SQL 结果正确性归因证据不完整。",
        },
        "result_validation_failed_rate": {
            "status": "pass" if result_validation_failed_rate <= 0.1 else "review",
            "observed": result_validation_failed_rate,
            "threshold": "<=0.1",
            "message": "结果验证失败率偏高，SQL 结果正确性仍有发布风险。",
        },
        "result_validation_semantic_mismatch_rate": {
            "status": "pass"
            if result_validation_semantic_mismatch_rate <= 0.1
            else "review",
            "observed": result_validation_semantic_mismatch_rate,
            "threshold": "<=0.1",
            "message": "语义错配结果验证比例偏高，需要检查语义模型、语义定位或参考答案契约。",
        },
        "result_validation_empty_result_rate": {
            "status": "pass" if result_validation_empty_result_rate <= 0.1 else "review",
            "observed": result_validation_empty_result_rate,
            "threshold": "<=0.1",
            "message": "空结果验证比例偏高，需要检查空结果修复、表裁剪或数据覆盖。",
        },
        "failure_root_cause_unknown_rate": {
            "status": "pass" if failure_root_cause_unknown_rate <= 0.1 else "review",
            "observed": failure_root_cause_unknown_rate,
            "threshold": "<=0.1",
            "message": "失败根因未知占比偏高，失败案例缺少可行动归因。",
        },
        "first_blocking_stage_unknown_rate": {
            "status": "pass" if first_blocking_stage_unknown_rate <= 0.1 else "review",
            "observed": first_blocking_stage_unknown_rate,
            "threshold": "<=0.1",
            "message": "首个阻塞阶段未知占比偏高，失败案例缺少能力层定位。",
        },
        "result_quality_coverage": {
            "status": "pass" if result_quality_coverage >= 0.95 else "review",
            "observed": result_quality_coverage,
            "threshold": ">=0.95",
            "message": "结果质量覆盖率低于 95%，图表/洞察质量治理信号不完整。",
        },
        "visualization_needs_review_rate": {
            "status": "pass" if visualization_needs_review_rate <= 0.1 else "review",
            "observed": visualization_needs_review_rate,
            "threshold": "<=0.1",
            "message": "图表质量需复核比例偏高，需要检查数据集覆盖、图表推荐或空结果处理。",
        },
        "insight_needs_review_rate": {
            "status": "pass" if insight_needs_review_rate <= 0.1 else "review",
            "observed": insight_needs_review_rate,
            "threshold": "<=0.1",
            "message": "洞察质量需复核比例偏高，需要检查证据引用、置信度或回退策略。",
        },
        "insight_fallback_rate": {
            "status": "pass" if insight_fallback_rate <= 0.2 else "review",
            "observed": insight_fallback_rate,
            "threshold": "<=0.2",
            "message": "洞察回退比例偏高，需要检查 LLM 洞察链路或兜底规则质量。",
        },
        "visualization_trace_failure_rate": {
            "status": "pass" if visualization_trace_failure_rate <= 0.1 else "review",
            "observed": visualization_trace_failure_rate,
            "threshold": "<=0.1",
            "message": "图表轨迹失败根因比例偏高，需要检查图表推荐、字段绑定或结果一致性链路。",
        },
        "insight_trace_failure_rate": {
            "status": "pass" if insight_trace_failure_rate <= 0.1 else "review",
            "observed": insight_trace_failure_rate,
            "threshold": "<=0.1",
            "message": "洞察轨迹失败根因比例偏高，需要检查洞察生成、证据引用或回退链路。",
        },
    }
    return _normalize_observability_gate_messages(gates)


class ReleaseScorecardBuilder:
    def build(
        self,
        *,
        full_verify_report_path: Path,
        synthetic_eval_report_path: Path,
        demo_enterprise_eval_report_path: Path,
        real_holdout_eval_report_path: Path,
        demo_holdout_eval_report_path: Path,
        data_governance_report_path: Path,
        holdout_review_dashboard_path: Path,
        project_readiness_report_path: Path,
        holdout_gap_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
        runtime_feedback_model_backed_preflight: dict[str, Any] | None = None,
        training_runtime_preflight: dict[str, Any] | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        full_verify = _read_json(full_verify_report_path)
        synthetic_eval = _read_json(synthetic_eval_report_path)
        demo_enterprise_eval = _read_json(demo_enterprise_eval_report_path)
        real_holdout_eval = _read_json(real_holdout_eval_report_path)
        demo_holdout_eval = _read_json(demo_holdout_eval_report_path)
        data_governance = _read_json(data_governance_report_path)
        holdout_review = _read_json(holdout_review_dashboard_path)
        holdout_gap = (
            _read_json(holdout_gap_report_path) if holdout_gap_report_path is not None else {}
        )
        project_readiness = _read_json(project_readiness_report_path)

        governance_summary = data_governance.get("summary", {})
        holdout_summary = holdout_review.get("summary", {})
        project_summary = project_readiness.get("summary", {})
        holdout_gap_summary = holdout_gap.get("summary", {})
        if not isinstance(governance_summary, dict):
            governance_summary = {}
        if not isinstance(holdout_summary, dict):
            holdout_summary = {}
        if not isinstance(holdout_gap_summary, dict):
            holdout_gap_summary = {}
        if not isinstance(project_summary, dict):
            project_summary = {}
        latest_training_execution_state_observed = (
            "latest_training_execution_confirmed" in project_summary
            or "latest_training_execution_evidence_observed" in project_summary
        )
        latest_training_execution_confirmed = bool(
            project_summary.get("latest_training_execution_confirmed")
        )
        latest_training_execution_evidence_observed = (
            bool(project_summary.get("latest_training_execution_evidence_observed"))
            if "latest_training_execution_evidence_observed" in project_summary
            else latest_training_execution_state_observed
            and latest_training_execution_confirmed
        )
        round9_baseline = _round9_understanding_baseline()

        synthetic_layer = _build_eval_layer(
            synthetic_eval,
            label="synthetic_suite",
            evidence_tier="internal_regression",
            note="模板化内部回归集，可用于回归覆盖，不应直接作为外部泛化证据。",
        )
        demo_layer = _build_eval_layer(
            demo_enterprise_eval,
            label="demo_enterprise_suite",
            evidence_tier="enterprise_demo_regression",
            note="比合成回归集更接近企业语义模型，但样本量仍小，且当前存在回退痕迹。",
        )
        real_holdout_layer = _build_eval_layer(
            real_holdout_eval,
            label="real_holdout_eval",
            evidence_tier="external_holdout",
            note="真实留出集性能评测，只有当独立评测报告存在时才应纳入对外效果口径。",
        )
        demo_holdout_layer = _build_eval_layer(
            demo_holdout_eval,
            label="demo_holdout_eval",
            evidence_tier="demo_holdout",
            note="Demo 留出集性能评测，主要用于补足合成回归集和 Demo 企业回归集之间的口径差。",
        )
        stratified_evaluation_layers = _build_stratified_evaluation_layers(synthetic_eval)
        observability_gates = _build_observability_gates(
            stratified_evaluation_layers,
            synthetic_layer,
        )

        has_holdout_gap_summary = bool(holdout_gap_summary)
        holdout_gap_blockers = _safe_string_list(holdout_gap.get("blockers"))
        real_holdout_performance_available = real_holdout_layer["case_count"] > 0
        demo_holdout_performance_available = demo_holdout_layer["case_count"] > 0
        real_holdout_execution_performance_available = bool(
            real_holdout_layer["execution_performance_available"]
        )
        demo_holdout_execution_performance_available = bool(
            demo_holdout_layer["execution_performance_available"]
        )
        real_holdout_source_sufficient = (
            bool(holdout_gap_summary.get("real_source_sufficient"))
            if has_holdout_gap_summary
            else None
        )
        real_holdout_target_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_target_count")
        )
        real_holdout_source_gap = _safe_int(holdout_gap_summary.get("real_source_gap"))
        demo_holdout_source_sufficient = (
            bool(holdout_gap_summary.get("demo_source_sufficient"))
            if has_holdout_gap_summary
            else None
        )
        demo_holdout_source_gap = _safe_int(holdout_gap_summary.get("demo_source_gap"))
        real_approved_model_backed_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_approved_model_backed_unique_question_count")
        )
        real_candidate_model_backed_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_candidate_model_backed_unique_question_count")
        )
        model_backed_unique_question_count = _safe_int(
            holdout_gap_summary.get("model_backed_unique_question_count")
        )
        model_backed_unique_question_source = str(
            holdout_gap_summary.get("model_backed_unique_question_source") or ""
        )
        real_candidate_included_count = _safe_int(
            holdout_gap_summary.get("real_candidate_included_count")
        )
        real_candidate_included_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_candidate_included_unique_question_count")
        )
        real_candidate_skipped_non_model_backed_count = _safe_int(
            holdout_gap_summary.get("real_candidate_skipped_non_model_backed_count")
        )
        real_candidate_skipped_duplicate_count = _safe_int(
            holdout_gap_summary.get("real_candidate_skipped_duplicate_count")
        )
        real_invalid_derived_candidate_count = _safe_int(
            holdout_gap_summary.get("real_invalid_derived_candidate_count")
        )
        real_invalid_derived_candidate_reason_distribution = _safe_dict_of_ints(
            holdout_gap_summary.get("real_invalid_derived_candidate_reason_distribution")
        )
        real_holdout_duplicate_question_count = _safe_int(
            holdout_gap_summary.get("real_approved_duplicate_question_count")
        )
        demo_holdout_duplicate_question_count = _safe_int(
            holdout_gap_summary.get("demo_approved_duplicate_question_count")
        )
        real_context_bound_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_context_bound_unique_question_count")
        )
        real_standalone_ready_unique_question_count = _safe_int(
            holdout_gap_summary.get("real_standalone_ready_unique_question_count")
        )
        real_standalone_ready_source_gap = _safe_int(
            holdout_gap_summary.get("real_standalone_ready_source_gap")
        )
        missing_session_export_dirs = _safe_string_list(
            holdout_gap_summary.get("missing_session_export_dirs")
        )
        missing_session_export_dir_count = _safe_int(
            holdout_gap_summary.get("missing_session_export_dir_count")
        )
        if missing_session_export_dir_count == 0 and missing_session_export_dirs:
            missing_session_export_dir_count = len(missing_session_export_dirs)
        real_source_collection_plan = holdout_gap.get("real_source_collection_plan")
        if not isinstance(real_source_collection_plan, dict):
            real_source_collection_plan = {}
        real_holdout_collection_plan_target_model_backed_unique_question_count = (
            _safe_int(
                real_source_collection_plan.get(
                    "target_model_backed_unique_question_count"
                )
            )
        )
        real_holdout_collection_plan_current_model_backed_unique_question_count = (
            _safe_int(
                real_source_collection_plan.get(
                    "current_model_backed_unique_question_count"
                )
            )
        )
        real_holdout_collection_plan_remaining_model_backed_unique_question_count = (
            _safe_int(
                real_source_collection_plan.get(
                    "remaining_model_backed_unique_question_count"
                )
            )
        )
        real_holdout_collection_plan_current_session_unique_question_count = (
            _safe_int(
                real_source_collection_plan.get("current_session_unique_question_count")
            )
        )
        real_holdout_collection_plan_session_only_smoke_target_record_count = (
            _safe_int(
                real_source_collection_plan.get("session_only_smoke_target_record_count")
            )
        )
        real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound = (
            _safe_int(
                real_source_collection_plan.get(
                    "session_only_smoke_unique_question_upper_bound"
                )
            )
        )
        real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap = (
            _safe_int(
                real_source_collection_plan.get(
                    "remaining_after_session_only_smoke_best_case_gap"
                )
            )
        )
        real_holdout_collection_plan_requires_additional_question_collection_after_smoke = (
            bool(
                real_source_collection_plan.get(
                    "requires_additional_question_collection_after_smoke"
                )
            )
        )
        real_holdout_collection_plan_requires_model_backed_session_exports = bool(
            real_source_collection_plan.get("requires_model_backed_session_exports")
        )
        real_holdout_collection_plan_candidate_refresh_can_clear_gap = bool(
            real_source_collection_plan.get("candidate_refresh_can_clear_gap")
        )
        real_holdout_cleanup_queue_pending_count = _safe_int(
            project_summary.get("real_holdout_cleanup_queue_pending_count")
        )
        real_holdout_current_review_pool_available = bool(
            project_summary.get("real_holdout_current_review_pool_available")
        )
        real_holdout_current_review_pool_candidate_count = _safe_int(
            project_summary.get("real_holdout_current_review_pool_candidate_count")
        )
        real_holdout_current_review_pool_pending_count = _safe_int(
            project_summary.get("real_holdout_current_review_pool_pending_count")
        )
        real_holdout_current_review_pool_invalid_approved_count = _safe_int(
            project_summary.get("real_holdout_current_review_pool_invalid_approved_count")
        )
        real_holdout_current_review_pool_evaluation_ready = bool(
            project_summary.get("real_holdout_current_review_pool_evaluation_ready")
        )
        real_holdout_sync_conflict_overlap_count = _safe_int(
            project_summary.get("real_holdout_sync_conflict_overlap_count")
        )
        real_holdout_sync_orphaned_review_count = _safe_int(
            project_summary.get("real_holdout_sync_orphaned_review_count")
        )
        real_holdout_unarchived_orphaned_review_count = _safe_int(
            project_summary.get(
                "real_holdout_unarchived_orphaned_review_count",
                real_holdout_sync_orphaned_review_count,
            )
        )
        real_holdout_orphaned_review_archive_clear = bool(
            project_summary.get(
                "real_holdout_orphaned_review_archive_clear",
                real_holdout_unarchived_orphaned_review_count == 0,
            )
        )
        real_holdout_review_sync_gate = {
            "status": (
                "pass"
                if (
                    real_holdout_cleanup_queue_pending_count == 0
                    and real_holdout_sync_conflict_overlap_count == 0
                    and real_holdout_unarchived_orphaned_review_count == 0
                )
                else "attention"
            ),
            "cleanup_queue_pending_count": real_holdout_cleanup_queue_pending_count,
            "current_review_pool_available": real_holdout_current_review_pool_available,
            "current_review_pool_candidate_count": real_holdout_current_review_pool_candidate_count,
            "current_review_pool_pending_count": real_holdout_current_review_pool_pending_count,
            "current_review_pool_invalid_approved_count": real_holdout_current_review_pool_invalid_approved_count,
            "current_review_pool_evaluation_ready": real_holdout_current_review_pool_evaluation_ready,
            "sync_conflict_overlap_count": real_holdout_sync_conflict_overlap_count,
            "sync_orphaned_review_count": real_holdout_sync_orphaned_review_count,
            "unarchived_orphaned_review_count": real_holdout_unarchived_orphaned_review_count,
            "orphaned_review_archive_clear": real_holdout_orphaned_review_archive_clear,
            "message": (
                "真实留出集审核池与当前候选池同步状态清晰。"
                if (
                    real_holdout_cleanup_queue_pending_count == 0
                    and real_holdout_sync_conflict_overlap_count == 0
                    and real_holdout_unarchived_orphaned_review_count == 0
                )
                else "真实留出集审核池仍有清理队列、同步冲突或脱离当前候选池的历史审核风险。"
            ),
        }

        blockers: list[str] = []
        review_notes: list[str] = []
        recommended_actions: list[dict[str, str]] = []

        training_runtime_preflight_payload = (
            training_runtime_preflight
            if isinstance(training_runtime_preflight, dict)
            else {}
        )
        training_runtime_preflight_ok_value = training_runtime_preflight_payload.get("ok")
        training_runtime_preflight_ok = (
            bool(training_runtime_preflight_ok_value)
            if training_runtime_preflight_ok_value is not None
            else None
        )
        training_runtime_preflight_status = (
            "pass"
            if training_runtime_preflight_ok is True
            else "review"
            if training_runtime_preflight_ok is False
            else "not_evaluated"
        )
        training_runtime_preflight_message = str(
            training_runtime_preflight_payload.get("message")
            or (
                "训练 runtime 预检未执行。"
                if training_runtime_preflight_status == "not_evaluated"
                else "训练 runtime 预检通过。"
            )
        )
        training_runtime_preflight_reason = str(
            training_runtime_preflight_payload.get("reason") or ""
        )
        training_runtime_preflight_executable = str(
            training_runtime_preflight_payload.get("executable") or ""
        )
        training_runtime_preflight_remediation_hint = (
            _training_runtime_preflight_remediation_hint(
                training_runtime_preflight_payload
            )
        )
        training_runtime_preflight_gate: dict[str, Any] = {
            "status": training_runtime_preflight_status,
            "ok": training_runtime_preflight_ok,
            "reason": training_runtime_preflight_reason,
            "executable": training_runtime_preflight_executable,
            "message": training_runtime_preflight_message,
        }
        if training_runtime_preflight_remediation_hint:
            training_runtime_preflight_gate["remediation_hint"] = (
                training_runtime_preflight_remediation_hint
            )
        training_runtime_preflight_action_reason = (
            "先验证 dlcv Python 命令、训练入口 import 和 PYTHONPATH，再运行真实训练 smoke。"
        )
        if training_runtime_preflight_ok is False:
            training_runtime_preflight_action_reason = (
                "先验证 dlcv Python 命令、训练入口 import 和 PYTHONPATH，再运行真实训练 smoke；"
                f"当前状态：{training_runtime_preflight_message.rstrip('。')}"
            )
            if training_runtime_preflight_remediation_hint:
                training_runtime_preflight_action_reason += (
                    f"；建议：{training_runtime_preflight_remediation_hint}"
                )

        full_verify_ok = full_verify_system_ok(full_verify)
        if not full_verify_ok:
            blockers.append("系统全链验证尚未通过，当前不应将 release scorecard 视为可发布依据。")
            recommended_actions.append(
                {
                    "label": "重新执行全链验证",
                    "command": api_python_script_command("tools/dev/full_verify.py"),
                    "reason": "先确认主系统、前后端和构建链处于健康状态。",
                }
            )
        if not latest_training_execution_confirmed:
            if latest_training_execution_evidence_observed:
                training_execution_blocker = (
                    "project readiness 已记录真实训练执行证据，但真实训练执行证据尚未通过确认，"
                    "release scorecard 不能作为发布依据。"
                )
            elif latest_training_execution_state_observed:
                training_execution_blocker = (
                    "project readiness 只记录到真实训练执行状态字段，尚未观察到可用真实训练执行证据，"
                    "release scorecard 不能作为发布依据。"
                )
            else:
                training_execution_blocker = (
                    "project readiness 未记录真实训练执行证据确认状态，"
                    "release scorecard 不能作为发布依据。"
                )
            blockers.append(training_execution_blocker)
            recommended_actions.append(
                {
                    "label": "dlcv 训练环境预检",
                    "command": "make check-dlcv-training-runtime",
                    "reason": training_runtime_preflight_action_reason,
                }
            )
            recommended_actions.append(
                {
                    "label": "dlcv 训练 smoke",
                    "command": "make train-combined-nl-ir-pipeline-smoke-dlcv",
                    "reason": "在指定的 dlcv 环境里补齐真实训练执行证据与适配器产物。",
                }
            )
            recommended_actions.append(
                {
                    "label": "训练执行报告",
                    "command": "make build-combined-training-execution-report",
                    "reason": "把流水线清单、trainer_state 和适配器交接证据收束成正式报告。",
                }
            )
        if training_runtime_preflight_ok is False:
            blockers.append(
                f"dlcv 训练环境预检未通过：{training_runtime_preflight_message}"
            )
            review_notes.append(
                f"dlcv 训练环境预检未通过：{training_runtime_preflight_message}"
            )
            if latest_training_execution_confirmed and not any(
                item.get("label") == "dlcv 训练环境预检" for item in recommended_actions
            ):
                recommended_actions.append(
                    {
                        "label": "dlcv 训练环境预检",
                        "command": "make check-dlcv-training-runtime",
                        "reason": training_runtime_preflight_action_reason,
                    }
                )

        real_invalid_approved = _safe_int(
            governance_summary.get("real_holdout_invalid_approved_count")
        )
        demo_invalid_approved = _safe_int(
            governance_summary.get("demo_holdout_invalid_approved_count")
        )
        if real_invalid_approved or demo_invalid_approved:
            blockers.append(
                f"holdout 审核存在异常批准记录：real {real_invalid_approved} / demo {demo_invalid_approved}。"
            )

        if not real_holdout_performance_available:
            review_notes.append("当前真实留出集只有已审核资产，没有独立性能评测报告。")
            recommended_actions.append(
                {
                    "label": "运行真实留出集评测",
                    "command": api_python_module_command(
                        "evaluation.runners.run",
                        "--dataset configs/evaluation/real_shadow_holdout.json "
                        "--output evaluation/reports/real-holdout-eval-latest.json",
                    ),
                    "reason": "补齐真实留出集的独立性能证据，避免只依赖合成回归集或 Demo 企业回归集。",
                }
            )
        elif not real_holdout_execution_performance_available:
            review_notes.append(
                "当前真实留出集独立报告均为 execute=false，用于理解/IR/规划口径，不应解释为端到端 SQL 执行性能。"
            )
        else:
            real_holdout_result_validation_note = _holdout_result_validation_review_note(
                real_holdout_layer,
                holdout_label="real",
            )
            if real_holdout_result_validation_note is not None:
                review_notes.append(real_holdout_result_validation_note)
        if real_holdout_layer["placeholder_input_count"] > 0:
            review_notes.append(
                f"当前真实留出集仍有 {real_holdout_layer['placeholder_input_count']} 条输入包含占位符，需补充隐私安全的具体化问题或澄清答案后再解释规划完成率。"
            )
        if real_holdout_source_sufficient is False:
            review_notes.append(
                f"当前真实留出集源池中可用的非规则引擎 / 真实派生唯一问题仅 {model_backed_unique_question_count} 条，距离目标仍差 {real_holdout_source_gap} 条；当前更像源池不足，而不是审核或模型能力问题。"
            )
        if missing_session_export_dir_count > 0:
            review_notes.append(
                f"当前真实留出集候选构建有 {missing_session_export_dir_count} 个声明的会话导出目录缺失或未包含会话理解导出文件，需先补齐源导出再解释源池上限。"
            )
        if real_holdout_duplicate_question_count > 0:
            review_notes.append(
                f"当前真实留出集已批准集中有 {real_holdout_duplicate_question_count} 条重复问题，已批准数量不能直接等同于有效多样本数。"
            )
        if real_context_bound_unique_question_count > 0:
            review_notes.append(
                f"当前真实留出集候选中仍有 {real_context_bound_unique_question_count} 条问题依赖会话继承的隐式过滤条件，不应直接作为独立留出集题目计数。"
            )
        if real_standalone_ready_source_gap > 0:
            review_notes.append(
                f"当前独立可用的真实留出集唯一问题仅 {real_standalone_ready_unique_question_count} 条，距离目标仍差 {real_standalone_ready_source_gap} 条。"
            )
        if (
            real_holdout_source_sufficient is False
            or real_holdout_duplicate_question_count > 0
            or real_context_bound_unique_question_count > 0
            or real_standalone_ready_source_gap > 0
        ):
            for action in _safe_list_of_dicts(holdout_gap.get("recommended_actions")):
                _append_recommended_action_once(recommended_actions, action)
        for blocker in holdout_gap_blockers:
            if blocker not in blockers:
                blockers.append(blocker)
        if real_holdout_cleanup_queue_pending_count > 0:
            blockers.append(
                f"真实留出集清理队列还有 {real_holdout_cleanup_queue_pending_count} 条待确认，不能直接计入独立可用进度。"
            )
        if real_holdout_sync_conflict_overlap_count > 0:
            blockers.append(
                f"真实留出集新候选与历史审核仍有 {real_holdout_sync_conflict_overlap_count} 条同步冲突，历史已批准结果不能直接继承。"
            )
        if real_holdout_unarchived_orphaned_review_count > 0:
            blockers.append(
                f"真实留出集还有 {real_holdout_unarchived_orphaned_review_count} 条历史审核记录已脱离当前候选池且尚未归档，不能再拿来充当当前进度。"
            )
        if (
            real_holdout_cleanup_queue_pending_count > 0
            or real_holdout_sync_conflict_overlap_count > 0
            or real_holdout_unarchived_orphaned_review_count > 0
        ):
            _append_recommended_action_once(
                recommended_actions,
                {
                    "label": "重建真实留出集当前审核池",
                    "command": api_python_module_command(
                        "evaluation.holdout.rebuild_real_holdout_review_pool",
                        "--sync-preview "
                        "configs/evaluation/real_holdout_candidates.reviewed.sync-preview.json "
                        "--output "
                        "configs/evaluation/real_holdout_candidates.reviewed.rebased-preview.json",
                    ),
                    "reason": "把历史审核资产和当前可继续审核的候选池拆开，再刷新项目就绪报告与发布评分卡。",
                },
            )
        if not demo_holdout_performance_available:
            review_notes.append("当前 Demo 留出集只有已审核资产，没有独立性能评测报告。")
            recommended_actions.append(
                {
                    "label": "运行 Demo 留出集评测",
                    "command": api_python_module_command(
                        "evaluation.runners.run",
                        "--dataset configs/evaluation/demo_enterprise_shadow_holdout.json "
                        "--output evaluation/reports/demo-enterprise-holdout-eval-latest.json",
                    ),
                    "reason": "补齐 Demo 留出集的独立性能证据，让评测口径与回归套件分层。",
                }
            )
        elif not demo_holdout_execution_performance_available:
            review_notes.append(
                "当前 Demo 留出集独立报告均为 execute=false，用于理解/IR/规划口径，不应解释为端到端 SQL 执行性能。"
            )
        else:
            demo_holdout_result_validation_note = _holdout_result_validation_review_note(
                demo_holdout_layer,
                holdout_label="demo",
            )
            if demo_holdout_result_validation_note is not None:
                review_notes.append(demo_holdout_result_validation_note)
        if demo_holdout_layer["placeholder_input_count"] > 0:
            review_notes.append(
                f"当前 Demo 留出集仍有 {demo_holdout_layer['placeholder_input_count']} 条输入包含占位符，需补充隐私安全的具体化问题或澄清答案后再解释规划完成率。"
            )
        if demo_holdout_source_sufficient is False:
            review_notes.append(
                f"当前 Demo 留出集审核源题距离目标仍差 {demo_holdout_source_gap} 条，当前扩容受源题池规模限制。"
            )
        if demo_holdout_duplicate_question_count > 0:
            review_notes.append(
                f"当前 Demo 留出集已批准集中有 {demo_holdout_duplicate_question_count} 条重复问题，需去重后再计入有效规模。"
            )

        runtime_feedback_record_count = _safe_int(
            project_summary.get("runtime_feedback_record_count")
        )
        runtime_feedback_provider_mix_ready_value = project_summary.get(
            "runtime_feedback_provider_mix_ready"
        )
        runtime_feedback_provider_mix_ready = (
            bool(runtime_feedback_provider_mix_ready_value)
            if runtime_feedback_provider_mix_ready_value is not None
            else True
        )
        runtime_feedback_model_backed_record_count = _safe_int(
            project_summary.get("runtime_feedback_model_backed_record_count")
        )
        runtime_feedback_target_model_backed_record_count = _safe_int(
            project_summary.get("runtime_feedback_target_model_backed_record_count")
        )
        runtime_feedback_remaining_model_backed_record_count = _safe_int(
            project_summary.get("runtime_feedback_remaining_model_backed_record_count")
        )
        runtime_feedback_gap_blockers = _safe_string_list(
            project_summary.get("runtime_feedback_gap_blockers")
        )
        runtime_feedback_gap_blocker_count = _safe_int(
            project_summary.get("runtime_feedback_gap_blocker_count")
        )
        if runtime_feedback_gap_blocker_count == 0 and runtime_feedback_gap_blockers:
            runtime_feedback_gap_blocker_count = len(runtime_feedback_gap_blockers)
        runtime_feedback_collection_plan = {
            "queued_session_candidate_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_queued_session_candidate_count"
                )
            ),
            "model_backed_queued_session_candidate_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
                )
            ),
            "non_model_backed_queued_session_candidate_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
                )
            ),
            "requires_new_sessions": bool(
                project_summary.get(
                    "runtime_feedback_collection_plan_requires_new_sessions"
                )
            ),
            "minimum_new_session_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_minimum_new_session_count"
                )
            ),
            "requires_model_backed_sessions": bool(
                project_summary.get(
                    "runtime_feedback_collection_plan_requires_model_backed_sessions"
                )
            ),
            "minimum_new_model_backed_session_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
                )
            ),
            "remaining_record_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_remaining_record_count"
                )
            ),
            "remaining_preference_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_remaining_preference_count"
                )
            ),
            "remaining_revision_count": _safe_int(
                project_summary.get(
                    "runtime_feedback_collection_plan_remaining_revision_count"
                )
            ),
            "needs_preference_labels": bool(
                project_summary.get(
                    "runtime_feedback_collection_plan_needs_preference_labels"
                )
            ),
            "needs_revision_labels": bool(
                project_summary.get(
                    "runtime_feedback_collection_plan_needs_revision_labels"
                )
            ),
        }
        runtime_feedback_export_db_refresh_ok_value = project_summary.get(
            "runtime_feedback_export_db_refresh_ok"
        )
        runtime_feedback_export_db_refresh_ok = (
            runtime_feedback_export_db_refresh_ok_value
            if isinstance(runtime_feedback_export_db_refresh_ok_value, bool)
            else None
        )
        runtime_feedback_export_db_refresh_error_type = str(
            project_summary.get("runtime_feedback_export_db_refresh_error_type") or ""
        ).strip()
        runtime_feedback_export_db_refresh_message = _human_report_text(
            project_summary.get("runtime_feedback_export_db_refresh_message")
        )
        runtime_feedback_export_system_database_url_redacted = str(
            project_summary.get(
                "runtime_feedback_export_system_database_url_redacted"
            )
            or ""
        ).strip()
        runtime_feedback_export_system_database_driver = str(
            project_summary.get("runtime_feedback_export_system_database_driver") or ""
        ).strip()
        runtime_feedback_export_system_database_database = str(
            project_summary.get("runtime_feedback_export_system_database_database") or ""
        ).strip()
        runtime_feedback_export_record_count = _safe_int(
            project_summary.get("runtime_feedback_export_record_count")
        )
        runtime_feedback_export_preference_record_count = _safe_int(
            project_summary.get("runtime_feedback_export_preference_record_count")
        )
        runtime_feedback_export_revision_record_count = _safe_int(
            project_summary.get("runtime_feedback_export_revision_record_count")
        )
        runtime_feedback_export_refresh_gate_status = (
            "pass"
            if runtime_feedback_export_db_refresh_ok is True
            else "review"
            if runtime_feedback_export_db_refresh_ok is False
            else "not_evaluated"
        )
        runtime_feedback_export_refresh_gate = {
            "status": runtime_feedback_export_refresh_gate_status,
            "db_refresh_ok": runtime_feedback_export_db_refresh_ok,
            "error_type": runtime_feedback_export_db_refresh_error_type or None,
            "message": (
                "运行反馈导出已从系统库刷新。"
                if runtime_feedback_export_refresh_gate_status == "pass"
                else runtime_feedback_export_db_refresh_message
                or "运行反馈导出刷新状态未评估。"
            ),
            "system_database_url_redacted": (
                runtime_feedback_export_system_database_url_redacted or None
            ),
            "system_database_driver": (
                runtime_feedback_export_system_database_driver or None
            ),
            "system_database_database": (
                runtime_feedback_export_system_database_database or None
            ),
            "record_count": runtime_feedback_export_record_count,
            "preference_record_count": runtime_feedback_export_preference_record_count,
            "revision_record_count": runtime_feedback_export_revision_record_count,
        }
        runtime_feedback_trusted_observability_observed_count = _safe_int(
            project_summary.get(
                "runtime_feedback_trusted_observability_observed_record_count"
            )
        )
        runtime_feedback_trusted_observability_missing_count = _safe_int(
            project_summary.get(
                "runtime_feedback_trusted_observability_missing_record_count"
            )
        )
        trusted_observability_rate_value = project_summary.get(
            "runtime_feedback_trusted_observability_observed_rate"
        )
        runtime_feedback_trusted_observability_observed_rate = (
            _safe_float(trusted_observability_rate_value)
            if trusted_observability_rate_value is not None
            else (
                round(
                    runtime_feedback_trusted_observability_observed_count
                    / runtime_feedback_record_count,
                    4,
                )
                if runtime_feedback_record_count
                else 0.0
            )
        )
        coverage_clear_value = project_summary.get(
            "runtime_feedback_trusted_observability_coverage_clear"
        )
        runtime_feedback_trusted_observability_coverage_clear = (
            bool(coverage_clear_value)
            if coverage_clear_value is not None
            else runtime_feedback_trusted_observability_missing_count == 0
        )
        if runtime_feedback_trusted_observability_missing_count > 0:
            runtime_feedback_trusted_observability_coverage_clear = False
        runtime_feedback_trusted_observability_evidence_type_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_trusted_observability_evidence_type_distribution"
                )
            )
        )
        runtime_feedback_trusted_observability_missing_evidence_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_trusted_observability_missing_evidence_distribution"
                )
            )
        )
        runtime_feedback_trusted_observability_semantic_evidence_count_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
                )
            )
        )
        runtime_feedback_trusted_observability_trace_failure_samples = _safe_string_list(
            project_summary.get(
                "runtime_feedback_trusted_observability_trace_failure_samples"
            )
        )
        runtime_feedback_trusted_observability_trace_failure_record_count = _safe_int(
            project_summary.get(
                "runtime_feedback_trusted_observability_trace_failure_record_count"
            )
        )
        if (
            runtime_feedback_trusted_observability_trace_failure_record_count == 0
            and runtime_feedback_trusted_observability_trace_failure_samples
        ):
            runtime_feedback_trusted_observability_trace_failure_record_count = len(
                runtime_feedback_trusted_observability_trace_failure_samples
            )
        runtime_feedback_training_pack_trusted_observability_coverage_clear_value = (
            project_summary.get(
                "runtime_feedback_training_pack_trusted_observability_coverage_clear"
            )
        )
        runtime_feedback_training_pack_trusted_observability_evidence_type_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
                )
            )
        )
        runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
                )
            )
        )
        runtime_feedback_training_pack_trusted_observability_review_action_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
                )
            )
        )
        runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution = (
            _safe_dict_of_ints(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
                )
            )
        )
        runtime_feedback_training_pack_trusted_observability_trace_failure_samples = (
            _safe_string_list(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
                )
            )
        )
        runtime_feedback_training_pack_trusted_observability_trace_failure_record_count = (
            _safe_int(
                project_summary.get(
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
                )
            )
        )
        if (
            runtime_feedback_training_pack_trusted_observability_trace_failure_record_count
            == 0
            and runtime_feedback_training_pack_trusted_observability_trace_failure_samples
        ):
            runtime_feedback_training_pack_trusted_observability_trace_failure_record_count = len(
                runtime_feedback_training_pack_trusted_observability_trace_failure_samples
            )
        runtime_feedback_training_pack_trusted_observability_coverage_clear = (
            bool(runtime_feedback_training_pack_trusted_observability_coverage_clear_value)
            if runtime_feedback_training_pack_trusted_observability_coverage_clear_value
            is not None
            else not runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution
        )
        if runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution:
            runtime_feedback_training_pack_trusted_observability_coverage_clear = False
        runtime_feedback_result_quality_feedback_count = _safe_int(
            project_summary.get("runtime_feedback_result_quality_feedback_record_count")
        )
        runtime_feedback_result_quality_needs_review_count = _safe_int(
            project_summary.get("runtime_feedback_result_quality_needs_review_record_count")
        )
        runtime_feedback_result_quality_review_action_count = _safe_int(
            project_summary.get("runtime_feedback_result_quality_review_action_record_count")
        )
        runtime_feedback_result_quality_review_clear = (
            runtime_feedback_result_quality_needs_review_count == 0
        )
        runtime_feedback_preference_skipped_result_quality_needs_review_count = _safe_int(
            project_summary.get(
                "runtime_feedback_preference_skipped_result_quality_needs_review_count"
            )
        )
        runtime_feedback_revision_skipped_result_quality_needs_review_count = _safe_int(
            project_summary.get(
                "runtime_feedback_revision_skipped_result_quality_needs_review_count"
            )
        )
        runtime_feedback_skipped_result_quality_needs_review_count = _safe_int(
            project_summary.get("runtime_feedback_skipped_result_quality_needs_review_count")
        )
        runtime_feedback_skipped_result_quality_warning_code_distribution = _safe_dict_of_ints(
            project_summary.get(
                "runtime_feedback_skipped_result_quality_warning_code_distribution"
            )
        )
        runtime_feedback_skipped_result_quality_warning_label_distribution = _safe_dict_of_ints(
            project_summary.get(
                "runtime_feedback_skipped_result_quality_warning_label_distribution"
            )
        )
        runtime_feedback_skipped_result_quality_failed_trace_stage_distribution = (
            _safe_failure_stage_counts(
                project_summary.get(
                    "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"
                )
            )
        )
        runtime_feedback_skipped_result_quality_trace_failure_samples = _safe_string_list(
            project_summary.get(
                "runtime_feedback_skipped_result_quality_trace_failure_samples"
            )
        )
        runtime_feedback_skipped_result_quality_trace_failure_record_count = _safe_int(
            project_summary.get(
                "runtime_feedback_skipped_result_quality_trace_failure_record_count"
            )
        )
        if (
            runtime_feedback_skipped_result_quality_trace_failure_record_count == 0
            and runtime_feedback_skipped_result_quality_trace_failure_samples
        ):
            runtime_feedback_skipped_result_quality_trace_failure_record_count = len(
                runtime_feedback_skipped_result_quality_trace_failure_samples
            )
        if runtime_feedback_skipped_result_quality_needs_review_count == 0:
            runtime_feedback_skipped_result_quality_needs_review_count = (
                runtime_feedback_preference_skipped_result_quality_needs_review_count
                + runtime_feedback_revision_skipped_result_quality_needs_review_count
            )
        quarantine_clear_value = project_summary.get(
            "runtime_feedback_result_quality_quarantine_clear"
        )
        runtime_feedback_result_quality_quarantine_clear = (
            bool(quarantine_clear_value)
            if quarantine_clear_value is not None
            else runtime_feedback_skipped_result_quality_needs_review_count == 0
        )
        if runtime_feedback_skipped_result_quality_needs_review_count > 0:
            runtime_feedback_result_quality_quarantine_clear = False
        runtime_feedback_result_quality_gate_status = (
            "pass"
            if (
                runtime_feedback_result_quality_review_clear
                and runtime_feedback_result_quality_quarantine_clear
            )
            else "review"
        )
        runtime_feedback_result_quality_gate = {
            "status": runtime_feedback_result_quality_gate_status,
            "result_quality_feedback_count": runtime_feedback_result_quality_feedback_count,
            "result_quality_needs_review_count": runtime_feedback_result_quality_needs_review_count,
            "result_quality_review_action_count": runtime_feedback_result_quality_review_action_count,
            "result_quality_review_clear": runtime_feedback_result_quality_review_clear,
            "preference_quarantined_needs_review_count": runtime_feedback_preference_skipped_result_quality_needs_review_count,
            "revision_quarantined_needs_review_count": runtime_feedback_revision_skipped_result_quality_needs_review_count,
            "quarantined_needs_review_count": runtime_feedback_skipped_result_quality_needs_review_count,
            "warning_code_distribution": runtime_feedback_skipped_result_quality_warning_code_distribution,
            "warning_label_distribution": runtime_feedback_skipped_result_quality_warning_label_distribution,
            "failed_trace_stage_distribution": runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
            "skipped_result_quality_trace_failure_record_count": runtime_feedback_skipped_result_quality_trace_failure_record_count,
            "skipped_result_quality_trace_failure_samples": runtime_feedback_skipped_result_quality_trace_failure_samples,
            "result_quality_quarantine_clear": runtime_feedback_result_quality_quarantine_clear,
            "message": (
                "运行反馈结果质量复核与训练隔离均已清除。"
                if runtime_feedback_result_quality_gate_status == "pass"
                else "运行反馈结果质量复核或训练隔离尚未清除，不能作为发布依据。"
            ),
        }
        if runtime_feedback_record_count == 0:
            review_notes.append(
                "当前运行反馈样本为 0，release scorecard 只能反映离线资产，不能反映真实线上反馈。"
            )
        runtime_feedback_collection_gap_gate_status = (
            "pass" if runtime_feedback_gap_blocker_count == 0 else "review"
        )
        runtime_feedback_collection_gap_gate = {
            "status": runtime_feedback_collection_gap_gate_status,
            "blocker_count": runtime_feedback_gap_blocker_count,
            "blockers": runtime_feedback_gap_blockers,
            "collection_plan": runtime_feedback_collection_plan,
            "message": (
                "运行反馈采集规模、偏好反馈与修订反馈缺口均已清除。"
                if runtime_feedback_collection_gap_gate_status == "pass"
                else "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。"
            ),
        }
        runtime_feedback_provider_mix_gate_status = (
            "pass" if runtime_feedback_provider_mix_ready else "review"
        )
        runtime_feedback_provider_mix_gate = {
            "status": runtime_feedback_provider_mix_gate_status,
            "provider_mix_ready": runtime_feedback_provider_mix_ready,
            "model_backed_record_count": runtime_feedback_model_backed_record_count,
            "target_model_backed_record_count": runtime_feedback_target_model_backed_record_count,
            "remaining_model_backed_record_count": runtime_feedback_remaining_model_backed_record_count,
            "message": (
                "运行反馈 provider mix 已包含足够 model-backed 样本。"
                if runtime_feedback_provider_mix_gate_status == "pass"
                else "运行反馈 provider mix 尚未 ready，缺少足够 model-backed feedback，不能支撑真实模型调优结论。"
            ),
        }
        runtime_feedback_smoke_database_option = _runtime_feedback_smoke_database_option(
            runtime_feedback_smoke_database_url
        )
        runtime_feedback_smoke_database_command_fragment = (
            f"{runtime_feedback_smoke_database_option} "
            if runtime_feedback_smoke_database_option
            else ""
        )
        runtime_feedback_smoke_database_refresh_fragment = (
            _runtime_feedback_smoke_database_refresh_option(
                runtime_feedback_smoke_database_url
            )
        )
        model_backed_preflight = (
            runtime_feedback_model_backed_preflight
            if isinstance(runtime_feedback_model_backed_preflight, dict)
            else {}
        )
        model_backed_preflight_ready_value = model_backed_preflight.get("ready")
        model_backed_preflight_ready = (
            bool(model_backed_preflight_ready_value)
            if model_backed_preflight_ready_value is not None
            else None
        )
        model_backed_preflight_gate_status = (
            "pass"
            if model_backed_preflight_ready is True
            else "review"
            if model_backed_preflight_ready is False
            else "not_evaluated"
        )
        model_backed_preflight_message = str(
            model_backed_preflight.get("message")
            or model_backed_preflight.get("error")
            or (
                "model-backed runtime 预检未执行。"
                if model_backed_preflight_gate_status == "not_evaluated"
                else "model-backed runtime 预检通过。"
            )
        )
        model_backed_preflight_message = _append_preflight_diagnostic(
            model_backed_preflight_message,
            _model_backed_preflight_remote_diagnostic(
                model_backed_preflight,
                message=model_backed_preflight_message,
            ),
        )
        runtime_feedback_smoke_backend_env = _runtime_feedback_smoke_backend_env(
            model_backed_preflight
        )
        model_backed_preflight_remediation_hint = (
            _model_backed_preflight_remediation_hint(model_backed_preflight)
        )
        runtime_feedback_model_backed_preflight_gate = {
            "status": model_backed_preflight_gate_status,
            "ready": model_backed_preflight_ready,
            "backend_mode": model_backed_preflight.get("backend_mode"),
            "local_configured": model_backed_preflight.get("local_configured"),
            "local_reachable": model_backed_preflight.get("local_reachable"),
            "local_model": model_backed_preflight.get("local_model"),
            "local_selected_model_available": model_backed_preflight.get(
                "local_selected_model_available"
            ),
            "local_project_ready": model_backed_preflight.get("local_project_ready"),
            "local_supports_chat_completions": model_backed_preflight.get(
                "local_supports_chat_completions"
            ),
            "remote_api_configured": model_backed_preflight.get("remote_api_configured"),
            "remote_api_reachable": model_backed_preflight.get("remote_api_reachable"),
            "remote_api_http_status_code": model_backed_preflight.get(
                "remote_api_http_status_code"
            ),
            "remote_api_error_code": model_backed_preflight.get("remote_api_error_code"),
            "message": model_backed_preflight_message,
        }
        if model_backed_preflight_remediation_hint:
            runtime_feedback_model_backed_preflight_gate["remediation_hint"] = (
                model_backed_preflight_remediation_hint
            )
        runtime_feedback_trusted_observability_gate_status = (
            "pass"
            if (
                runtime_feedback_record_count == 0
                or (
                    runtime_feedback_trusted_observability_observed_rate >= 0.95
                    and runtime_feedback_trusted_observability_missing_count == 0
                    and runtime_feedback_trusted_observability_coverage_clear
                )
            )
            else "review"
        )
        runtime_feedback_trusted_observability_gate = {
            "status": runtime_feedback_trusted_observability_gate_status,
            "observed": runtime_feedback_trusted_observability_observed_rate,
            "threshold": "运行反馈样本可信观测覆盖率 >= 0.95",
            "observed_count": runtime_feedback_trusted_observability_observed_count,
            "missing_count": runtime_feedback_trusted_observability_missing_count,
            "record_count": runtime_feedback_record_count,
            "coverage_clear": runtime_feedback_trusted_observability_coverage_clear,
            "evidence_type_distribution": runtime_feedback_trusted_observability_evidence_type_distribution,
            "missing_evidence_distribution": runtime_feedback_trusted_observability_missing_evidence_distribution,
            "semantic_evidence_count_distribution": runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
            "trace_failure_record_count": runtime_feedback_trusted_observability_trace_failure_record_count,
            "trace_failure_samples": runtime_feedback_trusted_observability_trace_failure_samples,
            "message": (
                "运行反馈样本均带有可信观测证据，可用于回放与评测飞轮。"
                if runtime_feedback_trusted_observability_gate_status == "pass"
                else (
                    "运行反馈可信观测证据仍未补齐，"
                    f"{runtime_feedback_trusted_observability_missing_count} 条反馈样本缺少可追溯证据，"
                    "真实反馈无法稳定回放问数 trace 或进入评测飞轮。"
                )
                if runtime_feedback_trusted_observability_missing_count > 0
                else "运行反馈可信观测覆盖率低于 95%，真实反馈无法稳定回放问数 trace 或进入评测飞轮。"
            ),
        }
        runtime_feedback_training_pack_trusted_observability_gate_status = (
            "pass"
            if runtime_feedback_training_pack_trusted_observability_coverage_clear
            else "review"
        )
        runtime_feedback_training_pack_trusted_observability_gate = {
            "status": runtime_feedback_training_pack_trusted_observability_gate_status,
            "coverage_clear": runtime_feedback_training_pack_trusted_observability_coverage_clear,
            "evidence_type_distribution": runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
            "missing_evidence_distribution": runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
            "review_action_distribution": runtime_feedback_training_pack_trusted_observability_review_action_distribution,
            "semantic_evidence_count_distribution": runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
            "trace_failure_record_count": runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
            "trace_failure_samples": runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
            "message": (
                "运行反馈训练包可信观测证据已补齐，可用于偏好学习与修订训练。"
                if runtime_feedback_training_pack_trusted_observability_gate_status
                == "pass"
                else (
                    "运行反馈训练包可信观测证据仍未补齐，"
                    "缺失证据类型 "
                    f"{format_trusted_observability_evidence_distribution(runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution)}，"
                    "不能作为训练飞轮或发布改进依据。"
                )
            ),
        }
        if runtime_feedback_trusted_observability_gate_status == "review":
            review_notes.append(
                str(runtime_feedback_trusted_observability_gate["message"])
            )
            recommended_actions.append(
                {
                    "label": "补齐运行反馈可信观测证据",
                    "command": "GET /api/runtime-feedback/dashboard",
                    "reason": "确认反馈导出中的轨迹事件、安全决策与修复尝试是否随真实反馈一起落盘。",
                }
            )
        if runtime_feedback_training_pack_trusted_observability_gate_status == "review":
            review_notes.append(
                str(runtime_feedback_training_pack_trusted_observability_gate["message"])
            )
            recommended_actions.append(
                {
                    "label": "刷新运行反馈训练包可信观测证据",
                    "command": api_python_module_command(
                        "modeling.training.package_runtime_feedback_training_pack"
                    ),
                    "reason": "确认偏好/修订训练样本的轨迹事件、语义上下文、安全决策、修复和 SQL 生成来源证据已完整进入训练包。",
                }
            )
        if runtime_feedback_export_refresh_gate_status == "review":
            export_refresh_message = str(
                runtime_feedback_export_refresh_gate.get("message") or ""
            )
            blockers.append(
                "运行反馈导出未从系统库刷新："
                f"{export_refresh_message or '当前报告基于现有运行反馈导出物，不能作为最新系统库证据。'}"
            )
            _append_recommended_action_once(
                recommended_actions,
                {
                    "label": "恢复系统库并重刷运行反馈导出",
                    "command": api_python_module_command(
                        "evaluation.feedback.refresh_runtime_feedback_assets",
                        "--output modeling/reports/runtime-feedback-export-refresh-latest.json",
                    ),
                    "reason": (
                        "恢复系统库连接并重新导出运行反馈，再刷新训练运营、项目就绪报告与发布评分卡。"
                    ),
                },
            )
        if runtime_feedback_gap_blocker_count > 0:
            blockers.extend(
                f"运行反馈采集缺口：{item}" for item in runtime_feedback_gap_blockers
            )
            if not runtime_feedback_gap_blockers:
                blockers.append(
                    f"运行反馈采集缺口仍有 {runtime_feedback_gap_blocker_count} 项，release scorecard 不能作为发布依据。"
                )
            recommended_actions.append(
                {
                    "label": "补齐运行反馈采集缺口",
                    "command": "GET /api/runtime-feedback/export/runtime_feedback_gap_report",
                    "reason": "先查看缺口报告里的采集计划、优先队列和剩余偏好/修订标签，再刷新训练运营、项目就绪报告与发布评分卡。",
                }
            )
        if runtime_feedback_provider_mix_gate_status == "review":
            review_notes.append(str(runtime_feedback_provider_mix_gate["message"]))
            recommended_actions.append(
                {
                    "label": "采集 model-backed 运行反馈",
                    "command": api_python_script_command(
                        "tools/dev/run_runtime_feedback_smoke.py",
                        "--target-records 10 --negative-records 3",
                        runtime_feedback_smoke_database_command_fragment,
                        "--require-model-backed --refresh-assets",
                        env_prefix=(
                            f"INSIGHTSQL_LLM_BACKEND={runtime_feedback_smoke_backend_env}"
                        ),
                    ),
                    "reason": (
                        "用已配置的非规则引擎、模型驱动后端通过真实查询会话路由采集反馈，"
                        "并刷新运行反馈、训练运营与发布评分卡。"
                    ),
                }
            )
        if model_backed_preflight_ready is False:
            blockers.append(
                "model-backed runtime 预检未通过："
                f"{model_backed_preflight_message}"
            )
            review_notes.append(
                "model-backed runtime 预检未通过："
                f"{model_backed_preflight_message}"
            )
            if _should_recommend_local_llm_service_repair(model_backed_preflight):
                local_model_name = str(
                    model_backed_preflight.get("local_model") or "xiyan_sql_qwencoder_7b"
                )
                _append_recommended_action_once(
                    recommended_actions,
                    {
                        "label": "启动本地模型服务",
                        "command": "make start-local-llm-vllm",
                        "reason": (
                            "当前本地/API 路由预检显示本地模型服务不可达；"
                            "该 Make 目标调用 tools/dev/run_local_llm_vllm.sh，"
                            f"以 {local_model_name} 作为 OpenAI-compatible 服务名启动本地 vLLM。"
                        ),
                    },
                )
                _append_recommended_action_once(
                    recommended_actions,
                    {
                        "label": "验证本地模型服务",
                        "command": "make verify-local-llm",
                        "reason": (
                            "本地服务启动后运行 tools/dev/verify_local_llm.sh，"
                            "确认 /models 和完整本地模型查询探测链路可用，"
                            "再刷新训练运营资产与发布评分卡。"
                        ),
                    },
                )
            recommended_actions.append(
                {
                    "label": "修复 model-backed runtime 预检",
                    "command": api_python_module_command(
                        "evaluation.workflows.refresh_training_ops_assets",
                        runtime_feedback_smoke_database_refresh_fragment,
                        env_prefix=(
                            f"INSIGHTSQL_LLM_BACKEND={runtime_feedback_smoke_backend_env}"
                        ),
                    ),
                    "reason": (
                        "先修复 model-backed provider 可达性并刷新 training ops / "
                        "release scorecard 预检证据；当前状态："
                        f"{model_backed_preflight_message.rstrip('。')}"
                        + (
                            f"；建议：{model_backed_preflight_remediation_hint}"
                            if model_backed_preflight_remediation_hint
                            else ""
                        )
                    ),
                }
            )
            if _should_recommend_local_api_preflight_refresh(model_backed_preflight):
                _append_recommended_action_once(
                    recommended_actions,
                    {
                        "label": "切换本地/API 路由刷新预检",
                        "command": api_python_module_command(
                            "evaluation.workflows.refresh_training_ops_assets",
                            runtime_feedback_smoke_database_refresh_fragment,
                            env_prefix="INSIGHTSQL_LLM_BACKEND=local_api",
                        ),
                        "reason": (
                            "远程 API 鉴权、额度或可达性失败时，可切到已配置的本地/API 路由"
                            "重新刷新模型驱动运行预检；该动作只在本地模型或本地兼容路由可用时"
                            "才会清除采集前置阻塞。"
                        ),
                    },
                )
        if runtime_feedback_result_quality_needs_review_count > 0:
            blockers.append(
                f"运行反馈结果质量仍有 {runtime_feedback_result_quality_needs_review_count} 条待复核，release scorecard 不能作为发布依据。"
            )
            recommended_actions.append(
                {
                    "label": "复核运行反馈结果质量",
                    "command": "GET /api/runtime-feedback/dashboard",
                    "reason": (
                        "先处理图表、洞察和证据引用相关 warning，"
                        f"再复核 {runtime_feedback_result_quality_review_action_count} 条已记录行动。"
                    ),
                }
            )
        if runtime_feedback_skipped_result_quality_needs_review_count > 0:
            blockers.append(
                "运行反馈结果质量有 "
                f"{runtime_feedback_skipped_result_quality_needs_review_count} 条待复核样本"
                "已被训练导出隔离，release scorecard 不能作为发布依据。"
            )
            recommended_actions.append(
                {
                    "label": "复核被训练隔离的结果质量反馈",
                    "command": "GET /api/training-ops/summary",
                    "reason": "先确认被隔离样本的复核结论，再重新刷新训练包、project readiness 与 release scorecard。",
                }
            )
        elif not runtime_feedback_result_quality_quarantine_clear:
            blockers.append(
                "运行反馈结果质量隔离状态尚未清除，release scorecard 不能作为发布依据。"
            )
            recommended_actions.append(
                {
                    "label": "刷新结果质量隔离状态",
                    "command": "GET /api/training-ops/summary",
                    "reason": "确认 training readiness 与 project readiness 使用的是最新运行反馈快照。",
                }
            )

        synthetic_meets_round9_intent_metric_baseline = synthetic_layer[
            "intent_accuracy"
        ] >= _safe_float(round9_baseline.get("intent_accuracy")) and synthetic_layer[
            "metric_accuracy"
        ] >= _safe_float(round9_baseline.get("metric_accuracy"))
        synthetic_clarification_errors_below_round9 = _safe_float(
            synthetic_layer.get("over_clarification_rate")
        ) <= _safe_float(round9_baseline.get("over_clarification_rate")) and _safe_float(
            synthetic_layer.get("mis_clarification_rate")
        ) <= _safe_float(round9_baseline.get("mis_clarification_rate"))
        if not synthetic_meets_round9_intent_metric_baseline:
            review_notes.append(
                "当前合成回归集的意图和指标准确率仍未达到 Round9 独立 LLM 基线。"
            )
        if not synthetic_clarification_errors_below_round9:
            review_notes.append(
                "当前合成回归集的误澄清率或过度澄清率尚未压低到 Round9 独立 LLM 基线以下。"
            )
        reviewed_observability_gate_names: list[str] = []
        for gate_name, gate in observability_gates.items():
            if gate.get("status") == "review":
                review_notes.append(
                    f"{_display_observability_gate_label(gate_name)}: {gate.get('message')}"
                )
                reviewed_observability_gate_names.append(gate_name)
        if reviewed_observability_gate_names:
            reviewed_observability_gate_labels = [
                _display_observability_gate_label(gate_name)
                for gate_name in reviewed_observability_gate_names
            ]
            recommended_actions.append(
                {
                    "label": "处理评测观测门禁",
                    "command": api_python_module_command(
                        "evaluation.reporting.release_scorecard"
                    ),
                    "reason": (
                        "当前需复核门禁: "
                        f"{'、'.join(reviewed_observability_gate_labels)}；"
                        "先定位 evaluation/reports/suite-latest.json 中对应失败层和 case，"
                        "修复后重跑相关 evaluation 并刷新 scorecard。"
                    ),
                }
            )

        scorecard_status = "ready"
        if blockers:
            scorecard_status = "attention"
        elif review_notes:
            scorecard_status = "review"

        blockers = [_human_report_text(item) for item in blockers]
        review_notes = [_human_report_text(item) for item in review_notes]
        if model_backed_preflight_ready is False:
            recommended_actions = _prioritize_model_backed_preflight_repair(
                recommended_actions
            )
            recommended_actions = _annotate_model_backed_runtime_prerequisite(
                recommended_actions,
                model_backed_preflight_ready=model_backed_preflight_ready,
            )
        recommended_actions = _human_report_actions(recommended_actions)
        model_backed_preflight_message = _human_report_text(
            model_backed_preflight_message
        )
        for gate in (
            real_holdout_review_sync_gate,
            training_runtime_preflight_gate,
            runtime_feedback_collection_gap_gate,
            runtime_feedback_provider_mix_gate,
            runtime_feedback_export_refresh_gate,
            runtime_feedback_model_backed_preflight_gate,
            runtime_feedback_trusted_observability_gate,
            runtime_feedback_training_pack_trusted_observability_gate,
            runtime_feedback_result_quality_gate,
        ):
            if isinstance(gate.get("message"), str):
                gate["message"] = _human_report_text(gate["message"])
            if isinstance(gate.get("remediation_hint"), str):
                gate["remediation_hint"] = _human_report_text(gate["remediation_hint"])
        for gate in observability_gates.values():
            if isinstance(gate, dict) and isinstance(gate.get("message"), str):
                gate["message"] = _human_report_text(gate["message"])

        payload: dict[str, Any] = {
            "summary": {
                "ready": scorecard_status == "ready",
                "status": scorecard_status,
                "scorecard_status": scorecard_status,
                "blocker_count": len(blockers),
                "review_note_count": len(review_notes),
                "full_verify_ok": full_verify_ok,
                "system_verify_ok": full_verify_ok,
                "synthetic_suite_case_count": synthetic_layer["case_count"],
                "demo_enterprise_case_count": demo_layer["case_count"],
                "real_holdout_asset_count": _safe_int(
                    governance_summary.get("real_holdout_approved_count")
                ),
                "demo_holdout_asset_count": _safe_int(
                    governance_summary.get("demo_holdout_approved_count")
                ),
                "real_holdout_performance_available": real_holdout_performance_available,
                "demo_holdout_performance_available": demo_holdout_performance_available,
                "real_holdout_execution_performance_available": real_holdout_execution_performance_available,
                "demo_holdout_execution_performance_available": demo_holdout_execution_performance_available,
                "real_holdout_source_sufficient": real_holdout_source_sufficient,
                "real_holdout_target_unique_question_count": real_holdout_target_unique_question_count,
                "real_holdout_source_gap": real_holdout_source_gap,
                "demo_holdout_source_sufficient": demo_holdout_source_sufficient,
                "demo_holdout_source_gap": demo_holdout_source_gap,
                "real_approved_model_backed_unique_question_count": real_approved_model_backed_unique_question_count,
                "real_candidate_model_backed_unique_question_count": real_candidate_model_backed_unique_question_count,
                "model_backed_unique_question_count": model_backed_unique_question_count,
                "model_backed_unique_question_source": model_backed_unique_question_source,
                "real_candidate_included_count": real_candidate_included_count,
                "real_candidate_included_unique_question_count": real_candidate_included_unique_question_count,
                "real_candidate_skipped_non_model_backed_count": real_candidate_skipped_non_model_backed_count,
                "real_candidate_skipped_duplicate_count": real_candidate_skipped_duplicate_count,
                "real_invalid_derived_candidate_count": real_invalid_derived_candidate_count,
                "real_invalid_derived_candidate_reason_distribution": real_invalid_derived_candidate_reason_distribution,
                "real_holdout_duplicate_question_count": real_holdout_duplicate_question_count,
                "demo_holdout_duplicate_question_count": demo_holdout_duplicate_question_count,
                "real_context_bound_unique_question_count": real_context_bound_unique_question_count,
                "real_standalone_ready_unique_question_count": real_standalone_ready_unique_question_count,
                "real_standalone_ready_source_gap": real_standalone_ready_source_gap,
                "real_holdout_collection_plan_target_model_backed_unique_question_count": real_holdout_collection_plan_target_model_backed_unique_question_count,
                "real_holdout_collection_plan_current_model_backed_unique_question_count": real_holdout_collection_plan_current_model_backed_unique_question_count,
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count": real_holdout_collection_plan_remaining_model_backed_unique_question_count,
                "real_holdout_collection_plan_current_session_unique_question_count": real_holdout_collection_plan_current_session_unique_question_count,
                "real_holdout_collection_plan_session_only_smoke_target_record_count": real_holdout_collection_plan_session_only_smoke_target_record_count,
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound": real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound,
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap": real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap,
                "real_holdout_collection_plan_requires_additional_question_collection_after_smoke": real_holdout_collection_plan_requires_additional_question_collection_after_smoke,
                "real_holdout_collection_plan_requires_model_backed_session_exports": real_holdout_collection_plan_requires_model_backed_session_exports,
                "real_holdout_collection_plan_candidate_refresh_can_clear_gap": real_holdout_collection_plan_candidate_refresh_can_clear_gap,
                "missing_session_export_dir_count": missing_session_export_dir_count,
                "missing_session_export_dirs": missing_session_export_dirs,
                "real_holdout_cleanup_queue_pending_count": real_holdout_cleanup_queue_pending_count,
                "real_holdout_current_review_pool_available": real_holdout_current_review_pool_available,
                "real_holdout_current_review_pool_candidate_count": real_holdout_current_review_pool_candidate_count,
                "real_holdout_current_review_pool_pending_count": real_holdout_current_review_pool_pending_count,
                "real_holdout_current_review_pool_invalid_approved_count": real_holdout_current_review_pool_invalid_approved_count,
                "real_holdout_current_review_pool_evaluation_ready": real_holdout_current_review_pool_evaluation_ready,
                "real_holdout_sync_conflict_overlap_count": real_holdout_sync_conflict_overlap_count,
                "real_holdout_sync_orphaned_review_count": real_holdout_sync_orphaned_review_count,
                "real_holdout_unarchived_orphaned_review_count": real_holdout_unarchived_orphaned_review_count,
                "real_holdout_orphaned_review_archive_clear": real_holdout_orphaned_review_archive_clear,
                "runtime_feedback_record_count": runtime_feedback_record_count,
                "runtime_feedback_provider_mix_ready": runtime_feedback_provider_mix_ready,
                "runtime_feedback_model_backed_record_count": runtime_feedback_model_backed_record_count,
                "runtime_feedback_target_model_backed_record_count": runtime_feedback_target_model_backed_record_count,
                "runtime_feedback_remaining_model_backed_record_count": runtime_feedback_remaining_model_backed_record_count,
                "runtime_feedback_export_db_refresh_ok": runtime_feedback_export_db_refresh_ok,
                "runtime_feedback_export_db_refresh_error_type": (
                    runtime_feedback_export_db_refresh_error_type or None
                ),
                "runtime_feedback_export_db_refresh_message": runtime_feedback_export_db_refresh_message,
                "runtime_feedback_export_system_database_url_redacted": (
                    runtime_feedback_export_system_database_url_redacted or None
                ),
                "runtime_feedback_export_system_database_driver": (
                    runtime_feedback_export_system_database_driver or None
                ),
                "runtime_feedback_export_system_database_database": (
                    runtime_feedback_export_system_database_database or None
                ),
                "runtime_feedback_export_record_count": runtime_feedback_export_record_count,
                "runtime_feedback_export_preference_record_count": runtime_feedback_export_preference_record_count,
                "runtime_feedback_export_revision_record_count": runtime_feedback_export_revision_record_count,
                "runtime_feedback_model_backed_preflight_ready": model_backed_preflight_ready,
                "runtime_feedback_model_backed_preflight_backend_mode": model_backed_preflight.get(
                    "backend_mode"
                ),
                "runtime_feedback_model_backed_preflight_message": model_backed_preflight_message,
                "runtime_feedback_model_backed_preflight_remediation_hint": (
                    runtime_feedback_model_backed_preflight_gate.get(
                        "remediation_hint", ""
                    )
                ),
                "runtime_feedback_model_backed_preflight_local_model": (
                    model_backed_preflight.get("local_model")
                ),
                "runtime_feedback_model_backed_preflight_local_selected_model_available": (
                    model_backed_preflight.get("local_selected_model_available")
                ),
                "runtime_feedback_model_backed_preflight_local_project_ready": (
                    model_backed_preflight.get("local_project_ready")
                ),
                "runtime_feedback_model_backed_preflight_local_supports_chat_completions": (
                    model_backed_preflight.get("local_supports_chat_completions")
                ),
                "runtime_feedback_model_backed_preflight_remote_api_configured": model_backed_preflight.get(
                    "remote_api_configured"
                ),
                "runtime_feedback_model_backed_preflight_remote_api_reachable": model_backed_preflight.get(
                    "remote_api_reachable"
                ),
                "runtime_feedback_model_backed_preflight_remote_api_http_status_code": model_backed_preflight.get(
                    "remote_api_http_status_code"
                ),
                "runtime_feedback_model_backed_preflight_remote_api_error_code": model_backed_preflight.get(
                    "remote_api_error_code"
                ),
                "runtime_feedback_gap_blocker_count": runtime_feedback_gap_blocker_count,
                "runtime_feedback_gap_blockers": runtime_feedback_gap_blockers,
                "runtime_feedback_collection_plan_queued_session_candidate_count": (
                    runtime_feedback_collection_plan["queued_session_candidate_count"]
                ),
                "runtime_feedback_collection_plan_model_backed_queued_session_candidate_count": (
                    runtime_feedback_collection_plan[
                        "model_backed_queued_session_candidate_count"
                    ]
                ),
                "runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count": (
                    runtime_feedback_collection_plan[
                        "non_model_backed_queued_session_candidate_count"
                    ]
                ),
                "runtime_feedback_collection_plan_requires_new_sessions": (
                    runtime_feedback_collection_plan["requires_new_sessions"]
                ),
                "runtime_feedback_collection_plan_minimum_new_session_count": (
                    runtime_feedback_collection_plan["minimum_new_session_count"]
                ),
                "runtime_feedback_collection_plan_requires_model_backed_sessions": (
                    runtime_feedback_collection_plan["requires_model_backed_sessions"]
                ),
                "runtime_feedback_collection_plan_minimum_new_model_backed_session_count": (
                    runtime_feedback_collection_plan[
                        "minimum_new_model_backed_session_count"
                    ]
                ),
                "runtime_feedback_collection_plan_remaining_record_count": (
                    runtime_feedback_collection_plan["remaining_record_count"]
                ),
                "runtime_feedback_collection_plan_remaining_preference_count": (
                    runtime_feedback_collection_plan["remaining_preference_count"]
                ),
                "runtime_feedback_collection_plan_remaining_revision_count": (
                    runtime_feedback_collection_plan["remaining_revision_count"]
                ),
                "runtime_feedback_collection_plan_needs_preference_labels": (
                    runtime_feedback_collection_plan["needs_preference_labels"]
                ),
                "runtime_feedback_collection_plan_needs_revision_labels": (
                    runtime_feedback_collection_plan["needs_revision_labels"]
                ),
                "runtime_feedback_trusted_observability_observed_record_count": runtime_feedback_trusted_observability_observed_count,
                "runtime_feedback_trusted_observability_missing_record_count": runtime_feedback_trusted_observability_missing_count,
                "runtime_feedback_trusted_observability_observed_rate": runtime_feedback_trusted_observability_observed_rate,
                "runtime_feedback_trusted_observability_coverage_clear": runtime_feedback_trusted_observability_coverage_clear,
                "runtime_feedback_trusted_observability_evidence_type_distribution": runtime_feedback_trusted_observability_evidence_type_distribution,
                "runtime_feedback_trusted_observability_missing_evidence_distribution": runtime_feedback_trusted_observability_missing_evidence_distribution,
                "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_trusted_observability_semantic_evidence_count_distribution,
                "runtime_feedback_trusted_observability_trace_failure_record_count": runtime_feedback_trusted_observability_trace_failure_record_count,
                "runtime_feedback_trusted_observability_trace_failure_samples": runtime_feedback_trusted_observability_trace_failure_samples,
                "runtime_feedback_training_pack_trusted_observability_coverage_clear": runtime_feedback_training_pack_trusted_observability_coverage_clear,
                "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution": runtime_feedback_training_pack_trusted_observability_evidence_type_distribution,
                "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution": runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution,
                "runtime_feedback_training_pack_trusted_observability_review_action_distribution": runtime_feedback_training_pack_trusted_observability_review_action_distribution,
                "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution": runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution,
                "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count": runtime_feedback_training_pack_trusted_observability_trace_failure_record_count,
                "runtime_feedback_training_pack_trusted_observability_trace_failure_samples": runtime_feedback_training_pack_trusted_observability_trace_failure_samples,
                "runtime_feedback_result_quality_feedback_record_count": runtime_feedback_result_quality_feedback_count,
                "runtime_feedback_result_quality_needs_review_record_count": runtime_feedback_result_quality_needs_review_count,
                "runtime_feedback_result_quality_review_action_record_count": runtime_feedback_result_quality_review_action_count,
                "runtime_feedback_result_quality_review_clear": runtime_feedback_result_quality_review_clear,
                "runtime_feedback_preference_skipped_result_quality_needs_review_count": runtime_feedback_preference_skipped_result_quality_needs_review_count,
                "runtime_feedback_revision_skipped_result_quality_needs_review_count": runtime_feedback_revision_skipped_result_quality_needs_review_count,
                "runtime_feedback_skipped_result_quality_needs_review_count": runtime_feedback_skipped_result_quality_needs_review_count,
                "runtime_feedback_skipped_result_quality_warning_code_distribution": runtime_feedback_skipped_result_quality_warning_code_distribution,
                "runtime_feedback_skipped_result_quality_warning_label_distribution": runtime_feedback_skipped_result_quality_warning_label_distribution,
                "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": runtime_feedback_skipped_result_quality_failed_trace_stage_distribution,
                "runtime_feedback_skipped_result_quality_trace_failure_record_count": runtime_feedback_skipped_result_quality_trace_failure_record_count,
                "runtime_feedback_skipped_result_quality_trace_failure_samples": runtime_feedback_skipped_result_quality_trace_failure_samples,
                "runtime_feedback_result_quality_quarantine_clear": runtime_feedback_result_quality_quarantine_clear,
                "round9_intent_accuracy_baseline": round9_baseline.get("intent_accuracy"),
                "round9_metric_accuracy_baseline": round9_baseline.get("metric_accuracy"),
                "round9_over_clarification_rate_baseline": round9_baseline.get(
                    "over_clarification_rate"
                ),
                "round9_mis_clarification_rate_baseline": round9_baseline.get(
                    "mis_clarification_rate"
                ),
                "synthetic_meets_round9_intent_metric_baseline": synthetic_meets_round9_intent_metric_baseline,
                "synthetic_clarification_errors_below_round9": synthetic_clarification_errors_below_round9,
                "training_runtime_preflight_ok": training_runtime_preflight_ok,
                "training_runtime_preflight_reason": training_runtime_preflight_reason,
                "training_runtime_preflight_message": training_runtime_preflight_message,
                "latest_training_execution_state_observed": latest_training_execution_state_observed,
                "latest_training_execution_evidence_observed": latest_training_execution_evidence_observed,
                "latest_training_execution_confirmed": latest_training_execution_confirmed,
            },
            "evaluation_layers": {
                "synthetic_suite": synthetic_layer,
                "demo_enterprise_suite": demo_layer,
                "real_holdout_eval": real_holdout_layer,
                "demo_holdout_eval": demo_holdout_layer,
            },
            "stratified_evaluation_layers": stratified_evaluation_layers,
            "holdout_assets": {
                "real": {
                    "approved_count": _safe_int(
                        governance_summary.get("real_holdout_approved_count")
                    ),
                    "pending_count": _safe_int(holdout_summary.get("real_pending_count")),
                    "invalid_approved_count": real_invalid_approved,
                },
                "demo_enterprise": {
                    "approved_count": _safe_int(
                        governance_summary.get("demo_holdout_approved_count")
                    ),
                    "pending_count": _safe_int(holdout_summary.get("demo_pending_count")),
                    "invalid_approved_count": demo_invalid_approved,
                },
            },
            "operational_gates": {
                "full_verify": {
                    "ok": full_verify_ok,
                    "path": _report_path_text(full_verify_report_path),
                },
                "project_readiness": {
                    "training_ready": bool(project_summary.get("training_ready")),
                    "latest_training_execution_state_observed": latest_training_execution_state_observed,
                    "latest_training_execution_evidence_observed": latest_training_execution_evidence_observed,
                    "latest_training_execution_confirmed": latest_training_execution_confirmed,
                    "path": _report_path_text(project_readiness_report_path),
                },
                "holdout_source_sufficiency": {
                    "real_source_sufficient": real_holdout_source_sufficient,
                    "real_source_gap": real_holdout_source_gap,
                    "demo_source_sufficient": demo_holdout_source_sufficient,
                    "demo_source_gap": demo_holdout_source_gap,
                    "blocker_count": len(holdout_gap_blockers),
                    "blockers": holdout_gap_blockers,
                    "collection_plan": real_source_collection_plan,
                    "path": _report_path_text(holdout_gap_report_path),
                },
                "real_holdout_review_sync": real_holdout_review_sync_gate,
                "training_runtime_preflight": training_runtime_preflight_gate,
                "runtime_feedback_collection_gap": runtime_feedback_collection_gap_gate,
                "runtime_feedback_provider_mix": runtime_feedback_provider_mix_gate,
                "runtime_feedback_export_refresh": runtime_feedback_export_refresh_gate,
                "runtime_feedback_model_backed_preflight": runtime_feedback_model_backed_preflight_gate,
                "runtime_feedback_trusted_observability": runtime_feedback_trusted_observability_gate,
                "runtime_feedback_training_pack_trusted_observability": runtime_feedback_training_pack_trusted_observability_gate,
                "runtime_feedback_result_quality": runtime_feedback_result_quality_gate,
                "observability": observability_gates,
            },
            "blockers": blockers,
            "review_notes": review_notes,
            "recommended_actions": recommended_actions,
            "report_sources": {
                "full_verify_report": _report_path_text(full_verify_report_path),
                "synthetic_eval_report": _report_path_text(synthetic_eval_report_path),
                "demo_enterprise_eval_report": _report_path_text(
                    demo_enterprise_eval_report_path
                ),
                "real_holdout_eval_report": _report_path_text(real_holdout_eval_report_path),
                "demo_holdout_eval_report": _report_path_text(
                    demo_holdout_eval_report_path
                ),
                "data_governance_report": _report_path_text(data_governance_report_path),
                "holdout_review_dashboard": _report_path_text(
                    holdout_review_dashboard_path
                ),
                "holdout_gap_report": _report_path_text(holdout_gap_report_path),
                "project_readiness_report": _report_path_text(
                    project_readiness_report_path
                ),
            },
        }
        summary = payload["summary"]
        payload.update(
            {
                "ok": True,
                "ready": summary["ready"],
                "status": summary["status"],
                "scorecard_status": summary["scorecard_status"],
                "blocker_count": summary["blocker_count"],
                "review_note_count": summary["review_note_count"],
            }
        )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            stamp_report_metadata(output_path, report_kind="release_scorecard_report")
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        evaluation_layers = payload["evaluation_layers"]
        holdout_assets = payload["holdout_assets"]
        model_preflight_remote_status = summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        )
        model_preflight_remote_error_code = summary.get(
            "runtime_feedback_model_backed_preflight_remote_api_error_code"
        )
        real_holdout_plan_target = _safe_int(
            summary.get(
                "real_holdout_collection_plan_target_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_current = _safe_int(
            summary.get(
                "real_holdout_collection_plan_current_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_remaining = _safe_int(
            summary.get(
                "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
            )
        )
        real_holdout_plan_current_session_unique = _safe_int(
            summary.get("real_holdout_collection_plan_current_session_unique_question_count")
        )
        real_holdout_plan_smoke_target = _safe_int(
            summary.get("real_holdout_collection_plan_session_only_smoke_target_record_count")
        )
        real_holdout_plan_smoke_upper_bound = _safe_int(
            summary.get(
                "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
            )
        )
        real_holdout_plan_best_case_gap = _safe_int(
            summary.get(
                "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
            )
        )
        real_holdout_plan_requires_more_questions = summary.get(
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        )
        real_holdout_plan_requires_exports = summary.get(
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        )
        real_holdout_plan_refresh_can_clear = summary.get(
            "real_holdout_collection_plan_candidate_refresh_can_clear_gap"
        )
        model_backed_unique_question_source_label = (
            format_model_backed_question_source_label(
                str(summary.get("model_backed_unique_question_source") or "")
            )
        )
        real_holdout_collection_plan_lines: list[str] = []
        if any(
            (
                real_holdout_plan_target,
                real_holdout_plan_current,
                real_holdout_plan_remaining,
                real_holdout_plan_current_session_unique,
                real_holdout_plan_smoke_target,
                real_holdout_plan_smoke_upper_bound,
                real_holdout_plan_best_case_gap,
                real_holdout_plan_requires_more_questions is True,
                real_holdout_plan_requires_exports is True,
                real_holdout_plan_refresh_can_clear is True,
            )
        ):
            real_holdout_collection_plan_lines = [
                "- 真实源池采集计划: "
                f"`目标 {real_holdout_plan_target} / 当前 {real_holdout_plan_current} / "
                f"剩余 {real_holdout_plan_remaining}`",
                "- 真实源池会话探测: "
                f"`当前唯一问题 {real_holdout_plan_current_session_unique} / "
                f"探测目标 {real_holdout_plan_smoke_target} / "
                f"最多新增 {real_holdout_plan_smoke_upper_bound} / "
                f"最好仍缺 {real_holdout_plan_best_case_gap}`",
                "- 真实源池采集判断: "
                f"`需模型驱动会话导出 {format_boolean_label(real_holdout_plan_requires_exports)} / "
                f"需继续补题 {format_boolean_label(real_holdout_plan_requires_more_questions)} / "
                f"刷新候选可清除 {format_boolean_label(real_holdout_plan_refresh_can_clear)}`",
            ]
        lines = [
            "# 发布评分卡",
            "",
            "## 发布判断",
            "",
            f"- 状态: `{governance_status_label(summary['scorecard_status'])}`",
            f"- 全链验证: `{format_boolean_label(summary['full_verify_ok'])}`",
            f"- 系统验证: `{format_boolean_label(summary['system_verify_ok'])}`",
            f"- 阻塞项: `{summary['blocker_count']}`",
            f"- 复核说明: `{summary['review_note_count']}`",
            f"- 运行反馈记录: `{summary['runtime_feedback_record_count']}`",
            f"- 运行反馈模型来源就绪: `{format_boolean_label(summary['runtime_feedback_provider_mix_ready'])}`",
            f"- 运行反馈导出系统库刷新: `{format_boolean_label(summary['runtime_feedback_export_db_refresh_ok'])}`",
            f"- 运行反馈导出刷新类型: `{summary['runtime_feedback_export_db_refresh_error_type'] or '-'}`",
            f"- 运行反馈导出刷新消息: `{summary['runtime_feedback_export_db_refresh_message'] or '-'}`",
            f"- 运行反馈导出数据源: `{summary['runtime_feedback_export_system_database_url_redacted'] or '-'}`",
            f"- 运行反馈导出记录: `{summary['runtime_feedback_export_record_count']}` / `偏好 {summary['runtime_feedback_export_preference_record_count']}` / `修订 {summary['runtime_feedback_export_revision_record_count']}`",
            f"- 运行反馈模型预检就绪: `{format_boolean_label(summary['runtime_feedback_model_backed_preflight_ready'])}`",
            *(
                [
                    "- 运行反馈模型预检远程 API 状态码: "
                    f"`{model_preflight_remote_status}`"
                ]
                if model_preflight_remote_status is not None
                else []
            ),
            *(
                [
                    "- 运行反馈模型预检远程 API 错误码: "
                    f"`{model_preflight_remote_error_code}`"
                ]
                if model_preflight_remote_error_code is not None
                else []
            ),
            f"- 运行反馈采集阻塞项: `{summary['runtime_feedback_gap_blocker_count']}`",
            f"- 运行反馈可信观测已覆盖记录: `{summary['runtime_feedback_trusted_observability_observed_record_count']}`",
            f"- 运行反馈可信观测缺失记录: `{summary['runtime_feedback_trusted_observability_missing_record_count']}`",
            f"- 运行反馈可信观测覆盖率: `{summary['runtime_feedback_trusted_observability_observed_rate']}`",
            f"- 运行反馈可信观测准入: `{format_boolean_label(summary['runtime_feedback_trusted_observability_coverage_clear'])}`",
            f"- 运行反馈可信观测证据类型: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_evidence_type_distribution'])}`",
            f"- 运行反馈可信观测缺失证据: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_missing_evidence_distribution'])}`",
            f"- 运行反馈可信观测语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['runtime_feedback_trusted_observability_semantic_evidence_count_distribution'])}`",
            f"- 运行反馈可信观测失败轨迹记录: `{summary['runtime_feedback_trusted_observability_trace_failure_record_count']}`",
            f"- 运行反馈训练包可信观测准入: `{format_boolean_label(summary['runtime_feedback_training_pack_trusted_observability_coverage_clear'])}`",
            f"- 运行反馈训练包证据类型: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_evidence_type_distribution'])}`",
            f"- 运行反馈训练包缺失证据: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution'])}`",
            f"- 运行反馈训练包复核行动: `{format_trusted_observability_review_action_distribution(summary['runtime_feedback_training_pack_trusted_observability_review_action_distribution'])}`",
            f"- 运行反馈训练包语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution'])}`",
            f"- 运行反馈训练包失败轨迹记录: `{summary['runtime_feedback_training_pack_trusted_observability_trace_failure_record_count']}`",
            f"- 运行反馈结果质量记录: `{summary['runtime_feedback_result_quality_feedback_record_count']}`",
            f"- 运行反馈结果质量待复核: `{summary['runtime_feedback_result_quality_needs_review_record_count']}`",
            f"- 运行反馈结果质量复核行动: `{summary['runtime_feedback_result_quality_review_action_record_count']}`",
            f"- 运行反馈结果质量复核已清除: `{format_boolean_label(summary['runtime_feedback_result_quality_review_clear'])}`",
            f"- 偏好样本隔离待复核: `{summary['runtime_feedback_preference_skipped_result_quality_needs_review_count']}`",
            f"- 修订样本隔离待复核: `{summary['runtime_feedback_revision_skipped_result_quality_needs_review_count']}`",
            f"- 运行反馈隔离样本待复核: `{summary['runtime_feedback_skipped_result_quality_needs_review_count']}`",
            f"- 运行反馈隔离复核信号: `{format_result_quality_warning_distribution(summary['runtime_feedback_skipped_result_quality_warning_code_distribution'])}`",
            f"- 运行反馈隔离失败轨迹阶段: `{format_failure_stage_distribution(summary['runtime_feedback_skipped_result_quality_failed_trace_stage_distribution'])}`",
            f"- 运行反馈隔离失败轨迹记录: `{summary['runtime_feedback_skipped_result_quality_trace_failure_record_count']}`",
            f"- 运行反馈训练隔离已清除: `{format_boolean_label(summary['runtime_feedback_result_quality_quarantine_clear'])}`",
            "",
            "## 评测层级",
            "",
            "| 层级 | 证据层 | 用例数 | 规划完成 | 流程完成 | 执行用例 | 占位输入 | 执行成功 | SQL 匹配 | 端到端 | 修复触发 | 回退比例 | 说明 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for key in (
            "synthetic_suite",
            "demo_enterprise_suite",
            "real_holdout_eval",
            "demo_holdout_eval",
        ):
            layer = evaluation_layers[key]
            repair_rate = (
                "-"
                if layer["repair_activation_rate"] is None
                else f"{layer['repair_activation_rate']:.4f}"
            )
            fallback_rate = (
                "-" if layer["fallback_case_rate"] is None else f"{layer['fallback_case_rate']:.4f}"
            )
            lines.append(
                "| "
                f"`{_display_evaluation_layer_label(layer)}` | "
                f"`{_display_evaluation_evidence_tier_label(layer)}` | "
                f"{layer['case_count']} | "
                f"{layer['planning_completed_rate']:.4f} | {layer['completed_rate']:.4f} | "
                f"{layer['execution_evaluated_case_count']} | {layer['placeholder_input_count']} | "
                f"{layer['execution_success_rate']:.4f} | "
                f"{layer['sql_result_match_rate']:.4f} | "
                f"{layer['end_to_end_accuracy']:.4f} | "
                f"{repair_rate} | {fallback_rate} | {_human_report_text(layer['note'])} |"
            )
        lines.extend(
            [
                "",
                "## 分层评测",
                "",
                "| 层级 | 用例数 | 意图理解 | 查询规划 | SQL 编译 | SQL 执行 | SQL 匹配 | 端到端 | 首个阻塞阶段 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        stratified_evaluation_layers = payload.get("stratified_evaluation_layers", {})
        for layer_key in STRATIFIED_LAYER_KEYS:
            layer = stratified_evaluation_layers.get(layer_key)
            if layer is None:
                continue
            first_blocking = format_first_blocking_stage_rate_distribution(
                _safe_dict_of_floats(layer.get("first_blocking_stage_rate"))
            )
            lines.append(
                "| "
                f"`{layer['label']}` | {layer['case_count']} | "
                f"{layer['understanding_success_rate']:.4f} | "
                f"{layer['planning_success_rate']:.4f} | "
                f"{layer['compilation_success_rate']:.4f} | "
                f"{layer['execution_success_rate']:.4f} | "
                f"{layer['sql_result_match_rate']:.4f} | "
                f"{layer['end_to_end_accuracy']:.4f} | "
                f"`{first_blocking}` |"
            )
        # L1 regression baseline snapshot
        l1_layer = stratified_evaluation_layers.get(STRATIFIED_L1_LAYER, {})
        l1_baseline = l1_layer.get("l1_regression_baseline", {})
        if l1_baseline:
            lines.extend(
                [
                    "",
                    "### L1 回归基线（CI 门禁锚点）",
                    "",
                    f"- 意图理解: `{l1_baseline.get('understanding_success_rate')}`",
                    f"- 查询规划: `{l1_baseline.get('planning_success_rate')}`",
                    f"- SQL 编译: `{l1_baseline.get('compilation_success_rate')}`",
                    f"- SQL 执行: `{l1_baseline.get('execution_success_rate')}`",
                    f"- SQL 匹配: `{l1_baseline.get('sql_result_match_rate')}`",
                ]
            )
        if stratified_evaluation_layers:
            lines.extend(
                [
                    "",
                    "### 可信查询观测",
                    "",
                    "| 层级 | 轨迹覆盖率 | Trace 事件 | 失败阶段数 | 失败阶段分布 | 风险标记 | 证据类型 | 缺失证据 | 安全覆盖率 | 安全拦截解释覆盖率 | 安全拦截 | 可见拦截 | 修复契约覆盖率 | 标准化修复尝试 | 标准化修复成功 |",
                    "|---|---:|---:|---:|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|",
                ]
            )
            for layer_key in STRATIFIED_LAYER_KEYS:
                layer = stratified_evaluation_layers.get(layer_key)
                if layer is None:
                    continue
                evidence_types = format_trusted_observability_evidence_distribution(
                    _safe_dict_of_ints(
                        layer.get("trusted_observability_evidence_type_distribution")
                    )
                )
                missing_evidence = format_trusted_observability_evidence_distribution(
                    _safe_dict_of_ints(
                        layer.get("trusted_observability_missing_evidence_distribution")
                    )
                )
                failed_stage_dist = format_failure_stage_distribution(
                    _safe_failure_stage_counts(layer.get("trace_failed_stage_counts"))
                )
                lines.append(
                    "| "
                    f"`{layer['label']}` | "
                    f"{layer.get('trace_event_observed_case_rate', 0.0):.4f} | "
                    f"{layer.get('trace_event_count', 0)} | "
                    f"{layer.get('trace_failed_stage_count', 0)} | "
                    f"`{failed_stage_dist}` | "
                    f"{layer.get('trace_risk_flag_count', 0)} | "
                    f"`{evidence_types}` | "
                    f"`{missing_evidence}` | "
                    f"{layer.get('safety_decision_observed_case_rate', 0.0):.4f} | "
                    f"{layer.get('safety_block_explanation_coverage', 1.0):.4f} | "
                    f"{layer.get('safety_decision_block_count', 0)} | "
                    f"{layer.get('safety_visible_block_count', 0)} | "
                    f"{layer.get('repair_attempt_contract_coverage', 1.0):.4f} | "
                    f"{layer.get('normalized_repair_attempt_count', 0)} | "
                    f"{layer.get('normalized_repair_success_count', 0)} |"
                )
            trace_failure_samples: list[tuple[str, dict[str, Any]]] = []
            for layer_key in STRATIFIED_LAYER_KEYS:
                layer = stratified_evaluation_layers.get(layer_key)
                if layer is None:
                    continue
                for sample in _safe_list_of_dicts(
                    layer.get("trace_failed_event_samples")
                ):
                    trace_failure_samples.append((str(layer["label"]), sample))
                    if len(trace_failure_samples) >= 10:
                        break
                if len(trace_failure_samples) >= 10:
                    break
            if trace_failure_samples:
                lines.extend(["", "#### 失败轨迹样本", ""])
                for label, sample in trace_failure_samples:
                    sample_json = json.dumps(
                        sample,
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    lines.append(f"- `{label}`: `{sample_json}`")
            lines.extend(
                [
                    "",
                    "### 理解决策观测",
                    "",
                    "| 层级 | 槽位决策覆盖率 | 原生一致率 | 槽位匹配 | 指标匹配 | 维度匹配 | 时间范围匹配 | 过滤条件匹配 | 平均证据数 | 低置信用例 | 决策来源 | 拒绝原因 |",
                    "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|",
                ]
            )
            for layer_key in STRATIFIED_LAYER_KEYS:
                layer = stratified_evaluation_layers.get(layer_key)
                if layer is None:
                    continue
                decision_sources = format_slot_decision_source_distribution(
                    _safe_dict_of_ints(layer.get("slot_decision_source_counts"))
                )
                rejection_counts = format_arbitration_rejection_reason_distribution(
                    _safe_dict_of_ints(layer.get("arbitration_rejection_reason_counts"))
                )
                filter_match = (
                    f"{layer.get('filters_slot_match_rate', 0.0):.4f}/"
                    f"{layer.get('metric_filters_slot_match_rate', 0.0):.4f}"
                )
                lines.append(
                    "| "
                    f"`{layer['label']}` | "
                    f"{layer.get('slot_decision_observed_case_rate', 0.0):.4f} | "
                    f"{layer.get('native_slot_decision_consistency_rate', 0.0):.4f} | "
                    f"{layer.get('slot_level_match_rate', 0.0):.4f} | "
                    f"{layer.get('metrics_slot_match_rate', 0.0):.4f} | "
                    f"{layer.get('dimensions_slot_match_rate', 0.0):.4f} | "
                    f"{layer.get('time_range_slot_match_rate', 0.0):.4f} | "
                    f"`{filter_match}` | "
                    f"{layer.get('avg_slot_decision_evidence_count', 0.0):.4f} | "
                    f"{layer.get('slot_decision_low_confidence_case_rate', 0.0):.4f} | "
                    f"`{decision_sources}` | "
                    f"`{rejection_counts}` |"
                )
            lines.extend(
                [
                    "",
                    "### 语义定位与修复观测",
                    "",
                    "| 层级 | 语义定位覆盖率 | 平均定位证据 | 定位状态 | 敏感字段用例 | 角色范围过滤 | 证据裁剪用例 | 修复分类覆盖率 | 失败族 | 修复类别 | 修复层 |",
                    "|---|---:|---:|---|---:|---:|---:|---:|---|---|---|",
                ]
            )
            for layer_key in STRATIFIED_LAYER_KEYS:
                layer = stratified_evaluation_layers.get(layer_key)
                if layer is None:
                    continue
                grounding_status = format_grounding_evidence_status_distribution(
                    _safe_dict_of_ints(layer.get("grounding_evidence_status_counts"))
                )
                failure_families = format_repair_failure_family_distribution(
                    _safe_dict_of_ints(layer.get("repair_taxonomy_failure_family_counts"))
                )
                repair_categories = format_repair_category_distribution(
                    _safe_dict_of_ints(layer.get("repair_taxonomy_category_counts"))
                )
                repair_layers = format_repair_layer_distribution(
                    _safe_dict_of_ints(layer.get("repair_taxonomy_layer_counts"))
                )
                lines.append(
                    "| "
                    f"`{layer['label']}` | "
                    f"{layer.get('grounding_evidence_observed_case_rate', 0.0):.4f} | "
                    f"{layer.get('avg_grounding_evidence_count', 0.0):.4f} | "
                    f"`{grounding_status}` | "
                    f"{layer.get('grounding_sensitive_field_case_count', 0)} | "
                    f"{layer.get('grounding_role_scope_applied_filter_count', 0)} | "
                    f"{layer.get('grounding_evidence_trimmed_case_count', 0)} | "
                    f"{layer.get('repair_taxonomy_observed_case_rate', 0.0):.4f} | "
                    f"`{failure_families}` | "
                    f"`{repair_categories}` | "
                    f"`{repair_layers}` |"
                )
            lines.extend(
                [
                    "",
                    "### 结果质量观测",
                    "",
                    "| 层级 | 结果质量覆盖率 | 图表轨迹失败率 | 洞察轨迹失败率 | 图表待复核用例 | 平均图表数 | 平均未覆盖数据集 | 平均图表数据集引用漂移 | 平均选项违约 | 图表告警 | 洞察待复核用例 | 平均洞察陈述 | 平均不支持洞察 | 平均证据引用漂移 | 平均证据字段漂移 | 洞察回退比例 | 洞察告警 |",
                    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|",
                ]
            )
            for layer_key in STRATIFIED_LAYER_KEYS:
                layer = stratified_evaluation_layers.get(layer_key)
                if layer is None:
                    continue
                failure_root_cause_rate = layer.get("failure_root_cause_rate", {})
                if not isinstance(failure_root_cause_rate, dict):
                    failure_root_cause_rate = {}
                viz_trace_failure_rate = _safe_float(
                    failure_root_cause_rate.get("V-visualization")
                )
                insight_trace_failure_rate = _safe_float(
                    failure_root_cause_rate.get("I-insight")
                )
                viz_warnings = format_result_quality_warning_distribution(
                    _safe_dict_of_ints(layer.get("visualization_warning_code_counts"))
                )
                insight_warnings = format_result_quality_warning_distribution(
                    _safe_dict_of_ints(layer.get("insight_warning_code_counts"))
                )
                lines.append(
                    "| "
                    f"`{layer['label']}` | "
                    f"{layer.get('result_quality_observed_case_rate', 0.0):.4f} | "
                    f"{viz_trace_failure_rate:.4f} | "
                    f"{insight_trace_failure_rate:.4f} | "
                    f"{layer.get('visualization_needs_review_case_count', 0)} | "
                    f"{layer.get('avg_visualization_chart_count', 0.0):.4f} | "
                    f"{layer.get('avg_visualization_uncovered_dataset_count', 0.0):.4f} | "
                    f"{layer.get('avg_visualization_chart_dataset_ref_drift_count', 0.0):.4f} | "
                    f"{layer.get('avg_visualization_option_contract_violation_count', 0.0):.4f} | "
                    f"`{viz_warnings}` | "
                    f"{layer.get('insight_needs_review_case_count', 0)} | "
                    f"{layer.get('avg_insight_statement_count', 0.0):.4f} | "
                    f"{layer.get('avg_insight_unsupported_statement_count', 0.0):.4f} | "
                    f"{layer.get('avg_insight_evidence_ref_drift_count', 0.0):.4f} | "
                    f"{layer.get('avg_insight_evidence_field_ref_drift_count', 0.0):.4f} | "
                    f"{layer.get('insight_fallback_case_rate', 0.0):.4f} | "
                    f"`{insight_warnings}` |"
                )
        lines.extend(
            [
                "",
                "## 留出集资产",
                "",
                f"- 真实留出集已批准: `{holdout_assets['real']['approved_count']}`",
                f"- 真实留出集待审核: `{holdout_assets['real']['pending_count']}`",
                f"- 真实留出集异常批准: `{holdout_assets['real']['invalid_approved_count']}`",
                f"- 真实留出集源池充足: `{format_boolean_label(summary['real_holdout_source_sufficient'])}` / 源缺口: `{summary['real_holdout_source_gap']}`",
                f"- 真实留出集模型驱动源问题: 当前候选池 `{summary['real_candidate_model_backed_unique_question_count']}` / 已批准评测集 `{summary['real_approved_model_backed_unique_question_count']}` / 合并来源 `{model_backed_unique_question_source_label}`",
                *real_holdout_collection_plan_lines,
                f"- 真实派生候选无效记录: `{summary['real_invalid_derived_candidate_count']}` / 原因: `{_format_int_distribution(summary['real_invalid_derived_candidate_reason_distribution'])}`",
                f"- 真实留出集缺失会话导出目录: `{summary['missing_session_export_dir_count']}`",
                f"- Demo 留出集已批准: `{holdout_assets['demo_enterprise']['approved_count']}`",
                f"- Demo 留出集待审核: `{holdout_assets['demo_enterprise']['pending_count']}`",
                f"- Demo 留出集异常批准: `{holdout_assets['demo_enterprise']['invalid_approved_count']}`",
                f"- Demo 留出集源池充足: `{format_boolean_label(summary['demo_holdout_source_sufficient'])}` / 源缺口: `{summary['demo_holdout_source_gap']}`",
                "",
            ]
        )
        lines.extend(["## SQL 复杂度分桶", ""])
        for key in (
            "synthetic_suite",
            "demo_enterprise_suite",
            "real_holdout_eval",
            "demo_holdout_eval",
        ):
            layer = evaluation_layers[key]
            join_bucket = format_sql_join_bucket_rate_distribution(
                layer["sql_result_match_rate_by_join_bucket"]
            )
            operator_bucket = format_sql_operator_bucket_rate_distribution(
                layer["sql_result_match_rate_by_operator_bucket"]
            )
            nested_bucket = format_sql_nested_bucket_rate_distribution(
                layer["sql_result_match_rate_by_nested_bucket"]
            )
            lines.append(
                f"- `{_display_evaluation_layer_label(layer)}` 嵌套算子用例比例: "
                f"`{layer['nested_operator_case_rate']:.4f}`"
            )
            lines.append(f"  - 平均 Wrapper 链长度: `{layer['avg_wrapper_chain_length']:.4f}`")
            lines.append(
                f"  - 平均后处理节点链长度: `{layer['avg_post_node_chain_length']:.4f}`"
            )
            lines.append(f"  - SQL 匹配率按 Join 分桶: `{join_bucket}`")
            lines.append(f"  - SQL 匹配率按算子分桶: `{operator_bucket}`")
            lines.append(f"  - SQL 匹配率按嵌套分桶: `{nested_bucket}`")
        lines.append("")
        lines.extend(["## 漂移与修复", ""])
        for key in (
            "synthetic_suite",
            "demo_enterprise_suite",
            "real_holdout_eval",
            "demo_holdout_eval",
        ):
            layer = evaluation_layers[key]
            failure_root_cause_rate = format_failure_root_cause_rate_distribution(
                layer["failure_root_cause_rate"]
            )
            first_blocking_stage_rate = format_first_blocking_stage_rate_distribution(
                layer["first_blocking_stage_rate"]
            )
            stage_success_funnel = format_evaluation_stage_success_funnel(
                layer["stage_success_funnel"]
            )
            repair_recovery_rate = format_failure_root_cause_rate_distribution(
                layer["repair_recovery_rate_by_failure_root_cause"]
            )
            lines.append(
                f"- `{_display_evaluation_layer_label(layer)}` 编译契约漂移用例比例: "
                f"`{layer['compiler_contract_drift_case_rate']:.4f}`"
            )
            lines.append(
                f"  - 运行时依赖漂移用例比例: `{layer['runtime_dependency_drift_case_rate']:.4f}`"
            )
            lines.append(
                f"  - 运行时绑定修复触发率: `{layer['runtime_binding_repair_activation_rate']:.4f}`"
            )
            lines.append(
                f"  - 算子链修复触发率: `{layer['operator_chain_repair_activation_rate']:.4f}`"
            )
            lines.append(f"  - 阶段成功漏斗: `{stage_success_funnel}`")
            lines.append(f"  - 首个阻塞阶段比例: `{first_blocking_stage_rate}`")
            lines.append(f"  - 失败根因比例: `{failure_root_cause_rate}`")
            lines.append(f"  - 修复后按失败根因恢复率: `{repair_recovery_rate}`")
        lines.append("")
        if payload["blockers"]:
            lines.extend(["## 阻塞项", ""])
            for item in payload["blockers"]:
                lines.append(f"- {item}")
            lines.append("")
        observability_gates = (
            payload.get("operational_gates", {})
            .get("observability", {})
        )
        if isinstance(observability_gates, dict):
            reviewed_gates = {
                name: gate
                for name, gate in observability_gates.items()
                if isinstance(gate, dict) and gate.get("status") == "review"
            }
            if reviewed_gates:
                lines.extend(
                    [
                        "## 运行门禁诊断",
                        "",
                        "| 门禁 | 观测值 | 阈值 | 证据类型 | 缺失证据 | 说明 |",
                        "|---|---:|---|---|---|---|",
                    ]
                )
                for gate_name, gate in sorted(reviewed_gates.items()):
                    evidence_types = format_trusted_observability_evidence_distribution(
                        _safe_dict_of_ints(gate.get("evidence_type_distribution"))
                    )
                    missing_evidence = format_trusted_observability_evidence_distribution(
                        _safe_dict_of_ints(gate.get("missing_evidence_distribution"))
                    )
                    lines.append(
                        "| "
                        f"`{_display_observability_gate_label(gate_name)}` | "
                        f"{gate.get('observed', '')} | "
                        f"`{gate.get('threshold', '')}` | "
                        f"`{evidence_types}` | "
                        f"`{missing_evidence}` | "
                        f"{gate.get('message', '')} |"
                    )
                lines.append("")
        if payload["review_notes"]:
            lines.extend(["## 复核说明", ""])
            for item in payload["review_notes"]:
                lines.append(f"- {item}")
            lines.append("")
        if payload["recommended_actions"]:
            lines.extend(["## 建议动作", ""])
            for item in payload["recommended_actions"]:
                lines.append(
                    f"- {item['label']}: `{_human_report_command_hint(item['command'])}`"
                )
                lines.append(f"  - {item['reason']}")
            lines.append("")
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a layered release scorecard for InsightSQL."
    )
    parser.add_argument(
        "--full-verify-report",
        default=str(ROOT / "evaluation" / "reports" / "full-verify-latest.json"),
    )
    parser.add_argument(
        "--synthetic-eval-report",
        default=str(ROOT / "evaluation" / "reports" / "suite-latest.json"),
    )
    parser.add_argument(
        "--demo-enterprise-eval-report",
        default=str(
            ROOT / "evaluation" / "reports" / "demo-enterprise-eval-latest.json"
        ),
    )
    parser.add_argument(
        "--real-holdout-eval-report",
        default=str(ROOT / "evaluation" / "reports" / "real-holdout-eval-latest.json"),
    )
    parser.add_argument(
        "--demo-holdout-eval-report",
        default=str(
            ROOT / "evaluation" / "reports" / "demo-enterprise-holdout-eval-latest.json"
        ),
    )
    parser.add_argument(
        "--data-governance-report",
        default=str(ROOT / "modeling" / "reports" / "data-governance-report-latest.json"),
    )
    parser.add_argument(
        "--holdout-review-dashboard",
        default=str(ROOT / "modeling" / "reports" / "holdout-review-dashboard-latest.json"),
    )
    parser.add_argument(
        "--holdout-gap-report",
        default=str(ROOT / "modeling" / "reports" / "holdout-gap-report-latest.json"),
    )
    parser.add_argument(
        "--project-readiness-report",
        default=str(ROOT / "modeling" / "reports" / "project-readiness-report-latest.json"),
    )
    parser.add_argument(
        "--runtime-feedback-smoke-database-url",
        default=None,
        help=(
            "Optional sqlite system DB URL to include in the model-backed runtime "
            "feedback collection recommendation."
        ),
    )
    parser.add_argument(
        "--runtime-feedback-model-backed-preflight-json",
        default=None,
        help="Optional JSON object describing model-backed runtime preflight evidence.",
    )
    parser.add_argument(
        "--training-runtime-preflight-json",
        default=None,
        help="Optional JSON object describing dlcv training runtime preflight evidence.",
    )
    parser.add_argument(
        "--training-ops-refresh-report",
        default=str(ROOT / "modeling" / "reports" / "training-ops-refresh-latest.json"),
        help=(
            "Training ops refresh report used as the default source for runtime "
            "and training preflight evidence when explicit preflight JSON is omitted."
        ),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "release-scorecard-latest.json"),
    )
    args = parser.parse_args()
    try:
        runtime_feedback_model_backed_preflight, training_runtime_preflight = (
            _resolve_release_scorecard_preflight_inputs(
                runtime_feedback_model_backed_preflight_json=(
                    args.runtime_feedback_model_backed_preflight_json
                ),
                training_runtime_preflight_json=args.training_runtime_preflight_json,
                training_ops_refresh_report_path=Path(args.training_ops_refresh_report),
            )
        )
    except ValueError as exc:
        parser.error(str(exc))

    payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=Path(args.full_verify_report),
        synthetic_eval_report_path=Path(args.synthetic_eval_report),
        demo_enterprise_eval_report_path=Path(args.demo_enterprise_eval_report),
        real_holdout_eval_report_path=Path(args.real_holdout_eval_report),
        demo_holdout_eval_report_path=Path(args.demo_holdout_eval_report),
        data_governance_report_path=Path(args.data_governance_report),
        holdout_review_dashboard_path=Path(args.holdout_review_dashboard),
        holdout_gap_report_path=Path(args.holdout_gap_report),
        project_readiness_report_path=Path(args.project_readiness_report),
        runtime_feedback_smoke_database_url=args.runtime_feedback_smoke_database_url,
        runtime_feedback_model_backed_preflight=runtime_feedback_model_backed_preflight,
        training_runtime_preflight=training_runtime_preflight,
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
