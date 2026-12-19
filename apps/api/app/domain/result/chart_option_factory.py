"""ECharts option construction for execution result charts."""

from __future__ import annotations

import logging
from typing import Any

from app.models.result_schemas import (
    ExecutionDataset,
)

logger = logging.getLogger(__name__)


class ChartOptionFactory:
    """Build chart options and bindings without owning chart orchestration."""

    def build_payload(
        self, chart_type: str, dataset: ExecutionDataset, profile: Any
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        x_field = profile.x_field
        numeric_fields = profile.numeric_fields
        if chart_type == "variance_bar":
            return self.build_variance_bar_option(dataset, x_field, "变化值"), {
                "x": x_field,
                "y": "变化值",
            }
        if chart_type == "combo_bar_line":
            return (
                self.build_combo_bar_line_option(
                    dataset, x_field, profile.value_fields, profile.ratio_like_fields
                ),
                {"x": x_field, "bars": profile.value_fields, "lines": profile.ratio_like_fields},
            )
        if chart_type == "heatmap":
            y_field = dataset.columns[1]
            value_field = dataset.columns[2]
            return self.build_heatmap_option(dataset, x_field, y_field, value_field), {
                "x": x_field,
                "y": y_field,
                "value": value_field,
            }
        if chart_type == "scatter":
            x_numeric = numeric_fields[0]
            y_numeric = numeric_fields[1]
            label_field = x_field if x_field not in numeric_fields else None
            return self.build_scatter_option(dataset, x_numeric, y_numeric, label_field), {
                "x": x_numeric,
                "y": y_numeric,
                "label": label_field,
            }
        if chart_type == "donut":
            metric_field = "贡献占比" if "贡献占比" in numeric_fields else profile.first_numeric
            return self.build_donut_option(dataset, x_field, metric_field), {
                "name": x_field,
                "value": metric_field,
            }
        if chart_type == "line":
            return self.build_line_option(dataset, x_field, profile.first_numeric), {
                "x": x_field,
                "y": profile.first_numeric,
            }
        if chart_type == "stacked_bar":
            return self.build_multi_series_bar_option(
                dataset, x_field, numeric_fields, stacked=True
            ), {"x": x_field, "series": numeric_fields}
        if chart_type == "grouped_bar":
            return self.build_multi_series_bar_option(
                dataset, x_field, numeric_fields, stacked=False
            ), {"x": x_field, "series": numeric_fields}
        if chart_type == "treemap":
            return self.build_treemap_option(dataset, x_field, profile.first_numeric), {
                "name": x_field,
                "value": profile.first_numeric,
            }
        if chart_type == "funnel":
            return self.build_funnel_option(dataset, x_field, profile.first_numeric), {
                "name": x_field,
                "value": profile.first_numeric,
            }
        if chart_type == "bullet":
            actual_field = next(
                (field for field in numeric_fields if field not in profile.target_like_fields),
                profile.first_numeric,
            )
            target_field = (
                profile.target_like_fields[0]
                if profile.target_like_fields
                else profile.first_numeric
            )
            return self.build_bullet_option(dataset, x_field, actual_field, target_field), {
                "category": x_field,
                "actual": actual_field,
                "target": target_field,
            }
        if chart_type == "pareto":
            return self.build_pareto_option(dataset, x_field, profile.first_numeric), {
                "x": x_field,
                "value": profile.first_numeric,
                "line": "累计占比",
            }
        return self.build_bar_option(dataset, x_field, profile.first_numeric), {
            "x": x_field,
            "y": profile.first_numeric,
        }

    def build_option_candidates(
        self,
        recommendation: dict[str, Any],
        dataset: ExecutionDataset,
        profile: Any,
    ) -> dict[str, dict[str, Any]]:
        candidates: dict[str, dict[str, Any]] = {}
        for candidate in [recommendation.get("selected"), *recommendation.get("alternatives", [])]:
            if not isinstance(candidate, dict):
                continue
            chart_type = candidate.get("chart_type")
            if not isinstance(chart_type, str):
                continue
            try:
                option, _ = self.build_payload(chart_type, dataset, profile)
            except Exception:  # noqa: BLE001
                logger.debug("图表类型 %s 候选构建跳过", chart_type, exc_info=True)
                continue
            candidates[chart_type] = option
        return candidates

    def build_combo_bar_line_option(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        value_fields: list[str],
        ratio_like_fields: list[str],
    ) -> dict[str, Any]:
        series: list[dict[str, Any]] = []
        for field in value_fields:
            series.append(
                {
                    "name": field,
                    "type": "bar",
                    "barMaxWidth": 34,
                    "yAxisIndex": 0,
                    "data": [row.get(field) for row in dataset.rows],
                }
            )
        for field in ratio_like_fields:
            series.append(
                {
                    "name": field,
                    "type": "line",
                    "smooth": True,
                    "symbolSize": 8,
                    "yAxisIndex": 1,
                    "data": [row.get(field) for row in dataset.rows],
                }
            )

        ratio_axis_is_percent = all("率" in field for field in ratio_like_fields)
        return {
            "tooltip": {"trigger": "axis"},
            "legend": {"data": [*value_fields, *ratio_like_fields]},
            "xAxis": {"type": "category", "data": [row.get(x_field) for row in dataset.rows]},
            "yAxis": [
                {"type": "value", "name": "主指标"},
                {
                    "type": "value",
                    "name": "关联指标",
                    "axisLabel": {"formatter": "{value}%"} if ratio_axis_is_percent else None,
                },
            ],
            "series": series,
        }

    def build_variance_bar_option(
        self, dataset: ExecutionDataset, x_field: str, y_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {
                "trigger": "axis",
                "axisPointer": {"type": "shadow"},
                "formatter": "{b}<br/>变化值: {c}",
            },
            "xAxis": {"type": "category", "data": [row.get(x_field) for row in dataset.rows]},
            "yAxis": {"type": "value"},
            "series": [
                {
                    "name": y_field,
                    "type": "bar",
                    "barMaxWidth": 42,
                    "data": [
                        {
                            "value": row.get(y_field),
                            "itemStyle": {
                                "color": "#2f855a"
                                if float(row.get(y_field, 0) or 0) >= 0
                                else "#c53030"
                            },
                        }
                        for row in dataset.rows
                    ],
                }
            ],
        }

    def build_line_option(
        self, dataset: ExecutionDataset, x_field: str, y_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": [row.get(x_field) for row in dataset.rows]},
            "yAxis": {"type": "value"},
            "series": [
                {
                    "name": y_field,
                    "type": "line",
                    "smooth": True,
                    "data": [row.get(y_field) for row in dataset.rows],
                }
            ],
        }

    def build_bar_option(
        self, dataset: ExecutionDataset, x_field: str, y_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": [row.get(x_field) for row in dataset.rows]},
            "yAxis": {"type": "value"},
            "series": [
                {
                    "name": y_field,
                    "type": "bar",
                    "data": [row.get(y_field) for row in dataset.rows],
                    "barMaxWidth": 42,
                }
            ],
        }

    def build_multi_series_bar_option(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        numeric_fields: list[str],
        *,
        stacked: bool,
    ) -> dict[str, Any]:
        series = []
        for field in numeric_fields:
            series.append(
                {
                    "name": field,
                    "type": "bar",
                    "stack": "total" if stacked else None,
                    "barMaxWidth": 36,
                    "data": [row.get(field) for row in dataset.rows],
                }
            )
        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "legend": {"data": numeric_fields},
            "xAxis": {"type": "category", "data": [row.get(x_field) for row in dataset.rows]},
            "yAxis": {"type": "value"},
            "series": series,
        }

    def build_donut_option(
        self, dataset: ExecutionDataset, x_field: str, y_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "item"},
            "legend": {"bottom": 0},
            "series": [
                {
                    "name": y_field,
                    "type": "pie",
                    "radius": ["45%", "72%"],
                    "avoidLabelOverlap": False,
                    "itemStyle": {"borderRadius": 8, "borderColor": "#fff", "borderWidth": 2},
                    "data": [
                        {"name": row.get(x_field), "value": row.get(y_field)}
                        for row in dataset.rows
                    ],
                }
            ],
        }

    def build_heatmap_option(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        y_field: str,
        value_field: str,
    ) -> dict[str, Any]:
        x_categories: list[str] = []
        y_categories: list[str] = []
        data: list[list[Any]] = []
        max_value = 0.0
        for row in dataset.rows:
            x_value = str(row.get(x_field))
            y_value = str(row.get(y_field))
            metric_value = row.get(value_field)
            if x_value not in x_categories:
                x_categories.append(x_value)
            if y_value not in y_categories:
                y_categories.append(y_value)
            if isinstance(metric_value, (int, float)):
                max_value = max(max_value, float(metric_value))
            data.append([x_value, y_value, metric_value])

        return {
            "tooltip": {"position": "top"},
            "grid": {"height": "70%", "top": "10%"},
            "xAxis": {"type": "category", "data": x_categories},
            "yAxis": {"type": "category", "data": y_categories},
            "visualMap": {
                "min": 0,
                "max": max_value or 1,
                "calculable": True,
                "orient": "horizontal",
                "left": "center",
                "bottom": 0,
            },
            "series": [
                {
                    "name": value_field,
                    "type": "heatmap",
                    "data": data,
                    "label": {"show": True},
                }
            ],
        }

    def build_scatter_option(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        y_field: str,
        label_field: str | None,
    ) -> dict[str, Any]:
        points = []
        for row in dataset.rows:
            points.append(
                {
                    "name": str(row.get(label_field)) if label_field else None,
                    "value": [row.get(x_field), row.get(y_field)],
                    "labelField": row.get(label_field) if label_field else None,
                }
            )

        return {
            "tooltip": {
                "trigger": "item",
                "formatter": "{b}<br/>{a}: ({c})" if label_field else "{a}: ({c})",
            },
            "xAxis": {"type": "value", "name": x_field},
            "yAxis": {"type": "value", "name": y_field},
            "series": [
                {
                    "name": f"{x_field} vs {y_field}",
                    "type": "scatter",
                    "symbolSize": 12,
                    "data": points,
                }
            ],
        }

    def build_treemap_option(
        self, dataset: ExecutionDataset, name_field: str, value_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "item"},
            "series": [
                {
                    "name": value_field,
                    "type": "treemap",
                    "breadcrumb": {"show": False},
                    "nodeClick": False,
                    "label": {"show": True, "formatter": "{b}"},
                    "data": [
                        {"name": row.get(name_field), "value": row.get(value_field)}
                        for row in dataset.rows
                    ],
                }
            ],
        }

    def build_funnel_option(
        self, dataset: ExecutionDataset, name_field: str, value_field: str
    ) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "item"},
            "series": [
                {
                    "name": value_field,
                    "type": "funnel",
                    "left": "10%",
                    "top": 24,
                    "bottom": 24,
                    "width": "80%",
                    "sort": "descending",
                    "label": {"show": True, "position": "inside"},
                    "data": [
                        {"name": row.get(name_field), "value": row.get(value_field)}
                        for row in dataset.rows
                    ],
                }
            ],
        }

    def build_bullet_option(
        self,
        dataset: ExecutionDataset,
        category_field: str,
        actual_field: str,
        target_field: str,
    ) -> dict[str, Any]:
        categories = [row.get(category_field) for row in dataset.rows]
        actual_values = [row.get(actual_field) for row in dataset.rows]
        target_values = [row.get(target_field) for row in dataset.rows]
        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "legend": {"data": [actual_field, target_field]},
            "grid": {"left": 90, "right": 36, "top": 28, "bottom": 24},
            "xAxis": {"type": "value"},
            "yAxis": {"type": "category", "data": categories},
            "series": [
                {
                    "name": target_field,
                    "type": "bar",
                    "barWidth": 22,
                    "itemStyle": {"color": "rgba(125, 140, 164, 0.35)", "borderRadius": 10},
                    "data": target_values,
                    "z": 1,
                },
                {
                    "name": actual_field,
                    "type": "bar",
                    "barWidth": 12,
                    "itemStyle": {"color": "#167c72", "borderRadius": 10},
                    "data": actual_values,
                    "z": 3,
                },
            ],
        }

    def build_pareto_option(
        self, dataset: ExecutionDataset, category_field: str, value_field: str
    ) -> dict[str, Any]:
        values = [float(row.get(value_field) or 0) for row in dataset.rows]
        total = sum(values) or 1.0
        cumulative = []
        running = 0.0
        for value in values:
            running += value
            cumulative.append(round(running / total * 100, 2))
        return {
            "tooltip": {"trigger": "axis"},
            "legend": {"data": [value_field, "累计占比"]},
            "xAxis": {
                "type": "category",
                "data": [row.get(category_field) for row in dataset.rows],
            },
            "yAxis": [
                {"type": "value", "name": value_field},
                {
                    "type": "value",
                    "name": "累计占比",
                    "max": 100,
                    "axisLabel": {"formatter": "{value}%"},
                },
            ],
            "series": [
                {
                    "name": value_field,
                    "type": "bar",
                    "barMaxWidth": 36,
                    "data": values,
                    "itemStyle": {"color": "#167c72"},
                },
                {
                    "name": "累计占比",
                    "type": "line",
                    "smooth": True,
                    "yAxisIndex": 1,
                    "data": cumulative,
                    "symbolSize": 8,
                    "itemStyle": {"color": "#d97706"},
                },
            ],
        }

    def build_comparison_option(
        self,
        main_dataset: ExecutionDataset,
        comparison_dataset: ExecutionDataset,
        x_field: str,
        metric_field: str,
        baseline_field: str,
    ) -> tuple[dict[str, Any], list[str]]:
        categories = self.union_categories(main_dataset, comparison_dataset, x_field)
        current_map = {str(row.get(x_field)): row.get(metric_field) for row in main_dataset.rows}
        baseline_map = {
            str(row.get(x_field)): row.get(baseline_field) for row in comparison_dataset.rows
        }

        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "legend": {"data": ["当前值", "对比基线"]},
            "xAxis": {"type": "category", "data": categories},
            "yAxis": {"type": "value"},
            "series": [
                {
                    "name": "当前值",
                    "type": "bar",
                    "barMaxWidth": 36,
                    "data": [current_map.get(category, 0) for category in categories],
                },
                {
                    "name": "对比基线",
                    "type": "bar",
                    "barMaxWidth": 36,
                    "data": [baseline_map.get(category, 0) for category in categories],
                },
            ],
        }, categories

    def build_waterfall_payload(
        self, current_value: float, delta: float
    ) -> tuple[dict[str, Any], list[str], list[float]]:
        baseline_value = round(float(current_value) - float(delta), 4)
        delta_value = round(float(delta), 4)
        data = [baseline_value, delta_value, float(current_value)]
        assist = [0, baseline_value, 0]
        colors = ["#8fa7bf", "#2f855a" if delta_value >= 0 else "#c53030", "#1a365d"]
        labels = ["对比基线", "变化", "当前值"]

        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "xAxis": {"type": "category", "data": labels},
            "yAxis": {"type": "value"},
            "series": [
                {
                    "type": "bar",
                    "stack": "waterfall",
                    "itemStyle": {"color": "rgba(0,0,0,0)"},
                    "emphasis": {"itemStyle": {"color": "rgba(0,0,0,0)"}},
                    "data": assist,
                },
                {
                    "name": "变化拆解",
                    "type": "bar",
                    "stack": "waterfall",
                    "label": {"show": True, "position": "top"},
                    "data": [
                        {"value": data[0], "itemStyle": {"color": colors[0]}},
                        {"value": data[1], "itemStyle": {"color": colors[1]}},
                        {"value": data[2], "itemStyle": {"color": colors[2]}},
                    ],
                },
            ],
        }, labels, data

    def build_signal_bar_option(self, signal_items: list[tuple[str, int]]) -> dict[str, Any]:
        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "xAxis": {"type": "category", "data": [name for name, _ in signal_items]},
            "yAxis": {"type": "value", "minInterval": 1},
            "series": [
                {
                    "name": "信号数量",
                    "type": "bar",
                    "barMaxWidth": 42,
                    "data": [count for _, count in signal_items],
                }
            ],
        }

    def union_categories(
        self,
        main_dataset: ExecutionDataset,
        comparison_dataset: ExecutionDataset,
        x_field: str,
    ) -> list[str]:
        categories: list[str] = []
        for dataset in (main_dataset, comparison_dataset):
            for row in dataset.rows:
                label = str(row.get(x_field))
                if label not in categories:
                    categories.append(label)
        return categories
