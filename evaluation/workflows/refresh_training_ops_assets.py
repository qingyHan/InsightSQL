from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.build_training_execution_report import (  # noqa: E402
    TrainingExecutionReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from modeling.training.build_training_readiness_bundle import (  # noqa: E402
    TrainingReadinessBundleBuilder,  # noqa: E402 - environment setup required before project imports
)
from modeling.training.package_runtime_feedback_training_pack import (  # noqa: E402 - environment setup required before project imports
    RuntimeFeedbackTrainingPackBuilder,
)
from modeling.training.preflight_nl_ir_training import (  # noqa: E402 - environment setup required before project imports
    build_preflight_report,
)

from evaluation.feedback.export_runtime_feedback_collection_workbook import (  # noqa: E402 - environment setup required before project imports
    RuntimeFeedbackCollectionWorkbookExporter,
)
from evaluation.feedback.runtime_feedback_dashboard import (  # noqa: E402
    RuntimeFeedbackDashboardBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.feedback.runtime_feedback_gap_report import (  # noqa: E402
    RuntimeFeedbackGapReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.export_holdout_review_workbook import (  # noqa: E402
    HoldoutReviewWorkbookExporter,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.export_real_holdout_context_cleanup_queue import (  # noqa: E402 - environment setup required before project imports
    RealHoldoutContextCleanupQueueExporter,
)
from evaluation.holdout.holdout_gap_report import (  # noqa: E402
    HoldoutGapReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.holdout_review_dashboard import (  # noqa: E402
    HoldoutReviewDashboardBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.materialize_real_holdout_current_review_pool import (  # noqa: E402 - environment setup required before project imports
    RealHoldoutCurrentReviewPoolMaterializer,
)
from evaluation.holdout.rebuild_real_holdout_review_pool import (  # noqa: E402
    RealHoldoutReviewPoolRebuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.suggest_real_holdout_context_cleanup_actions import (  # noqa: E402 - environment setup required before project imports
    RealHoldoutContextCleanupSuggestionBuilder,
)
from evaluation.holdout.sync_real_holdout_review import (  # noqa: E402
    RealHoldoutReviewSynchronizer,  # noqa: E402 - environment setup required before project imports
)
from evaluation.holdout.validate_holdout_reviews import (  # noqa: E402
    HoldoutReviewValidator,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.data_governance_report import (  # noqa: E402
    DataGovernanceReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.insight_evidence_calibration import (  # noqa: E402
    InsightEvidenceCalibrationBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.model_route_calibration import (  # noqa: E402
    ModelRouteCalibrationBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.project_readiness_report import (  # noqa: E402
    ProjectReadinessReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.release_scorecard import (  # noqa: E402
    ReleaseScorecardBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.report_metadata import (  # noqa: E402
    stamp_report_metadata,  # noqa: E402 - environment setup required before project imports
)
from evaluation.training.build_combined_training_exports import (  # noqa: E402
    CombinedTrainingExportBuilder,  # noqa: E402 - environment setup required before project imports
)
from evaluation.training.training_data_report import (  # noqa: E402
    TrainingDataReportBuilder,  # noqa: E402 - environment setup required before project imports
)
from tools.dev.check_training_runtime import (  # noqa: E402
    DEFAULT_IMPORT_MODULES,  # noqa: E402 - environment setup required before project imports
    DEFAULT_PYTHON_COMMAND,  # noqa: E402 - environment setup required before project imports
    build_training_runtime_preflight,  # noqa: E402 - environment setup required before project imports
)

_REMOTE_API_SECRET_PATTERNS = [
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
]

_REMOTE_API_ARTIFACT_DETAIL_KEYS = frozenset(
    {
        "remote_api_host",
        "remote_api_base_path",
        "remote_api_model",
        "remote_api_chat_path",
        "remote_api_error_message",
    }
)
_REMOTE_API_PUBLIC_STATUS_KEYS = frozenset(
    {
        "remote_api_configured",
        "remote_api_reachable",
        "remote_api_http_status_code",
        "remote_api_error_code",
    }
)

_PROJECT_READINESS_RELEASE_SCORECARD_SUMMARY_KEYS = (
    "real_holdout_target_unique_question_count",
)


def _read_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _status_value(status: Any, key: str, default: Any = None) -> Any:
    if isinstance(status, dict):
        return status.get(key, default)
    return getattr(status, key, default)


def _status_flag_allows_ready(value: Any) -> bool:
    return value is None or bool(value)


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


def _append_remote_api_preflight_diagnostic(
    message: str,
    *,
    remote_api_http_status_code: Any,
    remote_api_error_code: Any,
) -> str:
    parts: list[str] = []
    status_text = _remote_api_status_text(remote_api_http_status_code)
    if status_text and f"HTTP {status_text}" not in message:
        parts.append(f"远程 API 状态码 {status_text}")
    error_code_text = _remote_api_error_code_text(remote_api_error_code)
    if error_code_text:
        parts.append(f"远程 API 错误码 {error_code_text}")
    if not parts:
        return message
    diagnostic = "；".join(parts)
    message = str(message or "").strip().rstrip("。；; ")
    if not message:
        return f"{diagnostic}。"
    if diagnostic in message:
        return f"{message}。"
    return f"{message}；{diagnostic}。"


def _model_backed_runtime_preflight_remediation_hint(
    *,
    ready: bool,
    backend_mode: str,
    local_reachable: bool | None,
    local_selected_model_available: bool | None,
    local_project_ready: bool | None,
    local_supports_chat_completions: bool | None,
    remote_api_configured: bool,
    remote_api_http_status_code: Any,
    remote_api_error_message: Any,
    message: Any,
) -> str:
    if ready:
        return ""
    status_text = _remote_api_status_text(remote_api_http_status_code)
    remote_error_text = f"{remote_api_error_message or ''} {message or ''}".lower()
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
    remote_hint = ""
    if status_text in {"401", "403"} and any(
        marker in remote_error_text for marker in quota_markers
    ):
        remote_hint = (
            "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
        )
    elif status_text in {"401", "403"}:
        remote_hint = "远程 API 鉴权或模型访问权限不可用；请检查统一远程 API 凭据、账户权限和模型授权后重新刷新训练运营资产。"
    local_hint = ""
    if backend_mode in {"local", "local_api"} and local_reachable is False:
        local_hint = (
            "本地模型服务不可达；请启动或修复本地模型服务后重新刷新训练运营资产。"
            if backend_mode == "local_api"
            else "本地模型服务不可达；请启动或修复本地模型服务，或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
        )
    elif backend_mode in {"local", "local_api"} and local_supports_chat_completions is False:
        local_hint = (
            "本地模型服务未暴露 OpenAI-compatible 对话补全接口；请切换到兼容端点后重新刷新训练运营资产。"
            if backend_mode == "local_api"
            else "本地模型服务未暴露 OpenAI-compatible 对话补全接口；请切换到兼容端点或改用可用的统一远程 API。"
        )
    elif backend_mode in {"local", "local_api"} and local_selected_model_available is False:
        local_hint = "本地模型服务可达但当前配置模型不可用；请修正 INSIGHTSQL_LOCAL_LLM_MODEL 或用匹配模型启动本地服务后重新采集。"
    elif backend_mode in {"local", "local_api"} and local_project_ready is False:
        local_hint = (
            "本地模型服务尚不满足项目主链要求；请修复本地模型兼容性后重新刷新训练运营资产。"
            if backend_mode == "local_api"
            else "本地模型服务尚不满足项目主链要求；请修复本地模型兼容性或切换到可用的统一远程 API。"
        )
    if backend_mode == "heuristic":
        return "当前为规则引擎模式；请切换到统一远程 API、本地模型或本地/API 路由后重新刷新训练运营资产。"
    if backend_mode == "local_api":
        if local_hint and remote_hint:
            return f"{local_hint.rstrip('。')}；同时{remote_hint}"
        return local_hint or remote_hint
    if remote_hint:
        return remote_hint
    if local_hint:
        return local_hint
    if backend_mode == "api" and not remote_api_configured:
        return "统一远程 API 未配置；请补齐远程 API 配置或切换到本地/API 路由后重新刷新训练运营资产。"
    return ""


def _redact_remote_api_text(value: Any, *, api_key: str | None = None) -> str:
    redacted = str(value or "").strip()
    if api_key:
        redacted = redacted.replace(api_key, "[redacted:remote_api_key]")
    for pattern in _REMOTE_API_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:remote_api_secret]", redacted)
    return redacted


def _public_remote_api_error_code(value: Any, *, api_key: str | None = None) -> object | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    redacted = _redact_remote_api_text(value, api_key=api_key)
    if "[redacted:" in redacted:
        return None
    error_code_text = _remote_api_error_code_text(redacted)
    return error_code_text or None


def _remote_api_error_context(response: Any, *, api_key: str | None = None) -> dict[str, object]:
    error_code: object | None = None
    error_message = ""
    try:
        body = response.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        nested_error = body.get("error")
        if isinstance(nested_error, dict):
            error_code = nested_error.get("code") or body.get("code")
            error_message = str(nested_error.get("message") or body.get("message") or "")
        else:
            error_code = body.get("code")
            error_message = str(body.get("message") or body.get("error") or "")
    if not error_message:
        error_message = str(getattr(response, "text", "") or "")
    error_message = _redact_remote_api_text(error_message, api_key=api_key)
    context: dict[str, object] = {
        "http_status_code": getattr(response, "status_code", None),
    }
    public_error_code = _public_remote_api_error_code(error_code, api_key=api_key)
    if public_error_code is not None:
        context["error_code"] = public_error_code
    if error_message:
        context["error_message"] = error_message[:500]
    return context


def _probe_remote_api_status(settings: Any) -> dict[str, object]:
    remote_api = settings.resolve_remote_api_profile()
    if remote_api is None:
        return {
            "reachable": False,
            "message": "远程 API profile 未配置。",
        }

    try:
        import httpx

        timeout = min(max(float(getattr(settings, "llm_timeout_seconds", 5.0)), 1.0), 30.0)
        url = f"{remote_api.base_url}{remote_api.chat_path}"
        headers = {"Content-Type": "application/json"}
        if remote_api.api_key:
            headers["Authorization"] = f"Bearer {remote_api.api_key}"
        payload = {
            "model": remote_api.model,
            "messages": [
                {"role": "system", "content": "Return exactly OK."},
                {"role": "user", "content": "OK"},
            ],
            "temperature": 0,
            "max_tokens": 1,
        }
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.post(url, headers=headers, json=payload)
        if 200 <= response.status_code < 300:
            return {
                "reachable": True,
                "http_status_code": response.status_code,
                "message": "远程 API 对话补全预检通过。",
            }
        error_context = _remote_api_error_context(
            response,
            api_key=remote_api.api_key,
        )
        detail_fragments = [f"HTTP {response.status_code}"]
        if error_context.get("error_code") is not None:
            detail_fragments.append(f"供应商错误码={error_context['error_code']}")
        if error_context.get("error_message"):
            detail_fragments.append(f"供应商错误信息={error_context['error_message']}")
        return {
            "reachable": False,
            **error_context,
            "message": (
                "远程 API 对话补全预检失败："
                f"{'，'.join(detail_fragments)}。"
            ),
        }
    except Exception as exc:
        error_message = _redact_remote_api_text(exc, api_key=remote_api.api_key)
        return {
            "reachable": False,
            "message": f"远程 API 对话补全预检失败：{error_message}",
        }


def _remote_api_profile_context(remote_api: Any | None) -> dict[str, object]:
    if remote_api is None:
        return {
            "remote_api_host": None,
            "remote_api_base_path": None,
            "remote_api_model": None,
            "remote_api_chat_path": None,
        }
    base_url = str(getattr(remote_api, "base_url", "") or "")
    parsed = urlparse(base_url)
    return {
        "remote_api_host": parsed.netloc or None,
        "remote_api_base_path": parsed.path or "",
        "remote_api_model": getattr(remote_api, "model", None),
        "remote_api_chat_path": getattr(remote_api, "chat_path", None),
    }


def build_model_backed_runtime_preflight(
    *,
    settings: Any | None = None,
    local_status_provider: Callable[[], Any] | None = None,
    remote_status_provider: Callable[[], Any] | None = None,
) -> dict[str, object]:
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()
    backend_mode = str(settings.normalized_llm_backend())
    remote_api_profile = settings.resolve_remote_api_profile()
    remote_api_configured = remote_api_profile is not None
    remote_api_context = _remote_api_profile_context(remote_api_profile)
    remote_status = None
    should_probe_remote = remote_api_configured and backend_mode in {"api", "local_api"}
    if should_probe_remote:
        try:
            if remote_status_provider is None:
                def _default_remote_status_provider() -> Any:
                    return _probe_remote_api_status(settings)

                remote_status_provider = _default_remote_status_provider
            remote_status = remote_status_provider()
        except Exception as exc:
            remote_status = {
                "reachable": False,
                "message": (
                    "远程 API 状态探针失败："
                    f"{_redact_remote_api_text(exc, api_key=getattr(remote_api_profile, 'api_key', None))}"
                ),
            }
    should_probe_local = backend_mode in {"local", "local_api"} or (
        backend_mode == "api" and not remote_api_configured
    )
    local_status = None
    if should_probe_local:
        try:
            if local_status_provider is None:
                from app.infrastructure.llm.local import LocalLLMService

                def _default_local_status_provider() -> Any:
                    return LocalLLMService().get_status()

                local_status_provider = _default_local_status_provider
            local_status = local_status_provider()
        except Exception as exc:
            local_probe_message = (
                "本地模型状态探针失败："
                f"{_redact_remote_api_text(exc, api_key=getattr(remote_api_profile, 'api_key', None))}"
            )
            remote_api_reachable = (
                bool(_status_value(remote_status, "reachable", False))
                if remote_status is not None
                else None
            )
            remote_api_http_status_code = _status_value(remote_status, "http_status_code")
            remote_api_error_code = _public_remote_api_error_code(
                _status_value(remote_status, "error_code"),
                api_key=getattr(remote_api_profile, "api_key", None),
            )
            remote_api_error_message = (
                _redact_remote_api_text(
                    _status_value(remote_status, "error_message"),
                    api_key=getattr(remote_api_profile, "api_key", None),
                )
                if _status_value(remote_status, "error_message") is not None
                else None
            )
            remediation_hint = _model_backed_runtime_preflight_remediation_hint(
                ready=False,
                backend_mode=backend_mode,
                local_reachable=False,
                local_selected_model_available=None,
                local_project_ready=None,
                local_supports_chat_completions=None,
                remote_api_configured=remote_api_configured,
                remote_api_http_status_code=remote_api_http_status_code,
                remote_api_error_message=remote_api_error_message,
                message=local_probe_message,
            )
            return {
                "ready": False,
                "backend_mode": backend_mode,
                "local_configured": None,
                "local_reachable": False,
                "local_model": None,
                "local_selected_model_available": None,
                "local_project_ready": None,
                "local_supports_chat_completions": None,
                "remote_api_configured": remote_api_configured,
                "remote_api_reachable": remote_api_reachable,
                "remote_api_http_status_code": remote_api_http_status_code,
                "remote_api_error_code": remote_api_error_code,
                "remote_api_error_message": remote_api_error_message,
                **remote_api_context,
                "message": _humanize_governance_message(local_probe_message),
                "remediation_hint": _humanize_governance_message(remediation_hint),
            }

    local_configured = (
        bool(getattr(local_status, "configured", False)) if local_status is not None else None
    )
    local_reachable = (
        bool(getattr(local_status, "reachable", False)) if local_status is not None else None
    )
    local_model = (
        getattr(local_status, "configured_model", None) if local_status is not None else None
    )
    local_selected_model_available = (
        bool(_status_value(local_status, "selected_model_available", False))
        if local_status is not None
        and _status_value(local_status, "selected_model_available") is not None
        else None
    )
    local_project_ready = (
        bool(_status_value(local_status, "project_ready", False))
        if local_status is not None and _status_value(local_status, "project_ready") is not None
        else None
    )
    local_supports_chat_completions = (
        bool(_status_value(local_status, "supports_chat_completions", False))
        if local_status is not None
        and _status_value(local_status, "supports_chat_completions") is not None
        else None
    )
    local_provider_ready = bool(local_reachable) and all(
        _status_flag_allows_ready(value)
        for value in (
            local_selected_model_available,
            local_project_ready,
            local_supports_chat_completions,
        )
    )
    local_message = (
        str(getattr(local_status, "message", "") or "") if local_status is not None else ""
    )
    remote_api_reachable = (
        bool(_status_value(remote_status, "reachable", False))
        if remote_status is not None
        else None
    )
    remote_message = (
        _redact_remote_api_text(
            _status_value(remote_status, "message", ""),
            api_key=getattr(remote_api_profile, "api_key", None),
        )
        if remote_status is not None
        else ""
    )
    remote_api_http_status_code = _status_value(remote_status, "http_status_code")
    remote_api_error_code = _public_remote_api_error_code(
        _status_value(remote_status, "error_code"),
        api_key=getattr(remote_api_profile, "api_key", None),
    )
    remote_api_error_message = (
        _redact_remote_api_text(
            _status_value(remote_status, "error_message"),
            api_key=getattr(remote_api_profile, "api_key", None),
        )
        if _status_value(remote_status, "error_message") is not None
        else None
    )
    if backend_mode == "heuristic":
        ready = False
        message = "当前模型后端为规则引擎，不能采集模型驱动反馈。"
    elif backend_mode == "api":
        ready = bool(remote_api_reachable) or local_provider_ready
        if ready:
            message = remote_message or local_message or "远程 API 或本地模型提供方已可用于模型驱动反馈。"
        else:
            message = (
                remote_message
                or local_message
                or "api 模式缺少可达的远程 API profile，且本地模型提供方不可达。"
            )
    elif backend_mode == "local":
        ready = local_provider_ready
        message = "本地模型提供方可达。" if ready else local_message or "本地模型提供方不可达。"
    elif backend_mode == "local_api":
        ready = local_provider_ready or bool(remote_api_reachable)
        if ready:
            message = (
                local_message
                or remote_message
                or "local_api 模式已有可用的本地或远程模型驱动提供方。"
            )
        else:
            failure_messages = [
                item.strip()
                for item in (local_message, remote_message)
                if item and item.strip()
            ]
            message = (
                "；".join(failure_messages)
                if failure_messages
                else "local_api 模式未发现可用的本地或远程模型驱动提供方。"
            )
    else:
        ready = False
        message = f"不支持的模型后端模式: {backend_mode}"
    if not ready:
        message = _append_remote_api_preflight_diagnostic(
            message,
            remote_api_http_status_code=remote_api_http_status_code,
            remote_api_error_code=remote_api_error_code,
        )
    remediation_hint = _model_backed_runtime_preflight_remediation_hint(
        ready=ready,
        backend_mode=backend_mode,
        local_reachable=local_reachable,
        local_selected_model_available=local_selected_model_available,
        local_project_ready=local_project_ready,
        local_supports_chat_completions=local_supports_chat_completions,
        remote_api_configured=remote_api_configured,
        remote_api_http_status_code=remote_api_http_status_code,
        remote_api_error_message=remote_api_error_message,
        message=message,
    )
    return {
        "ready": ready,
        "backend_mode": backend_mode,
        "local_configured": local_configured,
        "local_reachable": local_reachable,
        "local_model": local_model,
        "local_selected_model_available": local_selected_model_available,
        "local_project_ready": local_project_ready,
        "local_supports_chat_completions": local_supports_chat_completions,
        "remote_api_configured": remote_api_configured,
        "remote_api_reachable": remote_api_reachable,
        "remote_api_http_status_code": remote_api_http_status_code,
        "remote_api_error_code": remote_api_error_code,
        "remote_api_error_message": remote_api_error_message,
        **remote_api_context,
        "message": _humanize_governance_message(message),
        "remediation_hint": _humanize_governance_message(remediation_hint),
    }


def trusted_observability_gap_csv_path(runtime_feedback_gap_report: Path) -> Path:
    return runtime_feedback_gap_report.with_name(
        f"{runtime_feedback_gap_report.stem}.trusted-observability.csv"
    )


def result_quality_gap_csv_path(runtime_feedback_gap_report: Path) -> Path:
    return runtime_feedback_gap_report.with_name(
        f"{runtime_feedback_gap_report.stem}.result-quality.csv"
    )


def runtime_feedback_gap_artifact_paths(runtime_feedback_gap_report: Path) -> dict[str, str]:
    return {
        "runtime_feedback_gap_report": _project_relative_artifact_text(
            str(runtime_feedback_gap_report)
        ),
        "runtime_feedback_result_quality_gap_csv": str(
            _project_relative_artifact_text(
                str(result_quality_gap_csv_path(runtime_feedback_gap_report))
            )
        ),
        "runtime_feedback_trusted_observability_gap_csv": str(
            _project_relative_artifact_text(
                str(trusted_observability_gap_csv_path(runtime_feedback_gap_report))
            )
        ),
    }


def _project_relative_artifact_text(value: str) -> str:
    text = str(value)
    native_root = str(ROOT).rstrip("\\/")
    root_variants = {
        ROOT.as_posix().rstrip("/"),
        native_root,
        native_root.replace("\\", "\\\\"),
    }
    for root_text in sorted((item for item in root_variants if item), key=len, reverse=True):
        for separator in ("\\\\", "\\", "/"):
            text = text.replace(f"{root_text}{separator}", "")
        text = text.replace(root_text, ".")
    text = text.replace("\\\\", "/")
    return re.sub(r"(?<=[A-Za-z0-9_.): -])\\(?=[A-Za-z0-9_. -])", "/", text)


def _project_relative_artifact_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _project_relative_artifact_text(value)
    if isinstance(value, list):
        return [_project_relative_artifact_payload(item) for item in value]
    if isinstance(value, dict):
        return {
            key: _project_relative_artifact_payload(item)
            for key, item in value.items()
        }
    return value


def _normalize_generated_artifact_file(path: Path) -> None:
    if not path.exists() or path.is_dir():
        return
    if path.suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        normalized = _project_relative_artifact_payload(payload)
        if normalized != payload:
            path.write_text(
                json.dumps(normalized, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return
    if path.suffix in {".csv", ".jsonl", ".md"}:
        text = path.read_text(encoding="utf-8")
        normalized_text = _project_relative_artifact_text(text)
        if normalized_text != text:
            path.write_text(normalized_text, encoding="utf-8")


def _normalize_generated_artifacts(*paths: Path | None) -> None:
    for path in paths:
        if path is None:
            continue
        _normalize_generated_artifact_file(path)
        if path.suffix == ".json":
            _normalize_generated_artifact_file(path.with_suffix(".md"))


def _read_string_list(payload: dict[str, object], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _read_int_distribution(payload: dict[str, object], key: str) -> dict[str, int]:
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


def _distribution_total(distribution: dict[str, int]) -> int:
    return sum(int(count or 0) for count in distribution.values())


def _humanize_governance_message(value: object) -> str:
    text = str(value or "").strip()
    replacements = (
        ("INSIGHTSQL_LLM_BACKEND 为 heuristic", "模型后端为规则引擎"),
        ("chat completions", "对话补全"),
        ("provider code", "供应商错误码"),
        ("provider message", "供应商错误信息"),
        ("model-backed runtime", "模型驱动运行"),
        ("model-backed feedback", "模型驱动反馈"),
        ("model-backed", "模型驱动"),
        ("runtime feedback", "运行反馈"),
        ("preference", "偏好反馈"),
        ("revision", "修订反馈"),
        ("heuristic", "规则引擎"),
    )
    for raw_text, label in replacements:
        text = text.replace(raw_text, label)
    text = re.sub(
        r"本地模型(?:服务|状态探针)不可达[:：]?\s*(?:\[[^\]]*Errno[^\]]*\]\s*)?connection refused",
        "本地模型服务不可达",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"本地模型状态探针失败[:：]\s*(?:\[[^\]]*Errno[^\]]*\]\s*)?connection refused",
        "本地模型状态探针失败：本地模型服务不可达",
        text,
        flags=re.IGNORECASE,
    )
    if re.fullmatch(
        r"(?:\[[^\]]*Errno[^\]]*\]\s*)?connection refused\.?",
        text,
        flags=re.IGNORECASE,
    ):
        text = "本地模型服务不可达"
    text = text.replace("对话补全 预检", "对话补全预检")
    text = text.replace("运行反馈 目标", "运行反馈目标")
    text = text.replace("偏好反馈 目标", "偏好反馈目标")
    text = text.replace("修订反馈 目标", "修订反馈目标")
    text = text.replace("偏好反馈 与 修订反馈 缺口", "偏好反馈与修订反馈缺口")
    text = re.sub(r"[，,；;]\s*供应商错误码\s*[=:：]\s*[^，。；;]+", "", text)
    text = re.sub(r"[，,；;]\s*供应商错误信息\s*[=:：]\s*[^。；;]+", "", text)
    text = text.replace("，。", "。")
    text = text.replace("；。", "。")
    return text


def _sanitize_model_backed_runtime_preflight_artifact(
    payload: dict[str, object],
) -> dict[str, object]:
    sanitized: dict[str, object] = {}
    for key, value in payload.items():
        if key in _REMOTE_API_ARTIFACT_DETAIL_KEYS:
            continue
        sanitized[key] = _humanize_governance_message(value) if key == "message" else value
    return sanitized


def _sanitize_model_preflight_summary_fields(
    payload: dict[str, object],
    *,
    prefix: str,
) -> dict[str, object]:
    sanitized: dict[str, object] = {}
    for key, value in payload.items():
        unprefixed_key = key.removeprefix(prefix)
        if (
            key.startswith(f"{prefix}remote_api_")
            and unprefixed_key not in _REMOTE_API_PUBLIC_STATUS_KEYS
        ):
            continue
        if key == f"{prefix}message":
            sanitized[key] = _humanize_governance_message(value)
        else:
            sanitized[key] = value
    return sanitized


def _sanitize_release_scorecard_refresh_summary(
    payload: dict[str, object],
) -> dict[str, object]:
    return _sanitize_model_preflight_summary_fields(
        payload,
        prefix="release_scorecard_runtime_feedback_model_backed_preflight_",
    )


def _sanitize_release_scorecard_summary_for_refresh_artifact(
    payload: dict[str, object],
) -> dict[str, object]:
    return _sanitize_model_preflight_summary_fields(
        payload,
        prefix="runtime_feedback_model_backed_preflight_",
    )


def _sanitize_training_ops_refresh_artifact_payload(
    payload: dict[str, object],
) -> dict[str, object]:
    sanitized = _project_relative_artifact_payload(payload)
    sanitized = dict(sanitized)
    model_backed_preflight = sanitized.get("model_backed_runtime_preflight")
    if isinstance(model_backed_preflight, dict):
        sanitized["model_backed_runtime_preflight"] = (
            _sanitize_model_backed_runtime_preflight_artifact(model_backed_preflight)
        )
    summary = sanitized.get("summary")
    if isinstance(summary, dict):
        sanitized["summary"] = _sanitize_release_scorecard_refresh_summary(summary)
    release_scorecard_summary = sanitized.get("release_scorecard_summary")
    if isinstance(release_scorecard_summary, dict):
        sanitized["release_scorecard_summary"] = (
            _sanitize_release_scorecard_summary_for_refresh_artifact(
                release_scorecard_summary
            )
        )
    return sanitized


def _gate_payload(operational_gates: dict[object, object], key: str) -> dict[str, object]:
    value = operational_gates.get(key, {})
    return value if isinstance(value, dict) else {}


def build_training_ops_refresh_summary(
    *,
    project_payload: dict[str, object],
    release_scorecard_payload: dict[str, object],
    runtime_feedback_collection_workbook_summary: dict[str, object] | None = None,
) -> dict[str, object]:
    project_summary = project_payload.get("summary", {})
    summary = dict(project_summary) if isinstance(project_summary, dict) else {}

    release_summary = release_scorecard_payload.get("summary", {})
    release_summary = release_summary if isinstance(release_summary, dict) else {}
    operational_gates = release_scorecard_payload.get("operational_gates", {})
    operational_gates = operational_gates if isinstance(operational_gates, dict) else {}
    model_backed_preflight_gate = _gate_payload(
        operational_gates, "runtime_feedback_model_backed_preflight"
    )
    training_runtime_preflight_gate = _gate_payload(
        operational_gates, "training_runtime_preflight"
    )
    summary["release_scorecard_status"] = release_summary.get(
        "scorecard_status", "missing"
    )
    summary["release_scorecard_blocker_count"] = int(
        release_summary.get("blocker_count", 0) or 0
    )
    summary["release_scorecard_review_note_count"] = int(
        release_summary.get("review_note_count", 0) or 0
    )
    summary["latest_training_execution_state_observed"] = bool(
        release_summary.get(
            "latest_training_execution_state_observed",
            "latest_training_execution_confirmed" in release_summary,
        )
    )
    summary["latest_training_execution_evidence_observed"] = bool(
        release_summary.get(
            "latest_training_execution_evidence_observed",
            release_summary.get("latest_training_execution_confirmed", False),
        )
    )
    summary["latest_training_execution_confirmed"] = bool(
        release_summary.get(
            "latest_training_execution_confirmed",
            summary.get("latest_training_execution_confirmed", False),
        )
    )
    summary["release_scorecard_training_runtime_preflight_status"] = str(
        training_runtime_preflight_gate.get("status")
        or release_summary.get("training_runtime_preflight_status")
        or "not_evaluated"
    )
    training_runtime_preflight_ok = (
        training_runtime_preflight_gate.get("ok")
        if "ok" in training_runtime_preflight_gate
        else release_summary.get("training_runtime_preflight_ok")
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
    summary["release_scorecard_training_runtime_preflight_message"] = (
        _humanize_governance_message(
            training_runtime_preflight_gate.get("message")
            or release_summary.get("training_runtime_preflight_message")
        )
    )
    summary["release_scorecard_training_runtime_preflight_remediation_hint"] = (
        _humanize_governance_message(
            training_runtime_preflight_gate.get("remediation_hint")
        )
    )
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
    summary["release_scorecard_runtime_feedback_model_backed_preflight_message"] = (
        _humanize_governance_message(
            model_backed_preflight_gate.get("message")
            or release_summary.get("runtime_feedback_model_backed_preflight_message")
        )
    )
    summary[
        "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
    ] = _humanize_governance_message(
        model_backed_preflight_gate.get("remediation_hint")
        or release_summary.get(
            "runtime_feedback_model_backed_preflight_remediation_hint"
        )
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
    summary["real_holdout_source_sufficient"] = release_summary.get(
        "real_holdout_source_sufficient"
    )
    summary["real_holdout_target_unique_question_count"] = int(
        release_summary.get("real_holdout_target_unique_question_count", 0) or 0
    )
    summary["real_holdout_source_gap"] = int(
        release_summary.get("real_holdout_source_gap", 0) or 0
    )
    summary["demo_holdout_source_sufficient"] = release_summary.get(
        "demo_holdout_source_sufficient"
    )
    summary["demo_holdout_source_gap"] = int(
        release_summary.get("demo_holdout_source_gap", 0) or 0
    )
    summary["model_backed_unique_question_count"] = int(
        release_summary.get("model_backed_unique_question_count", 0) or 0
    )
    summary["model_backed_unique_question_source"] = str(
        release_summary.get("model_backed_unique_question_source") or ""
    )
    summary["real_approved_model_backed_unique_question_count"] = int(
        release_summary.get("real_approved_model_backed_unique_question_count", 0) or 0
    )
    summary["real_candidate_model_backed_unique_question_count"] = int(
        release_summary.get("real_candidate_model_backed_unique_question_count", 0) or 0
    )
    summary["real_candidate_included_count"] = int(
        release_summary.get("real_candidate_included_count", 0) or 0
    )
    summary["real_candidate_included_unique_question_count"] = int(
        release_summary.get("real_candidate_included_unique_question_count", 0) or 0
    )
    summary["real_candidate_skipped_non_model_backed_count"] = int(
        release_summary.get("real_candidate_skipped_non_model_backed_count", 0) or 0
    )
    summary["real_candidate_skipped_duplicate_count"] = int(
        release_summary.get("real_candidate_skipped_duplicate_count", 0) or 0
    )
    summary["real_invalid_derived_candidate_count"] = int(
        release_summary.get("real_invalid_derived_candidate_count", 0) or 0
    )
    summary["real_invalid_derived_candidate_reason_distribution"] = (
        _read_int_distribution(
            release_summary,
            "real_invalid_derived_candidate_reason_distribution",
        )
    )
    summary["real_holdout_standalone_ready_unique_question_count"] = int(
        release_summary.get("real_standalone_ready_unique_question_count", 0) or 0
    )
    summary["real_holdout_standalone_ready_source_gap"] = int(
        release_summary.get("real_standalone_ready_source_gap", 0) or 0
    )
    summary[
        "real_holdout_collection_plan_target_model_backed_unique_question_count"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_target_model_backed_unique_question_count",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_current_model_backed_unique_question_count"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_current_model_backed_unique_question_count",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_remaining_model_backed_unique_question_count"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_remaining_model_backed_unique_question_count",
            0,
        )
        or 0
    )
    summary["real_holdout_collection_plan_current_session_unique_question_count"] = int(
        release_summary.get(
            "real_holdout_collection_plan_current_session_unique_question_count",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_session_only_smoke_target_record_count"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_session_only_smoke_target_record_count",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap"
    ] = int(
        release_summary.get(
            "real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap",
            0,
        )
        or 0
    )
    summary[
        "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
    ] = bool(
        release_summary.get(
            "real_holdout_collection_plan_requires_additional_question_collection_after_smoke"
        )
    )
    summary["real_holdout_collection_plan_requires_model_backed_session_exports"] = bool(
        release_summary.get(
            "real_holdout_collection_plan_requires_model_backed_session_exports"
        )
    )
    summary["real_holdout_collection_plan_candidate_refresh_can_clear_gap"] = bool(
        release_summary.get("real_holdout_collection_plan_candidate_refresh_can_clear_gap")
    )
    summary["missing_session_export_dir_count"] = int(
        release_summary.get("missing_session_export_dir_count", 0) or 0
    )
    summary["missing_session_export_dirs"] = _read_string_list(
        release_summary,
        "missing_session_export_dirs",
    )

    result_quality_gate = _gate_payload(
        operational_gates, "runtime_feedback_result_quality"
    )
    result_quality_status = str(result_quality_gate.get("status") or "missing")
    summary["release_scorecard_runtime_feedback_result_quality_status"] = (
        result_quality_status
    )
    summary["release_scorecard_runtime_feedback_result_quality_feedback_count"] = int(
        result_quality_gate.get("result_quality_feedback_count", 0) or 0
    )
    summary[
        "release_scorecard_runtime_feedback_result_quality_needs_review_count"
    ] = int(result_quality_gate.get("result_quality_needs_review_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_result_quality_review_action_count"
    ] = int(result_quality_gate.get("result_quality_review_action_count", 0) or 0)
    summary["release_scorecard_runtime_feedback_result_quality_review_clear"] = bool(
        result_quality_gate.get("result_quality_review_clear")
    )
    summary["release_scorecard_runtime_feedback_quarantined_needs_review_count"] = int(
        result_quality_gate.get("quarantined_needs_review_count", 0) or 0
    )
    summary["release_scorecard_runtime_feedback_warning_code_distribution"] = (
        _read_int_distribution(result_quality_gate, "warning_code_distribution")
    )
    summary["release_scorecard_runtime_feedback_warning_label_distribution"] = (
        _read_int_distribution(result_quality_gate, "warning_label_distribution")
    )
    summary["release_scorecard_runtime_feedback_failed_trace_stage_distribution"] = (
        _read_int_distribution(result_quality_gate, "failed_trace_stage_distribution")
    )
    skipped_trace_samples = _read_string_list(
        result_quality_gate,
        "skipped_result_quality_trace_failure_samples",
    )
    skipped_trace_count = int(
        result_quality_gate.get("skipped_result_quality_trace_failure_record_count", 0)
        or 0
    )
    if skipped_trace_count == 0 and skipped_trace_samples:
        skipped_trace_count = len(skipped_trace_samples)
    summary[
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count"
    ] = skipped_trace_count
    summary[
        "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples"
    ] = skipped_trace_samples
    summary[
        "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
    ] = bool(result_quality_gate.get("result_quality_quarantine_clear"))
    summary["release_scorecard_runtime_feedback_result_quality_message"] = str(
        result_quality_gate.get("message") or result_quality_gate.get("reason") or ""
    )
    summary["release_scorecard_runtime_feedback_result_quality_review_count"] = (
        1 if result_quality_status == "review" else 0
    )

    trusted_observability_gate = _gate_payload(
        operational_gates, "runtime_feedback_trusted_observability"
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_status"] = str(
        trusted_observability_gate.get("status") or "missing"
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_observed"] = (
        trusted_observability_gate.get("observed")
    )
    summary["release_scorecard_runtime_feedback_trusted_observability_threshold"] = (
        trusted_observability_gate.get("threshold")
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_observed_count"
    ] = int(trusted_observability_gate.get("observed_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
    ] = int(trusted_observability_gate.get("missing_count", 0) or 0)
    summary["release_scorecard_runtime_feedback_trusted_observability_record_count"] = int(
        trusted_observability_gate.get("record_count", 0) or 0
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
    ] = (
        bool(trusted_observability_gate.get("coverage_clear"))
        if "coverage_clear" in trusted_observability_gate
        else summary[
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        ]
        == 0
    )
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
    ] = _read_int_distribution(trusted_observability_gate, "evidence_type_distribution")
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] = _read_int_distribution(trusted_observability_gate, "missing_evidence_distribution")
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] = _read_int_distribution(
        trusted_observability_gate,
        "semantic_evidence_count_distribution",
    )
    trusted_trace_samples = _read_string_list(
        trusted_observability_gate,
        "trace_failure_samples",
    )
    trusted_trace_count = int(
        trusted_observability_gate.get("trace_failure_record_count", 0) or 0
    )
    if trusted_trace_count == 0 and trusted_trace_samples:
        trusted_trace_count = len(trusted_trace_samples)
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count"
    ] = trusted_trace_count
    summary[
        "release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples"
    ] = trusted_trace_samples
    summary["release_scorecard_runtime_feedback_trusted_observability_message"] = str(
        trusted_observability_gate.get("message")
        or trusted_observability_gate.get("reason")
        or ""
    )

    training_pack_gate = _gate_payload(
        operational_gates, "runtime_feedback_training_pack_trusted_observability"
    )
    training_pack_missing_evidence = _read_int_distribution(
        training_pack_gate,
        "missing_evidence_distribution",
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
    ] = str(training_pack_gate.get("status") or "missing")
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] = _read_int_distribution(training_pack_gate, "evidence_type_distribution")
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] = training_pack_missing_evidence
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count"
    ] = _distribution_total(training_pack_missing_evidence)
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] = (
        bool(training_pack_gate.get("coverage_clear"))
        if "coverage_clear" in training_pack_gate
        else not training_pack_missing_evidence
    )
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] = _read_int_distribution(training_pack_gate, "review_action_distribution")
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] = _read_int_distribution(
        training_pack_gate,
        "semantic_evidence_count_distribution",
    )
    training_pack_trace_samples = _read_string_list(
        training_pack_gate,
        "trace_failure_samples",
    )
    training_pack_trace_count = int(
        training_pack_gate.get("trace_failure_record_count", 0) or 0
    )
    if training_pack_trace_count == 0 and training_pack_trace_samples:
        training_pack_trace_count = len(training_pack_trace_samples)
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] = training_pack_trace_count
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] = training_pack_trace_samples
    summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
    ] = str(training_pack_gate.get("message") or training_pack_gate.get("reason") or "")

    collection_gap_gate = _gate_payload(
        operational_gates, "runtime_feedback_collection_gap"
    )
    collection_gap_blockers = [
        _humanize_governance_message(item)
        for item in _read_string_list(collection_gap_gate, "blockers")
    ]
    if not collection_gap_blockers:
        collection_gap_blockers = [
            _humanize_governance_message(item)
            for item in _read_string_list(summary, "runtime_feedback_gap_blockers")
        ]
    collection_gap_blocker_count = int(
        collection_gap_gate.get("blocker_count", 0)
        or release_summary.get("runtime_feedback_gap_blocker_count", 0)
        or summary.get("runtime_feedback_gap_blocker_count", 0)
        or 0
    )
    if collection_gap_blocker_count == 0 and collection_gap_blockers:
        collection_gap_blocker_count = len(collection_gap_blockers)
    collection_gap_status = str(collection_gap_gate.get("status") or "missing")
    if collection_gap_status == "missing" and collection_gap_blocker_count > 0:
        collection_gap_status = "review"
    collection_gap_message = _humanize_governance_message(
        collection_gap_gate.get("message") or collection_gap_gate.get("reason") or ""
    )
    if not collection_gap_message and collection_gap_blocker_count > 0:
        collection_gap_message = "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。"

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
        collection_gap_message
    )
    summary["release_scorecard_runtime_feedback_collection_gap_clear"] = bool(
        collection_gap_blocker_count == 0
        and collection_gap_status not in {"review", "fail", "failed", "block", "blocked"}
    )

    collection_workbook_summary = runtime_feedback_collection_workbook_summary or {}
    collection_plan = collection_workbook_summary.get("collection_plan", {})
    collection_plan = collection_plan if isinstance(collection_plan, dict) else {}
    summary["release_scorecard_runtime_feedback_collection_plan_requires_new_sessions"] = bool(
        collection_plan.get("requires_new_sessions", False)
    )
    summary[
        "release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count"
    ] = int(collection_plan.get("minimum_new_session_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions"
    ] = bool(collection_plan.get("requires_model_backed_sessions", False))
    summary[
        "release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count"
    ] = int(collection_plan.get("minimum_new_model_backed_session_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count"
    ] = int(collection_plan.get("queued_session_candidate_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count"
    ] = int(collection_plan.get("model_backed_queued_session_candidate_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count"
    ] = int(collection_plan.get("non_model_backed_queued_session_candidate_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_remaining_record_count"
    ] = int(collection_plan.get("remaining_record_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_remaining_preference_count"
    ] = int(collection_plan.get("remaining_preference_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_plan_remaining_revision_count"
    ] = int(collection_plan.get("remaining_revision_count", 0) or 0)
    summary["release_scorecard_runtime_feedback_collection_plan_needs_preference_labels"] = bool(
        collection_plan.get("needs_preference_labels", False)
    )
    summary["release_scorecard_runtime_feedback_collection_plan_needs_revision_labels"] = bool(
        collection_plan.get("needs_revision_labels", False)
    )
    summary[
        "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
    ] = int(collection_workbook_summary.get("planned_feedback_record_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
    ] = int(collection_workbook_summary.get("planned_preference_label_count", 0) or 0)
    summary[
        "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
    ] = int(collection_workbook_summary.get("planned_revision_label_count", 0) or 0)
    return _sanitize_release_scorecard_refresh_summary(summary)


def evaluation_report_path(filename: str) -> Path:
    return ROOT / "evaluation" / "reports" / filename


def _build_training_runtime_preflight_for_refresh() -> dict[str, object]:
    return build_training_runtime_preflight(
        python_command=os.environ.get("DLCV_PYTHON", DEFAULT_PYTHON_COMMAND),
        import_modules=list(DEFAULT_IMPORT_MODULES),
    )


def _resolve_model_backed_runtime_preflight_for_refresh(
    model_backed_runtime_preflight: dict[str, object] | None = None,
) -> dict[str, object]:
    if model_backed_runtime_preflight is not None:
        return _sanitize_model_backed_runtime_preflight_artifact(
            model_backed_runtime_preflight
        )
    return build_model_backed_runtime_preflight()


def _build_combined_training_preflight_for_refresh(output_path: Path) -> dict[str, object]:
    payload = build_preflight_report(
        ROOT / "modeling" / "configs" / "generated" / "combined" / "bundle_manifest.json",
        "chat",
        ROOT / "modeling" / "training" / "runs" / "nl_ir_pipeline_real",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def runtime_feedback_collection_workbook_manifest_path() -> Path:
    return (
        ROOT
        / "datasets"
        / "labels"
        / "runtime_feedback"
        / "runtime_feedback_collection_workbook_manifest.json"
    )


def project_readiness_runtime_feedback_export_refresh_kwargs(
    runtime_feedback_export_refresh_payload: dict[str, object] | None,
) -> dict[str, object]:
    if runtime_feedback_export_refresh_payload is not None:
        return {
            "runtime_feedback_export_refresh_payload": runtime_feedback_export_refresh_payload
        }
    return {
        "runtime_feedback_export_refresh_report_path": (
            ROOT
            / "modeling"
            / "reports"
            / "runtime-feedback-export-refresh-latest.json"
        )
    }


def sync_project_readiness_summary_from_release_scorecard(
    *,
    project_payload: dict[str, object],
    release_scorecard_payload: dict[str, object],
    project_readiness_report: Path | None = None,
) -> dict[str, object]:
    release_summary = release_scorecard_payload.get("summary", {})
    if not isinstance(release_summary, dict):
        return project_payload

    project_summary = project_payload.get("summary", {})
    if not isinstance(project_summary, dict):
        project_summary = {}
        project_payload["summary"] = project_summary

    changed = False
    for key in _PROJECT_READINESS_RELEASE_SCORECARD_SUMMARY_KEYS:
        if key not in release_summary:
            continue
        value = release_summary[key]
        if project_summary.get(key) == value:
            continue
        project_summary[key] = value
        changed = True

    if changed and project_readiness_report is not None:
        project_readiness_report.write_text(
            json.dumps(project_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return project_payload


def refresh_training_ops_assets(
    *,
    full_verify_report_path: Path | None = None,
    runtime_feedback_smoke_database_url: str | None = None,
    runtime_feedback_export_refresh_payload: dict[str, object] | None = None,
    model_backed_runtime_preflight: dict[str, object] | None = None,
) -> dict[str, object]:
    resolved_full_verify_report_path = full_verify_report_path or evaluation_report_path(
        "full-verify-latest.json"
    )
    runtime_feedback_dashboard = (
        ROOT / "modeling" / "reports" / "runtime-feedback-dashboard-latest.json"
    )
    runtime_feedback_gap_report = (
        ROOT / "modeling" / "reports" / "runtime-feedback-gap-report-latest.json"
    )
    runtime_feedback_training_pack = (
        ROOT / "modeling" / "reports" / "runtime-feedback-training-pack-latest.json"
    )
    training_data_report = ROOT / "modeling" / "reports" / "training-data-report-latest.json"
    holdout_review_dashboard = (
        ROOT / "modeling" / "reports" / "holdout-review-dashboard-latest.json"
    )
    real_holdout_review_sync_report = (
        ROOT / "modeling" / "reports" / "real-holdout-review-sync-latest.json"
    )
    real_holdout_rebased_validation_report = (
        ROOT / "modeling" / "reports" / "real-holdout-review-rebased-validation-latest.json"
    )
    real_holdout_current_review_path = (
        ROOT / "configs" / "evaluation" / "real_holdout_candidates.reviewed.current.json"
    )
    holdout_gap_report = ROOT / "modeling" / "reports" / "holdout-gap-report-latest.json"
    data_governance_report = ROOT / "modeling" / "reports" / "data-governance-report-latest.json"
    smoke_adapter_eval_report = (
        ROOT / "modeling" / "reports" / "understanding-adapter-eval-combined-smoke-dlcv.json"
    )
    fallback_adapter_eval_report = (
        ROOT / "modeling" / "reports" / "understanding-adapter-eval-combined.json"
    )
    smoke_adapter_eval_payload = _read_json(smoke_adapter_eval_report)
    adapter_eval_report = (
        smoke_adapter_eval_report
        if int(smoke_adapter_eval_payload.get("case_count", 0) or 0) >= 5
        else fallback_adapter_eval_report
    )
    training_execution_report = (
        ROOT / "modeling" / "reports" / "combined-training-execution-report-latest.json"
    )
    training_readiness_report = (
        ROOT / "modeling" / "reports" / "training-readiness-bundle-latest.json"
    )
    combined_training_preflight_report = (
        ROOT / "modeling" / "reports" / "nl-ir-training-preflight-combined.json"
    )
    project_readiness_report = (
        ROOT / "modeling" / "reports" / "project-readiness-report-latest.json"
    )
    release_scorecard_report = ROOT / "modeling" / "reports" / "release-scorecard-latest.json"
    insight_evidence_calibration_report = (
        ROOT / "modeling" / "reports" / "insight-evidence-calibration-latest.json"
    )
    model_route_calibration_report = (
        ROOT / "modeling" / "reports" / "model-route-calibration-latest.json"
    )
    real_holdout_rebased_preview = (
        ROOT / "configs" / "evaluation" / "real_holdout_candidates.reviewed.rebased-preview.json"
    )

    runtime_feedback_gap_payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=ROOT / "modeling" / "exports" / "sessions" / "session_manifest.json",
        session_nl_ir_path=ROOT / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl",
        feedback_path=ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl",
        feedback_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_manifest.json",
        preference_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_preference_manifest.json",
        revision_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_revision_manifest.json",
        output_path=runtime_feedback_gap_report,
    )
    _normalize_generated_artifacts(runtime_feedback_gap_report)
    runtime_feedback_collection_workbook_manifest = (
        RuntimeFeedbackCollectionWorkbookExporter().export(
            queue_path=runtime_feedback_gap_report.with_name(
                f"{runtime_feedback_gap_report.stem}.queue.csv"
            ),
            output_dir=ROOT / "datasets" / "labels" / "runtime_feedback",
        )
    )
    runtime_feedback_collection_workbook_manifest = _project_relative_artifact_payload(
        runtime_feedback_collection_workbook_manifest
    )
    _normalize_generated_artifacts(runtime_feedback_collection_workbook_manifest_path())
    RuntimeFeedbackDashboardBuilder().build(
        feedback_path=ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl",
        feedback_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_manifest.json",
        preference_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_preference.jsonl",
        preference_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_preference_manifest.json",
        revision_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_revision_manifest.json",
        collection_workbook_manifest_path=runtime_feedback_collection_workbook_manifest_path(),
        output_path=runtime_feedback_dashboard,
    )
    _normalize_generated_artifacts(runtime_feedback_dashboard)
    RuntimeFeedbackTrainingPackBuilder().build(
        feedback_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_manifest.json",
        preference_dataset_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_preference.jsonl",
        preference_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_preference_manifest.json",
        revision_dataset_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_revision.jsonl",
        revision_manifest_path=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "runtime_feedback_revision_manifest.json",
        runtime_dashboard_path=runtime_feedback_dashboard,
        output_path=runtime_feedback_training_pack,
        output_dataset_dir=ROOT / "modeling" / "exports" / "runtime_feedback" / "training_pack",
    )
    _normalize_generated_artifacts(
        runtime_feedback_training_pack,
        ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "training_pack"
        / "runtime_feedback_training_pack_manifest.json",
    )
    CombinedTrainingExportBuilder().build(
        base_exports_dir=ROOT / "modeling" / "exports",
        enterprise_exports_dir=ROOT / "modeling" / "exports" / "demo_enterprise",
        runtime_feedback_training_pack_dir=ROOT
        / "modeling"
        / "exports"
        / "runtime_feedback"
        / "training_pack",
        output_dir=ROOT / "modeling" / "exports" / "combined",
    )
    TrainingDataReportBuilder().build(
        exports_dir=ROOT / "modeling" / "exports",
        session_exports_dir=ROOT / "modeling" / "exports" / "sessions",
        runtime_feedback_exports_dir=ROOT / "modeling" / "exports" / "runtime_feedback",
        demo_enterprise_exports_dir=ROOT / "modeling" / "exports" / "demo_enterprise",
        combined_exports_dir=ROOT / "modeling" / "exports" / "combined",
        evaluation_dir=ROOT / "configs" / "evaluation",
        output_path=training_data_report,
    )
    _normalize_generated_artifacts(training_data_report)
    RealHoldoutContextCleanupQueueExporter().export(
        candidates_path=ROOT / "configs" / "evaluation" / "real_holdout_candidates.json",
        output_dir=ROOT / "datasets" / "labels" / "real_holdout",
    )
    _normalize_generated_artifacts(
        ROOT
        / "datasets"
        / "labels"
        / "real_holdout"
        / "real_holdout_context_cleanup_queue_manifest.json",
    )
    RealHoldoutContextCleanupSuggestionBuilder().build(
        queue_path=ROOT
        / "datasets"
        / "labels"
        / "real_holdout"
        / "real_holdout_context_cleanup_queue.csv",
        output_dir=ROOT / "datasets" / "labels" / "real_holdout",
    )
    _normalize_generated_artifacts(
        ROOT
        / "datasets"
        / "labels"
        / "real_holdout"
        / "real_holdout_context_cleanup_suggestions_manifest.json",
    )
    RealHoldoutReviewSynchronizer().analyze(
        candidates_path=ROOT / "configs" / "evaluation" / "real_holdout_candidates.json",
        reviewed_path=ROOT / "configs" / "evaluation" / "real_holdout_candidates.reviewed.json",
        report_output_path=real_holdout_review_sync_report,
        output_reviewed_path=ROOT
        / "configs"
        / "evaluation"
        / "real_holdout_candidates.reviewed.sync-preview.json",
    )
    _normalize_generated_artifacts(
        real_holdout_review_sync_report,
        ROOT
        / "configs"
        / "evaluation"
        / "real_holdout_candidates.reviewed.sync-preview.json",
    )
    RealHoldoutReviewPoolRebuilder().rebuild(
        sync_preview_path=ROOT
        / "configs"
        / "evaluation"
        / "real_holdout_candidates.reviewed.sync-preview.json",
        output_path=real_holdout_rebased_preview,
    )
    _normalize_generated_artifacts(real_holdout_rebased_preview)
    RealHoldoutCurrentReviewPoolMaterializer().materialize(
        rebased_preview_path=real_holdout_rebased_preview,
        output_path=real_holdout_current_review_path,
    )
    _normalize_generated_artifacts(real_holdout_current_review_path)
    HoldoutReviewValidator().validate(
        real_holdout_current_review_path,
        output_path=real_holdout_rebased_validation_report,
    )
    _normalize_generated_artifacts(real_holdout_rebased_validation_report)
    HoldoutReviewWorkbookExporter().export(
        reviewed_path=real_holdout_current_review_path,
        output_dir=ROOT / "datasets" / "labels" / "real_holdout",
        output_stem="real_holdout_current_review_workbook",
    )
    _normalize_generated_artifacts(
        ROOT
        / "datasets"
        / "labels"
        / "real_holdout"
        / "real_holdout_current_review_workbook_manifest.json",
    )
    HoldoutReviewDashboardBuilder().build(
        real_validation_path=ROOT
        / "modeling"
        / "reports"
        / "real-holdout-review-validation-latest.json",
        demo_validation_path=ROOT
        / "modeling"
        / "reports"
        / "demo-enterprise-holdout-review-validation-latest.json",
        real_workbook_manifest_path=ROOT
        / "data"
        / "labels"
        / "real_holdout"
        / "real_holdout_review_workbook_manifest.json",
        demo_workbook_manifest_path=ROOT
        / "data"
        / "labels"
        / "demo_enterprise_holdout"
        / "demo_enterprise_holdout_review_workbook_manifest.json",
        real_current_workbook_manifest_path=ROOT
        / "data"
        / "labels"
        / "real_holdout"
        / "real_holdout_current_review_workbook_manifest.json",
        real_rebased_validation_path=real_holdout_rebased_validation_report,
        real_cleanup_queue_manifest_path=ROOT
        / "data"
        / "labels"
        / "real_holdout"
        / "real_holdout_context_cleanup_queue_manifest.json",
        real_cleanup_suggestion_manifest_path=ROOT
        / "data"
        / "labels"
        / "real_holdout"
        / "real_holdout_context_cleanup_suggestions_manifest.json",
        real_sync_report_path=real_holdout_review_sync_report,
        real_rebased_preview_path=real_holdout_rebased_preview,
        output_path=holdout_review_dashboard,
    )
    _normalize_generated_artifacts(holdout_review_dashboard)
    holdout_gap_payload = HoldoutGapReportBuilder().build(
        session_manifest_path=ROOT / "modeling" / "exports" / "sessions" / "session_manifest.json",
        session_nl_ir_path=ROOT / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl",
        real_candidates_path=ROOT / "configs" / "evaluation" / "real_holdout_candidates.json",
        real_reviewed_path=ROOT
        / "configs"
        / "evaluation"
        / "real_holdout_candidates.reviewed.json",
        demo_reviewed_path=ROOT
        / "configs"
        / "evaluation"
        / "demo_enterprise_holdout_candidates.reviewed.json",
        real_dataset_path=ROOT / "configs" / "evaluation" / "real_shadow_holdout.json",
        demo_dataset_path=ROOT / "configs" / "evaluation" / "demo_enterprise_shadow_holdout.json",
        session_export_database_url=runtime_feedback_smoke_database_url,
        output_path=holdout_gap_report,
    )
    _normalize_generated_artifacts(holdout_gap_report)
    DataGovernanceReportBuilder().build(
        training_data_report_path=training_data_report,
        mapping_validation_report_path=ROOT
        / "modeling"
        / "reports"
        / "demo-enterprise-mapping-validation-latest.json",
        real_holdout_review_validation_path=ROOT
        / "modeling"
        / "reports"
        / "real-holdout-review-validation-latest.json",
        demo_holdout_review_validation_path=ROOT
        / "modeling"
        / "reports"
        / "demo-enterprise-holdout-review-validation-latest.json",
        real_holdout_manifest_path=ROOT
        / "configs"
        / "evaluation"
        / "real_shadow_holdout_manifest.json",
        real_holdout_dataset_path=ROOT / "configs" / "evaluation" / "real_shadow_holdout.json",
        demo_holdout_manifest_path=ROOT
        / "configs"
        / "evaluation"
        / "demo_enterprise_shadow_holdout_manifest.json",
        demo_holdout_dataset_path=ROOT
        / "configs"
        / "evaluation"
        / "demo_enterprise_shadow_holdout.json",
        contracts_dir=ROOT / "datasets" / "manifests" / "contracts",
        output_path=data_governance_report,
    )
    _normalize_generated_artifacts(data_governance_report)
    TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=ROOT
        / "modeling"
        / "training"
        / "runs"
        / "nl_ir_pipeline_combined_smoke_dlcv"
        / "pipeline_manifest.json",
        output_path=training_execution_report,
        run_label="combined_smoke_dlcv",
    )
    _normalize_generated_artifacts(training_execution_report)
    _build_combined_training_preflight_for_refresh(combined_training_preflight_report)
    _normalize_generated_artifacts(combined_training_preflight_report)
    TrainingReadinessBundleBuilder().build(
        preflight_report_path=combined_training_preflight_report,
        launch_bundle_path=ROOT
        / "modeling"
        / "training"
        / "runs"
        / "nl_ir_training_launch_bundle_combined"
        / "launch_bundle.json",
        adapter_eval_path=adapter_eval_report,
        training_execution_report_path=training_execution_report,
        runtime_feedback_pack_path=runtime_feedback_training_pack,
        output_path=training_readiness_report,
    )
    _normalize_generated_artifacts(training_readiness_report)
    project_payload = ProjectReadinessReportBuilder().build(
        full_verify_report_path=resolved_full_verify_report_path,
        training_readiness_bundle_path=training_readiness_report,
        data_governance_report_path=data_governance_report,
        holdout_review_dashboard_path=holdout_review_dashboard,
        runtime_feedback_dashboard_path=runtime_feedback_dashboard,
        runtime_feedback_gap_report_path=runtime_feedback_gap_report,
        **project_readiness_runtime_feedback_export_refresh_kwargs(
            runtime_feedback_export_refresh_payload
        ),
        output_path=project_readiness_report,
    )
    _normalize_generated_artifacts(project_readiness_report)
    training_runtime_preflight = _build_training_runtime_preflight_for_refresh()
    model_backed_runtime_preflight = _resolve_model_backed_runtime_preflight_for_refresh(
        model_backed_runtime_preflight
    )
    release_scorecard_payload = ReleaseScorecardBuilder().build(
        full_verify_report_path=resolved_full_verify_report_path,
        synthetic_eval_report_path=evaluation_report_path("suite-latest.json"),
        demo_enterprise_eval_report_path=evaluation_report_path(
            "demo-enterprise-eval-latest.json"
        ),
        real_holdout_eval_report_path=evaluation_report_path(
            "real-holdout-eval-latest.json"
        ),
        demo_holdout_eval_report_path=evaluation_report_path(
            "demo-enterprise-holdout-eval-latest.json"
        ),
        data_governance_report_path=data_governance_report,
        holdout_review_dashboard_path=holdout_review_dashboard,
        holdout_gap_report_path=holdout_gap_report,
        project_readiness_report_path=project_readiness_report,
        runtime_feedback_smoke_database_url=runtime_feedback_smoke_database_url,
        runtime_feedback_model_backed_preflight=model_backed_runtime_preflight,
        training_runtime_preflight=training_runtime_preflight,
        output_path=release_scorecard_report,
    )
    _normalize_generated_artifacts(release_scorecard_report)
    release_scorecard_payload = _project_relative_artifact_payload(
        release_scorecard_payload
    )
    project_payload = sync_project_readiness_summary_from_release_scorecard(
        project_payload=project_payload,
        release_scorecard_payload=release_scorecard_payload,
        project_readiness_report=project_readiness_report,
    )
    _normalize_generated_artifacts(project_readiness_report)
    project_payload = _project_relative_artifact_payload(project_payload)
    insight_evidence_calibration_payload = InsightEvidenceCalibrationBuilder().build(
        dataset_path=ROOT / "configs" / "evaluation" / "insight_evidence_calibration.json",
        output_path=insight_evidence_calibration_report,
    )
    _normalize_generated_artifacts(insight_evidence_calibration_report)
    model_route_calibration_payload = ModelRouteCalibrationBuilder().build(
        dataset_path=ROOT / "configs" / "evaluation" / "model_route_calibration.json",
        output_path=model_route_calibration_report,
    )
    report_paths = {
        "runtime_feedback_dashboard": runtime_feedback_dashboard,
        "runtime_feedback_gap_report": runtime_feedback_gap_report,
        "runtime_feedback_training_pack": runtime_feedback_training_pack,
        "training_data_report": training_data_report,
        "holdout_review_dashboard": holdout_review_dashboard,
        "real_holdout_review_sync_report": real_holdout_review_sync_report,
        "real_holdout_rebased_validation_report": real_holdout_rebased_validation_report,
        "holdout_gap_report": holdout_gap_report,
        "data_governance_report": data_governance_report,
        "training_execution_report": training_execution_report,
        "training_readiness_report": training_readiness_report,
        "project_readiness_report": project_readiness_report,
        "release_scorecard_report": release_scorecard_report,
        "insight_evidence_calibration_report": insight_evidence_calibration_report,
        "model_route_calibration_report": model_route_calibration_report,
    }
    _normalize_generated_artifacts(model_route_calibration_report)
    for report_kind, path in report_paths.items():
        stamp_report_metadata(path, report_kind=report_kind)
    _normalize_generated_artifacts(*report_paths.values())
    payload = {
        "runtime_feedback_dashboard": str(runtime_feedback_dashboard),
        **runtime_feedback_gap_artifact_paths(runtime_feedback_gap_report),
        "runtime_feedback_collection_workbook_manifest": str(
            runtime_feedback_collection_workbook_manifest_path()
        ),
        "runtime_feedback_training_pack": str(runtime_feedback_training_pack),
        "training_data_report": str(training_data_report),
        "holdout_review_dashboard": str(holdout_review_dashboard),
        "real_holdout_review_sync_report": str(real_holdout_review_sync_report),
        "real_holdout_rebased_validation_report": str(real_holdout_rebased_validation_report),
        "real_holdout_current_review_path": str(real_holdout_current_review_path),
        "real_holdout_cleanup_suggestions_manifest": str(
            ROOT
            / "data"
            / "labels"
            / "real_holdout"
            / "real_holdout_context_cleanup_suggestions_manifest.json"
        ),
        "holdout_gap_report": str(holdout_gap_report),
        "data_governance_report": str(data_governance_report),
        "training_execution_report": str(training_execution_report),
        "training_readiness_report": str(training_readiness_report),
        "project_readiness_report": str(project_readiness_report),
        "release_scorecard_report": str(release_scorecard_report),
        "insight_evidence_calibration_report": str(insight_evidence_calibration_report),
        "model_route_calibration_report": str(model_route_calibration_report),
        "training_runtime_preflight": training_runtime_preflight,
        "model_backed_runtime_preflight": model_backed_runtime_preflight,
        "summary": build_training_ops_refresh_summary(
            project_payload=project_payload,
            release_scorecard_payload=release_scorecard_payload,
            runtime_feedback_collection_workbook_summary=runtime_feedback_collection_workbook_manifest,
        ),
        "runtime_feedback_gap_summary": runtime_feedback_gap_payload.get("summary", {}),
        "runtime_feedback_collection_workbook_summary": runtime_feedback_collection_workbook_manifest,
        "release_scorecard_summary": release_scorecard_payload.get("summary", {}),
        "holdout_gap_summary": holdout_gap_payload.get("summary", {}),
        "insight_evidence_calibration_summary": insight_evidence_calibration_payload.get(
            "summary", {}
        ),
        "model_route_calibration_summary": model_route_calibration_payload.get("summary", {}),
    }
    return _sanitize_training_ops_refresh_artifact_payload(payload)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Refresh training, feedback and governance assets without requiring a live system DB."
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "training-ops-refresh-latest.json"),
        help="Where to write a JSON summary of refreshed assets.",
    )
    parser.add_argument(
        "--full-verify-report",
        default=str(evaluation_report_path("full-verify-latest.json")),
        help="Full verification report to use when rebuilding project readiness and release scorecard.",
    )
    parser.add_argument(
        "--runtime-feedback-smoke-database-url",
        default=None,
        help=(
            "Optional sqlite system DB URL to thread into the release scorecard's "
            "model-backed runtime feedback recommendation."
        ),
    )
    args = parser.parse_args()

    payload = refresh_training_ops_assets(
        full_verify_report_path=Path(args.full_verify_report),
        runtime_feedback_smoke_database_url=args.runtime_feedback_smoke_database_url,
    )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    stamp_report_metadata(output_path, report_kind="training_ops_refresh_report")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
