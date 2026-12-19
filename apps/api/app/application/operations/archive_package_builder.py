from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.application.operations.export_service import OperationalExportService

_ARCHIVE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)
_ARCHIVE_TEXT_SUFFIXES = {".csv", ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml"}


def _redact_archive_secret_text(value: Any) -> str:
    redacted = str(value or "")
    for pattern in _ARCHIVE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:operational_archive_secret]", redacted)
    return redacted


def _redact_archive_secrets(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_archive_secret_text(value)
    if isinstance(value, list):
        return [_redact_archive_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_archive_secrets(item) for item in value)
    if isinstance(value, dict):
        return {key: _redact_archive_secrets(item) for key, item in value.items()}
    return value


class OperationalArchivePackageBuilder:
    """Builds operational archive ZIP packages outside HTTP route modules."""

    def __init__(self, export_service: OperationalExportService) -> None:
        self.export_service = export_service

    def build_operational_archive(
        self,
        *,
        domain: str,
        filename_prefix: str,
        briefing: Any,
        handoff: Any,
        include_briefing_json: bool = True,
        extra_json_entries: Mapping[str, Any] | None = None,
        extra_bytes_entries: Mapping[str, bytes] | None = None,
    ) -> bytes:
        archive_manifest = self.export_service.build_archive_manifest(domain, briefing, handoff)
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
            self._write_text(
                archive,
                "README.md",
                self.export_service.render_archive_readme(archive_manifest),
            )
            self._write_text(
                archive,
                f"{filename_prefix}-share-latest.md",
                self.export_service.render_share_markdown(domain, briefing, handoff),
            )
            self._write_json(
                archive,
                f"{filename_prefix}-archive-manifest-latest.json",
                archive_manifest,
            )
            for filename, payload in (extra_json_entries or {}).items():
                self._write_json(archive, filename, payload)
            if include_briefing_json:
                self._write_json(
                    archive,
                    f"{filename_prefix}-briefing-latest.json",
                    briefing,
                )
            self._write_text(
                archive,
                f"{filename_prefix}-briefing-latest.md",
                self.export_service.render_briefing_markdown(domain, briefing),
            )
            self._write_json(
                archive,
                f"{filename_prefix}-handoff-latest.json",
                handoff,
            )
            self._write_text(
                archive,
                f"{filename_prefix}-handoff-latest.md",
                self.export_service.render_handoff_markdown(domain, handoff),
            )
            for filename, payload in (extra_bytes_entries or {}).items():
                archive.writestr(filename, self._prepare_bytes(filename, payload))
        archive_buffer.seek(0)
        return archive_buffer.read()

    def _write_text(self, archive: zipfile.ZipFile, filename: str, content: str) -> None:
        archive.writestr(filename, _redact_archive_secret_text(content))

    def _write_json(self, archive: zipfile.ZipFile, filename: str, payload: Any) -> None:
        archive.writestr(filename, self._dump_json(payload))

    def _dump_json(self, payload: Any) -> str:
        payload = _redact_archive_secrets(payload)
        model_dump_json = getattr(payload, "model_dump_json", None)
        if callable(model_dump_json):
            return _redact_archive_secret_text(model_dump_json(indent=2))
        return json.dumps(payload, ensure_ascii=False, indent=2, default=str)

    def _prepare_bytes(self, filename: str, payload: bytes) -> bytes:
        if Path(filename).suffix.lower() not in _ARCHIVE_TEXT_SUFFIXES:
            return payload
        try:
            return _redact_archive_secret_text(payload.decode("utf-8")).encode("utf-8")
        except UnicodeDecodeError:
            return payload
