from __future__ import annotations

from typing import Any

from app.domain.result.chart_option_factory import ChartOptionFactory
from app.domain.result.chart_storyboard import ChartStoryboardService
from app.domain.result.visualization_recommendation import (
    VisualizationPreferenceContext,
    VisualizationRecommendationService,
)
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ChartSpec,
    ExecutionDataset,
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class ChartService:
    def __init__(self) -> None:
        self.recommendation_service = VisualizationRecommendationService()
        self.option_factory = ChartOptionFactory()
        self.storyboard_service = ChartStoryboardService()

    def build(
        self,
        result: ExecutionResult,
        request: StructuredQueryRequest,
        *,
        semantic: SemanticConfig | None = None,
        preference_context: VisualizationPreferenceContext | None = None,
    ) -> list[ChartSpec]:
        charts: list[ChartSpec] = []
        for dataset in result.datasets:
            if dataset.row_count == 0 or not dataset.columns:
                continue
            charts.extend(
                self._build_dataset_charts(dataset, request, semantic, preference_context)
            )

        comparison_chart = self._build_comparison_chart(result, request, semantic)
        if comparison_chart is not None:
            charts.append(comparison_chart)

        waterfall_chart = self._build_waterfall_chart(result)
        if waterfall_chart is not None:
            charts.append(waterfall_chart)

        structural_signal_chart = self._build_structural_signal_chart(result)
        if structural_signal_chart is not None:
            charts.append(structural_signal_chart)

        return self.storyboard_service.apply(charts)

    def _build_chart_explanation(self, recommendation: dict[str, Any]) -> dict[str, Any]:
        selected_value = recommendation.get("selected")
        selected: dict[str, Any] = selected_value if isinstance(selected_value, dict) else {}
        selected_chart_type = self._safe_text(selected.get("chart_type"))
        reasons = self._string_list(selected.get("reasons"))
        transformations = self._string_list(recommendation.get("transformations"))
        alternatives = [
            chart_type
            for item in recommendation.get("alternatives", [])
            if isinstance(item, dict)
            for chart_type in [self._safe_text(item.get("chart_type"))]
            if chart_type
        ]
        score = selected.get("score")
        template = self._safe_text(recommendation.get("template"))
        template_role = self._safe_text(recommendation.get("template_role"))
        template_reason = self._safe_text(recommendation.get("template_reason"))
        explanation: dict[str, Any] = {
            "selected_chart_type": selected_chart_type,
            "reasons": reasons,
            "transformations": transformations,
            "alternatives": alternatives,
        }
        if isinstance(score, (int, float)):
            explanation["score"] = float(score)
        if template:
            explanation["template"] = template
        if template_role:
            explanation["template_role"] = template_role
        if template_reason:
            explanation["template_reason"] = template_reason
        preference_summary = recommendation.get("preference_summary")
        if isinstance(preference_summary, dict):
            explanation["preference_summary"] = preference_summary
        summary = template_reason or (reasons[0] if reasons else "")
        if summary:
            explanation["summary"] = summary
        return explanation

    @staticmethod
    def _safe_text(value: Any) -> str:
        return str(value).strip() if value is not None and str(value).strip() else ""

    @classmethod
    def _string_list(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [text for item in value for text in [cls._safe_text(item)] if text]

    def _build_dataset_charts(
        self,
        dataset: ExecutionDataset,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
        preference_context: VisualizationPreferenceContext | None,
    ) -> list[ChartSpec]:
        profile = self.recommendation_service.profile_dataset(dataset, request)
        recommendation = self.recommendation_service.recommend(
            profile, preference_context=preference_context
        )
        chart_type = str(recommendation["selected"]["chart_type"])
        ordered_dataset = self.recommendation_service.order_dataset_rows(
            dataset, profile, chart_type
        )
        x_field = profile.x_field
        numeric_fields = profile.numeric_fields
        option, data_binding = self.option_factory.build_payload(
            chart_type, ordered_dataset, profile
        )
        option_candidates = self.option_factory.build_option_candidates(
            recommendation, ordered_dataset, profile
        )
        explanation = self._build_chart_explanation(recommendation)

        main_chart = ChartSpec(
            chart_type=chart_type,
            title=ordered_dataset.title,
            dataset_step_id=ordered_dataset.step_id,
            option=option,
            option_candidates=option_candidates,
            data_binding=data_binding,
            interaction=self._build_chart_interaction(ordered_dataset, x_field, request, semantic),
            highlight_rules=self._build_highlight_rules(ordered_dataset, x_field, numeric_fields),
            layout={"span": 12},
            recommendation=recommendation,
            explanation=explanation,
        )
        companion_chart = self._build_summary_companion_chart(
            ordered_dataset,
            request,
            semantic,
            profile,
            main_chart_type=chart_type,
        )
        if companion_chart is not None:
            main_chart.layout = {"span": 16, "template": "summary_plus_main", "role": "main"}
            main_chart.interaction = {
                **main_chart.interaction,
                "view_template": "summary_plus_main",
                "view_role": "main",
            }
            main_chart.recommendation = {
                **main_chart.recommendation,
                "template": "summary_plus_main",
                "template_role": "main",
                "template_reason": "复杂结果优先生成摘要图 + 主图，先看重点排序，再进入完整结构视图。",
            }
            main_chart.explanation = self._build_chart_explanation(main_chart.recommendation)
            return [main_chart, companion_chart]
        trend_companion_chart = self._build_trend_companion_chart(
            ordered_dataset,
            request,
            semantic,
            profile,
            main_chart_type=chart_type,
        )
        if trend_companion_chart is not None:
            main_chart.layout = {"span": 16, "template": "trend_storyboard", "role": "trend_main"}
            main_chart.interaction = {
                **main_chart.interaction,
                "view_template": "trend_storyboard",
                "view_role": "trend_main",
            }
            main_chart.recommendation = {
                **main_chart.recommendation,
                "template": "trend_storyboard",
                "template_role": "trend_main",
                "template_reason": "趋势结果优先先看整体走势，再补阶段变化，便于快速定位拐点与波动区间。",
            }
            main_chart.explanation = self._build_chart_explanation(main_chart.recommendation)
            return [main_chart, trend_companion_chart]
        ranking_companion_chart = self._build_ranking_companion_chart(
            ordered_dataset,
            request,
            semantic,
            profile,
            main_chart_type=chart_type,
        )
        if ranking_companion_chart is not None:
            main_chart.layout = {
                "span": 16,
                "template": "ranking_storyboard",
                "role": "ranking_main",
            }
            main_chart.interaction = {
                **main_chart.interaction,
                "view_template": "ranking_storyboard",
                "view_role": "ranking_main",
            }
            main_chart.recommendation = {
                **main_chart.recommendation,
                "template": "ranking_storyboard",
                "template_role": "ranking_main",
                "template_reason": "排名结果优先看头部集中度，再看排序与累计贡献，便于快速识别关键少数。",
            }
            main_chart.explanation = self._build_chart_explanation(main_chart.recommendation)
            return [main_chart, ranking_companion_chart]
        return [main_chart]

    def _build_summary_companion_chart(
        self,
        dataset: ExecutionDataset,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
        profile: Any,
        *,
        main_chart_type: str,
    ) -> ChartSpec | None:
        companion_dataset = self._build_summary_companion_dataset(dataset, profile, main_chart_type)
        if companion_dataset is None:
            return None
        x_field = companion_dataset.columns[0]
        y_field = companion_dataset.columns[1]
        recommendation = {
            "selected": {
                "chart_type": "bar",
                "score": 0.9,
                "reasons": [
                    "复杂结果优先补一张摘要图，帮助先看头部对象与重点排序",
                    f"当前主图为 {main_chart_type}，摘要图用于快速定位重点类别",
                ],
            },
            "transformations": [
                f"sort_desc_by:{y_field}",
                f"top_n:{companion_dataset.row_count}",
            ],
            "template": "summary_plus_main",
            "template_role": "summary",
            "template_reason": "复杂结果优先生成摘要图 + 主图，先看重点排序，再进入完整结构视图。",
        }
        return ChartSpec(
            chart_type="bar",
            title=companion_dataset.title,
            dataset_step_id=companion_dataset.step_id,
            option=self.option_factory.build_bar_option(companion_dataset, x_field, y_field),
            data_binding={"x": x_field, "y": y_field},
            interaction={
                **self._build_chart_interaction(companion_dataset, x_field, request, semantic),
                "view_template": "summary_plus_main",
                "view_role": "summary",
                "template_parent_chart_type": main_chart_type,
            },
            highlight_rules=self._build_highlight_rules(companion_dataset, x_field, [y_field]),
            layout={"span": 8, "template": "summary_plus_main", "role": "summary"},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_trend_companion_chart(
        self,
        dataset: ExecutionDataset,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
        profile: Any,
        *,
        main_chart_type: str,
    ) -> ChartSpec | None:
        companion_dataset = self._build_trend_companion_dataset(dataset, profile, main_chart_type)
        if companion_dataset is None:
            return None
        x_field = companion_dataset.columns[0]
        y_field = companion_dataset.columns[1]
        recommendation = {
            "selected": {
                "chart_type": "variance_bar",
                "score": 0.88,
                "reasons": [
                    "趋势结果优先补一张阶段变化图，帮助快速识别上升、回落和拐点区间",
                    f"当前主图为 {main_chart_type}，阶段变化图用于补充相邻时间点的变化幅度",
                ],
            },
            "transformations": ["diff_from_previous_point", "preserve_time_order"],
            "template": "trend_storyboard",
            "template_role": "change_summary",
            "template_reason": "趋势结果优先先看整体走势，再补阶段变化，便于快速定位拐点与波动区间。",
        }
        return ChartSpec(
            chart_type="variance_bar",
            title=companion_dataset.title,
            dataset_step_id=companion_dataset.step_id,
            option=self.option_factory.build_variance_bar_option(
                companion_dataset, x_field, y_field
            ),
            data_binding={"x": x_field, "y": y_field},
            interaction={
                **self._build_chart_interaction(companion_dataset, x_field, request, semantic),
                "view_template": "trend_storyboard",
                "view_role": "change_summary",
                "template_parent_chart_type": main_chart_type,
            },
            highlight_rules=self._build_highlight_rules(companion_dataset, x_field, [y_field]),
            layout={"span": 8, "template": "trend_storyboard", "role": "change_summary"},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_trend_companion_dataset(
        self,
        dataset: ExecutionDataset,
        profile: Any,
        main_chart_type: str,
    ) -> ExecutionDataset | None:
        if main_chart_type != "line" or not profile.is_temporal_x or profile.row_count < 4:
            return None
        metric_field = profile.first_numeric
        x_field = profile.x_field
        delta_rows: list[dict[str, Any]] = []
        previous_value: float | None = None
        for row in dataset.rows:
            point_label = row.get(x_field)
            point_value = row.get(metric_field)
            if point_label is None or not isinstance(point_value, (int, float)):
                previous_value = (
                    float(point_value) if isinstance(point_value, (int, float)) else None
                )
                continue
            current_value = float(point_value)
            if previous_value is not None:
                delta_rows.append(
                    {x_field: point_label, "变化值": round(current_value - previous_value, 4)}
                )
            previous_value = current_value
        if len(delta_rows) < 3:
            return None
        return ExecutionDataset(
            step_id=dataset.step_id,
            title=f"{dataset.title} · 阶段变化",
            columns=[x_field, "变化值"],
            rows=delta_rows,
            row_count=len(delta_rows),
            masked_fields=list(dataset.masked_fields),
        )

    def _build_ranking_companion_chart(
        self,
        dataset: ExecutionDataset,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
        profile: Any,
        *,
        main_chart_type: str,
    ) -> ChartSpec | None:
        companion_dataset = self._build_ranking_companion_dataset(dataset, profile, main_chart_type)
        if companion_dataset is None:
            return None
        x_field = companion_dataset.columns[0]
        y_field = companion_dataset.columns[1]
        recommendation = {
            "selected": {
                "chart_type": "donut",
                "score": 0.87,
                "reasons": [
                    "排名结果优先补一张头部集中度图，帮助先判断关键少数贡献是否过高",
                    f"当前主图为 {main_chart_type}，集中度图用于补充头部与长尾占比",
                ],
            },
            "transformations": ["aggregate_head_tail_share", "head_count:3"],
            "template": "ranking_storyboard",
            "template_role": "head_share",
            "template_reason": "排名结果优先看头部集中度，再看排序与累计贡献，便于快速识别关键少数。",
        }
        return ChartSpec(
            chart_type="donut",
            title=companion_dataset.title,
            dataset_step_id=companion_dataset.step_id,
            option=self.option_factory.build_donut_option(companion_dataset, x_field, y_field),
            data_binding={"name": x_field, "value": y_field},
            interaction={
                **self._build_chart_interaction(companion_dataset, x_field, request, semantic),
                "view_template": "ranking_storyboard",
                "view_role": "head_share",
                "template_parent_chart_type": main_chart_type,
            },
            highlight_rules=self._build_highlight_rules(companion_dataset, x_field, [y_field]),
            layout={"span": 8, "template": "ranking_storyboard", "role": "head_share"},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_ranking_companion_dataset(
        self,
        dataset: ExecutionDataset,
        profile: Any,
        main_chart_type: str,
    ) -> ExecutionDataset | None:
        if main_chart_type != "pareto" or profile.is_temporal_x or profile.row_count < 5:
            return None
        metric_field = profile.first_numeric
        numeric_values: list[float] = []
        for row in dataset.rows:
            value = row.get(metric_field)
            if isinstance(value, (int, float)):
                numeric_values.append(float(value))
        if len(numeric_values) < 5:
            return None
        total_value = sum(numeric_values)
        if total_value <= 0:
            return None
        head_count = min(3, len(numeric_values) - 1)
        head_value = sum(numeric_values[:head_count])
        tail_value = total_value - head_value
        if tail_value <= 0:
            return None
        return ExecutionDataset(
            step_id=dataset.step_id,
            title=f"{dataset.title} · 头部集中度",
            columns=["分组", "贡献占比"],
            rows=[
                {"分组": f"TOP{head_count}", "贡献占比": round(head_value / total_value, 4)},
                {"分组": "其他", "贡献占比": round(tail_value / total_value, 4)},
            ],
            row_count=2,
            masked_fields=list(dataset.masked_fields),
        )

    def _build_summary_companion_dataset(
        self,
        dataset: ExecutionDataset,
        profile: Any,
        main_chart_type: str,
    ) -> ExecutionDataset | None:
        if not self._should_attach_summary_companion(profile, main_chart_type):
            return None

        metric_field = profile.first_numeric
        aggregated_rows = self._aggregate_rows_for_summary(dataset, profile.x_field, metric_field)
        if len(aggregated_rows) <= 3:
            return None

        top_rows = aggregated_rows[: min(5, len(aggregated_rows))]
        return ExecutionDataset(
            step_id=dataset.step_id,
            title=f"{dataset.title} · 重点排序",
            columns=[profile.x_field, metric_field],
            rows=top_rows,
            row_count=len(top_rows),
            masked_fields=list(dataset.masked_fields),
        )

    def _aggregate_rows_for_summary(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        metric_field: str,
    ) -> list[dict[str, Any]]:
        aggregated: dict[str, float] = {}
        for row in dataset.rows:
            label = row.get(x_field)
            value = row.get(metric_field)
            if label is None or not isinstance(value, (int, float)):
                continue
            key = str(label)
            aggregated[key] = aggregated.get(key, 0.0) + float(value)
        rows = [
            {x_field: label, metric_field: round(value, 4)} for label, value in aggregated.items()
        ]

        def metric_sort_value(item: dict[str, Any]) -> float:
            value = item.get(metric_field)
            return float(value) if isinstance(value, (int, float)) else 0.0

        rows.sort(key=metric_sort_value, reverse=True)
        return rows

    def _should_attach_summary_companion(self, profile: Any, main_chart_type: str) -> bool:
        if profile.row_count < 4 or profile.is_temporal_x:
            return False
        if profile.x_field in profile.numeric_fields:
            return False
        if main_chart_type in {
            "line",
            "bar",
            "donut",
            "variance_bar",
            "pareto",
            "waterfall",
            "signal_bar",
        }:
            return False
        return main_chart_type in {
            "combo_bar_line",
            "grouped_bar",
            "stacked_bar",
            "treemap",
            "heatmap",
            "scatter",
            "bullet",
            "funnel",
        }

    def _build_comparison_chart(
        self,
        result: ExecutionResult,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
    ) -> ChartSpec | None:
        if len(result.datasets) < 2:
            return None

        main_dataset = result.datasets[0]
        comparison_dataset = next(
            (dataset for dataset in result.datasets if dataset.step_id == "comparison"), None
        )
        if comparison_dataset is None:
            return None
        if not main_dataset.columns or not comparison_dataset.columns:
            return None

        x_field = main_dataset.columns[0]
        main_numeric_fields = self._numeric_fields(main_dataset)
        comparison_numeric_fields = self._numeric_fields(comparison_dataset)
        if not main_numeric_fields or not comparison_numeric_fields:
            return None
        if main_dataset.columns[0] != comparison_dataset.columns[0]:
            return None

        metric_field = main_numeric_fields[0]
        baseline_field = comparison_numeric_fields[0]
        option, _ = self.option_factory.build_comparison_option(
            main_dataset,
            comparison_dataset,
            x_field,
            metric_field,
            baseline_field,
        )
        recommendation = {
            "selected": {
                "chart_type": "grouped_bar",
                "score": 0.9,
                "reasons": [
                    "对比结果需要并排呈现当前值与基线值",
                    f"共同维度为 {x_field}，适合按维度对齐比较",
                ],
            },
            "transformations": ["align_current_and_baseline_by_dimension"],
        }
        return ChartSpec(
            chart_type="grouped_bar",
            title="当前结果 vs 对比基线",
            dataset_step_id=main_dataset.step_id,
            option=option,
            data_binding={"x": x_field, "series": ["当前值", "对比基线"]},
            interaction={
                **self._build_chart_interaction(main_dataset, x_field, request, semantic),
                "comparison": True,
            },
            highlight_rules=[],
            layout={"span": 24},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_waterfall_chart(self, result: ExecutionResult) -> ChartSpec | None:
        current_value = result.derived_metrics.get("main_metric_total")
        delta = result.derived_metrics.get("comparison_delta")
        if not isinstance(current_value, (int, float)) or not isinstance(delta, (int, float)):
            return None

        option, labels, data = self.option_factory.build_waterfall_payload(
            float(current_value), float(delta)
        )
        recommendation = {
            "selected": {
                "chart_type": "waterfall",
                "score": 0.88,
                "reasons": ["对比结果包含总量与变化值，适合用瀑布图解释增减构成"],
            },
            "transformations": ["derive_start_delta_end_waterfall"],
        }
        return ChartSpec(
            chart_type="waterfall",
            title="总量变化拆解",
            dataset_step_id=result.datasets[0].step_id if result.datasets else "main",
            option=option,
            data_binding={"categories": labels, "values": data},
            interaction={"drilldown": False, "comparison": True},
            highlight_rules=[],
            layout={"span": 24},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_structural_signal_chart(self, result: ExecutionResult) -> ChartSpec | None:
        summary = result.derived_metrics.get("structural_signal_summary")
        if not isinstance(summary, dict) or not summary:
            return None

        signal_items = [
            (str(name), int(count)) for name, count in summary.items() if isinstance(count, int)
        ]
        if not signal_items:
            return None

        option = self.option_factory.build_signal_bar_option(signal_items)
        recommendation = {
            "selected": {
                "chart_type": "signal_bar",
                "score": 0.86,
                "reasons": ["结构性信号已聚合为类别计数，适合用条形图快速比较信号强弱"],
            },
            "transformations": ["aggregate_structural_signal_counts"],
        }
        return ChartSpec(
            chart_type="signal_bar",
            title="结构性信号概览",
            dataset_step_id=result.datasets[0].step_id if result.datasets else "main",
            option=option,
            data_binding={"x": "signal_type", "y": "count"},
            interaction={"drilldown": False, "comparison": True, "signal_summary": True},
            highlight_rules=[],
            layout={"span": 24},
            recommendation=recommendation,
            explanation=self._build_chart_explanation(recommendation),
        )

    def _build_chart_interaction(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        request: StructuredQueryRequest,
        semantic: SemanticConfig | None,
    ) -> dict[str, Any]:
        interaction: dict[str, Any] = {
            "dataset_step_id": dataset.step_id,
            "current_dimension": x_field,
            "disabled_reason": "masked_dimension" if x_field in dataset.masked_fields else None,
        }
        if x_field in dataset.masked_fields:
            interaction["drilldown"] = False
            return interaction

        next_dimension, drilldown_path = self._resolve_next_dimension(request, x_field, semantic)
        interaction["drilldown"] = bool(next_dimension)
        interaction["drilldown_path"] = drilldown_path
        if next_dimension:
            interaction["suggested_next_dimension"] = next_dimension
            interaction["suggested_question"] = f"继续按{next_dimension}展开"
        return interaction

    def _resolve_next_dimension(
        self,
        request: StructuredQueryRequest,
        current_dimension: str,
        semantic: SemanticConfig | None,
    ) -> tuple[str | None, list[str]]:
        if semantic is None or not request.metrics:
            return None, []

        for metric_name in request.metrics:
            for rule in semantic.drilldown_rules:
                if rule.metric_name != metric_name or current_dimension not in rule.dimensions:
                    continue
                current_index = rule.dimensions.index(current_dimension)
                next_dimension = (
                    rule.dimensions[current_index + 1]
                    if current_index + 1 < len(rule.dimensions)
                    else None
                )
                return next_dimension, list(rule.dimensions)
        return None, []

    def _build_highlight_rules(
        self,
        dataset: ExecutionDataset,
        x_field: str,
        numeric_fields: list[str],
    ) -> list[dict[str, Any]]:
        if not numeric_fields or not dataset.rows:
            return []
        primary_numeric = numeric_fields[0]
        numeric_rows = [
            row for row in dataset.rows if isinstance(row.get(primary_numeric), (int, float))
        ]
        if not numeric_rows:
            return []
        top_row = max(numeric_rows, key=lambda row: float(row.get(primary_numeric, 0)))
        return [
            {
                "type": "max_point",
                "field": primary_numeric,
                "dimension": x_field,
                "value": top_row.get(primary_numeric),
                "label": top_row.get(x_field),
            }
        ]

    def _numeric_fields(self, dataset: ExecutionDataset) -> list[str]:
        if not dataset.rows:
            return []
        numeric_fields: list[str] = []
        for column in dataset.columns[1:]:
            if any(isinstance(row.get(column), (int, float)) for row in dataset.rows):
                numeric_fields.append(column)
        return numeric_fields
