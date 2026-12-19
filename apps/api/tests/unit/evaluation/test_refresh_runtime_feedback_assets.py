"""运行时反馈资产刷新测试。

覆盖从 DB 刷新 feedback assets 和输出目录契约。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from evaluation.feedback import refresh_runtime_feedback_assets as refresh_module
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


def test_refresh_runtime_feedback_assets_normalizes_project_local_paths() -> None:
    payload = refresh_module._sanitize_runtime_feedback_refresh_payload(
        {
            "runtime_feedback_output": str(
                refresh_module.ROOT
                / "modeling"
                / "exports"
                / "runtime_feedback"
                / "runtime_feedback.jsonl"
            ),
            "training_ops_refresh": {
                "runtime_feedback_dashboard": str(
                    refresh_module.ROOT
                    / "modeling"
                    / "reports"
                    / "runtime-feedback-dashboard-latest.json"
                ),
                "summary": {
                    "runtime_feedback_export_system_database_database": "insightsql"
                },
            },
        }
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert (
        payload["runtime_feedback_output"]
        == "modeling/exports/runtime_feedback/runtime_feedback.jsonl"
    )
    assert (
        payload["training_ops_refresh"]["runtime_feedback_dashboard"]
        == "modeling/reports/runtime-feedback-dashboard-latest.json"
    )
    assert str(refresh_module.ROOT) not in serialized_payload


def test_refresh_runtime_feedback_assets_from_db(monkeypatch, tmp_path: Path) -> None:
    calls: dict[str, object] = {}

    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", tmp_path / "runtime_feedback.jsonl")
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", tmp_path / "runtime_feedback_preference.jsonl")
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", tmp_path / "runtime_feedback_revision.jsonl")
    monkeypatch.setattr(refresh_module, "SESSION_OUTPUT_DIR", tmp_path / "sessions")
    monkeypatch.setattr(refresh_module, "TRAINING_OPS_REFRESH_REPORT", tmp_path / "training-ops-refresh-latest.json")

    class FakeRuntimeFeedbackExporter:
        def export(self, *, db, output_path):
            calls["feedback_db"] = db
            calls["feedback_output"] = output_path
            return {"record_count": 90}

    class FakePreferenceExporter:
        def export(self, *, feedback_path, output_path):
            calls["preference_feedback_path"] = feedback_path
            calls["preference_output"] = output_path
            return {"record_count": 90}

    class FakeRevisionExporter:
        def export(self, *, feedback_path, output_path):
            calls["revision_feedback_path"] = feedback_path
            calls["revision_output"] = output_path
            return {"record_count": 39}

    class FakeSessionTrainingExporter:
        def __init__(self, db):
            calls["session_db"] = db

        def export(self, *, output_dir):
            calls["session_output_dir"] = output_dir
            return {"record_count": 106}

    monkeypatch.setattr(refresh_module, "RuntimeFeedbackExporter", FakeRuntimeFeedbackExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackPreferenceExporter", FakePreferenceExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackRevisionExporter", FakeRevisionExporter)
    monkeypatch.setattr(refresh_module, "SessionTrainingExporter", FakeSessionTrainingExporter)
    def fake_refresh_training_ops_assets(
        *,
        full_verify_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
        runtime_feedback_export_refresh_payload: dict[str, object] | None = None,
    ):
        calls["full_verify_report_path"] = full_verify_report_path
        calls["runtime_feedback_smoke_database_url"] = runtime_feedback_smoke_database_url
        calls["runtime_feedback_export_refresh_payload"] = (
            runtime_feedback_export_refresh_payload
        )
        return {
            "summary": {"runtime_feedback_record_count": 90, "combined_train_count": 134},
            "runtime_feedback_collection_workbook_manifest": str(
                tmp_path / "runtime_feedback_collection_workbook_manifest.json"
            ),
            "runtime_feedback_collection_workbook_summary": {
                "candidate_count": 47,
                "planned_feedback_record_count": 44,
                "planned_preference_label_count": 4,
                "planned_revision_label_count": 9,
            },
        }

    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        fake_refresh_training_ops_assets,
    )

    class FakeBind:
        url = "sqlite:////tmp/runtime-feedback-smoke-clean-system.db"

    class FakeDb:
        def get_bind(self):
            return FakeBind()

    fake_db = FakeDb()
    full_verify_report = tmp_path / "full-verify-latest.json"
    payload = refresh_module.refresh_runtime_feedback_assets_from_db(
        fake_db,
        full_verify_report_path=full_verify_report,
    )

    assert payload["system_database_url"] == (
        "sqlite:////tmp/runtime-feedback-smoke-clean-system.db"
    )
    assert payload["runtime_feedback_manifest"] == {"record_count": 90}
    assert payload["preference_manifest"] == {"record_count": 90}
    assert payload["revision_manifest"] == {"record_count": 39}
    assert payload["session_manifest"] == {"record_count": 106}
    assert payload["training_ops_refresh"]["summary"]["runtime_feedback_record_count"] == 90
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_db_refresh_ok"
    ] is True
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_system_database_url_redacted"
    ] == "sqlite:////tmp/runtime-feedback-smoke-clean-system.db"
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_record_count"
    ] == 90
    persisted_refresh = json.loads(
        (tmp_path / "training-ops-refresh-latest.json").read_text(encoding="utf-8")
    )
    assert persisted_refresh["summary"]["runtime_feedback_export_db_refresh_ok"] is True
    assert payload["runtime_feedback_collection_workbook_manifest"] == (
        tmp_path / "runtime_feedback_collection_workbook_manifest.json"
    ).relative_to(refresh_module.ROOT).as_posix()
    assert payload["runtime_feedback_collection_workbook_summary"] == {
        "candidate_count": 47,
        "planned_feedback_record_count": 44,
        "planned_preference_label_count": 4,
        "planned_revision_label_count": 9,
    }
    assert (tmp_path / "training-ops-refresh-latest.json").exists()
    assert calls["feedback_db"] is fake_db
    assert calls["session_db"] is fake_db
    assert calls["full_verify_report_path"] == full_verify_report
    assert calls["runtime_feedback_smoke_database_url"] == (
        "sqlite:////tmp/runtime-feedback-smoke-clean-system.db"
    )
    assert calls["runtime_feedback_export_refresh_payload"] == {
        "db_refresh_ok": True,
        "db_refresh_error_type": None,
        "db_refresh_message": "",
        "system_database_url": "sqlite:////tmp/runtime-feedback-smoke-clean-system.db",
        "system_database_url_redacted": "sqlite:////tmp/runtime-feedback-smoke-clean-system.db",
        "system_database_driver": None,
        "system_database_database": None,
        "runtime_feedback_manifest": {"record_count": 90},
        "preference_manifest": {"record_count": 90},
        "revision_manifest": {"record_count": 39},
    }
    assert calls["feedback_output"] == tmp_path / "runtime_feedback.jsonl"
    assert calls["preference_feedback_path"] == tmp_path / "runtime_feedback.jsonl"
    assert calls["revision_feedback_path"] == tmp_path / "runtime_feedback.jsonl"
    assert calls["session_output_dir"] == tmp_path / "sessions"


def test_refresh_runtime_feedback_assets_from_db_normalizes_export_manifest_files(
    monkeypatch,
    tmp_path: Path,
) -> None:
    feedback_output = tmp_path / "runtime_feedback.jsonl"
    preference_output = tmp_path / "runtime_feedback_preference.jsonl"
    revision_output = tmp_path / "runtime_feedback_revision.jsonl"
    session_output_dir = tmp_path / "sessions"
    training_ops_report = tmp_path / "training-ops-refresh-latest.json"
    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", feedback_output)
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", preference_output)
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", revision_output)
    monkeypatch.setattr(refresh_module, "SESSION_OUTPUT_DIR", session_output_dir)
    monkeypatch.setattr(refresh_module, "TRAINING_OPS_REFRESH_REPORT", training_ops_report)

    def write_manifest_for_output(output_path: Path, payload: dict[str, object]) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")
        output_path.with_name(f"{output_path.stem}_manifest.json").write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )

    class FakeRuntimeFeedbackExporter:
        def export(self, *, db, output_path):
            payload = {
                "output_path": str(output_path),
                "record_count": 2,
            }
            write_manifest_for_output(output_path, payload)
            return payload

    class FakePreferenceExporter:
        def export(self, *, feedback_path, output_path):
            payload = {
                "output_path": str(output_path),
                "feedback_path": str(feedback_path),
                "record_count": 2,
            }
            write_manifest_for_output(output_path, payload)
            return payload

    class FakeRevisionExporter:
        def export(self, *, feedback_path, output_path):
            payload = {
                "output_path": str(output_path),
                "feedback_path": str(feedback_path),
                "record_count": 1,
            }
            write_manifest_for_output(output_path, payload)
            return payload

    class FakeSessionTrainingExporter:
        def __init__(self, db):
            pass

        def export(self, *, output_dir):
            output_dir.mkdir(parents=True)
            payload = {"output_dir": str(output_dir), "session_count": 2}
            (output_dir / "session_manifest.json").write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
            return payload

    monkeypatch.setattr(refresh_module, "RuntimeFeedbackExporter", FakeRuntimeFeedbackExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackPreferenceExporter", FakePreferenceExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackRevisionExporter", FakeRevisionExporter)
    monkeypatch.setattr(refresh_module, "SessionTrainingExporter", FakeSessionTrainingExporter)
    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        lambda **_kwargs: {
            "summary": {"runtime_feedback_record_count": 2},
            "runtime_feedback_collection_workbook_manifest": "",
            "runtime_feedback_collection_workbook_summary": {},
        },
    )

    class FakeBind:
        url = "sqlite:///runtime-feedback.db"

    class FakeDb:
        def get_bind(self):
            return FakeBind()

    payload = refresh_module.refresh_runtime_feedback_assets_from_db(FakeDb())
    serialized_payload = json.dumps(payload, ensure_ascii=False)

    assert str(tmp_path) not in serialized_payload
    assert payload["runtime_feedback_manifest"]["output_path"] == (
        "runtime/test-artifacts/api/"
        f"{tmp_path.name}/runtime_feedback.jsonl"
    )
    assert payload["session_manifest"]["output_dir"] == (
        "runtime/test-artifacts/api/"
        f"{tmp_path.name}/sessions"
    )
    for manifest_path in (
        feedback_output.with_name("runtime_feedback_manifest.json"),
        preference_output.with_name("runtime_feedback_preference_manifest.json"),
        revision_output.with_name("runtime_feedback_revision_manifest.json"),
        session_output_dir / "session_manifest.json",
    ):
        manifest_text = manifest_path.read_text(encoding="utf-8")
        assert str(tmp_path) not in manifest_text


def test_refresh_runtime_feedback_assets_from_db_rejects_empty_db_when_existing_export_has_records(
    monkeypatch, tmp_path: Path
) -> None:
    calls: dict[str, object] = {}

    feedback_output = tmp_path / "runtime_feedback.jsonl"
    preference_output = tmp_path / "runtime_feedback_preference.jsonl"
    revision_output = tmp_path / "runtime_feedback_revision.jsonl"
    feedback_output.with_name("runtime_feedback_manifest.json").write_text(
        json.dumps({"record_count": 55}),
        encoding="utf-8",
    )
    feedback_output.write_text(
        json.dumps({"feedback_id": "existing"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", feedback_output)
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", preference_output)
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", revision_output)

    class FakeQuery:
        def count(self):
            return 0

    class FakeBind:
        url = make_url("postgresql+psycopg://insightsql:secret@localhost:5432/insightsql")

    class FakeDb:
        def get_bind(self):
            return FakeBind()

        def query(self, model):
            calls["count_model"] = model
            return FakeQuery()

    class FailingIfCalledExporter:
        def export(self, *, db, output_path):
            calls["export_called"] = True
            output_path.write_text("", encoding="utf-8")
            return {"record_count": 0}

    monkeypatch.setattr(
        refresh_module,
        "RuntimeFeedbackExporter",
        FailingIfCalledExporter,
    )

    try:
        refresh_module.refresh_runtime_feedback_assets_from_db(FakeDb())
    except refresh_module.RuntimeFeedbackEmptyRefreshError as exc:
        assert "系统数据库可连接但运行反馈记录为空" in str(exc)
    else:
        raise AssertionError("empty DB refresh should preserve existing runtime feedback")

    assert calls["count_model"].__name__ == "QuerySessionFeedbackModel"
    assert calls.get("export_called") is None
    assert feedback_output.read_text(encoding="utf-8").strip() == (
        json.dumps({"feedback_id": "existing"}, ensure_ascii=False)
    )


def test_refresh_runtime_feedback_assets_redacts_non_sqlite_source_url(
    monkeypatch, tmp_path: Path
) -> None:
    calls: dict[str, object] = {}

    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", tmp_path / "runtime_feedback.jsonl")
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", tmp_path / "runtime_feedback_preference.jsonl")
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", tmp_path / "runtime_feedback_revision.jsonl")
    monkeypatch.setattr(refresh_module, "SESSION_OUTPUT_DIR", tmp_path / "sessions")
    monkeypatch.setattr(
        refresh_module,
        "TRAINING_OPS_REFRESH_REPORT",
        tmp_path / "training-ops-refresh-latest.json",
    )

    class FakeRuntimeFeedbackExporter:
        def export(self, *, db, output_path):
            output_path.write_text("", encoding="utf-8")
            return {"record_count": 1}

    class FakePreferenceExporter:
        def export(self, *, feedback_path, output_path):
            output_path.write_text("", encoding="utf-8")
            return {"record_count": 1}

    class FakeRevisionExporter:
        def export(self, *, feedback_path, output_path):
            output_path.write_text("", encoding="utf-8")
            return {"record_count": 1}

    class FakeSessionTrainingExporter:
        def __init__(self, db):
            pass

        def export(self, *, output_dir):
            output_dir.mkdir(parents=True)
            return {"record_count": 1}

    monkeypatch.setattr(refresh_module, "RuntimeFeedbackExporter", FakeRuntimeFeedbackExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackPreferenceExporter", FakePreferenceExporter)
    monkeypatch.setattr(refresh_module, "RuntimeFeedbackRevisionExporter", FakeRevisionExporter)
    monkeypatch.setattr(refresh_module, "SessionTrainingExporter", FakeSessionTrainingExporter)

    def fake_refresh_training_ops_assets(
        *,
        full_verify_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
        runtime_feedback_export_refresh_payload: dict[str, object] | None = None,
    ):
        calls["runtime_feedback_smoke_database_url"] = runtime_feedback_smoke_database_url
        calls["runtime_feedback_export_refresh_payload"] = (
            runtime_feedback_export_refresh_payload
        )
        return {
            "summary": {"runtime_feedback_record_count": 1},
            "runtime_feedback_collection_workbook_manifest": "",
            "runtime_feedback_collection_workbook_summary": {},
        }

    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        fake_refresh_training_ops_assets,
    )

    class FakeBind:
        url = make_url("postgresql+psycopg://insightsql:super-secret@localhost:5432/insightsql")

    class FakeDb:
        def get_bind(self):
            return FakeBind()

    payload = refresh_module.refresh_runtime_feedback_assets_from_db(FakeDb())

    assert payload["db_refresh_ok"] is True
    assert payload["system_database_url"] is None
    assert payload["system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@localhost:5432/insightsql"
    )
    assert payload["system_database_driver"] == "postgresql+psycopg"
    assert payload["system_database_database"] == "insightsql"
    assert "super-secret" not in json.dumps(payload)
    assert calls["runtime_feedback_smoke_database_url"] is None
    refresh_payload = calls["runtime_feedback_export_refresh_payload"]
    assert isinstance(refresh_payload, dict)
    assert refresh_payload["system_database_url"] is None
    assert refresh_payload["system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@localhost:5432/insightsql"
    )
    assert "super-secret" not in json.dumps(refresh_payload)


def test_refresh_runtime_feedback_assets_main_falls_back_when_db_unavailable(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    calls: dict[str, object] = {}
    output_path = tmp_path / "runtime-feedback-export-refresh-latest.json"
    full_verify_report = tmp_path / "full-verify-latest.json"
    feedback_output = tmp_path / "runtime_feedback.jsonl"
    preference_output = tmp_path / "runtime_feedback_preference.jsonl"
    revision_output = tmp_path / "runtime_feedback_revision.jsonl"
    session_output_dir = tmp_path / "sessions"
    session_output_dir.mkdir()
    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", feedback_output)
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", preference_output)
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", revision_output)
    monkeypatch.setattr(refresh_module, "SESSION_OUTPUT_DIR", session_output_dir)
    monkeypatch.setattr(
        refresh_module,
        "TRAINING_OPS_REFRESH_REPORT",
        tmp_path / "training-ops-refresh-latest.json",
    )
    feedback_output.with_name("runtime_feedback_manifest.json").write_text(
        json.dumps({"record_count": 6}),
        encoding="utf-8",
    )
    feedback_output.write_text(
        json.dumps(
            {
                "ui_context": {"result_quality_warning_labels": ["洞察 fallback"]},
                "trace": {
                    "result_quality_summary": {
                        "warning_labels": ["洞察 fallback"],
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    preference_output.with_name("runtime_feedback_preference_manifest.json").write_text(
        json.dumps({"record_count": 6}),
        encoding="utf-8",
    )
    preference_output.write_text(
        json.dumps(
            {
                "input": {
                    "ui_context": {"result_quality_warning_labels": ["洞察 fallback"]}
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    revision_output.with_name("runtime_feedback_revision_manifest.json").write_text(
        json.dumps({"record_count": 1}),
        encoding="utf-8",
    )
    revision_output.write_text(
        json.dumps(
            {
                "input": {
                    "trace": {
                        "result_quality_summary": {
                            "warning_labels": ["洞察 fallback"],
                        }
                    }
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_output_dir / "session_manifest.json").write_text(
        json.dumps({"session_count": 53}),
        encoding="utf-8",
    )

    class FakeDb:
        def get_bind(self):
            class FakeBind:
                url = make_url(
                    "postgresql+psycopg://insightsql:super-secret@localhost:5432/insightsql"
                )

            return FakeBind()

        def close(self):
            calls["db_closed"] = True

    class FailingRuntimeFeedbackExporter:
        def export(self, *, db, output_path):
            raise SQLAlchemyError("database unavailable")

    def fake_refresh_training_ops_assets(
        *,
        full_verify_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
        runtime_feedback_export_refresh_payload: dict[str, object] | None = None,
    ):
        calls["full_verify_report_path"] = full_verify_report_path
        calls["runtime_feedback_smoke_database_url"] = runtime_feedback_smoke_database_url
        calls["runtime_feedback_export_refresh_payload"] = (
            runtime_feedback_export_refresh_payload
        )
        return {
            "summary": {
                "runtime_feedback_record_count": 1,
                "release_scorecard_blocker_count": 7,
                "release_scorecard_status": "attention",
            },
            "runtime_feedback_collection_workbook_manifest": str(
                tmp_path / "runtime_feedback_collection_workbook_manifest.json"
            ),
            "runtime_feedback_collection_workbook_summary": {
                "candidate_count": 47,
                "planned_feedback_record_count": 44,
                "planned_preference_label_count": 4,
                "planned_revision_label_count": 9,
            },
        }

    monkeypatch.setattr(refresh_module, "SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(
        refresh_module,
        "RuntimeFeedbackExporter",
        FailingRuntimeFeedbackExporter,
    )
    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        fake_refresh_training_ops_assets,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "refresh_runtime_feedback_assets.py",
            "--full-verify-report",
            str(full_verify_report),
            "--output",
            str(output_path),
        ],
    )

    refresh_module.main()

    stdout_summary = json.loads(capsys.readouterr().out)
    assert stdout_summary["runtime_feedback_record_count"] == 1
    assert stdout_summary["runtime_feedback_export_record_count"] == 6
    assert "release_scorecard_blocker_count" not in stdout_summary
    assert "release_scorecard_status" not in stdout_summary

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["db_refresh_ok"] is False
    assert payload["db_refresh_error_type"] == "SQLAlchemyError"
    assert payload["db_refresh_message"] == (
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert payload["system_database_url"] is None
    assert payload["system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@localhost:5432/insightsql"
    )
    assert payload["system_database_driver"] == "postgresql+psycopg"
    assert payload["system_database_database"] == "insightsql"
    assert "super-secret" not in json.dumps(payload)
    for exported_path in (feedback_output, preference_output, revision_output):
        exported_text = exported_path.read_text(encoding="utf-8")
        assert "洞察 fallback" not in exported_text
        assert "洞察回退" in exported_text
    assert payload["runtime_feedback_manifest"] == {"record_count": 6}
    assert payload["preference_manifest"] == {"record_count": 6}
    assert payload["revision_manifest"] == {"record_count": 1}
    assert payload["session_manifest"] == {"session_count": 53}
    assert payload["training_ops_refresh"]["summary"]["runtime_feedback_record_count"] == 1
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_db_refresh_ok"
    ] is False
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_db_refresh_error_type"
    ] == "SQLAlchemyError"
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_db_refresh_message"
    ] == "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_system_database_url_redacted"
    ] == "postgresql+psycopg://insightsql:***@localhost:5432/insightsql"
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_record_count"
    ] == 6
    assert payload["training_ops_refresh"]["summary"]["release_scorecard_blocker_count"] == 7
    assert payload["training_ops_refresh"]["summary"]["release_scorecard_status"] == "attention"
    persisted_refresh = json.loads(
        (tmp_path / "training-ops-refresh-latest.json").read_text(encoding="utf-8")
    )
    assert (
        persisted_refresh["summary"]["runtime_feedback_export_db_refresh_error_type"]
        == "SQLAlchemyError"
    )
    assert (
        persisted_refresh["summary"]["runtime_feedback_export_db_refresh_message"]
        == "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert "System database unavailable" not in serialized_payload
    assert "existing runtime feedback artifacts" not in serialized_payload
    assert payload["runtime_feedback_collection_workbook_manifest"] == (
        tmp_path / "runtime_feedback_collection_workbook_manifest.json"
    ).relative_to(refresh_module.ROOT).as_posix()
    assert payload["runtime_feedback_collection_workbook_summary"] == {
        "candidate_count": 47,
        "planned_feedback_record_count": 44,
        "planned_preference_label_count": 4,
        "planned_revision_label_count": 9,
    }
    assert calls["full_verify_report_path"] == full_verify_report
    refresh_payload = calls["runtime_feedback_export_refresh_payload"]
    assert isinstance(refresh_payload, dict)
    assert refresh_payload["db_refresh_ok"] is False
    assert refresh_payload["db_refresh_error_type"] == "SQLAlchemyError"
    assert refresh_payload["db_refresh_message"] == (
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。"
    )
    assert refresh_payload["system_database_url"] is None
    assert refresh_payload["system_database_url_redacted"] == (
        "postgresql+psycopg://insightsql:***@localhost:5432/insightsql"
    )
    assert refresh_payload["runtime_feedback_manifest"] == {"record_count": 6}
    assert calls["runtime_feedback_smoke_database_url"] is None
    assert calls["db_closed"] is True


def test_refresh_runtime_feedback_assets_main_preserves_existing_exports_when_db_is_empty(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    calls: dict[str, object] = {}
    output_path = tmp_path / "runtime-feedback-export-refresh-latest.json"
    feedback_output = tmp_path / "runtime_feedback.jsonl"
    preference_output = tmp_path / "runtime_feedback_preference.jsonl"
    revision_output = tmp_path / "runtime_feedback_revision.jsonl"
    session_output_dir = tmp_path / "sessions"
    session_output_dir.mkdir()
    monkeypatch.setattr(refresh_module, "FEEDBACK_OUTPUT", feedback_output)
    monkeypatch.setattr(refresh_module, "PREFERENCE_OUTPUT", preference_output)
    monkeypatch.setattr(refresh_module, "REVISION_OUTPUT", revision_output)
    monkeypatch.setattr(refresh_module, "SESSION_OUTPUT_DIR", session_output_dir)
    monkeypatch.setattr(
        refresh_module,
        "TRAINING_OPS_REFRESH_REPORT",
        tmp_path / "training-ops-refresh-latest.json",
    )
    feedback_output.with_name("runtime_feedback_manifest.json").write_text(
        json.dumps({"record_count": 55}),
        encoding="utf-8",
    )
    feedback_output.write_text(
        json.dumps({"feedback_id": "existing"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    preference_output.with_name("runtime_feedback_preference_manifest.json").write_text(
        json.dumps({"record_count": 55}),
        encoding="utf-8",
    )
    revision_output.with_name("runtime_feedback_revision_manifest.json").write_text(
        json.dumps({"record_count": 14}),
        encoding="utf-8",
    )
    (session_output_dir / "session_manifest.json").write_text(
        json.dumps({"session_count": 12}),
        encoding="utf-8",
    )

    class FakeQuery:
        def count(self):
            return 0

    class FakeDb:
        def get_bind(self):
            class FakeBind:
                url = make_url(
                    "postgresql+psycopg://insightsql:super-secret@localhost:5432/insightsql"
                )

            return FakeBind()

        def query(self, model):
            calls["count_model"] = model
            return FakeQuery()

        def close(self):
            calls["db_closed"] = True

    class FailingIfCalledExporter:
        def export(self, *, db, output_path):
            calls["export_called"] = True
            output_path.write_text("", encoding="utf-8")
            return {"record_count": 0}

    def fake_refresh_training_ops_assets(
        *,
        full_verify_report_path: Path | None = None,
        runtime_feedback_smoke_database_url: str | None = None,
        runtime_feedback_export_refresh_payload: dict[str, object] | None = None,
    ):
        calls["runtime_feedback_smoke_database_url"] = runtime_feedback_smoke_database_url
        calls["runtime_feedback_export_refresh_payload"] = (
            runtime_feedback_export_refresh_payload
        )
        return {
            "summary": {"runtime_feedback_record_count": 55},
            "runtime_feedback_collection_workbook_manifest": "",
            "runtime_feedback_collection_workbook_summary": {},
        }

    monkeypatch.setattr(refresh_module, "SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(
        refresh_module,
        "RuntimeFeedbackExporter",
        FailingIfCalledExporter,
    )
    monkeypatch.setattr(
        refresh_module,
        "refresh_training_ops_assets",
        fake_refresh_training_ops_assets,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "refresh_runtime_feedback_assets.py",
            "--output",
            str(output_path),
        ],
    )

    refresh_module.main()

    stdout_summary = json.loads(capsys.readouterr().out)
    assert stdout_summary["runtime_feedback_export_db_refresh_ok"] is False
    assert stdout_summary["runtime_feedback_export_record_count"] == 55

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["db_refresh_ok"] is False
    assert payload["db_refresh_error_type"] == "RuntimeFeedbackEmptyRefreshError"
    assert payload["db_refresh_message"] == (
        "系统数据库可连接但运行反馈记录为空；已保留现有运行反馈导出物，未用空库覆盖。"
    )
    assert payload["runtime_feedback_manifest"] == {"record_count": 55}
    assert payload["training_ops_refresh"]["summary"][
        "runtime_feedback_export_db_refresh_message"
    ] == "系统数据库可连接但运行反馈记录为空；已保留现有运行反馈导出物，未用空库覆盖。"
    assert calls["runtime_feedback_smoke_database_url"] is None
    assert calls["runtime_feedback_export_refresh_payload"]["db_refresh_ok"] is False
    assert calls.get("export_called") is None
    assert calls["db_closed"] is True
    assert feedback_output.read_text(encoding="utf-8").strip() == (
        json.dumps({"feedback_id": "existing"}, ensure_ascii=False)
    )
