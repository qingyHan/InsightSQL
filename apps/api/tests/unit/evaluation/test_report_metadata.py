"""报告 metadata 契约测试。

覆盖应用层报告 metadata、Git revision 基础设施和 evaluation 兼容入口。"""

from __future__ import annotations

import json

from evaluation.reporting import report_metadata as evaluation_report_metadata

from app.application.operations import report_metadata
from app.infrastructure.vcs import git_revision


def test_resolve_git_revision_returns_clean_head(monkeypatch) -> None:
    monkeypatch.delenv(git_revision.REPORT_SOURCE_REVISION_ENV, raising=False)

    def fake_run_git_command(*args: str) -> str | None:
        if args == ("rev-parse", "HEAD"):
            return "abc123"
        if args == ("status", "--short", "--untracked-files=all"):
            return ""
        return None

    monkeypatch.setattr(git_revision, "_run_git_command", fake_run_git_command)
    git_revision.resolve_git_revision.cache_clear()
    try:
        assert git_revision.resolve_git_revision() == "abc123"
    finally:
        git_revision.resolve_git_revision.cache_clear()


def test_resolve_git_revision_appends_dirty_fingerprint(monkeypatch) -> None:
    monkeypatch.delenv(git_revision.REPORT_SOURCE_REVISION_ENV, raising=False)

    def fake_run_git_command(*args: str) -> str | None:
        if args == ("rev-parse", "HEAD"):
            return "abc123"
        if args == ("status", "--short", "--untracked-files=all"):
            return " M apps/api/app/api/dependencies.py\n?? apps/web/src/services/api.test.ts"
        return None

    monkeypatch.setattr(git_revision, "_run_git_command", fake_run_git_command)
    git_revision.resolve_git_revision.cache_clear()
    try:
        revision = git_revision.resolve_git_revision()
    finally:
        git_revision.resolve_git_revision.cache_clear()

    assert revision is not None
    assert revision.startswith("abc123-dirty-")


def test_resolve_git_revision_uses_report_source_revision_override(monkeypatch) -> None:
    monkeypatch.setenv(git_revision.REPORT_SOURCE_REVISION_ENV, "verified-revision")
    monkeypatch.setattr(
        git_revision,
        "_run_git_command",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Git must not be queried")),
    )
    git_revision.resolve_git_revision.cache_clear()
    try:
        assert git_revision.resolve_git_revision() == "verified-revision"
    finally:
        git_revision.resolve_git_revision.cache_clear()


def test_stamp_report_metadata_uses_current_schema_label(tmp_path, monkeypatch) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps({"summary": "ok"}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(report_metadata, "resolve_git_revision", lambda: "abc123")
    monkeypatch.setattr(report_metadata, "current_utc_iso", lambda: "2026-06-16T00:00:00+00:00")

    payload = report_metadata.stamp_report_metadata(report_path, report_kind="smoke_report")

    assert payload["report_metadata"]["schema_version"] == "insightsql-report-current"
    assert payload["report_metadata"]["report_kind"] == "smoke_report"


def test_evaluation_report_metadata_reexports_current_contract() -> None:
    assert evaluation_report_metadata.stamp_report_metadata is report_metadata.stamp_report_metadata
    assert evaluation_report_metadata.resolve_git_revision is git_revision.resolve_git_revision
