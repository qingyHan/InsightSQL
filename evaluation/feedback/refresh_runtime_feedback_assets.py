from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402 - environment setup required before project imports
)
from app.models.db import QuerySessionFeedbackModel  # noqa: E402
from evaluation.feedback.export_runtime_feedback import (  # noqa: E402
    RuntimeFeedbackExporter,  # noqa: E402 - environment setup required before project imports
    _normalize_result_quality_warning_labels,  # noqa: E402
)
from evaluation.feedback.export_runtime_feedback_preferences import (  # noqa: E402
    RuntimeFeedbackPreferenceExporter,  # noqa: E402 - environment setup required before project imports
)
from evaluation.feedback.export_runtime_feedback_revisions import (  # noqa: E402
    RuntimeFeedbackRevisionExporter,  # noqa: E402 - environment setup required before project imports
)
from evaluation.reporting.report_metadata import (  # noqa: E402
    stamp_report_metadata,  # noqa: E402 - environment setup required before project imports
)
from evaluation.training.session_training_export import (  # noqa: E402
    SessionTrainingExporter,  # noqa: E402 - environment setup required before project imports
)
from evaluation.workflows.refresh_training_ops_assets import (  # noqa: E402
    _project_relative_artifact_payload,  # noqa: E402
    refresh_training_ops_assets,  # noqa: E402 - environment setup required before project imports
)

FEEDBACK_OUTPUT = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
PREFERENCE_OUTPUT = (
    ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_preference.jsonl"
)
REVISION_OUTPUT = (
    ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback_revision.jsonl"
)
SESSION_OUTPUT_DIR = ROOT / "modeling" / "exports" / "sessions"
TRAINING_OPS_REFRESH_REPORT = ROOT / "modeling" / "reports" / "training-ops-refresh-latest.json"
DB_REFRESH_FALLBACK_MESSAGE = "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
EMPTY_DB_REFRESH_FALLBACK_MESSAGE = (
    "系统数据库可连接但运行反馈记录为空；已保留现有运行反馈导出物，未用空库覆盖。"
)


class RuntimeFeedbackEmptyRefreshError(SQLAlchemyError):
    """Raised when an empty system DB would overwrite existing runtime feedback."""


def _safe_system_database_url(db: Session) -> str | None:
    try:
        url = str(db.get_bind().url)
    except Exception:
        return None
    if not url.startswith("sqlite:///"):
        return None
    return url


def _system_database_source_metadata(db: Session) -> dict[str, object]:
    try:
        url = db.get_bind().url
    except Exception:
        return {
            "system_database_url_redacted": None,
            "system_database_driver": None,
            "system_database_database": None,
        }
    render_as_string = getattr(url, "render_as_string", None)
    if callable(render_as_string):
        redacted_url = render_as_string(hide_password=True)
    else:
        redacted_url = str(url)
    return {
        "system_database_url_redacted": redacted_url,
        "system_database_driver": getattr(url, "drivername", None),
        "system_database_database": getattr(url, "database", None),
    }


def _read_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _manifest_record_count(path: Path) -> int:
    manifest = _read_json(path)
    try:
        return int(manifest.get("record_count", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _runtime_feedback_manifest_path() -> Path:
    return FEEDBACK_OUTPUT.with_name(f"{FEEDBACK_OUTPUT.stem}_manifest.json")


def _guard_against_empty_runtime_feedback_db_refresh(
    db: Session,
    *,
    allow_empty_db_refresh: bool,
) -> None:
    if allow_empty_db_refresh:
        return
    existing_record_count = _manifest_record_count(_runtime_feedback_manifest_path())
    if existing_record_count <= 0:
        return
    if not hasattr(db, "query"):
        return
    db_record_count = int(db.query(QuerySessionFeedbackModel).count() or 0)
    if db_record_count > 0:
        return
    raise RuntimeFeedbackEmptyRefreshError(EMPTY_DB_REFRESH_FALLBACK_MESSAGE)


def _db_refresh_fallback_message(error: BaseException | None) -> str:
    if isinstance(error, RuntimeFeedbackEmptyRefreshError):
        return str(error) or EMPTY_DB_REFRESH_FALLBACK_MESSAGE
    return DB_REFRESH_FALLBACK_MESSAGE


def _normalize_existing_runtime_feedback_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    changed_count = 0
    output_lines: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        try:
            payload = json.loads(raw_line)
        except json.JSONDecodeError:
            output_lines.append(raw_line)
            continue
        normalized = _normalize_result_quality_warning_labels(payload)
        if normalized != payload:
            changed_count += 1
        output_lines.append(json.dumps(normalized, ensure_ascii=False))
    if changed_count:
        path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    return changed_count


def _normalize_existing_runtime_feedback_artifacts() -> dict[str, int]:
    return {
        "runtime_feedback": _normalize_existing_runtime_feedback_jsonl(FEEDBACK_OUTPUT),
        "runtime_feedback_preference": _normalize_existing_runtime_feedback_jsonl(
            PREFERENCE_OUTPUT
        ),
        "runtime_feedback_revision": _normalize_existing_runtime_feedback_jsonl(
            REVISION_OUTPUT
        ),
    }


def _write_training_ops_refresh_report(training_ops_refresh: dict[str, object]) -> None:
    training_ops_refresh = _sanitize_runtime_feedback_refresh_payload(
        training_ops_refresh
    )
    TRAINING_OPS_REFRESH_REPORT.parent.mkdir(parents=True, exist_ok=True)
    TRAINING_OPS_REFRESH_REPORT.write_text(
        json.dumps(training_ops_refresh, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    stamp_report_metadata(TRAINING_OPS_REFRESH_REPORT, report_kind="training_ops_refresh_report")


def _sanitize_runtime_feedback_refresh_payload(
    payload: dict[str, object],
) -> dict[str, object]:
    sanitized = _project_relative_artifact_payload(payload)
    return sanitized if isinstance(sanitized, dict) else {}


def _sanitize_manifest_payload(payload: dict[str, object]) -> dict[str, object]:
    sanitized = _project_relative_artifact_payload(payload)
    return sanitized if isinstance(sanitized, dict) else {}


def _write_sanitized_manifest(path: Path, payload: dict[str, object]) -> dict[str, object]:
    sanitized = _sanitize_manifest_payload(payload)
    if path.exists():
        path.write_text(json.dumps(sanitized, ensure_ascii=False, indent=2), encoding="utf-8")
    return sanitized


def _manifest_path_for_output(output_path: Path) -> Path:
    return output_path.with_name(f"{output_path.stem}_manifest.json")


def _normalize_export_manifest_files(
    *,
    runtime_feedback_manifest: dict[str, object],
    preference_manifest: dict[str, object],
    revision_manifest: dict[str, object],
    session_manifest: dict[str, object],
) -> dict[str, dict[str, object]]:
    return {
        "runtime_feedback_manifest": _write_sanitized_manifest(
            _manifest_path_for_output(FEEDBACK_OUTPUT),
            runtime_feedback_manifest,
        ),
        "preference_manifest": _write_sanitized_manifest(
            _manifest_path_for_output(PREFERENCE_OUTPUT),
            preference_manifest,
        ),
        "revision_manifest": _write_sanitized_manifest(
            _manifest_path_for_output(REVISION_OUTPUT),
            revision_manifest,
        ),
        "session_manifest": _write_sanitized_manifest(
            SESSION_OUTPUT_DIR / "session_manifest.json",
            session_manifest,
        ),
    }


def _runtime_feedback_refresh_stdout_summary(
    payload: dict[str, object],
) -> dict[str, object]:
    training_ops_refresh = payload.get("training_ops_refresh")
    training_ops_summary = (
        training_ops_refresh.get("summary", {})
        if isinstance(training_ops_refresh, dict)
        else {}
    )
    if not isinstance(training_ops_summary, dict):
        training_ops_summary = {}
    return {
        str(key): value
        for key, value in training_ops_summary.items()
        if not str(key).startswith("release_scorecard_")
    }


def _runtime_feedback_collection_workbook_payload(
    training_ops_refresh: dict[str, object],
) -> dict[str, object]:
    return {
        "runtime_feedback_collection_workbook_manifest": training_ops_refresh.get(
            "runtime_feedback_collection_workbook_manifest",
            "",
        ),
        "runtime_feedback_collection_workbook_summary": training_ops_refresh.get(
            "runtime_feedback_collection_workbook_summary",
            {},
        ),
    }


def _runtime_feedback_export_refresh_payload(
    *,
    db_refresh_ok: bool,
    db_refresh_error_type: str | None,
    db_refresh_message: str,
    system_database_url: str | None,
    system_database_source_metadata: dict[str, object],
    runtime_feedback_manifest: dict[str, object],
    preference_manifest: dict[str, object],
    revision_manifest: dict[str, object],
) -> dict[str, object]:
    return {
        "db_refresh_ok": db_refresh_ok,
        "db_refresh_error_type": db_refresh_error_type,
        "db_refresh_message": db_refresh_message,
        "system_database_url": system_database_url,
        **system_database_source_metadata,
        "runtime_feedback_manifest": runtime_feedback_manifest,
        "preference_manifest": preference_manifest,
        "revision_manifest": revision_manifest,
    }


def _annotate_training_ops_refresh_with_export_source(
    training_ops_refresh: dict[str, object],
    *,
    db_refresh_ok: bool,
    db_refresh_error_type: str | None,
    db_refresh_message: str,
    system_database_source_metadata: dict[str, object],
    runtime_feedback_manifest: dict[str, object],
    preference_manifest: dict[str, object],
    revision_manifest: dict[str, object],
) -> dict[str, object]:
    summary = training_ops_refresh.get("summary")
    if not isinstance(summary, dict):
        summary = {}
        training_ops_refresh["summary"] = summary
    summary.update(
        {
            "runtime_feedback_export_db_refresh_ok": db_refresh_ok,
            "runtime_feedback_export_db_refresh_error_type": db_refresh_error_type,
            "runtime_feedback_export_db_refresh_message": db_refresh_message,
            "runtime_feedback_export_system_database_url_redacted": (
                system_database_source_metadata.get("system_database_url_redacted")
            ),
            "runtime_feedback_export_system_database_driver": (
                system_database_source_metadata.get("system_database_driver")
            ),
            "runtime_feedback_export_system_database_database": (
                system_database_source_metadata.get("system_database_database")
            ),
            "runtime_feedback_export_record_count": int(
                runtime_feedback_manifest.get("record_count", 0) or 0
            ),
            "runtime_feedback_export_preference_record_count": int(
                preference_manifest.get("record_count", 0) or 0
            ),
            "runtime_feedback_export_revision_record_count": int(
                revision_manifest.get("record_count", 0) or 0
            ),
        }
    )
    return training_ops_refresh


def refresh_runtime_feedback_assets_without_db(
    *,
    full_verify_report_path: Path | None = None,
    error: BaseException | None = None,
    db: Session | None = None,
) -> dict[str, object]:
    _normalize_existing_runtime_feedback_artifacts()
    system_database_source_metadata = (
        _system_database_source_metadata(db)
        if db is not None
        else {
            "system_database_url_redacted": None,
            "system_database_driver": None,
            "system_database_database": None,
        }
    )
    runtime_feedback_manifest = _read_json(
        FEEDBACK_OUTPUT.with_name(f"{FEEDBACK_OUTPUT.stem}_manifest.json")
    )
    preference_manifest = _read_json(
        PREFERENCE_OUTPUT.with_name(f"{PREFERENCE_OUTPUT.stem}_manifest.json")
    )
    revision_manifest = _read_json(
        REVISION_OUTPUT.with_name(f"{REVISION_OUTPUT.stem}_manifest.json")
    )
    session_manifest = _read_json(SESSION_OUTPUT_DIR / "session_manifest.json")
    manifests = _normalize_export_manifest_files(
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
        session_manifest=session_manifest,
    )
    runtime_feedback_manifest = manifests["runtime_feedback_manifest"]
    preference_manifest = manifests["preference_manifest"]
    revision_manifest = manifests["revision_manifest"]
    session_manifest = manifests["session_manifest"]
    db_refresh_message = _db_refresh_fallback_message(error)
    runtime_feedback_export_refresh_payload = _runtime_feedback_export_refresh_payload(
        db_refresh_ok=False,
        db_refresh_error_type=type(error).__name__ if error is not None else None,
        db_refresh_message=db_refresh_message,
        system_database_url=None,
        system_database_source_metadata=system_database_source_metadata,
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
    )
    training_ops_refresh = refresh_training_ops_assets(
        full_verify_report_path=full_verify_report_path,
        runtime_feedback_smoke_database_url=None,
        runtime_feedback_export_refresh_payload=runtime_feedback_export_refresh_payload,
    )
    _annotate_training_ops_refresh_with_export_source(
        training_ops_refresh,
        db_refresh_ok=False,
        db_refresh_error_type=type(error).__name__ if error is not None else None,
        db_refresh_message=db_refresh_message,
        system_database_source_metadata=system_database_source_metadata,
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
    )
    _write_training_ops_refresh_report(training_ops_refresh)
    payload = {
        "db_refresh_ok": False,
        "db_refresh_error_type": type(error).__name__ if error is not None else None,
        "db_refresh_message": db_refresh_message,
        "system_database_url": None,
        **system_database_source_metadata,
        "runtime_feedback_output": str(FEEDBACK_OUTPUT),
        "preference_output": str(PREFERENCE_OUTPUT),
        "revision_output": str(REVISION_OUTPUT),
        "session_output_dir": str(SESSION_OUTPUT_DIR),
        "training_ops_refresh_report": str(TRAINING_OPS_REFRESH_REPORT),
        "runtime_feedback_manifest": runtime_feedback_manifest,
        "preference_manifest": preference_manifest,
        "revision_manifest": revision_manifest,
        "session_manifest": session_manifest,
        **_runtime_feedback_collection_workbook_payload(training_ops_refresh),
        "training_ops_refresh": training_ops_refresh,
    }
    return _sanitize_runtime_feedback_refresh_payload(payload)


def refresh_runtime_feedback_assets_from_db(
    db: Session,
    *,
    full_verify_report_path: Path | None = None,
    allow_empty_db_refresh: bool = False,
) -> dict[str, object]:
    system_database_url = _safe_system_database_url(db)
    system_database_source_metadata = _system_database_source_metadata(db)
    _guard_against_empty_runtime_feedback_db_refresh(
        db,
        allow_empty_db_refresh=allow_empty_db_refresh,
    )
    runtime_feedback_manifest = RuntimeFeedbackExporter().export(db=db, output_path=FEEDBACK_OUTPUT)
    preference_manifest = RuntimeFeedbackPreferenceExporter().export(
        feedback_path=FEEDBACK_OUTPUT,
        output_path=PREFERENCE_OUTPUT,
    )
    revision_manifest = RuntimeFeedbackRevisionExporter().export(
        feedback_path=FEEDBACK_OUTPUT,
        output_path=REVISION_OUTPUT,
    )
    session_manifest = SessionTrainingExporter(db).export(output_dir=SESSION_OUTPUT_DIR)
    manifests = _normalize_export_manifest_files(
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
        session_manifest=session_manifest,
    )
    runtime_feedback_manifest = manifests["runtime_feedback_manifest"]
    preference_manifest = manifests["preference_manifest"]
    revision_manifest = manifests["revision_manifest"]
    session_manifest = manifests["session_manifest"]
    runtime_feedback_export_refresh_payload = _runtime_feedback_export_refresh_payload(
        db_refresh_ok=True,
        db_refresh_error_type=None,
        db_refresh_message="",
        system_database_url=system_database_url,
        system_database_source_metadata=system_database_source_metadata,
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
    )
    training_ops_refresh = refresh_training_ops_assets(
        full_verify_report_path=full_verify_report_path,
        runtime_feedback_smoke_database_url=system_database_url,
        runtime_feedback_export_refresh_payload=runtime_feedback_export_refresh_payload,
    )
    _annotate_training_ops_refresh_with_export_source(
        training_ops_refresh,
        db_refresh_ok=True,
        db_refresh_error_type=None,
        db_refresh_message="",
        system_database_source_metadata=system_database_source_metadata,
        runtime_feedback_manifest=runtime_feedback_manifest,
        preference_manifest=preference_manifest,
        revision_manifest=revision_manifest,
    )
    _write_training_ops_refresh_report(training_ops_refresh)

    payload = {
        "db_refresh_ok": True,
        "db_refresh_error_type": None,
        "db_refresh_message": "",
        "system_database_url": system_database_url,
        **system_database_source_metadata,
        "runtime_feedback_output": str(FEEDBACK_OUTPUT),
        "preference_output": str(PREFERENCE_OUTPUT),
        "revision_output": str(REVISION_OUTPUT),
        "session_output_dir": str(SESSION_OUTPUT_DIR),
        "training_ops_refresh_report": str(TRAINING_OPS_REFRESH_REPORT),
        "runtime_feedback_manifest": runtime_feedback_manifest,
        "preference_manifest": preference_manifest,
        "revision_manifest": revision_manifest,
        "session_manifest": session_manifest,
        **_runtime_feedback_collection_workbook_payload(training_ops_refresh),
        "training_ops_refresh": training_ops_refresh,
    }
    return _sanitize_runtime_feedback_refresh_payload(payload)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Re-export runtime feedback and session assets from the configured system DB, then refresh downstream reports."
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "runtime-feedback-export-refresh-latest.json"),
        help="Where to write the refresh summary payload.",
    )
    parser.add_argument(
        "--full-verify-report",
        default=None,
        help="Optional full verification report to use when rebuilding project readiness and release scorecard.",
    )
    parser.add_argument(
        "--allow-empty-db-refresh",
        action="store_true",
        help="Allow a reachable empty system DB to overwrite existing runtime feedback exports.",
    )
    args = parser.parse_args()

    full_verify_report_path = (
        Path(args.full_verify_report) if args.full_verify_report else None
    )
    db = SessionLocal()
    try:
        payload = refresh_runtime_feedback_assets_from_db(
            db,
            full_verify_report_path=full_verify_report_path,
            allow_empty_db_refresh=args.allow_empty_db_refresh,
        )
    except SQLAlchemyError as exc:
        payload = refresh_runtime_feedback_assets_without_db(
            full_verify_report_path=full_verify_report_path,
            error=exc,
            db=db,
        )
    finally:
        db.close()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = _sanitize_runtime_feedback_refresh_payload(payload)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            _runtime_feedback_refresh_stdout_summary(payload),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
