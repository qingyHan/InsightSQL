from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.application.operations.report_metadata import (
    extract_report_generated_at,
    extract_report_source_revision,
)
from app.core.project_paths import resolve_project_root

ArtifactRegistry = Mapping[str, tuple[str, Path]]


class TrainingArtifactStore:
    """Unified access layer for offline reports and delivery documents."""

    def __init__(self, *, project_root: Path | None = None) -> None:
        self.project_root = project_root or resolve_project_root(Path(__file__).resolve())

    def display_path(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.project_root.resolve()).as_posix()
        except ValueError:
            return path.name

    def read_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}

    def read_summary(self, path: Path) -> dict[str, Any]:
        summary = self.read_json(path).get("summary", {})
        return summary if isinstance(summary, dict) else {}

    def updated_at(self, path: Path) -> str | None:
        if not path.exists():
            return None
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()

    def snapshot_entry(
        self,
        key: str,
        label: str,
        path: Path,
        *,
        kind: str,
        download_prefix: str | None = None,
        include_markdown_download: bool = False,
    ) -> dict[str, Any]:
        payload = self.read_json(path) if kind == "report" else {}
        updated_at = self.updated_at(path)
        markdown_path = path.with_suffix(".md")
        entry: dict[str, Any] = {
            "key": key,
            "label": label,
            "kind": kind,
            "path": self.display_path(path),
            "exists": path.exists(),
            "updated_at": updated_at,
            "generated_at": extract_report_generated_at(payload, path) if payload else updated_at,
            "source_revision": extract_report_source_revision(payload) if payload else None,
            "filename": path.name,
            "size_bytes": path.stat().st_size if path.exists() else 0,
        }
        if download_prefix:
            entry["download_path"] = f"{download_prefix}/{key}"
            if include_markdown_download and markdown_path.exists():
                entry["markdown_download_path"] = f"{download_prefix}/{key}.md"
                entry["markdown_filename"] = markdown_path.name
            else:
                entry["markdown_download_path"] = None
                entry["markdown_filename"] = None
        return entry

    def build_snapshot_entries(
        self,
        registry: ArtifactRegistry,
        *,
        kind: str,
        download_prefix: str | None = None,
        include_markdown_download: bool = False,
    ) -> list[dict[str, Any]]:
        return [
            self.snapshot_entry(
                key,
                label,
                path,
                kind=kind,
                download_prefix=download_prefix,
                include_markdown_download=include_markdown_download,
            )
            for key, (label, path) in registry.items()
        ]

    def resolve(self, registry: ArtifactRegistry, key: str) -> tuple[str, Path] | None:
        return registry.get(key)

    def read_bytes(self, path: Path) -> bytes:
        return path.read_bytes()

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def resolve_markdown_path(self, path: Path) -> Path:
        return path.with_suffix(".md")
