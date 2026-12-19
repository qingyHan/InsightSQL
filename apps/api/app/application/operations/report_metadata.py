"""Current report metadata contract for operational artifacts."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.infrastructure.vcs.git_revision import resolve_git_revision

SourceRevisionResolver = Callable[[], str | None]


def current_utc_iso() -> str:
    return datetime.now(UTC).isoformat()


def read_report_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    metadata = payload.get("report_metadata")
    return metadata if isinstance(metadata, dict) else {}


def extract_report_generated_at(payload: dict[str, Any], path: Path) -> str | None:
    value = payload.get("generated_at")
    if isinstance(value, str) and value.strip():
        return value.strip()
    metadata = read_report_metadata(payload)
    metadata_value = metadata.get("generated_at")
    if isinstance(metadata_value, str) and metadata_value.strip():
        return metadata_value.strip()
    if path.exists():
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
    return None


def extract_report_source_revision(payload: dict[str, Any]) -> str | None:
    value = payload.get("source_revision")
    if isinstance(value, str) and value.strip():
        return value.strip()
    metadata = read_report_metadata(payload)
    metadata_value = metadata.get("source_revision")
    if isinstance(metadata_value, str) and metadata_value.strip():
        return metadata_value.strip()
    return None


def stamp_report_metadata(
    path: Path,
    *,
    report_kind: str | None = None,
    source_revision: str | None = None,
    resolve_source_revision: SourceRevisionResolver | None = None,
) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}

    generated_at = current_utc_iso()
    revision = (
        source_revision
        if source_revision is not None
        else (resolve_source_revision or resolve_git_revision)()
    )
    payload["generated_at"] = generated_at
    if revision:
        payload["source_revision"] = revision
    metadata = read_report_metadata(payload)
    metadata.update(
        {
            "generated_at": generated_at,
            "source_revision": revision,
            "report_kind": report_kind or metadata.get("report_kind") or path.stem,
            "schema_version": "insightsql-report-current",
        }
    )
    payload["report_metadata"] = metadata
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
