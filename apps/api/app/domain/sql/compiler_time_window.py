"""Resolve logical SQL compiler time windows and bind parameters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.utils.time_parser import shift_time_range


@dataclass(frozen=True)
class SQLCompilerTimeWindow:
    time_range: dict[str, str] | None
    valid: bool = True


@dataclass(frozen=True)
class SQLCompilerTimeFilter:
    clauses: list[str] = field(default_factory=list)
    bind_params: dict[str, Any] = field(default_factory=dict)


class SQLCompilerTimeWindowResolver:
    """Resolve effective time windows for template and logical SQL compiler steps."""

    @staticmethod
    def resolve(
        *,
        request_time_range: dict[str, str] | None,
        step_type: str,
        comparison_basis: str | None,
        logical_time_range: dict[str, str] | None = None,
        step_time_range: dict[str, str] | None = None,
    ) -> SQLCompilerTimeWindow:
        time_range = request_time_range or logical_time_range or step_time_range
        if str(step_type or "").strip().lower() == "comparison":
            if not comparison_basis:
                return SQLCompilerTimeWindow(time_range=None, valid=False)
            time_range = shift_time_range(time_range, comparison_basis)
            if time_range is None:
                return SQLCompilerTimeWindow(time_range=None, valid=False)
        return SQLCompilerTimeWindow(time_range=time_range, valid=True)

    @staticmethod
    def build_filter(
        *,
        time_range: dict[str, str] | None,
        time_column: str | None,
        param_prefix: str,
        param_suffix: str | None = None,
    ) -> SQLCompilerTimeFilter:
        if not time_range or not time_column:
            return SQLCompilerTimeFilter()
        if param_suffix:
            start_param = f"{param_prefix}_start_{param_suffix}"
            end_param = f"{param_prefix}_end_{param_suffix}"
        else:
            start_param = f"{param_prefix}_start"
            end_param = f"{param_prefix}_end"
        return SQLCompilerTimeFilter(
            clauses=[f"{time_column} >= :{start_param} AND {time_column} < :{end_param}"],
            bind_params={
                start_param: time_range["start"],
                end_param: time_range["end"],
            },
        )
