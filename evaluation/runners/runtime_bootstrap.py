"""Bootstrap shared runtime state for evaluation entry points."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class EvaluationRuntime:
    root_dir: Path
    api_dir: Path
    runtime_dir: Path


DEFAULT_EVALUATION_REFERENCE_DATE = "2026-04-13"


def configure_evaluation_runtime(module_file: str | Path) -> EvaluationRuntime:
    module_path = Path(module_file).resolve()
    root_dir = module_path.parents[2]
    api_dir = root_dir / "apps" / "api"
    runtime_dir = module_path.parents[1] / ".runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    for candidate in (root_dir, api_dir):
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))

    _cleanup_stale_artifacts(runtime_dir)
    _configure_system_database(runtime_dir)
    _configure_evaluation_environment()
    return EvaluationRuntime(root_dir=root_dir, api_dir=api_dir, runtime_dir=runtime_dir)


def _cleanup_stale_artifacts(runtime_dir: Path) -> None:
    try:
        from app.utils.runtime_artifacts import cleanup_stale_evaluation_artifacts

        cleanup_stale_evaluation_artifacts(runtime_dir)
    except ImportError:  # pragma: no cover - cleanup 失败不阻断主流程
        pass


def _configure_system_database(runtime_dir: Path) -> None:
    system_db = os.environ.get("INSIGHTSQL_EVAL_SYSTEM_DATABASE_PATH")
    if not system_db:
        system_db = str(runtime_dir / f"system-{os.getpid()}-{uuid4().hex[:8]}.db")
    os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] = f"sqlite:///{Path(system_db).as_posix()}"


def _configure_evaluation_environment() -> None:
    os.environ["INSIGHTSQL_APP_ENV"] = "test"
    os.environ["INSIGHTSQL_DEFAULT_USER_ROLE"] = "admin"
    os.environ["INSIGHTSQL_SCHEDULER_ENABLED"] = "false"
    os.environ["INSIGHTSQL_EVENT_BROKER_BACKEND"] = "memory"
    os.environ["INSIGHTSQL_SCHEDULER_MODE"] = "thread"

    if "INSIGHTSQL_EVAL_LLM_BACKEND" in os.environ:
        os.environ["INSIGHTSQL_LLM_BACKEND"] = os.environ["INSIGHTSQL_EVAL_LLM_BACKEND"]
        print(
            f"[evaluation] LLM backend = {os.environ['INSIGHTSQL_LLM_BACKEND']}"
            " (来自 INSIGHTSQL_EVAL_LLM_BACKEND)",
            file=sys.stderr,
        )
    else:
        os.environ["INSIGHTSQL_LLM_BACKEND"] = "heuristic"
        print(
            "[evaluation][WARN] 未设置 INSIGHTSQL_EVAL_LLM_BACKEND，使用 heuristic baseline 跑 (不打真实 LLM)。"
            " 如需真实评测请设置 INSIGHTSQL_EVAL_LLM_BACKEND=api（或 compatible_api / local_api）。",
            file=sys.stderr,
        )

    reference_date = os.environ.get("INSIGHTSQL_EVAL_REFERENCE_DATE") or os.environ.get(
        "INSIGHTSQL_REFERENCE_DATE"
    )
    os.environ["INSIGHTSQL_REFERENCE_DATE"] = reference_date or DEFAULT_EVALUATION_REFERENCE_DATE
