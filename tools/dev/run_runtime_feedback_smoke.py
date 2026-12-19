# ruff: noqa: E402

"""验证 query-session 反馈采集、导出与下游治理刷新链路。

该脚本通过真实 FastAPI route 创建查询会话、审批执行、提交反馈，并可选刷新
runtime feedback / preference / revision / training ops 产物；用于把运行反馈
采集缺口从“手工提示”推进到可重复执行的本地验证闭环。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "apps" / "api"
DEFAULT_SYSTEM_DB_PATH = ROOT / "runtime" / "runtime-feedback-smoke-system.db"
DEFAULT_REFERENCE_DATE = "2026-03-10"
DEFAULT_REFRESH_OUTPUT_PATH = (
    ROOT / "modeling" / "reports" / "runtime-feedback-export-refresh-latest.json"
)
NON_MODEL_BACKED_PROVIDERS = {"heuristic", "heuristic_fast_path", "fallback", "unknown", ""}
RUNTIME_FEEDBACK_SMOKE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)
MODEL_BACKED_PREFLIGHT_PUBLIC_KEYS = frozenset(
    {
        "ready",
        "backend_mode",
        "local_configured",
        "local_reachable",
        "local_model",
        "local_selected_model_available",
        "local_project_ready",
        "local_supports_chat_completions",
        "remote_api_configured",
        "remote_api_reachable",
        "remote_api_http_status_code",
        "remote_api_error_code",
        "message",
        "remediation_hint",
    }
)

QUESTION_SOURCE = "embedded_demo_retail_v1"
QUESTION_BANK = [
    "上个月各门店营收和毛利对比如何",
    "上个月各门店营收怎么样",
    "最近7天各品类营收趋势怎么样",
    "最近30天门店毛利率排名",
    "上个月客单价和订单数变化如何",
    "最近30天各门店订单数对比",
    "上个月服装品类营收和毛利怎么样",
    "最近7天门店营收趋势",
    "上个月各品类毛利率对比",
    "最近30天客单价最高的门店有哪些",
    "上个月营收最高的品类是什么",
    "最近7天订单数最多的门店",
    "上个月各门店毛利排名",
    "上个月各门店订单数排名",
    "上个月各门店客单价排名",
    "上个月各品类营收排名",
    "上个月各品类毛利排名",
    "上个月各品类订单数排名",
    "上个月各品类客单价排名",
    "上个月各品类毛利率排名",
    "2026年2月各门店营收对比",
    "2026年2月各门店毛利对比",
    "2026年2月各门店订单数对比",
    "2026年2月各门店毛利率对比",
    "2026年2月各门店客单价对比",
    "2026年2月各品类营收对比",
    "2026年2月各品类毛利对比",
    "2026年2月各品类订单数对比",
    "2026年2月各品类毛利率对比",
    "2026年2月各品类客单价对比",
    "2026年1月各门店营收对比",
    "2026年1月各门店毛利对比",
    "2026年1月各门店订单数对比",
    "2026年1月各门店毛利率对比",
    "2026年1月各门店客单价对比",
    "2026年1月各品类营收对比",
    "2026年1月各品类毛利对比",
    "2026年1月各品类订单数对比",
    "2026年1月各品类毛利率对比",
    "2026年1月各品类客单价对比",
    "2026年2月朝阳店营收和毛利是多少",
    "2026年2月海淀店营收和毛利是多少",
    "2026年2月通州店营收和毛利是多少",
    "2026年2月服装品类在各门店的营收和毛利对比",
    "2026年2月食品品类在各门店的营收和毛利对比",
    "2026年2月日化品类在各门店的营收和毛利对比",
    "2026年2月每日营收趋势",
    "2026年2月每日订单数趋势",
    "2026年2月每日毛利趋势",
]

POSITIVE_COMMENTS = [
    "结果可作为经营复盘依据，图表和洞察都清楚。",
    "指标口径符合预期，可以保留当前回答。",
    "查询结果稳定，适合进入反馈训练样本。",
    "图表表达清晰，便于向业务同步。",
]

NEGATIVE_COMMENTS = [
    "希望结果解释更聚焦关键差异，需要修订回答。",
    "图表默认选择还不够直观，需要调整展示方式。",
    "审批后等待体验偏长，需要优化工作流提示。",
    "洞察建议还可以更可行动，需要补充业务解释。",
]


@dataclass(frozen=True)
class RuntimeImports:
    app: Any
    test_client: Any
    analyst_headers: dict[str, str]
    build_query_fixture: Any
    session_local: Any
    feedback_exporter: Any
    refresh_assets_from_db: Any


class ModelBackedRuntimePreflightError(RuntimeError):
    def __init__(self, message: str, *, preflight: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.preflight = dict(preflight or {})


def questions_for_collection(target_records: int, *, offset: int = 0) -> list[str]:
    unique_questions = list(dict.fromkeys(QUESTION_BANK))
    if len(unique_questions) != len(QUESTION_BANK):
        raise ValueError(f"{QUESTION_SOURCE} must contain only unique questions")
    if offset < 0:
        raise ValueError("Question collection offset must be >= 0")
    if offset + target_records > len(unique_questions):
        raise ValueError(
            f"Requested {target_records} records at offset {offset} but {QUESTION_SOURCE} "
            f"contains only {len(unique_questions)} unique questions"
        )
    return unique_questions[offset : offset + target_records]


def ensure_python_paths() -> None:
    for path in (ROOT, API_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def _default_system_database_url() -> str:
    DEFAULT_SYSTEM_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_SYSTEM_DB_PATH.as_posix()}"


def configure_environment(
    *,
    system_database_url: str | None,
    use_current_system_db: bool,
    default_llm_backend: str | None = "heuristic",
) -> str:
    if system_database_url:
        effective_url = system_database_url
        os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] = effective_url
    elif use_current_system_db and os.environ.get("INSIGHTSQL_SYSTEM_DATABASE_URL"):
        effective_url = str(os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"])
    else:
        effective_url = _default_system_database_url()
        os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] = effective_url

    os.environ.setdefault("INSIGHTSQL_APP_ENV", "development")
    if default_llm_backend is not None:
        os.environ.setdefault("INSIGHTSQL_LLM_BACKEND", default_llm_backend)
    os.environ.setdefault("INSIGHTSQL_EVENT_BROKER_BACKEND", "memory")
    os.environ.setdefault("INSIGHTSQL_SCHEDULER_ENABLED", "false")
    os.environ.setdefault("INSIGHTSQL_SCHEDULER_MODE", "thread")
    os.environ.setdefault("INSIGHTSQL_RATE_LIMIT_ENABLED", "false")
    os.environ.setdefault("INSIGHTSQL_REFERENCE_DATE", DEFAULT_REFERENCE_DATE)
    return effective_url


def safe_system_database_url(database_url: str | None) -> str | None:
    value = str(database_url or "").strip()
    if value.startswith("sqlite:///"):
        return value
    return None


def redacted_system_database_url(database_url: str | None) -> str | None:
    value = str(database_url or "").strip()
    if not value:
        return None
    try:
        from sqlalchemy.engine import make_url

        return make_url(value).render_as_string(hide_password=True)
    except Exception:
        return re.sub(r"(://[^:/@\s]+:)[^@\s/]+(@)", r"\1***\2", value)


def redact_diagnostic_text(value: Any) -> str:
    redacted = str(value or "").strip()
    for pattern in RUNTIME_FEEDBACK_SMOKE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:runtime_feedback_smoke_secret]", redacted)
    return redacted


def public_model_backed_preflight_diagnostics(error: BaseException) -> dict[str, Any]:
    raw_preflight = getattr(error, "preflight", None)
    if not isinstance(raw_preflight, dict):
        return {
            "ready": False,
            "error_type": type(error).__name__,
            "message": redact_diagnostic_text(error),
        }

    diagnostics: dict[str, Any] = {
        "ready": False,
        "error_type": type(error).__name__,
    }
    for key in sorted(MODEL_BACKED_PREFLIGHT_PUBLIC_KEYS):
        if key not in raw_preflight:
            continue
        value = raw_preflight[key]
        diagnostics[key] = (
            redact_diagnostic_text(value)
            if key in {"message", "remediation_hint"}
            else value
        )
    diagnostics.setdefault("message", redact_diagnostic_text(error))
    return diagnostics


def ensure_model_backed_runtime_ready(
    *,
    settings: Any,
    local_status_provider: Callable[[], Any],
    remote_status_provider: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    ensure_python_paths()

    from evaluation.workflows.refresh_training_ops_assets import (
        build_model_backed_runtime_preflight,
    )

    preflight = build_model_backed_runtime_preflight(
        settings=settings,
        local_status_provider=local_status_provider,
        remote_status_provider=remote_status_provider,
    )
    backend_mode = str(preflight.get("backend_mode") or "")
    local_status_message = str(preflight.get("message") or "")

    if backend_mode == "heuristic":
        raise ModelBackedRuntimePreflightError(
            "--require-model-backed requires INSIGHTSQL_LLM_BACKEND to be local, api, "
            "or local_api; current backend is heuristic.",
            preflight=preflight,
        )
    if backend_mode == "api" and not bool(preflight.get("ready")):
        if bool(preflight.get("remote_api_configured")):
            raise ModelBackedRuntimePreflightError(
                "--require-model-backed requires the configured remote API profile "
                "to be reachable in api mode. Check INSIGHTSQL_API_* credentials, "
                "account quota, and model authorization, or switch "
                "INSIGHTSQL_LLM_BACKEND to local/local_api for local model collection. "
                f"Preflight status: {local_status_message}",
                preflight=preflight,
            )
        raise ModelBackedRuntimePreflightError(
            "--require-model-backed requires a configured remote API profile or a "
            "reachable local model provider for api mode. Set INSIGHTSQL_API_BASE_URL "
            "and INSIGHTSQL_API_MODEL, or start the configured local LLM service. "
            f"Preflight status: {local_status_message}",
            preflight=preflight,
        )
    if backend_mode == "local" and not bool(preflight.get("ready")):
        raise ModelBackedRuntimePreflightError(
            "--require-model-backed requires a reachable local model provider for "
            f"local mode; current local status: {local_status_message}",
            preflight=preflight,
        )
    if backend_mode == "local_api" and not bool(preflight.get("ready")):
        raise ModelBackedRuntimePreflightError(
            "--require-model-backed requires at least one model-backed provider for "
            f"local_api mode; current provider status: {local_status_message}",
            preflight=preflight,
        )
    if backend_mode not in {"api", "local", "local_api"}:
        raise ModelBackedRuntimePreflightError(
            f"--require-model-backed does not support backend mode {backend_mode!r}.",
            preflight=preflight,
        )
    return dict(preflight)


def run_model_backed_runtime_preflight() -> dict[str, Any]:
    ensure_python_paths()

    from app.core.config import get_settings
    from app.infrastructure.llm.local import LocalLLMService

    return ensure_model_backed_runtime_ready(
        settings=get_settings(),
        local_status_provider=lambda: LocalLLMService().get_status(),
    )


def load_runtime_imports() -> RuntimeImports:
    ensure_python_paths()

    from evaluation.feedback.export_runtime_feedback import RuntimeFeedbackExporter
    from evaluation.feedback.refresh_runtime_feedback_assets import (
        refresh_runtime_feedback_assets_from_db,
    )

    from app.core.database import SessionLocal
    from app.main import app
    from tests.unit.api.test_query_api import ANALYST_HEADERS, build_query_fixture
    from tests.utils.client import TestClient

    return RuntimeImports(
        app=app,
        test_client=TestClient,
        analyst_headers=ANALYST_HEADERS,
        build_query_fixture=build_query_fixture,
        session_local=SessionLocal,
        feedback_exporter=RuntimeFeedbackExporter,
        refresh_assets_from_db=refresh_runtime_feedback_assets_from_db,
    )


def _read_mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_string(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _read_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _result_quality_warning_labels(warning_codes: list[str]) -> list[str]:
    if not warning_codes:
        return []
    ensure_python_paths()
    from app.models.constants import RESULT_QUALITY_WARNING_LABELS

    return [RESULT_QUALITY_WARNING_LABELS.get(code, code) for code in warning_codes]


def _build_result_quality_context(session_payload: dict[str, Any] | None) -> dict[str, Any]:
    session_payload = _read_mapping(session_payload)
    follow_up_context = _read_mapping(session_payload.get("follow_up_context"))
    result_quality = _read_mapping(follow_up_context.get("result_quality"))
    visualization = _read_mapping(result_quality.get("visualization"))
    insight = _read_mapping(result_quality.get("insight"))
    warning_codes = sorted(
        set(
            _read_string_list(visualization.get("warning_codes"))
            + _read_string_list(insight.get("warning_codes"))
        )
    )
    visualization_status = _read_string(visualization.get("coverage_status"))
    insight_status = _read_string(insight.get("coverage_status"))
    observed = bool(visualization or insight)
    needs_review = bool(
        warning_codes
        or visualization_status == "needs_review"
        or insight_status == "needs_review"
    )
    return {
        "observed": observed,
        "needs_review": needs_review,
        "warning_codes": warning_codes,
        "warning_labels": _result_quality_warning_labels(warning_codes),
    }


def _attach_result_quality_context(
    ui_context: dict[str, Any],
    *,
    session_payload: dict[str, Any] | None,
) -> None:
    result_quality = _build_result_quality_context(session_payload)
    if not result_quality["observed"]:
        return
    ui_context["result_quality_observed"] = True
    ui_context["result_quality_needs_review"] = bool(result_quality["needs_review"])
    ui_context["result_quality_warning_codes"] = list(result_quality["warning_codes"])
    ui_context["result_quality_warning_labels"] = list(result_quality["warning_labels"])
    if result_quality["needs_review"]:
        ui_context.setdefault(
            "result_quality_review_action",
            {
                "key": "result_quality_review",
                "target": "runtime_feedback_smoke",
                "source": "runtime_feedback_smoke",
            },
        )


def feedback_payload(
    index: int,
    *,
    negative_records: int,
    session_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    is_negative = index < negative_records
    if is_negative:
        feedback_type = ["workflow", "visualization_preference", "result_quality"][index % 3]
        tags = ["runtime", "revision", "workflow"]
        ui_context: dict[str, Any] = {
            "page": "query_workbench",
            "source": "runtime_feedback_smoke",
            "collection_mode": "batch_smoke",
        }
        if feedback_type == "visualization_preference":
            tags = ["runtime", "revision", "visual_override"]
            ui_context["visualization_overrides"] = [
                {"chart_key": "main", "chart_type": "bar"}
            ]
        _attach_result_quality_context(ui_context, session_payload=session_payload)
        return {
            "feedback_type": feedback_type,
            "helpful": False,
            "rating": 2 if index % 2 == 0 else 3,
            "comment": NEGATIVE_COMMENTS[index % len(NEGATIVE_COMMENTS)],
            "tags": tags,
            "ui_context": ui_context,
        }

    positive_index = index - negative_records
    feedback_type = ["result_quality", "visualization_preference", "workflow"][
        positive_index % 3
    ]
    tags = ["runtime", "accepted"]
    ui_context = {
        "page": "query_workbench",
        "source": "runtime_feedback_smoke",
        "collection_mode": "batch_smoke",
    }
    if feedback_type == "visualization_preference":
        tags = ["runtime", "accepted", "visual_override"]
        ui_context["visualization_overrides"] = [{"chart_key": "main", "chart_type": "bar"}]
    _attach_result_quality_context(ui_context, session_payload=session_payload)
    return {
        "feedback_type": feedback_type,
        "helpful": True,
        "rating": 4 if positive_index % 2 == 0 else 5,
        "comment": POSITIVE_COMMENTS[positive_index % len(POSITIVE_COMMENTS)],
        "tags": tags,
        "ui_context": ui_context,
    }


def understanding_provider(session_payload: dict[str, Any]) -> str:
    trace = session_payload.get("understanding_trace")
    if isinstance(trace, dict):
        provider = trace.get("provider")
        if isinstance(provider, str) and provider.strip():
            return provider.strip()
    return "unknown"


def require_model_backed_provider(*, provider: str, session_id: str) -> None:
    if provider not in NON_MODEL_BACKED_PROVIDERS:
        return
    raise RuntimeError(
        "Expected model-backed query session before collecting runtime feedback, "
        f"but session {session_id} used provider={provider or 'unknown'}."
    )


def collect_runtime_feedback(
    *,
    imports: RuntimeImports,
    target_records: int,
    negative_records: int,
    require_model_backed: bool,
    session_only: bool = False,
    question_offset: int = 0,
) -> dict[str, Any]:
    collected: list[dict[str, Any]] = []
    submitted_feedback_count = 0
    questions = questions_for_collection(target_records, offset=question_offset)
    with imports.test_client(imports.app) as client:
        datasource = imports.build_query_fixture(client)
        for index, question in enumerate(questions):
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": question},
                headers=imports.analyst_headers,
            )
            session_response.raise_for_status()
            session = session_response.json()
            completed = session
            if session.get("status") != "completed":
                approve_response = client.post(
                    f"/api/query-sessions/{session['id']}/approval-decisions",
                    json={"approved": True},
                    headers=imports.analyst_headers,
                )
                approve_response.raise_for_status()
                completed = approve_response.json()
            if completed.get("status") != "completed":
                raise RuntimeError(
                    f"session {session['id']} ended as {completed.get('status')}, expected completed"
                )
            provider = understanding_provider(completed)
            if require_model_backed:
                require_model_backed_provider(
                    provider=provider,
                    session_id=str(session["id"]),
                )

            feedback: dict[str, Any] | None = None
            if not session_only:
                feedback_response = client.post(
                    f"/api/query-sessions/{session['id']}/feedback",
                    json=feedback_payload(
                        index,
                        negative_records=negative_records,
                        session_payload=completed,
                    ),
                    headers=imports.analyst_headers,
                )
                feedback_response.raise_for_status()
                feedback = feedback_response.json()
                submitted_feedback_count += 1
            collected.append(
                {
                    "session_id": session["id"],
                    "feedback_id": feedback["id"] if feedback is not None else None,
                    "question": question,
                    "feedback_type": feedback["feedback_type"] if feedback is not None else None,
                    "helpful": feedback["helpful"] if feedback is not None else None,
                    "rating": feedback.get("rating") if feedback is not None else None,
                    "status": completed.get("status"),
                    "provider": provider,
                    "feedback_submitted": feedback is not None,
                }
            )
    return {
        "collected": collected,
        "collected_session_count": len(collected),
        "submitted_feedback_count": submitted_feedback_count,
        "session_only": session_only,
        "question_source": QUESTION_SOURCE,
        "available_question_count": len(QUESTION_BANK),
        "unique_question_count": len({item["question"] for item in collected}),
        "question_offset": question_offset,
    }


def export_feedback(imports: RuntimeImports) -> dict[str, Any]:
    db = imports.session_local()
    try:
        output = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
        return imports.feedback_exporter().export(db=db, output_path=output)
    finally:
        db.close()


def refresh_assets(imports: RuntimeImports) -> dict[str, Any]:
    db = imports.session_local()
    try:
        return imports.refresh_assets_from_db(db)
    finally:
        db.close()


def write_refresh_summary(refresh_payload: dict[str, Any], output_path: Path) -> str:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(refresh_payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(output_path)


def model_backed_preflight_failure_payload(
    *,
    system_database_url: str,
    target_records: int,
    negative_records: int,
    error: BaseException,
) -> dict[str, Any]:
    error_message = redact_diagnostic_text(error)
    preflight_diagnostics = public_model_backed_preflight_diagnostics(error)
    return {
        "ok": False,
        "stage": "model_backed_runtime_preflight",
        "system_database_url": safe_system_database_url(system_database_url),
        "system_database_url_redacted": redacted_system_database_url(system_database_url),
        "target_records": target_records,
        "negative_records": negative_records,
        "collected_record_count": 0,
        "collected": [],
        "model_backed_runtime_preflight": preflight_diagnostics,
        "feedback_export_manifest": None,
        "refresh": None,
        "refresh_output": None,
        "error": error_message,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run query-session runtime feedback smoke collection through real API routes."
        )
    )
    parser.add_argument(
        "--target-records",
        type=int,
        default=1,
        help="Number of query sessions and feedback records to collect.",
    )
    parser.add_argument(
        "--question-offset",
        type=int,
        default=0,
        help="Zero-based offset into the deterministic unique question bank.",
    )
    parser.add_argument(
        "--negative-records",
        type=int,
        default=1,
        help="Number of collected records that should be low-rating revision candidates.",
    )
    parser.add_argument(
        "--system-database-url",
        default=None,
        help="Explicit INSIGHTSQL_SYSTEM_DATABASE_URL for this run.",
    )
    parser.add_argument(
        "--use-current-system-db",
        action="store_true",
        help=(
            "Use the existing INSIGHTSQL_SYSTEM_DATABASE_URL. By default the script uses "
            "runtime/runtime-feedback-smoke-system.db to avoid accidental writes to a dev/prod DB."
        ),
    )
    parser.add_argument(
        "--refresh-assets",
        action="store_true",
        help="Refresh runtime feedback, preference, revision, session, training ops, and scorecard artifacts after collection.",
    )
    parser.add_argument(
        "--require-model-backed",
        action="store_true",
        help="Abort before submitting feedback when the query session falls back to heuristic/fallback providers.",
    )
    parser.add_argument(
        "--session-only",
        action="store_true",
        help=(
            "Create and approve query sessions without submitting feedback; use this for "
            "holdout source collection so runtime feedback labels are not polluted."
        ),
    )
    parser.add_argument(
        "--refresh-output",
        default=str(DEFAULT_REFRESH_OUTPUT_PATH),
        help="Where to write the refresh summary when --refresh-assets is used.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    question_offset = int(getattr(args, "question_offset", 0) or 0)
    if args.target_records <= 0:
        raise SystemExit("--target-records must be positive")
    if args.negative_records < 0:
        raise SystemExit("--negative-records must be >= 0")
    if question_offset < 0:
        raise SystemExit("--question-offset must be >= 0")
    questions_for_collection(args.target_records, offset=question_offset)
    negative_records = min(args.negative_records, args.target_records)

    effective_db_url = configure_environment(
        system_database_url=args.system_database_url,
        use_current_system_db=args.use_current_system_db,
        default_llm_backend=None if args.require_model_backed else "heuristic",
    )
    try:
        runtime_preflight = (
            run_model_backed_runtime_preflight() if args.require_model_backed else None
        )
    except RuntimeError as exc:
        print(
            json.dumps(
                model_backed_preflight_failure_payload(
                    system_database_url=effective_db_url,
                    target_records=args.target_records,
                    negative_records=negative_records,
                    error=exc,
                ),
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        raise SystemExit(1) from exc
    imports = load_runtime_imports()
    collection_payload = collect_runtime_feedback(
        imports=imports,
        target_records=args.target_records,
        negative_records=negative_records,
        require_model_backed=args.require_model_backed,
        session_only=args.session_only,
        question_offset=question_offset,
    )
    feedback_manifest = None if args.session_only else export_feedback(imports)
    refresh_payload = refresh_assets(imports) if args.refresh_assets else None
    refresh_output = (
        write_refresh_summary(refresh_payload, Path(args.refresh_output))
        if refresh_payload is not None
        else None
    )
    payload = {
        "system_database_url": safe_system_database_url(effective_db_url),
        "system_database_url_redacted": redacted_system_database_url(effective_db_url),
        "target_records": args.target_records,
        "negative_records": negative_records,
        "session_only": args.session_only,
        "question_offset": question_offset,
        "question_source": collection_payload.get("question_source", QUESTION_SOURCE),
        "available_question_count": int(
            collection_payload.get("available_question_count", len(QUESTION_BANK)) or 0
        ),
        "unique_question_count": int(
            collection_payload.get(
                "unique_question_count",
                len(
                    {
                        str(item.get("question") or "").strip()
                        for item in collection_payload["collected"]
                        if isinstance(item, dict) and str(item.get("question") or "").strip()
                    }
                ),
            )
            or 0
        ),
        "collected_session_count": int(
            collection_payload.get("collected_session_count", len(collection_payload["collected"]))
            or 0
        ),
        "submitted_feedback_count": int(
            collection_payload.get("submitted_feedback_count", len(collection_payload["collected"]))
            or 0
        ),
        "collected_record_count": int(
            collection_payload.get("submitted_feedback_count", len(collection_payload["collected"]))
            or 0
        ),
        "collected": collection_payload["collected"],
        "model_backed_runtime_preflight": runtime_preflight,
        "feedback_export_manifest": feedback_manifest,
        "refresh": refresh_payload,
        "refresh_output": refresh_output,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
