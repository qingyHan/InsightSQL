from __future__ import annotations

from collections import Counter
from typing import Any

from app.models.result_schemas import (
    ChartSpec,
    ExecutionDataset,
    ExecutionResult,
)


class ChartQualityService:
    """Builds static quality diagnostics for generated chart specifications."""

    FIELD_BINDING_KEYS = {"x", "y", "name", "value"}
    CARTESIAN_CHART_TYPES = {
        "bar",
        "line",
        "grouped_bar",
        "variance_bar",
        "combo_bar_line",
        "scatter",
        "bullet",
        "waterfall",
        "signal_bar",
    }

    def build_summary(
        self,
        result: ExecutionResult,
        charts: list[ChartSpec],
        *,
        preference_context_available: bool,
    ) -> dict[str, Any]:
        dataset_count = len(result.datasets)
        non_empty_dataset_count = sum(
            1 for dataset in result.datasets if dataset.row_count > 0 and bool(dataset.columns)
        )
        empty_dataset_count = max(0, dataset_count - non_empty_dataset_count)
        chart_type_counts = Counter(chart.chart_type for chart in charts)
        dataset_ids_with_charts = {
            chart.dataset_step_id for chart in charts if chart.dataset_step_id
        }
        uncovered_dataset_ids = [
            dataset.step_id
            for dataset in result.datasets
            if dataset.row_count > 0
            and bool(dataset.columns)
            and dataset.step_id not in dataset_ids_with_charts
        ]
        candidate_chart_count = sum(len(chart.option_candidates) for chart in charts)
        interactive_chart_count = sum(1 for chart in charts if bool(chart.interaction))
        highlighted_chart_count = sum(1 for chart in charts if chart.highlight_rules)
        dataset_ref_drift_samples = self._dataset_ref_drift_samples(result, charts)
        binding_field_drift_samples = self._binding_field_drift_samples(result, charts)
        option_contract_violation_samples = self._option_contract_violation_samples(charts)
        explanation_stats = self._chart_explanation_stats(charts)
        result_consistency_stats = self._chart_result_consistency_stats(result, charts)
        template_counts = Counter(
            str(chart.layout.get("template"))
            for chart in charts
            if isinstance(chart.layout, dict) and chart.layout.get("template")
        )
        warning_codes: list[str] = []
        if dataset_count > 0 and not charts:
            warning_codes.append("no_chart_generated")
        if uncovered_dataset_ids:
            warning_codes.append("dataset_without_chart")
        if empty_dataset_count > 0:
            warning_codes.append("empty_dataset")
        if dataset_ref_drift_samples:
            warning_codes.append("chart_dataset_ref_drift")
        if binding_field_drift_samples:
            warning_codes.append("chart_binding_field_drift")
        if option_contract_violation_samples:
            warning_codes.append("chart_option_contract_violation")
        if explanation_stats["missing_samples"]:
            warning_codes.append("chart_without_explanation")
        if result_consistency_stats["mismatch_samples"]:
            warning_codes.append("chart_result_mismatch")
        return {
            "dataset_count": dataset_count,
            "non_empty_dataset_count": non_empty_dataset_count,
            "empty_dataset_count": empty_dataset_count,
            "chart_count": len(charts),
            "chart_type_counts": dict(chart_type_counts),
            "template_counts": dict(template_counts),
            "candidate_chart_count": candidate_chart_count,
            "interactive_chart_count": interactive_chart_count,
            "highlighted_chart_count": highlighted_chart_count,
            "chart_dataset_ref_drift_count": len(dataset_ref_drift_samples),
            "chart_dataset_ref_drift_samples": dataset_ref_drift_samples[:10],
            "binding_field_drift_count": len(binding_field_drift_samples),
            "binding_field_drift_samples": binding_field_drift_samples[:10],
            "option_contract_violation_count": len(option_contract_violation_samples),
            "option_contract_violation_samples": option_contract_violation_samples[:10],
            "explained_chart_count": explanation_stats["explained_chart_count"],
            "chart_explanation_coverage": explanation_stats["coverage"],
            "chart_explanation_reason_count": explanation_stats["reason_count"],
            "chart_explanation_transformation_count": explanation_stats[
                "transformation_count"
            ],
            "chart_explanation_missing_samples": explanation_stats["missing_samples"][:10],
            "chart_result_consistency_checked_count": result_consistency_stats[
                "checked_count"
            ],
            "chart_result_consistency_coverage": result_consistency_stats["coverage"],
            "chart_result_mismatch_count": len(
                result_consistency_stats["mismatch_samples"]
            ),
            "chart_result_mismatch_samples": result_consistency_stats[
                "mismatch_samples"
            ][:10],
            "preference_context_available": preference_context_available,
            "uncovered_dataset_ids": uncovered_dataset_ids[:10],
            "warning_codes": warning_codes,
            "coverage_status": (
                "covered"
                if not uncovered_dataset_ids and not dataset_ref_drift_samples and charts
                else "needs_review"
            ),
        }

    def _dataset_ref_drift_samples(
        self,
        result: ExecutionResult,
        charts: list[ChartSpec],
    ) -> list[dict[str, str]]:
        dataset_ids = {dataset.step_id for dataset in result.datasets if dataset.step_id}
        samples: list[dict[str, str]] = []
        for chart in charts:
            dataset_step_id = str(chart.dataset_step_id or "").strip()
            if dataset_step_id and dataset_step_id in dataset_ids:
                continue
            samples.append(
                {
                    "chart_title": chart.title,
                    "chart_type": chart.chart_type,
                    "dataset_step_id": dataset_step_id,
                    "reason": (
                        "unknown_dataset_step_id"
                        if dataset_step_id
                        else "missing_dataset_step_id"
                    ),
                }
            )
        return samples

    def _binding_field_drift_samples(
        self,
        result: ExecutionResult,
        charts: list[ChartSpec],
    ) -> list[dict[str, str]]:
        dataset_columns_by_step = {
            dataset.step_id: set(dataset.columns)
            for dataset in result.datasets
            if dataset.step_id and dataset.columns
        }
        samples: list[dict[str, str]] = []
        for chart in charts:
            if chart.interaction.get("signal_summary") is True:
                continue
            columns = dataset_columns_by_step.get(chart.dataset_step_id, set())
            option_labels = self._chart_option_labels(chart.option)
            allowed_fields = columns | option_labels
            for key, raw_value in chart.data_binding.items():
                if key not in self.FIELD_BINDING_KEYS or not isinstance(raw_value, str):
                    continue
                field_name = raw_value.strip()
                if not field_name or field_name in allowed_fields:
                    continue
                samples.append(
                    {
                        "chart_title": chart.title,
                        "chart_type": chart.chart_type,
                        "dataset_step_id": chart.dataset_step_id,
                        "binding_key": key,
                        "field": field_name,
                    }
                )
        return samples

    def _chart_option_labels(self, option: dict[str, Any]) -> set[str]:
        labels: set[str] = set()
        legend = option.get("legend")
        if isinstance(legend, dict):
            labels.update(self._string_values(legend.get("data")))
        series = option.get("series")
        if isinstance(series, list):
            for item in series:
                if not isinstance(item, dict):
                    continue
                name = item.get("name")
                if isinstance(name, str) and name.strip():
                    labels.add(name.strip())
        return labels

    def _option_contract_violation_samples(self, charts: list[ChartSpec]) -> list[dict[str, str]]:
        samples: list[dict[str, str]] = []
        for chart in charts:
            series = chart.option.get("series")
            if not isinstance(series, list) or not series:
                samples.append(self._chart_contract_sample(chart, "missing_series"))
                continue
            if not any(self._series_has_data(item) for item in series):
                samples.append(self._chart_contract_sample(chart, "missing_series_data"))
                continue
            if chart.chart_type in self.CARTESIAN_CHART_TYPES:
                if not self._has_axis_option(chart.option.get("xAxis")):
                    samples.append(self._chart_contract_sample(chart, "missing_x_axis"))
                if not self._has_axis_option(chart.option.get("yAxis")):
                    samples.append(self._chart_contract_sample(chart, "missing_y_axis"))
        return samples

    def _chart_explanation_stats(self, charts: list[ChartSpec]) -> dict[str, Any]:
        explained_chart_count = 0
        reason_count = 0
        transformation_count = 0
        missing_samples: list[dict[str, str]] = []
        for chart in charts:
            explanation = chart.explanation if isinstance(chart.explanation, dict) else {}
            reasons = self._string_list(explanation.get("reasons"))
            transformations = self._string_list(explanation.get("transformations"))
            summary = str(explanation.get("summary") or "").strip()
            if reasons or summary:
                explained_chart_count += 1
                reason_count += len(reasons)
                transformation_count += len(transformations)
                continue
            missing_samples.append(
                {
                    "chart_title": chart.title,
                    "chart_type": chart.chart_type,
                    "dataset_step_id": chart.dataset_step_id,
                    "reason": "missing_recommendation_explanation",
                }
            )
        chart_count = len(charts)
        coverage = round(explained_chart_count / chart_count, 4) if chart_count else 0.0
        return {
            "explained_chart_count": explained_chart_count,
            "coverage": coverage,
            "reason_count": reason_count,
            "transformation_count": transformation_count,
            "missing_samples": missing_samples,
        }

    def _chart_result_consistency_stats(
        self,
        result: ExecutionResult,
        charts: list[ChartSpec],
    ) -> dict[str, Any]:
        datasets_by_step = {
            dataset.step_id: dataset
            for dataset in result.datasets
            if dataset.step_id and dataset.columns
        }
        checked_count = 0
        mismatch_samples: list[dict[str, Any]] = []
        for chart in charts:
            dataset = datasets_by_step.get(chart.dataset_step_id)
            if dataset is None:
                continue
            comparison = self._expected_chart_data(dataset, chart)
            if comparison is None:
                continue
            checked_count += 1
            mismatch = self._chart_data_mismatch(chart, comparison)
            if mismatch is not None:
                mismatch_samples.append(mismatch)
        chart_count = len(charts)
        coverage = round(checked_count / chart_count, 4) if chart_count else 0.0
        return {
            "checked_count": checked_count,
            "coverage": coverage,
            "mismatch_samples": mismatch_samples,
        }

    def _expected_chart_data(
        self,
        dataset: ExecutionDataset,
        chart: ChartSpec,
    ) -> dict[str, Any] | None:
        binding = chart.data_binding if isinstance(chart.data_binding, dict) else {}
        x_field = binding.get("x")
        y_field = binding.get("y")
        name_field = binding.get("name")
        value_field = binding.get("value")
        heatmap_value_field = binding.get("value")
        heatmap_y_field = binding.get("y")
        if (
            chart.chart_type == "heatmap"
            and isinstance(x_field, str)
            and isinstance(heatmap_y_field, str)
            and isinstance(heatmap_value_field, str)
        ):
            if not self._dataset_has_fields(
                dataset, [x_field, heatmap_y_field, heatmap_value_field]
            ):
                return None
            return {
                "mode": "heatmap",
                "x_field": x_field,
                "y_field": heatmap_y_field,
                "value_field": heatmap_value_field,
                "x_values": self._unique_strings(row.get(x_field) for row in dataset.rows),
                "y_values": self._unique_strings(
                    row.get(heatmap_y_field) for row in dataset.rows
                ),
                "series_data": [
                    [
                        str(row.get(x_field)),
                        str(row.get(heatmap_y_field)),
                        row.get(heatmap_value_field),
                    ]
                    for row in dataset.rows
                ],
            }
        if isinstance(x_field, str) and isinstance(y_field, str):
            if not self._dataset_has_fields(dataset, [x_field, y_field]):
                return None
            return {
                "mode": "xy",
                "x_field": x_field,
                "y_field": y_field,
                "x_values": [row.get(x_field) for row in dataset.rows],
                "series": {y_field: [row.get(y_field) for row in dataset.rows]},
            }
        series_fields = self._series_fields(binding.get("series"))
        if isinstance(x_field, str) and series_fields:
            if not self._dataset_has_fields(dataset, [x_field, *series_fields]):
                return None
            return {
                "mode": "multi_series",
                "x_field": x_field,
                "x_values": [row.get(x_field) for row in dataset.rows],
                "series": {
                    field: [row.get(field) for row in dataset.rows]
                    for field in series_fields
                },
            }
        combo_fields = [
            *self._series_fields(binding.get("bars")),
            *self._series_fields(binding.get("lines")),
        ]
        if isinstance(x_field, str) and combo_fields:
            if not self._dataset_has_fields(dataset, [x_field, *combo_fields]):
                return None
            return {
                "mode": "multi_series",
                "x_field": x_field,
                "x_values": [row.get(x_field) for row in dataset.rows],
                "series": {
                    field: [row.get(field) for row in dataset.rows]
                    for field in combo_fields
                },
            }
        if isinstance(name_field, str) and isinstance(value_field, str):
            if not self._dataset_has_fields(dataset, [name_field, value_field]):
                return None
            return {
                "mode": "name_value",
                "name_field": name_field,
                "value_field": value_field,
                "data": [
                    {"name": row.get(name_field), "value": row.get(value_field)}
                    for row in dataset.rows
                ],
            }
        return None

    def _chart_data_mismatch(
        self,
        chart: ChartSpec,
        expected: dict[str, Any],
    ) -> dict[str, Any] | None:
        mode = expected.get("mode")
        if mode in {"xy", "multi_series"}:
            x_mismatch = self._axis_data_mismatch(
                chart, "xAxis", expected["x_values"]
            )
            if x_mismatch is not None:
                return self._chart_result_sample(
                    chart,
                    reason="x_axis_data_mismatch",
                    field=str(expected["x_field"]),
                    expected=expected["x_values"],
                    actual=x_mismatch,
                )
            series = expected.get("series")
            if not isinstance(series, dict):
                return None
            for field, expected_values in series.items():
                actual_values = self._series_values(chart, str(field))
                if actual_values != expected_values:
                    return self._chart_result_sample(
                        chart,
                        reason="series_data_mismatch",
                        field=str(field),
                        expected=expected_values,
                        actual=actual_values,
                    )
            return None
        if mode == "name_value":
            actual = self._first_series_name_value_data(chart)
            if actual != expected["data"]:
                return self._chart_result_sample(
                    chart,
                    reason="name_value_data_mismatch",
                    field=str(expected["value_field"]),
                    expected=expected["data"],
                    actual=actual,
                )
            return None
        if mode == "heatmap":
            x_mismatch = self._axis_data_mismatch(chart, "xAxis", expected["x_values"])
            if x_mismatch is not None:
                return self._chart_result_sample(
                    chart,
                    reason="x_axis_data_mismatch",
                    field=str(expected["x_field"]),
                    expected=expected["x_values"],
                    actual=x_mismatch,
                )
            y_mismatch = self._axis_data_mismatch(chart, "yAxis", expected["y_values"])
            if y_mismatch is not None:
                return self._chart_result_sample(
                    chart,
                    reason="y_axis_data_mismatch",
                    field=str(expected["y_field"]),
                    expected=expected["y_values"],
                    actual=y_mismatch,
                )
            actual_series = self._first_series_raw_data(chart)
            if actual_series != expected["series_data"]:
                return self._chart_result_sample(
                    chart,
                    reason="heatmap_data_mismatch",
                    field=str(expected["value_field"]),
                    expected=expected["series_data"],
                    actual=actual_series,
                )
        return None

    @staticmethod
    def _dataset_has_fields(dataset: ExecutionDataset, fields: list[str]) -> bool:
        columns = set(dataset.columns)
        return all(field in columns for field in fields)

    @staticmethod
    def _series_fields(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item or "").strip()]

    @staticmethod
    def _unique_strings(values: Any) -> list[str]:
        result: list[str] = []
        for value in values:
            text = str(value)
            if text not in result:
                result.append(text)
        return result

    def _axis_data_mismatch(
        self, chart: ChartSpec, axis_key: str, expected_values: list[Any]
    ) -> list[Any] | None:
        axis = chart.option.get(axis_key)
        if not isinstance(axis, dict):
            return []
        raw_data = axis.get("data")
        actual_values = raw_data if isinstance(raw_data, list) else []
        return None if actual_values == expected_values else actual_values

    def _series_values(self, chart: ChartSpec, field: str) -> list[Any]:
        series = chart.option.get("series")
        if not isinstance(series, list):
            return []
        selected_series = None
        for item in series:
            if isinstance(item, dict) and item.get("name") == field:
                selected_series = item
                break
        if selected_series is None:
            selected_series = next((item for item in series if isinstance(item, dict)), None)
        if not isinstance(selected_series, dict):
            return []
        data = selected_series.get("data")
        if not isinstance(data, list):
            return []
        return [self._series_value(item) for item in data]

    @staticmethod
    def _series_value(item: Any) -> Any:
        if isinstance(item, dict) and "value" in item:
            return item.get("value")
        return item

    def _first_series_name_value_data(self, chart: ChartSpec) -> list[dict[str, Any]]:
        data = self._first_series_raw_data(chart)
        values: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                return []
            values.append({"name": item.get("name"), "value": item.get("value")})
        return values

    def _first_series_raw_data(self, chart: ChartSpec) -> list[Any]:
        series = chart.option.get("series")
        if not isinstance(series, list):
            return []
        first_series = next((item for item in series if isinstance(item, dict)), None)
        if not isinstance(first_series, dict):
            return []
        data = first_series.get("data")
        return data if isinstance(data, list) else []

    @staticmethod
    def _chart_result_sample(
        chart: ChartSpec,
        *,
        reason: str,
        field: str,
        expected: Any,
        actual: Any,
    ) -> dict[str, Any]:
        return {
            "chart_title": chart.title,
            "chart_type": chart.chart_type,
            "dataset_step_id": chart.dataset_step_id,
            "reason": reason,
            "field": field,
            "expected": expected,
            "actual": actual,
        }

    @staticmethod
    def _series_has_data(value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        data = value.get("data")
        return isinstance(data, list) and len(data) > 0

    @staticmethod
    def _has_axis_option(value: Any) -> bool:
        if isinstance(value, dict):
            return True
        if isinstance(value, list):
            return any(isinstance(item, dict) for item in value)
        return False

    @staticmethod
    def _chart_contract_sample(chart: ChartSpec, reason: str) -> dict[str, str]:
        return {
            "chart_title": chart.title,
            "chart_type": chart.chart_type,
            "dataset_step_id": chart.dataset_step_id,
            "reason": reason,
        }

    @staticmethod
    def _string_values(value: Any) -> set[str]:
        if not isinstance(value, list):
            return set()
        return {str(item).strip() for item in value if str(item or "").strip()}

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item or "").strip()]
