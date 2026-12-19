"""Resolve source revision metadata from the local Git checkout."""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from hashlib import sha1
from pathlib import Path

from app.core.project_paths import resolve_project_root

ROOT = resolve_project_root(Path(__file__).resolve())
REPORT_SOURCE_REVISION_ENV = "INSIGHTSQL_REPORT_SOURCE_REVISION"


def _run_git_command(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:  # noqa: BLE001
        return None
    output = result.stdout.strip()
    if result.returncode != 0 or not output:
        return None
    return output


def _resolve_git_status_fingerprint() -> str | None:
    status_output = _run_git_command("status", "--short", "--untracked-files=all")
    if status_output is None:
        return None
    normalized = "\n".join(line.rstrip() for line in status_output.splitlines() if line.strip())
    if not normalized:
        return ""
    return sha1(normalized.encode("utf-8")).hexdigest()[:12]


@lru_cache(maxsize=1)
def resolve_git_revision() -> str | None:
    configured_revision = os.environ.get(REPORT_SOURCE_REVISION_ENV, "").strip()
    if configured_revision:
        return configured_revision
    revision = _run_git_command("rev-parse", "HEAD")
    if not revision:
        return None
    status_fingerprint = _resolve_git_status_fingerprint()
    if status_fingerprint is None:
        return revision
    if not status_fingerprint:
        return revision
    return f"{revision}-dirty-{status_fingerprint}"
