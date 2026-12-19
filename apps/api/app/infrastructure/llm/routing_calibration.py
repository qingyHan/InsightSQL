from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.project_paths import resolve_project_root


class RoutingCalibrationProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._cached_thresholds: dict[str, int] | None = None
        self._cached_artifact_mtime_ns: int | None = None

    def get_thresholds(self) -> dict[str, int]:
        base_thresholds = {
            "local_llm_route_score_max": int(self.settings.local_llm_route_score_max),
            "hybrid_strong_model_threshold": int(
                getattr(self.settings, "hybrid_strong_model_threshold", 6)
            ),
            "local_hybrid_strong_model_threshold": int(
                getattr(self.settings, "local_hybrid_strong_model_threshold", 6)
            ),
        }
        if not self.settings.route_calibration_artifact_enabled:
            return base_thresholds

        artifact_path = self._artifact_path()
        if artifact_path is None or not artifact_path.exists():
            return base_thresholds

        try:
            mtime_ns = artifact_path.stat().st_mtime_ns
        except OSError:
            return base_thresholds
        if self._cached_thresholds is not None and self._cached_artifact_mtime_ns == mtime_ns:
            return {**base_thresholds, **self._cached_thresholds}

        try:
            payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return base_thresholds

        artifact_thresholds = self._coerce_thresholds(payload)
        self._cached_thresholds = artifact_thresholds
        self._cached_artifact_mtime_ns = mtime_ns
        return {**base_thresholds, **artifact_thresholds}

    def _artifact_path(self) -> Path | None:
        if self.settings.route_calibration_artifact_path:
            return Path(self.settings.route_calibration_artifact_path)
        if self.settings.app_env == "test":
            return None
        root = resolve_project_root(Path(__file__).resolve())
        return root / "modeling" / "reports" / "model-route-calibration-latest.json"

    def _coerce_thresholds(self, payload: Any) -> dict[str, int]:
        if not isinstance(payload, dict):
            return {}
        raw_thresholds = payload.get("suggested_thresholds") or payload.get("thresholds")
        if not isinstance(raw_thresholds, dict):
            return {}
        normalized: dict[str, int] = {}
        for key in (
            "local_llm_route_score_max",
            "hybrid_strong_model_threshold",
            "local_hybrid_strong_model_threshold",
        ):
            value = raw_thresholds.get(key)
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                normalized[key] = max(int(value), 0)
        return normalized
