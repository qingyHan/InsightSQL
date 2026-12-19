from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.application.audit.service import AuditService
from app.application.result.session_result_dataset import SessionResultDatasetService
from app.core.config import get_settings
from app.core.database import SessionLocal, _build_engine_kwargs
from app.models.db import QuerySessionFeedbackModel, QuerySessionModel


class SessionTrainingExporter:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit_service = AuditService()
        self.session_result_dataset_service = SessionResultDatasetService(get_settings())

    def export(
        self,
        *,
        output_dir: Path,
        datasource_id: str | None = None,
        limit: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        fallback_only: bool = False,
    ) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        query = self.db.query(QuerySessionModel).filter(QuerySessionModel.status == "completed")
        if datasource_id:
            query = query.filter(QuerySessionModel.datasource_id == datasource_id)
        candidate_rows = query.order_by(QuerySessionModel.created_at.desc()).all()
        rows = self._filter_rows(
            candidate_rows,
            provider=provider,
            model=model,
            fallback_only=fallback_only,
        )
        if limit is not None:
            rows = rows[:limit]

        feedback_origin_map = self._load_feedback_origin_map([row.id for row in rows])
        feedback_trace_map = self._load_feedback_trace_map([row.id for row in rows])

        nl_ir_records: list[dict[str, Any]] = []
        ir_sql_records: list[dict[str, Any]] = []
        insight_records: list[dict[str, Any]] = []
        provider_distribution: dict[str, int] = {}
        model_distribution: dict[str, int] = {}
        fallback_session_count = 0
        bootstrap_session_count = 0

        for session in rows:
            if not session.structured_request_json or not session.sql_draft_json:
                continue
            session_audit = self.audit_service.load_session_events(self.db, session)
            feedback_trace = feedback_trace_map.get(session.id, {})
            understanding_trace = self._audit_or_feedback_payload(
                session_audit,
                "llm_understanding_used",
                feedback_trace,
                "understanding_trace",
            )
            insight_trace = self._audit_or_feedback_payload(
                session_audit,
                "llm_insight_used",
                feedback_trace,
                "insight_trace",
            )
            origin_summary = feedback_origin_map.get(
                session.id,
                {
                    "bootstrap_source": False,
                    "bootstrap_feedback_count": 0,
                },
            )
            trace_provider = str((understanding_trace or {}).get("provider", "unknown"))
            trace_model = str((understanding_trace or {}).get("model", "unknown"))
            provider_distribution[trace_provider] = provider_distribution.get(trace_provider, 0) + 1
            model_distribution[trace_model] = model_distribution.get(trace_model, 0) + 1
            if bool((understanding_trace or {}).get("used_fallback")):
                fallback_session_count += 1
            if bool(origin_summary.get("bootstrap_source")):
                bootstrap_session_count += 1

            nl_ir_records.append(
                {
                    "id": session.id,
                    "task": "nl_to_ir",
                    "source": "query_session",
                    "question": session.raw_question,
                    "target_ir": session.structured_request_json,
                    "trace": understanding_trace,
                    "datasource_id": session.datasource_id,
                    "bootstrap_source": bool(origin_summary.get("bootstrap_source")),
                    "bootstrap_feedback_count": int(
                        origin_summary.get("bootstrap_feedback_count", 0) or 0
                    ),
                    "created_at": session.created_at.isoformat() if session.created_at else None,
                }
            )
            ir_sql_records.append(
                {
                    "id": session.id,
                    "task": "ir_to_sql",
                    "source": "query_session",
                    "question": session.raw_question,
                    "input_ir": session.structured_request_json,
                    "grounded_context": session.grounded_context_json or {},
                    "query_plan": session.query_plan_json or {},
                    "target_sql_draft": session.sql_draft_json,
                    "datasource_id": session.datasource_id,
                    "created_at": session.created_at.isoformat() if session.created_at else None,
                }
            )
            if session.insight_report_json:
                insight_records.append(
                    {
                        "id": session.id,
                        "task": "result_to_insight",
                        "source": "query_session",
                        "question": session.raw_question,
                        "execution_result": self.session_result_dataset_service.load_execution_result_payload(
                            self.db,
                            session,
                        )
                        or {},
                        "target_insight_report": session.insight_report_json,
                        "trace": insight_trace,
                        "datasource_id": session.datasource_id,
                        "created_at": session.created_at.isoformat()
                        if session.created_at
                        else None,
                    }
                )

        nl_ir_path = output_dir / "session_nl_ir.jsonl"
        ir_sql_path = output_dir / "session_ir_sql.jsonl"
        insight_path = output_dir / "session_result_insight.jsonl"
        nl_ir_path.write_text(self._to_jsonl(nl_ir_records), encoding="utf-8")
        ir_sql_path.write_text(self._to_jsonl(ir_sql_records), encoding="utf-8")
        insight_path.write_text(self._to_jsonl(insight_records), encoding="utf-8")

        manifest = {
            "output_dir": str(output_dir),
            "session_count": len(nl_ir_records),
            "insight_sample_count": len(insight_records),
            "filters": {
                "datasource_id": datasource_id,
                "provider": provider,
                "model": model,
                "fallback_only": fallback_only,
                "limit": limit,
            },
            "provider_distribution": provider_distribution,
            "model_distribution": model_distribution,
            "fallback_session_count": fallback_session_count,
            "bootstrap_session_count": bootstrap_session_count,
            "files": {
                "session_nl_ir": str(nl_ir_path),
                "session_ir_sql": str(ir_sql_path),
                "session_result_insight": str(insight_path),
            },
        }
        (output_dir / "session_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _load_feedback_origin_map(self, session_ids: list[str]) -> dict[str, dict[str, int | bool]]:
        if not session_ids:
            return {}
        feedback_rows = (
            self.db.query(QuerySessionFeedbackModel)
            .filter(QuerySessionFeedbackModel.session_id.in_(session_ids))
            .all()
        )
        result: dict[str, dict[str, int | bool]] = {
            session_id: {"bootstrap_source": False, "bootstrap_feedback_count": 0}
            for session_id in session_ids
        }
        for feedback in feedback_rows:
            ui_context = (
                feedback.ui_context_json if isinstance(feedback.ui_context_json, dict) else {}
            )
            tags = feedback.tags_json if isinstance(feedback.tags_json, list) else []
            is_bootstrap_source = str(
                ui_context.get("source", "")
            ).strip() == "bootstrap_training_signals" or any(
                str(tag).strip() == "bootstrap" for tag in tags
            )
            if not is_bootstrap_source:
                continue
            summary = result.setdefault(
                feedback.session_id,
                {"bootstrap_source": False, "bootstrap_feedback_count": 0},
            )
            summary["bootstrap_source"] = True
            summary["bootstrap_feedback_count"] = (
                int(summary.get("bootstrap_feedback_count", 0) or 0) + 1
            )
        return result

    def _load_feedback_trace_map(
        self,
        session_ids: list[str],
    ) -> dict[str, dict[str, dict[str, Any]]]:
        if not session_ids:
            return {}
        feedback_rows = (
            self.db.query(QuerySessionFeedbackModel)
            .filter(QuerySessionFeedbackModel.session_id.in_(session_ids))
            .order_by(QuerySessionFeedbackModel.created_at.desc())
            .all()
        )
        result: dict[str, dict[str, dict[str, Any]]] = {}
        for feedback in feedback_rows:
            trace = feedback.trace_json if isinstance(feedback.trace_json, dict) else {}
            if not trace:
                continue
            summary = result.setdefault(feedback.session_id, {})
            for source_key, target_key in (
                ("understanding_trace", "understanding_trace"),
                ("insight_trace", "insight_trace"),
            ):
                payload = trace.get(source_key)
                if target_key not in summary and isinstance(payload, dict) and payload:
                    summary[target_key] = payload
        return result

    def _latest_audit_payload(
        self, audit_log: list[dict[str, Any]], action: str
    ) -> dict[str, Any] | None:
        for event in reversed(audit_log):
            if event.get("action") == action and isinstance(event.get("payload"), dict):
                return event["payload"]
        return None

    def _audit_or_feedback_payload(
        self,
        audit_log: list[dict[str, Any]],
        action: str,
        feedback_trace: dict[str, dict[str, Any]],
        feedback_key: str,
    ) -> dict[str, Any] | None:
        audit_payload = self._latest_audit_payload(audit_log, action)
        if isinstance(audit_payload, dict) and audit_payload:
            return audit_payload
        feedback_payload = feedback_trace.get(feedback_key)
        return feedback_payload if isinstance(feedback_payload, dict) and feedback_payload else None

    def _filter_rows(
        self,
        rows: list[QuerySessionModel],
        *,
        provider: str | None,
        model: str | None,
        fallback_only: bool,
    ) -> list[QuerySessionModel]:
        filtered_rows: list[QuerySessionModel] = []
        feedback_trace_map = self._load_feedback_trace_map([row.id for row in rows])
        for row in rows:
            understanding_trace = self._audit_or_feedback_payload(
                self.audit_service.load_session_events(self.db, row),
                "llm_understanding_used",
                feedback_trace_map.get(row.id, {}),
                "understanding_trace",
            )
            understanding_trace = understanding_trace or {}
            trace_provider = str(understanding_trace.get("provider", "unknown"))
            trace_model = str(understanding_trace.get("model", "unknown"))
            used_fallback = bool(understanding_trace.get("used_fallback"))
            if provider and trace_provider != provider:
                continue
            if model and trace_model != model:
                continue
            if fallback_only and not used_fallback:
                continue
            filtered_rows.append(row)
        return filtered_rows

    def _to_jsonl(self, rows: list[dict[str, Any]]) -> str:
        return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + (
            "\n" if rows else ""
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export training samples from completed real query sessions."
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "sessions"),
        help="Directory for exported JSONL files.",
    )
    parser.add_argument("--datasource-id", default=None, help="Optional datasource filter.")
    parser.add_argument("--limit", type=int, default=None, help="Optional maximum session count.")
    parser.add_argument(
        "--provider",
        default=None,
        help="Optional understanding trace provider filter, e.g. local/openai/heuristic.",
    )
    parser.add_argument("--model", default=None, help="Optional understanding trace model filter.")
    parser.add_argument(
        "--fallback-only",
        action="store_true",
        help="Export only sessions where understanding used fallback.",
    )
    parser.add_argument(
        "--system-database-url",
        default=None,
        help=(
            "Explicit system database URL for this export. Prefer this when replaying "
            "release recommended actions against a local SQLite artifact or a non-default DB."
        ),
    )
    args = parser.parse_args()

    explicit_engine = None
    session_factory = SessionLocal
    if args.system_database_url:
        settings = get_settings()
        engine_kwargs, connect_args = _build_engine_kwargs(args.system_database_url, settings)
        explicit_engine = create_engine(
            args.system_database_url,
            future=True,
            connect_args=connect_args,
            **engine_kwargs,
        )
        session_factory = sessionmaker(
            bind=explicit_engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    try:
        with session_factory() as db:
            exporter = SessionTrainingExporter(db)
            manifest = exporter.export(
                output_dir=Path(args.output_dir),
                datasource_id=args.datasource_id,
                limit=args.limit,
                provider=args.provider,
                model=args.model,
                fallback_only=args.fallback_only,
            )
    finally:
        if explicit_engine is not None:
            explicit_engine.dispose()
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
