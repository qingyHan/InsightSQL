from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class EvaluationRunReportWriter:
    """Persist evaluation run reports in the canonical JSON format."""

    def write_report(self, output_path: Path, report: dict[str, Any]) -> None:
        self._write_json(output_path, report)
        self._partial_snapshot_path(output_path).unlink(missing_ok=True)

    def write_partial_snapshot(
        self,
        output_path: Path,
        *,
        cases: list[dict[str, Any]],
        dataset_path: Path,
        mode: str,
        dataset_meta: dict[str, Any] | None,
    ) -> None:
        partial_report = {
            "dataset_path": str(dataset_path),
            "mode": mode,
            "case_count": len(cases),
            "partial": True,
            "cases": cases,
            "dataset_meta": dataset_meta,
        }
        self._write_json(self._partial_snapshot_path(output_path), partial_report)

    def _partial_snapshot_path(self, output_path: Path) -> Path:
        return output_path.with_suffix(".partial.json")

    def _write_json(self, output_path: Path, payload: dict[str, Any]) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
