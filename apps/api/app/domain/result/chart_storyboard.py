from __future__ import annotations

from app.models.result_schemas import (
    ChartSpec,
)


class ChartStoryboardService:
    def apply(self, charts: list[ChartSpec]) -> list[ChartSpec]:
        charts = self._apply_comparison_storyboard(charts)
        charts = self._apply_contribution_storyboard(charts)
        charts = self._apply_drilldown_storyboard(charts)
        return charts

    def _apply_comparison_storyboard(self, charts: list[ChartSpec]) -> list[ChartSpec]:
        comparison_chart_index = next(
            (
                index
                for index, chart in enumerate(charts)
                if chart.chart_type == "grouped_bar" and chart.title == "当前结果 vs 对比基线"
            ),
            None,
        )
        variance_chart_index = next(
            (
                index
                for index, chart in enumerate(charts)
                if chart.chart_type == "variance_bar"
                and str(chart.dataset_step_id).startswith("comparison_rollup")
            ),
            None,
        )
        waterfall_chart_index = next(
            (index for index, chart in enumerate(charts) if chart.chart_type == "waterfall"), None
        )
        signal_chart_index = next(
            (index for index, chart in enumerate(charts) if chart.chart_type == "signal_bar"), None
        )

        storyboard_indexes = [
            index
            for index in [
                variance_chart_index,
                waterfall_chart_index,
                comparison_chart_index,
                signal_chart_index,
            ]
            if index is not None
        ]
        if len(storyboard_indexes) < 2:
            return charts

        template = "comparison_storyboard"
        reason = (
            "对比类结果优先按变化排序、总量拆解和基线对照组织，方便先看增减，再回到结构和原因。"
        )
        if variance_chart_index is not None:
            self._apply_template_metadata(
                charts[variance_chart_index],
                span=14 if waterfall_chart_index is not None else 12,
                template=template,
                role="change_rank",
                reason=reason,
            )
        if waterfall_chart_index is not None:
            self._apply_template_metadata(
                charts[waterfall_chart_index],
                span=10 if variance_chart_index is not None else 12,
                template=template,
                role="total_change",
                reason=reason,
            )
        if comparison_chart_index is not None:
            self._apply_template_metadata(
                charts[comparison_chart_index],
                span=24,
                template=template,
                role="baseline_compare",
                reason=reason,
            )
        if signal_chart_index is not None:
            self._apply_template_metadata(
                charts[signal_chart_index],
                span=24 if comparison_chart_index is not None else 12,
                template=template,
                role="signal_summary",
                reason=reason,
            )

        priority_order = [
            index
            for index in [
                variance_chart_index,
                waterfall_chart_index,
                comparison_chart_index,
                signal_chart_index,
            ]
            if index is not None
        ]
        priority_set = set(priority_order)
        return [charts[index] for index in priority_order] + [
            chart for index, chart in enumerate(charts) if index not in priority_set
        ]

    def _apply_contribution_storyboard(self, charts: list[ChartSpec]) -> list[ChartSpec]:
        aggregate_chart_index = next(
            (
                index
                for index, chart in enumerate(charts)
                if str(chart.dataset_step_id).startswith("aggregate_")
                and not self._chart_has_template(chart)
            ),
            None,
        )
        if aggregate_chart_index is None:
            return charts

        drilldown_chart_indexes = [
            index
            for index, chart in enumerate(charts)
            if str(chart.dataset_step_id).startswith("drilldown_")
            and not self._chart_has_template(chart)
        ]
        main_chart_index = next(
            (
                index
                for index, chart in enumerate(charts)
                if chart.dataset_step_id == "main" and not self._chart_has_template(chart)
            ),
            None,
        )
        storyboard_indexes = [aggregate_chart_index, *drilldown_chart_indexes[:1]]
        if main_chart_index is not None:
            storyboard_indexes.append(main_chart_index)
        if len(storyboard_indexes) < 2:
            return charts

        template = "contribution_storyboard"
        reason = "贡献类结果优先展示贡献概览，再补来源明细和背景结果，方便快速判断主要驱动项。"
        self._apply_template_metadata(
            charts[aggregate_chart_index],
            span=10 if drilldown_chart_indexes else 12,
            template=template,
            role="contribution_share",
            reason=reason,
        )
        if drilldown_chart_indexes:
            self._apply_template_metadata(
                charts[drilldown_chart_indexes[0]],
                span=14 if main_chart_index is not None else 24,
                template=template,
                role="contribution_detail",
                reason=reason,
            )
        if main_chart_index is not None:
            self._apply_template_metadata(
                charts[main_chart_index],
                span=24,
                template=template,
                role="context_overview",
                reason=reason,
            )

        priority_order = [aggregate_chart_index, *drilldown_chart_indexes[:1]]
        if main_chart_index is not None:
            priority_order.append(main_chart_index)
        priority_set = set(priority_order)
        return [charts[index] for index in priority_order] + [
            chart for index, chart in enumerate(charts) if index not in priority_set
        ]

    def _apply_drilldown_storyboard(self, charts: list[ChartSpec]) -> list[ChartSpec]:
        drilldown_chart_indexes = [
            index
            for index, chart in enumerate(charts)
            if str(chart.dataset_step_id).startswith("drilldown_")
            and not self._chart_has_template(chart)
        ]
        if not drilldown_chart_indexes:
            return charts

        main_chart_index = next(
            (
                index
                for index, chart in enumerate(charts)
                if chart.dataset_step_id == "main" and not self._chart_has_template(chart)
            ),
            None,
        )
        if main_chart_index is None:
            return charts

        template = "drilldown_storyboard"
        reason = (
            "多步下钻结果优先展示焦点对象，再按层级展开原因路径，帮助顺着分析链快速定位问题来源。"
        )
        self._apply_template_metadata(
            charts[main_chart_index],
            span=10 if drilldown_chart_indexes else 12,
            template=template,
            role="focus_overview",
            reason=reason,
        )
        self._apply_template_metadata(
            charts[drilldown_chart_indexes[0]],
            span=14 if len(drilldown_chart_indexes) > 1 else 24,
            template=template,
            role="drilldown_primary",
            reason=reason,
        )
        for index in drilldown_chart_indexes[1:]:
            self._apply_template_metadata(
                charts[index],
                span=24,
                template=template,
                role="drilldown_secondary",
                reason=reason,
            )

        priority_order = [main_chart_index, *drilldown_chart_indexes]
        priority_set = set(priority_order)
        return [charts[index] for index in priority_order] + [
            chart for index, chart in enumerate(charts) if index not in priority_set
        ]

    def _chart_has_template(self, chart: ChartSpec) -> bool:
        layout = chart.layout if isinstance(chart.layout, dict) else {}
        recommendation = chart.recommendation if isinstance(chart.recommendation, dict) else {}
        interaction = chart.interaction if isinstance(chart.interaction, dict) else {}
        return any(
            isinstance(value, str) and bool(value)
            for value in [
                layout.get("template"),
                recommendation.get("template"),
                interaction.get("view_template"),
            ]
        )

    def _apply_template_metadata(
        self,
        chart: ChartSpec,
        *,
        span: int,
        template: str,
        role: str,
        reason: str,
    ) -> None:
        chart.layout = {
            **chart.layout,
            "span": span,
            "template": template,
            "role": role,
        }
        chart.interaction = {
            **chart.interaction,
            "view_template": template,
            "view_role": role,
        }
        chart.recommendation = {
            **chart.recommendation,
            "template": template,
            "template_role": role,
            "template_reason": reason,
        }
        chart.explanation = {
            **chart.explanation,
            "template": template,
            "template_role": role,
            "template_reason": reason,
            "summary": chart.explanation.get("summary") or reason,
        }
