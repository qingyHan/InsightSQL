"""Runtime risk, scan, and row-limit policies for SQL compiler outputs."""

from __future__ import annotations

from app.models.query_contracts import (
    StructuredQueryRequest,
)


class SQLCompilerRuntimePolicy:
    @staticmethod
    def estimate_scan_level(has_time_range: bool, has_filters: bool) -> str:
        if has_time_range and has_filters:
            return "low"
        if has_time_range or has_filters:
            return "medium"
        return "high"

    @staticmethod
    def effective_row_limit(request: StructuredQueryRequest, row_limit: int) -> int:
        if request.result_limit:
            return max(1, min(request.result_limit, row_limit))
        return max(1, row_limit)

    @staticmethod
    def determine_risk_level(
        *,
        has_sensitive_fields: bool,
        has_where: bool,
        has_skipped_sensitive: bool,
        requires_deeper_reasoning: bool,
        has_focus_filters: bool,
    ) -> str:
        if has_sensitive_fields or not has_where:
            return "high"
        if has_skipped_sensitive or requires_deeper_reasoning or has_focus_filters:
            return "medium"
        return "low"
