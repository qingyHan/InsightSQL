"""Period comparison rules shared by SQL compilation paths."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.models.query_contracts import (
    LogicalPlanNode,
    StructuredQueryRequest,
)
from app.utils.time_parser import shift_time_range


class SQLPeriodComparisonPolicy:
    """Resolves previous-period filters, labels, and comparison time windows."""

    @staticmethod
    def is_previous_period_threshold_value(value: Any) -> bool:
        normalized = str(value or "").strip().lower()
        return normalized in {
            "previous_period",
            "previous",
            "prior_period",
            "baseline_period",
            "last_period",
            "上期",
            "上一期",
            "上一周期",
            "上个周期",
            "上月",
            "上个月",
        }

    def metric_filter_specs(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode | None,
        selected_metrics: list[str],
    ) -> list[dict[str, str]]:
        specs: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in [
            *request.metric_filters,
            *(logical_node.having if logical_node is not None else []),
        ]:
            if hasattr(item, "model_dump"):
                payload = item.model_dump(mode="json")
            elif isinstance(item, dict):
                payload = dict(item)
            else:
                continue
            metric_name = str(payload.get("metric_name") or payload.get("field") or "").strip()
            operator = str(payload.get("operator") or "").strip()
            if metric_name not in selected_metrics or operator not in {">", "<", ">=", "<="}:
                continue
            if not self.is_previous_period_threshold_value(payload.get("value")):
                continue
            signature = (metric_name, operator)
            if signature in seen:
                continue
            specs.append({"metric_name": metric_name, "operator": operator})
            seen.add(signature)
        return specs

    @staticmethod
    def is_full_month_range(time_range: dict[str, str] | None) -> bool:
        if not time_range:
            return False
        try:
            start = date.fromisoformat(str(time_range["start"]))
            end = date.fromisoformat(str(time_range["end"]))
        except (KeyError, TypeError, ValueError):
            return False
        if start.day != 1:
            return False
        next_month = date(
            start.year + (1 if start.month == 12 else 0),
            1 if start.month == 12 else start.month + 1,
            1,
        )
        return end == next_month

    def metric_labels(
        self,
        metric_name: str,
        time_range: dict[str, str] | None,
        comparison_basis: str | None,
    ) -> tuple[str, str]:
        if comparison_basis == "year_over_year":
            return metric_name, f"去年同期{metric_name}"
        if self.is_full_month_range(time_range):
            return metric_name, f"上月{metric_name}"
        return metric_name, f"上期{metric_name}"

    def previous_time_range(
        self,
        time_range: dict[str, str] | None,
        comparison_basis: str | None,
    ) -> dict[str, str] | None:
        if (
            comparison_basis == "period_over_period"
            and time_range is not None
            and self.is_full_month_range(time_range)
        ):
            try:
                start = date.fromisoformat(str(time_range["start"]))
            except (KeyError, TypeError, ValueError):
                return None
            previous_month = 12 if start.month == 1 else start.month - 1
            previous_year = start.year - 1 if start.month == 1 else start.year
            return {
                "start": date(previous_year, previous_month, 1).isoformat(),
                "end": start.isoformat(),
            }
        return shift_time_range(time_range, comparison_basis)

    @staticmethod
    def should_emit_change_metric(request: StructuredQueryRequest) -> bool:
        question = str(request.source_question or "")
        return any(
            keyword in question
            for keyword in [
                "最明显",
                "最大",
                "最小",
                "最多",
                "最少",
                "最高",
                "最低",
                "最严重",
                "排名",
                "top",
                "Top",
                "TOP",
            ]
        )
