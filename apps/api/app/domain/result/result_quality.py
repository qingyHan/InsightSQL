from __future__ import annotations

from typing import Any

from app.domain.result.chart_quality import ChartQualityService
from app.domain.result.insight_quality import InsightQualityService
from app.models.result_schemas import (
    ChartSpec,
    ExecutionResult,
    InsightReport,
)


class ResultQualityService:
    """Facade for result-side diagnostics used by the execution orchestrator."""

    def __init__(
        self,
        chart_quality_service: ChartQualityService | None = None,
        insight_quality_service: InsightQualityService | None = None,
    ) -> None:
        self.chart_quality_service = chart_quality_service or ChartQualityService()
        self.insight_quality_service = insight_quality_service or InsightQualityService()

    def build_visualization_summary(
        self,
        result: ExecutionResult,
        charts: list[ChartSpec],
        *,
        preference_context_available: bool,
    ) -> dict[str, Any]:
        return self.chart_quality_service.build_summary(
            result,
            charts,
            preference_context_available=preference_context_available,
        )

    def build_insight_summary(
        self,
        report: InsightReport,
        trace: dict[str, object],
        result: ExecutionResult | None = None,
    ) -> dict[str, Any]:
        return self.insight_quality_service.build_summary(report, trace, result)
