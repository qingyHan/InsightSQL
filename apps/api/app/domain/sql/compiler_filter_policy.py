"""Filter normalization helpers for SQL compiler inputs."""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    FilterCondition,
)


class SQLCompilerFilterPolicy:
    @staticmethod
    def coerce_filter_conditions(payload: Any) -> list[FilterCondition]:
        filters: list[FilterCondition] = []
        for item in payload or []:
            if not isinstance(item, dict):
                continue
            try:
                filters.append(FilterCondition.model_validate(item))
            except Exception:
                continue
        return filters
