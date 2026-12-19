"""Centralized pipeline tuning configuration.

All magic numbers that control scoring, thresholds, and weights across the
query pipeline are loaded from ``configs/runtime/pipeline_tuning.json`` with mtime
caching (same pattern as ``RoutingCalibrationProvider``).  Callers use the
module-level ``get_pipeline_tuning()`` singleton.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.project_paths import resolve_project_root

_CONFIG_PATHS = (
    Path("configs/runtime/pipeline_tuning.json"),
    Path("configs/pipeline_tuning.json"),
)


@dataclass(frozen=True)
class UnderstandingTuning:
    llm_adopt_threshold: float = 0.65
    llm_skip_threshold: float = 0.3
    heuristic_fallback_threshold: float = 0.7


@dataclass(frozen=True)
class GroundingTuning:
    required_table_weight: int = 8
    business_object_weight: int = 5
    name_match_weight: int = 3
    default_entity_weight: int = 2
    required_field_weight: int = 7
    keyword_match_weight: int = 4
    approximate_match_weight: int = 2
    token_budget: int = 8192


@dataclass(frozen=True)
class InsightTuning:
    iqr_multiplier: float = 1.5
    evidence_strong: float = 0.85
    evidence_weak: float = 0.60
    confidence_base: float = 0.7
    confidence_row_factor: float = 0.005


@dataclass(frozen=True)
class PlanningTuning:
    suppression_threshold: float = 0.72


@dataclass(frozen=True)
class MonitorTuning:
    critical_multiplier: float = 2.5
    warning_multiplier: float = 1.5


@dataclass(frozen=True)
class ComplexityTuning:
    l2_threshold: int = 2
    l3_threshold: int = 4
    length_penalty: int = 48


@dataclass(frozen=True)
class PipelineTuningConfig:
    understanding: UnderstandingTuning = field(default_factory=UnderstandingTuning)
    grounding: GroundingTuning = field(default_factory=GroundingTuning)
    insight: InsightTuning = field(default_factory=InsightTuning)
    planning: PlanningTuning = field(default_factory=PlanningTuning)
    monitor: MonitorTuning = field(default_factory=MonitorTuning)
    complexity: ComplexityTuning = field(default_factory=ComplexityTuning)


def _coerce_section(payload: dict[str, Any], key: str, cls: type) -> Any:
    """Build a frozen dataclass from a JSON sub-dict, ignoring unknown keys."""
    raw = payload.get(key)
    if not isinstance(raw, dict):
        return cls()
    valid_fields = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    filtered = {k: v for k, v in raw.items() if k in valid_fields}
    return cls(**filtered)


def _load_from_json(path: Path) -> PipelineTuningConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return PipelineTuningConfig()
    if not isinstance(payload, dict):
        return PipelineTuningConfig()
    return PipelineTuningConfig(
        understanding=_coerce_section(payload, "understanding", UnderstandingTuning),
        grounding=_coerce_section(payload, "grounding", GroundingTuning),
        insight=_coerce_section(payload, "insight", InsightTuning),
        planning=_coerce_section(payload, "planning", PlanningTuning),
        monitor=_coerce_section(payload, "monitor", MonitorTuning),
        complexity=_coerce_section(payload, "complexity", ComplexityTuning),
    )


class PipelineTuningProvider:
    """mtime-cached loader for ``pipeline_tuning.json``."""

    def __init__(self) -> None:
        self._cached: PipelineTuningConfig | None = None
        self._cached_mtime_ns: int | None = None

    def _config_path(self) -> Path | None:
        root = resolve_project_root(Path(__file__).resolve())
        for relative_path in _CONFIG_PATHS:
            path = root / relative_path
            if path.exists():
                return path
        return None

    def get(self) -> PipelineTuningConfig:
        path = self._config_path()
        if path is None:
            return PipelineTuningConfig()
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            return PipelineTuningConfig()
        if self._cached is not None and self._cached_mtime_ns == mtime_ns:
            return self._cached
        config = _load_from_json(path)
        self._cached = config
        self._cached_mtime_ns = mtime_ns
        return config


_provider = PipelineTuningProvider()


def get_pipeline_tuning() -> PipelineTuningConfig:
    """Return the current ``PipelineTuningConfig`` singleton (mtime-cached)."""
    return _provider.get()
