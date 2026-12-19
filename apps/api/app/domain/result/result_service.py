from __future__ import annotations

from typing import Any, Protocol

from app.models.enums import UserRole
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
    InsightItem,
    InsightReport,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class ResultViewerContext(Protocol):
    @property
    def user_role(self) -> UserRole: ...


class ResultService:
    auto_derivation_rules = (
        ("毛利率", ("毛利", "营收")),
        ("客单价", ("营收", "订单数")),
    )

    def enrich(
        self,
        result: ExecutionResult,
        plan: QueryPlan,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        actor: ResultViewerContext,
    ) -> ExecutionResult:
        derived_metrics: dict[str, Any] = {}
        primary_metric_name = request.metrics[0] if request.metrics else None
        metric_map = {metric.name: metric for metric in semantic.metrics}
        primary_metric = metric_map.get(primary_metric_name or "")
        ratio_like_metric = self._is_ratio_like_metric(
            primary_metric_name, primary_metric.expression if primary_metric else None
        )
        if result.datasets:
            main_dataset = result.datasets[0]
            numeric_columns = [
                column for column in main_dataset.columns if column not in request.dimensions
            ]
            if main_dataset.rows and numeric_columns:
                metric_totals: dict[str, float] = {}
                metric_max_values: dict[str, float] = {}
                for numeric_column in numeric_columns:
                    metric_values: list[float] = []
                    for row in main_dataset.rows:
                        value = row.get(numeric_column)
                        if isinstance(value, (int, float)):
                            metric_values.append(float(value))
                    if not metric_values:
                        continue
                    aggregate_value = round(sum(metric_values), 4)
                    metric_totals[numeric_column] = aggregate_value
                    metric_max_values[numeric_column] = round(max(metric_values), 4)
                    if numeric_column == numeric_columns[0]:
                        if ratio_like_metric:
                            derived_metrics["main_metric_average"] = round(
                                aggregate_value / len(metric_values), 4
                            )
                        else:
                            derived_metrics["main_metric_total"] = aggregate_value
                        derived_metrics["main_metric_max"] = round(max(metric_values), 4)
                if len(metric_totals) > 1:
                    derived_metrics["metric_totals"] = metric_totals
                    derived_metrics["metric_max_values"] = metric_max_values

        step_type_map = {step.step_id: step.step_type for step in plan.steps}
        comparison_dataset = next(
            (
                dataset
                for dataset in result.datasets
                if step_type_map.get(dataset.step_id) == "comparison"
            ),
            None,
        )
        if comparison_dataset is not None and result.datasets:
            main_rows = result.datasets[0].rows
            compare_rows = comparison_dataset.rows
            if main_rows and compare_rows:
                main_numeric = self._first_numeric(main_rows[0])
                compare_numeric = self._first_numeric(compare_rows[0])
                numeric_columns = [
                    column
                    for column in result.datasets[0].columns[1:]
                    if column in comparison_dataset.columns
                    and any(
                        isinstance(row.get(column), (int, float))
                        for row in [*main_rows, *compare_rows]
                    )
                ]
                if main_numeric is not None and compare_numeric is not None:
                    delta = main_numeric - compare_numeric
                    ratio = delta / compare_numeric if compare_numeric else None
                    delta_key = (
                        "comparison_average_delta" if ratio_like_metric else "comparison_delta"
                    )
                    ratio_key = (
                        "comparison_average_ratio" if ratio_like_metric else "comparison_ratio"
                    )
                    derived_metrics[delta_key] = round(delta, 4)
                    if ratio is not None:
                        derived_metrics[ratio_key] = round(ratio, 4)
                if len(numeric_columns) > 1:
                    comparison_metric_deltas: dict[str, float] = {}
                    comparison_metric_ratios: dict[str, float] = {}
                    for numeric_column in numeric_columns:
                        current_total = sum(
                            float(row.get(numeric_column, 0))
                            for row in main_rows
                            if isinstance(row.get(numeric_column), (int, float))
                        )
                        baseline_total = sum(
                            float(row.get(numeric_column, 0))
                            for row in compare_rows
                            if isinstance(row.get(numeric_column), (int, float))
                        )
                        comparison_metric_deltas[numeric_column] = round(
                            current_total - baseline_total, 4
                        )
                        if baseline_total:
                            comparison_metric_ratios[numeric_column] = round(
                                (current_total - baseline_total) / baseline_total, 4
                            )
                    derived_metrics["comparison_metric_deltas"] = comparison_metric_deltas
                    if comparison_metric_ratios:
                        derived_metrics["comparison_metric_ratios"] = comparison_metric_ratios

        auto_derived_metadata = self._apply_cross_metric_derivations(result, semantic)
        if auto_derived_metadata:
            derived_metrics.update(auto_derived_metadata)

        structural_signal_metadata = self._build_structural_signals(result)
        if structural_signal_metadata:
            derived_metrics.update(structural_signal_metadata)

        result.derived_metrics = derived_metrics
        result.warnings = list(dict.fromkeys(result.warnings))
        return result

    def sanitize_for_viewer(
        self,
        result: ExecutionResult,
        semantic: SemanticConfig,
        actor: ResultViewerContext,
    ) -> tuple[ExecutionResult, dict[str, str], bool]:
        projected = ExecutionResult.model_validate(result.model_dump(mode="json"))
        replacements = self._apply_sensitive_field_policies(projected, semantic, actor)
        mask_applied = bool(replacements)
        if mask_applied:
            projected.warnings.append(f"结果已按当前查看角色 {actor.user_role.value} 重新裁剪。")
            projected.warnings = list(dict.fromkeys(projected.warnings))
        return projected, replacements, mask_applied

    def sanitize_insight_report(
        self,
        report: InsightReport,
        replacements: dict[str, str],
        mask_applied: bool,
    ) -> InsightReport:
        if not mask_applied:
            return report

        projected = InsightReport.model_validate(report.model_dump(mode="json"))
        projected.summary = self._replace_sensitive_tokens(projected.summary, replacements)
        if "敏感字段已按当前查看权限隐藏" not in projected.summary:
            projected.summary = (
                f"{projected.summary}（部分敏感字段已按当前查看权限隐藏）"
                if projected.summary
                else "部分敏感字段已按当前查看权限隐藏。"
            )

        for section_name in ("current_state", "comparison", "anomalies", "reasons", "suggestions"):
            items = getattr(projected, section_name)
            setattr(
                projected,
                section_name,
                [self._sanitize_insight_item(item, replacements) for item in items],
            )
        return projected

    def _apply_sensitive_field_policies(
        self,
        result: ExecutionResult,
        semantic: SemanticConfig,
        actor: ResultViewerContext,
    ) -> dict[str, str]:
        if actor.user_role == UserRole.ADMIN:
            return {}

        alias_map = self._build_mask_alias_map(semantic)
        replacements: dict[str, str] = {}
        for dataset in result.datasets:
            masked_columns: list[str] = list(dataset.masked_fields)
            for column in dataset.columns:
                policy = alias_map.get(column)
                if not policy:
                    continue
                for row in dataset.rows:
                    original = row.get(column)
                    masked = self._mask_value(original, policy.mask_pattern)
                    row[column] = masked
                    if isinstance(original, str) and isinstance(masked, str) and original != masked:
                        replacements[original] = masked
                masked_columns.append(column)
            if masked_columns:
                dataset.masked_fields = list(dict.fromkeys(masked_columns))
                result.warnings.append(
                    f"结果已按权限对字段脱敏：{'、'.join(dataset.masked_fields)}"
                )
        result.warnings = list(dict.fromkeys(result.warnings))
        return replacements

    def _build_mask_alias_map(self, semantic: SemanticConfig) -> dict[str, Any]:
        alias_map: dict[str, Any] = {}
        for policy in semantic.sensitive_fields:
            if policy.access.lower() != "mask":
                continue
            aliases = {policy.field}
            for dimension in semantic.dimensions:
                if dimension.source_table == policy.table and dimension.column == policy.field:
                    aliases.add(dimension.column)
                    aliases.add(dimension.name)
                    if dimension.display_name:
                        aliases.add(dimension.display_name)
            for alias in aliases:
                alias_map[alias] = policy
        return alias_map

    def _mask_value(self, value: Any, mask_pattern: str | None) -> Any:
        if value is None:
            return value
        if mask_pattern:
            if isinstance(value, str) and "{value}" in mask_pattern:
                return mask_pattern.format(value=value)
            return mask_pattern
        if isinstance(value, str):
            if len(value) <= 1:
                return "*"
            if len(value) == 2:
                return f"{value[0]}*"
            if len(value) <= 4:
                return f"{value[0]}**"
            return f"{value[0]}***{value[-1]}"
        return "***"

    def _first_numeric(self, row: dict[str, Any]) -> float | None:
        for value in row.values():
            if isinstance(value, (int, float)):
                return float(value)
        return None

    def _is_ratio_like_metric(self, metric_name: str | None, expression: str | None) -> bool:
        metric_name = metric_name or ""
        expression = expression or ""
        return (
            any(token in metric_name for token in ["率", "均价", "客单价", "单价", "平均"])
            or "/" in expression
            or "NULLIF" in expression.upper()
        )

    def _apply_cross_metric_derivations(
        self,
        result: ExecutionResult,
        semantic: SemanticConfig,
    ) -> dict[str, Any]:
        available_metric_names = {metric.name for metric in semantic.metrics}
        auto_derived_columns: dict[str, list[str]] = {}
        auto_derived_averages: dict[str, float] = {}

        for dataset in result.datasets:
            applied_fields: list[str] = []
            for derived_name, (numerator_field, denominator_field) in self.auto_derivation_rules:
                if derived_name not in available_metric_names:
                    continue
                if derived_name in dataset.columns:
                    continue
                if (
                    numerator_field not in dataset.columns
                    or denominator_field not in dataset.columns
                ):
                    continue

                derived_values: list[float] = []
                for row in dataset.rows:
                    numerator = row.get(numerator_field)
                    denominator = row.get(denominator_field)
                    if (
                        isinstance(numerator, (int, float))
                        and isinstance(denominator, (int, float))
                        and denominator
                    ):
                        value = round(float(numerator) / float(denominator), 4)
                        row[derived_name] = value
                        derived_values.append(value)
                    else:
                        row[derived_name] = None

                if not derived_values:
                    continue

                dataset.columns.append(derived_name)
                applied_fields.append(derived_name)
                auto_derived_averages[derived_name] = round(
                    sum(derived_values) / len(derived_values), 4
                )

            if applied_fields:
                auto_derived_columns[dataset.step_id] = applied_fields

        if not auto_derived_columns:
            return {}

        applied_field_names = [
            field for fields in auto_derived_columns.values() for field in fields
        ]
        result.warnings.append(
            f"系统已自动补充关联指标：{'、'.join(dict.fromkeys(applied_field_names))}"
        )
        metadata: dict[str, Any] = {"auto_derived_columns": auto_derived_columns}
        if auto_derived_averages:
            metadata["auto_derived_averages"] = auto_derived_averages
        return metadata

    def _build_structural_signals(self, result: ExecutionResult) -> dict[str, Any]:
        if len(result.datasets) < 2:
            return {}

        main_dataset = result.datasets[0]
        comparison_dataset = next(
            (dataset for dataset in result.datasets if dataset.step_id == "comparison"), None
        )
        if comparison_dataset is None:
            return {}
        if not main_dataset.columns or not comparison_dataset.columns:
            return {}

        dimension_field = main_dataset.columns[0]
        if comparison_dataset.columns[0] != dimension_field:
            return {}

        baseline_index_map = {
            str(row.get(dimension_field)): (index, row)
            for index, row in enumerate(comparison_dataset.rows)
        }
        signals: list[dict[str, Any]] = []

        for current_index, current_row in enumerate(main_dataset.rows):
            dimension_value = str(current_row.get(dimension_field))
            baseline_match = baseline_index_map.get(dimension_value)
            if baseline_match is None:
                continue
            baseline_index, baseline_row = baseline_match
            signals.extend(
                self._build_margin_signals(
                    dimension_field,
                    dimension_value,
                    current_index,
                    baseline_index,
                    current_row,
                    baseline_row,
                )
            )
            signals.extend(
                self._build_ticket_signals(
                    dimension_field,
                    dimension_value,
                    current_index,
                    baseline_index,
                    current_row,
                    baseline_row,
                )
            )

        if not signals:
            return {}

        ranked_signals = sorted(
            signals,
            key=lambda item: float(item.get("severity_score", 0)),
            reverse=True,
        )[:12]
        summary: dict[str, int] = {}
        for signal in ranked_signals:
            signal_type = str(signal.get("signal_type", "未分类"))
            summary[signal_type] = summary.get(signal_type, 0) + 1

        return {
            "structural_signals": ranked_signals,
            "structural_signal_summary": summary,
        }

    def _build_margin_signals(
        self,
        dimension_field: str,
        dimension_value: str,
        current_index: int,
        baseline_index: int,
        current_row: dict[str, Any],
        baseline_row: dict[str, Any],
    ) -> list[dict[str, Any]]:
        current_revenue = self._numeric_value(current_row.get("营收"))
        baseline_revenue = self._numeric_value(baseline_row.get("营收"))
        current_profit = self._numeric_value(current_row.get("毛利"))
        baseline_profit = self._numeric_value(baseline_row.get("毛利"))
        current_margin_rate = self._ratio_value(
            current_row, "毛利率", current_profit, current_revenue
        )
        baseline_margin_rate = self._ratio_value(
            baseline_row, "毛利率", baseline_profit, baseline_revenue
        )

        if (
            current_revenue is None
            or baseline_revenue is None
            or current_profit is None
            or baseline_profit is None
        ):
            return []
        if current_margin_rate is None or baseline_margin_rate is None:
            return []

        revenue_delta = round(current_revenue - baseline_revenue, 4)
        profit_delta = round(current_profit - baseline_profit, 4)
        margin_rate_delta = round(current_margin_rate - baseline_margin_rate, 4)
        revenue_growth = self._safe_growth_rate(current_revenue, baseline_revenue)
        profit_growth = self._safe_growth_rate(current_profit, baseline_profit)
        signals: list[dict[str, Any]] = []

        if revenue_delta > 0 and margin_rate_delta < 0:
            signals.append(
                {
                    "signal_type": "增收不增利",
                    "dimension_name": dimension_field,
                    "dimension_value": dimension_value,
                    "severity_score": round(
                        abs(margin_rate_delta) * 100 + abs(revenue_growth or 0), 4
                    ),
                    "current_row_index": current_index,
                    "baseline_row_index": baseline_index,
                    "current_metrics": {
                        "营收": round(current_revenue, 4),
                        "毛利": round(current_profit, 4),
                        "毛利率": round(current_margin_rate, 4),
                    },
                    "baseline_metrics": {
                        "营收": round(baseline_revenue, 4),
                        "毛利": round(baseline_profit, 4),
                        "毛利率": round(baseline_margin_rate, 4),
                    },
                    "deltas": {
                        "营收": revenue_delta,
                        "毛利": profit_delta,
                        "毛利率": margin_rate_delta,
                    },
                }
            )

        if revenue_growth is not None and profit_growth is not None:
            growth_gap = round(profit_growth - revenue_growth, 4)
            if growth_gap <= -0.05:
                signals.append(
                    {
                        "signal_type": "利润增速跑输营收",
                        "dimension_name": dimension_field,
                        "dimension_value": dimension_value,
                        "severity_score": round(abs(growth_gap), 4),
                        "current_row_index": current_index,
                        "baseline_row_index": baseline_index,
                        "current_metrics": {
                            "营收": round(current_revenue, 4),
                            "毛利": round(current_profit, 4),
                        },
                        "baseline_metrics": {
                            "营收": round(baseline_revenue, 4),
                            "毛利": round(baseline_profit, 4),
                        },
                        "deltas": {
                            "营收增长率": round(revenue_growth, 4),
                            "毛利增长率": round(profit_growth, 4),
                            "增长率差": growth_gap,
                        },
                    }
                )
        return signals

    def _build_ticket_signals(
        self,
        dimension_field: str,
        dimension_value: str,
        current_index: int,
        baseline_index: int,
        current_row: dict[str, Any],
        baseline_row: dict[str, Any],
    ) -> list[dict[str, Any]]:
        current_revenue = self._numeric_value(current_row.get("营收"))
        baseline_revenue = self._numeric_value(baseline_row.get("营收"))
        current_orders = self._numeric_value(current_row.get("订单数"))
        baseline_orders = self._numeric_value(baseline_row.get("订单数"))
        current_ticket = self._ratio_value(current_row, "客单价", current_revenue, current_orders)
        baseline_ticket = self._ratio_value(
            baseline_row, "客单价", baseline_revenue, baseline_orders
        )

        if (
            current_orders is None
            or baseline_orders is None
            or current_ticket is None
            or baseline_ticket is None
        ):
            return []

        orders_delta = round(current_orders - baseline_orders, 4)
        ticket_delta = round(current_ticket - baseline_ticket, 4)
        orders_growth = self._safe_growth_rate(current_orders, baseline_orders)
        ticket_growth = self._safe_growth_rate(current_ticket, baseline_ticket)

        if orders_delta <= 0 or ticket_delta >= 0:
            return []

        return [
            {
                "signal_type": "订单涨但客单价跌",
                "dimension_name": dimension_field,
                "dimension_value": dimension_value,
                "severity_score": round(abs(ticket_growth or 0) + abs(orders_growth or 0), 4),
                "current_row_index": current_index,
                "baseline_row_index": baseline_index,
                "current_metrics": {
                    "订单数": round(current_orders, 4),
                    "客单价": round(current_ticket, 4),
                },
                "baseline_metrics": {
                    "订单数": round(baseline_orders, 4),
                    "客单价": round(baseline_ticket, 4),
                },
                "deltas": {
                    "订单数": orders_delta,
                    "客单价": ticket_delta,
                },
            }
        ]

    def _ratio_value(
        self,
        row: dict[str, Any],
        explicit_field: str,
        numerator: float | None,
        denominator: float | None,
    ) -> float | None:
        explicit_value = self._numeric_value(row.get(explicit_field))
        if explicit_value is not None:
            return explicit_value
        if numerator is None or denominator is None or denominator == 0:
            return None
        return round(numerator / denominator, 4)

    def _numeric_value(self, value: Any) -> float | None:
        if isinstance(value, (int, float)):
            return float(value)
        return None

    def _safe_growth_rate(
        self, current_value: float | None, baseline_value: float | None
    ) -> float | None:
        if current_value is None or baseline_value is None or baseline_value == 0:
            return None
        return round((current_value - baseline_value) / baseline_value, 4)

    def _sanitize_insight_item(
        self, item: InsightItem, replacements: dict[str, str]
    ) -> InsightItem:
        projected = InsightItem.model_validate(item.model_dump(mode="json"))
        projected.statement = self._replace_sensitive_tokens(projected.statement, replacements)
        return projected

    def _replace_sensitive_tokens(self, text: str, replacements: dict[str, str]) -> str:
        if not text or not replacements:
            return text

        sanitized = text
        for original, masked in sorted(
            replacements.items(), key=lambda item: len(item[0]), reverse=True
        ):
            sanitized = sanitized.replace(original, masked)
        return sanitized
