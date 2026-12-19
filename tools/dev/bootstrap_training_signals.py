from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from tools.dev.run_runtime_feedback_smoke import (
    redacted_system_database_url,
    safe_system_database_url,
)

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "apps" / "api"
for path in (ROOT, API_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


SCENARIOS: list[dict[str, Any]] = [
    {
        "question": "上个月各门店营收和毛利对比如何？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 5,
            "comment": "门店对比结果清晰，适合作为训练正样本。",
            "tags": ["bootstrap", "positive", "result_quality"],
        },
    },
    {
        "question": "最近30天哪个门店营收下滑最明显？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": False,
            "rating": 2,
            "comment": "希望突出变化值和变化率，便于直接定位异常门店。",
            "tags": ["bootstrap", "negative", "revision"],
        },
    },
    {
        "question": "最近30天各品类营收和毛利率表现怎么样？",
        "feedback": {
            "feedback_type": "visualization_preference",
            "helpful": True,
            "rating": 4,
            "comment": "品类分析更适合 treemap 视图。",
            "tags": ["bootstrap", "visualization", "positive"],
            "ui_context": {
                "visualization_overrides": [
                    {"chart_key": "main-品类经营表现", "chart_type": "treemap"},
                ]
            },
        },
    },
    {
        "question": "上个月朝阳店客单价和毛利率怎么样？",
        "feedback": {
            "feedback_type": "workflow",
            "helpful": False,
            "rating": 3,
            "comment": "希望在审批前先显示重点指标解释，减少理解成本。",
            "tags": ["bootstrap", "workflow", "revision"],
        },
    },
    {
        "question": "最近30天线上渠道和线下渠道营收对比如何？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 4,
            "comment": "渠道对比结果稳定，可直接保留。",
            "tags": ["bootstrap", "positive", "channel"],
        },
    },
    {
        "question": "最近30天各客户等级营收占比怎么样？",
        "feedback": {
            "feedback_type": "visualization_preference",
            "helpful": False,
            "rating": 2,
            "comment": "客户等级占比更适合 donut 或 stacked bar，当前图表表达一般。",
            "tags": ["bootstrap", "negative", "visualization"],
            "ui_context": {
                "visualization_overrides": [
                    {"chart_key": "main-客户等级营收占比", "chart_type": "bar"},
                ]
            },
        },
    },
    {
        "question": "最近30天各门店营收、毛利和订单数的综合表现如何？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 5,
            "comment": "多指标结果完整，适合作为综合分析正样本。",
            "tags": ["bootstrap", "positive", "multi_metric"],
        },
    },
    {
        "question": "上个月哪个门店的毛利率最高？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 4,
            "comment": "排名问题回答简洁清楚。",
            "tags": ["bootstrap", "positive", "ranking"],
        },
    },
    {
        "question": "最近30天各品类在不同门店的营收分布如何？",
        "feedback": {
            "feedback_type": "workflow",
            "helpful": False,
            "rating": 2,
            "comment": "想先看摘要图再下钻门店和品类的细分结果。",
            "tags": ["bootstrap", "negative", "drilldown"],
        },
    },
    {
        "question": "最近30天哪个门店客诉压力最大，同时营收表现如何？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 4,
            "comment": "关联业务问题的回答有参考价值。",
            "tags": ["bootstrap", "positive", "cross_signal"],
        },
    },
    {
        "question": "最近30天各门店库存和营收之间有没有明显异常？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": False,
            "rating": 3,
            "comment": "希望把异常判断规则和证据提示再讲清楚一些。",
            "tags": ["bootstrap", "negative", "insight"],
        },
    },
    {
        "question": "上个月各门店销售额趋势和阶段变化如何？",
        "feedback": {
            "feedback_type": "visualization_preference",
            "helpful": True,
            "rating": 5,
            "comment": "趋势图表现稳定，适合作为正向图表偏好样本。",
            "tags": ["bootstrap", "positive", "trend"],
            "ui_context": {
                "visualization_overrides": [
                    {"chart_key": "main-门店销售趋势", "chart_type": "line"},
                ]
            },
        },
    },
    {
        "question": "最近30天各品类订单数和营收的关系如何？",
        "feedback": {
            "feedback_type": "visualization_preference",
            "helpful": False,
            "rating": 2,
            "comment": "订单数和营收关系更适合 scatter 图来观察相关性。",
            "tags": ["bootstrap", "negative", "scatter"],
            "ui_context": {
                "visualization_overrides": [
                    {"chart_key": "main-品类订单营收关系", "chart_type": "scatter"},
                ]
            },
        },
    },
    {
        "question": "上个月哪些门店营收高但毛利偏低？",
        "feedback": {
            "feedback_type": "result_quality",
            "helpful": True,
            "rating": 4,
            "comment": "能快速定位高营收低毛利门店，结果有业务价值。",
            "tags": ["bootstrap", "positive", "margin"],
        },
    },
]


def _merge_feedback_payload(feedback_template: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "feedback_type": str(feedback_template["feedback_type"]),
        "helpful": bool(feedback_template["helpful"]),
        "rating": int(feedback_template["rating"]),
        "comment": str(feedback_template["comment"]),
        "tags": list(feedback_template.get("tags", [])),
        "ui_context": {
            "page": "query_workbench",
            "source": "bootstrap_training_signals",
        },
    }
    extra_ui_context = feedback_template.get("ui_context", {})
    if isinstance(extra_ui_context, dict):
        payload["ui_context"].update(extra_ui_context)
    return payload


def _build_clarification_answers(clarification_questions: list[dict[str, Any]]) -> dict[str, str]:
    answers: dict[str, str] = {}
    for question in clarification_questions:
        key = str(question.get("key", "")).strip()
        if not key:
            continue
        options = question.get("options", [])
        if isinstance(options, list) and options:
            answers[key] = str(options[0])
    return answers


def _configure_environment(*, system_db_mode: str, llm_backend: str) -> dict[str, str]:
    configured: dict[str, str] = {
        "system_db_mode": system_db_mode,
        "llm_backend": llm_backend,
    }
    os.environ["INSIGHTSQL_LLM_BACKEND"] = llm_backend
    os.environ.setdefault("INSIGHTSQL_SCHEDULER_ENABLED", "false")
    os.environ.setdefault("INSIGHTSQL_EVENT_BROKER_BACKEND", "memory")
    if system_db_mode == "local-sqlite":
        sqlite_path = ROOT / "runtime" / "bootstrap_training_signals_system.db"
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] = f"sqlite:///{sqlite_path.as_posix()}"
    else:
        os.environ.setdefault("INSIGHTSQL_SYSTEM_DATABASE_URL", "")
    system_database_url = os.environ.get("INSIGHTSQL_SYSTEM_DATABASE_URL", "")
    configured["system_database_url"] = safe_system_database_url(system_database_url)
    configured["system_database_url_redacted"] = (
        redacted_system_database_url(system_database_url) or ""
    )
    return configured


def run_bootstrap(*, limit: int | None = None, system_db_mode: str = "local-sqlite", llm_backend: str = "heuristic") -> dict[str, Any]:
    environment = _configure_environment(system_db_mode=system_db_mode, llm_backend=llm_backend)

    from evaluation.feedback.export_runtime_feedback import RuntimeFeedbackExporter
    from evaluation.feedback.export_runtime_feedback_preferences import (
        RuntimeFeedbackPreferenceExporter,
    )
    from evaluation.feedback.export_runtime_feedback_revisions import (
        RuntimeFeedbackRevisionExporter,
    )
    from evaluation.training.session_training_export import SessionTrainingExporter
    from evaluation.workflows.refresh_training_ops_assets import refresh_training_ops_assets

    from app.core.database import SessionLocal
    from app.main import app
    from tests.unit.api.test_query_api import ANALYST_HEADERS, build_query_fixture
    from tests.utils.client import TestClient

    selected_scenarios = SCENARIOS[:limit] if limit is not None else SCENARIOS

    created_sessions: list[dict[str, Any]] = []
    feedback_ids: list[str] = []
    datasource_id: str | None = None
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        datasource_id = str(datasource["id"])
        for index, scenario in enumerate(selected_scenarios, start=1):
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": scenario["question"]},
                headers=ANALYST_HEADERS,
            )
            session_response.raise_for_status()
            session = session_response.json()
            clarification_rounds = 0

            while session.get("status") == "clarify_pending":
                clarification_questions = session.get("clarification_questions", [])
                clarification_answers = _build_clarification_answers(clarification_questions)
                if not clarification_answers:
                    raise RuntimeError(
                        f"Session {session['id']} requires clarification but no selectable answers were found."
                    )
                clarify_response = client.post(
                    f"/api/query-sessions/{session['id']}/clarification-responses",
                    json={"answers": clarification_answers},
                    headers=ANALYST_HEADERS,
                )
                clarify_response.raise_for_status()
                session = clarify_response.json()
                clarification_rounds += 1

            approve_response = client.post(
                f"/api/query-sessions/{session['id']}/approval-decisions",
                json={"approved": True},
                headers=ANALYST_HEADERS,
            )
            approve_response.raise_for_status()
            completed = approve_response.json()

            feedback_response = client.post(
                f"/api/query-sessions/{session['id']}/feedback",
                json=_merge_feedback_payload(scenario["feedback"]),
                headers=ANALYST_HEADERS,
            )
            feedback_response.raise_for_status()
            feedback = feedback_response.json()

            created_sessions.append(
                {
                    "index": index,
                    "question": scenario["question"],
                    "session_id": session["id"],
                    "initial_status": session_response.json().get("status"),
                    "clarification_rounds": clarification_rounds,
                    "status": completed["status"],
                }
            )
            feedback_ids.append(str(feedback["id"]))

    db = SessionLocal()
    try:
        runtime_feedback_output = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
        session_output_dir = ROOT / "modeling" / "exports" / "sessions"

        runtime_feedback_manifest = RuntimeFeedbackExporter().export(db=db, output_path=runtime_feedback_output)
        preference_manifest = RuntimeFeedbackPreferenceExporter().export(
            feedback_path=runtime_feedback_output,
            output_path=runtime_feedback_output.with_name("runtime_feedback_preference.jsonl"),
        )
        revision_manifest = RuntimeFeedbackRevisionExporter().export(
            feedback_path=runtime_feedback_output,
            output_path=runtime_feedback_output.with_name("runtime_feedback_revision.jsonl"),
        )
        session_manifest = SessionTrainingExporter(db).export(output_dir=session_output_dir)
    finally:
        db.close()

    refresh_payload = refresh_training_ops_assets()
    return {
        "bootstrap_session_count": len(created_sessions),
        "datasource_id": datasource_id,
        "environment": environment,
        "created_sessions": created_sessions,
        "feedback_ids": feedback_ids,
        "runtime_feedback_manifest": runtime_feedback_manifest,
        "preference_manifest": preference_manifest,
        "revision_manifest": revision_manifest,
        "session_manifest": session_manifest,
        "training_ops_summary": refresh_payload.get("summary", {}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap a batch of completed sessions and runtime feedback signals.")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for how many built-in scenarios to execute.")
    parser.add_argument(
        "--system-db-mode",
        choices=["local-sqlite", "env"],
        default="local-sqlite",
        help="Use a local sqlite system db by default so the script can run even when PostgreSQL is offline.",
    )
    parser.add_argument(
        "--llm-backend",
        default="heuristic",
        help="LLM backend used for bootstrap sessions. Defaults to heuristic for offline stability.",
    )
    args = parser.parse_args()

    payload = run_bootstrap(limit=args.limit, system_db_mode=args.system_db_mode, llm_backend=args.llm_backend)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
