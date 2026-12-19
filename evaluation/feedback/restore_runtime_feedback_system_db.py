from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402 - environment setup required before project imports
)
from app.models.db import (  # noqa: E402
    DatasourceModel,  # noqa: E402 - environment setup required before project imports
    QuerySessionFeedbackModel,  # noqa: E402
    QuerySessionModel,  # noqa: E402
)
from app.models.enums import (  # noqa: E402
    ApprovalStatus,  # noqa: E402 - environment setup required before project imports
    DatasourceStatus,  # noqa: E402
    QuerySessionStatus,  # noqa: E402
)
from evaluation.reporting.report_metadata import (  # noqa: E402
    stamp_report_metadata,  # noqa: E402 - environment setup required before project imports
)

DEFAULT_INPUT = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
DEFAULT_OUTPUT = (
    ROOT / "modeling" / "reports" / "runtime-feedback-system-db-restore-latest.json"
)
REQUIRED_FIELDS = (
    "feedback_id",
    "session_id",
    "raw_question",
    "datasource_id",
    "actor_user_id",
    "actor_role",
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw_line.strip():
            continue
        try:
            payload = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"{path}:{line_number}: expected JSON object")
        rows.append(payload)
    return rows


def _require_text(row: dict[str, Any], field: str) -> str:
    value = row.get(field)
    if value is None or str(value).strip() == "":
        raise ValueError(f"runtime feedback export row missing required field: {field}")
    return str(value)


def _tenant_id(row: dict[str, Any]) -> str:
    return str(row.get("tenant_id") or "default").strip() or "default"


def _portable_source_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _execution_result_from_trace(trace: dict[str, Any]) -> dict[str, Any]:
    summary = _dict_or_empty(trace.get("execution_summary"))
    if not summary:
        return {}

    execution_status = str(summary.get("execution_status") or "").strip().lower()
    session_status = str(summary.get("session_status") or "").strip().lower()
    status = execution_status or (
        "success"
        if session_status == QuerySessionStatus.COMPLETED.value
        else session_status or "unknown"
    )
    warnings: list[str] = []
    if int(summary.get("dataset_count") or 0) > 0:
        warnings.append("该历史恢复记录仅保留结果摘要，明细结果集不可用。")
    return {
        "status": status,
        "datasets": [],
        "warnings": warnings,
        "derived_metrics": {"restored_execution_summary": summary},
    }


def _parse_created_at(value: Any) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _infer_datasource_db_type(row: dict[str, Any]) -> str:
    trace = _dict_or_empty(row.get("trace"))
    sql_draft = _dict_or_empty(trace.get("sql_draft"))
    steps = _list_or_empty(sql_draft.get("steps"))
    for step in steps:
        if not isinstance(step, dict):
            continue
        derived_spec = _dict_or_empty(step.get("derived_spec"))
        provenance = _dict_or_empty(derived_spec.get("generation_provenance"))
        dialect = str(provenance.get("dialect", "")).strip()
        if dialect:
            return dialect
    return "sqlite"


class RuntimeFeedbackSystemDbRestorer:
    def restore(self, *, db: Any, input_path: Path, dry_run: bool = False) -> dict[str, Any]:
        rows = _read_jsonl(input_path)
        counts = {
            "input_record_count": len(rows),
            "created_datasource_count": 0,
            "existing_datasource_count": 0,
            "created_session_count": 0,
            "existing_session_count": 0,
            "created_feedback_count": 0,
            "existing_feedback_count": 0,
        }
        datasource_ids: set[str] = set()
        session_ids: set[str] = set()
        feedback_ids: set[str] = set()
        processed_datasource_ids: set[str] = set()
        processed_session_ids: set[str] = set()
        processed_feedback_ids: set[str] = set()
        datasource_identity: dict[str, str] = {}
        session_identity: dict[str, tuple[str, str, str]] = {}
        feedback_identity: dict[str, tuple[str, str]] = {}

        for row in rows:
            for field in REQUIRED_FIELDS:
                _require_text(row, field)
            datasource_id = _require_text(row, "datasource_id")
            session_id = _require_text(row, "session_id")
            feedback_id = _require_text(row, "feedback_id")
            tenant_id = _tenant_id(row)
            self._record_identity(datasource_identity, datasource_id, tenant_id, "datasource")
            self._record_identity(
                session_identity,
                session_id,
                (tenant_id, datasource_id, _require_text(row, "raw_question")),
                "session",
            )
            self._record_identity(
                feedback_identity,
                feedback_id,
                (tenant_id, session_id),
                "feedback",
            )
            datasource_ids.add(datasource_id)
            session_ids.add(session_id)
            feedback_ids.add(feedback_id)

            if datasource_id not in processed_datasource_ids:
                existing_datasource = db.get(DatasourceModel, datasource_id)
                if existing_datasource is not None:
                    self._validate_existing_datasource(existing_datasource, row)
                    counts["existing_datasource_count"] += 1
                else:
                    counts["created_datasource_count"] += 1
                    if not dry_run:
                        db.add(self._build_datasource(row, input_path))
                processed_datasource_ids.add(datasource_id)

            if session_id not in processed_session_ids:
                existing_session = db.get(QuerySessionModel, session_id)
                if existing_session is not None:
                    self._validate_existing_session(existing_session, row)
                    counts["existing_session_count"] += 1
                else:
                    counts["created_session_count"] += 1
                    if not dry_run:
                        db.add(self._build_session(row))
                processed_session_ids.add(session_id)

            if feedback_id not in processed_feedback_ids:
                existing_feedback = db.get(QuerySessionFeedbackModel, feedback_id)
                if existing_feedback is not None:
                    self._validate_existing_feedback(existing_feedback, row)
                    counts["existing_feedback_count"] += 1
                else:
                    counts["created_feedback_count"] += 1
                    if not dry_run:
                        db.add(self._build_feedback(row))
                processed_feedback_ids.add(feedback_id)

        counts.update(
            {
                "unique_datasource_count": len(datasource_ids),
                "unique_session_count": len(session_ids),
                "unique_feedback_count": len(feedback_ids),
                "input_path": str(input_path),
                "dry_run": dry_run,
            }
        )
        return counts

    def _record_identity(
        self,
        identities: dict[str, Any],
        record_id: str,
        identity: Any,
        entity: str,
    ) -> None:
        existing = identities.get(record_id)
        if existing is not None and existing != identity:
            raise ValueError(f"conflicting {entity} identity in runtime feedback export: {record_id}")
        identities[record_id] = identity

    def _validate_existing_datasource(
        self, datasource: DatasourceModel, row: dict[str, Any]
    ) -> None:
        if datasource.tenant_id != _tenant_id(row):
            raise ValueError(f"existing datasource tenant conflict: {datasource.id}")

    def _validate_existing_session(
        self, session: QuerySessionModel, row: dict[str, Any]
    ) -> None:
        expected = (_tenant_id(row), _require_text(row, "datasource_id"), _require_text(row, "raw_question"))
        observed = (session.tenant_id, session.datasource_id, session.raw_question)
        if observed != expected:
            raise ValueError(f"existing query session identity conflict: {session.id}")

    def _validate_existing_feedback(
        self, feedback: QuerySessionFeedbackModel, row: dict[str, Any]
    ) -> None:
        expected = (_tenant_id(row), _require_text(row, "session_id"))
        observed = (feedback.tenant_id, feedback.session_id)
        if observed != expected:
            raise ValueError(f"existing feedback identity conflict: {feedback.id}")

    def _build_datasource(
        self,
        row: dict[str, Any],
        input_path: Path,
    ) -> DatasourceModel:
        datasource_id = _require_text(row, "datasource_id")
        return DatasourceModel(
            id=datasource_id,
            tenant_id=_tenant_id(row),
            name=f"restored-runtime-feedback-{datasource_id[:12]}",
            db_type=_infer_datasource_db_type(row),
            database_name=f"restored_runtime_feedback_{datasource_id[:12]}",
            # 恢复记录只用于重建历史会话关系，并不代表一个可执行连接。
            # 归档状态保留外键与审计证据，同时避免污染真实数据源清单。
            status=DatasourceStatus.ARCHIVED.value,
            options_json={
                "source": "runtime_feedback_system_db_restore",
                "restored_from": _portable_source_path(input_path),
            },
        )

    def _build_session(self, row: dict[str, Any]) -> QuerySessionModel:
        trace = _dict_or_empty(row.get("trace"))
        created_at = _parse_created_at(row.get("created_at"))
        session = QuerySessionModel(
            id=_require_text(row, "session_id"),
            tenant_id=_tenant_id(row),
            user_id=_require_text(row, "actor_user_id"),
            user_role=_require_text(row, "actor_role"),
            datasource_id=_require_text(row, "datasource_id"),
            raw_question=_require_text(row, "raw_question"),
            status=str(row.get("status") or QuerySessionStatus.COMPLETED.value),
            approval_status=str(row.get("approval_status") or ApprovalStatus.APPROVED.value),
            structured_request_json=_dict_or_empty(row.get("structured_request")),
            query_plan_json=_dict_or_empty(row.get("query_plan")),
            grounded_context_json=_dict_or_empty(trace.get("semantic_context")),
            sql_draft_json=_dict_or_empty(trace.get("sql_draft")),
            execution_result_json=_execution_result_from_trace(trace),
            chart_specs_json=_list_or_empty(trace.get("chart_specs")),
            insight_report_json=_dict_or_empty(trace.get("insight_report")),
            repair_attempts_json=_list_or_empty(trace.get("repair_attempts")),
            audit_log_json=_list_or_empty(trace.get("audit_log")),
        )
        if created_at is not None:
            session.created_at = created_at
            session.updated_at = created_at
        return session

    def _build_feedback(self, row: dict[str, Any]) -> QuerySessionFeedbackModel:
        created_at = _parse_created_at(row.get("created_at"))
        feedback = QuerySessionFeedbackModel(
            id=_require_text(row, "feedback_id"),
            tenant_id=_tenant_id(row),
            session_id=_require_text(row, "session_id"),
            actor_user_id=_require_text(row, "actor_user_id"),
            actor_role=_require_text(row, "actor_role"),
            feedback_type=str(row.get("feedback_type") or "result_quality"),
            helpful=bool(row.get("helpful")),
            rating=row.get("rating"),
            comment=row.get("comment"),
            tags_json=_list_or_empty(row.get("tags")),
            ui_context_json=_dict_or_empty(row.get("ui_context")),
            trace_json=_dict_or_empty(row.get("trace")),
        )
        if created_at is not None:
            feedback.created_at = created_at
            feedback.updated_at = created_at
        return feedback


def restore_runtime_feedback_system_db(
    *,
    input_path: Path = DEFAULT_INPUT,
    output_path: Path = DEFAULT_OUTPUT,
    dry_run: bool = False,
) -> dict[str, Any]:
    db = SessionLocal()
    try:
        payload = RuntimeFeedbackSystemDbRestorer().restore(
            db=db,
            input_path=input_path,
            dry_run=dry_run,
        )
        if dry_run:
            db.rollback()
        else:
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    stamp_report_metadata(output_path, report_kind="runtime_feedback_system_db_restore")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Restore system DB query sessions and feedback from trusted runtime feedback exports."
    )
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = restore_runtime_feedback_system_db(
        input_path=Path(args.input),
        output_path=Path(args.output),
        dry_run=args.dry_run,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
