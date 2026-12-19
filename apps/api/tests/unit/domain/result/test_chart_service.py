"""结果图表领域服务测试。

覆盖多种数据形态下的图表选择、排序、storyboard、候选重排和 drilldown metadata。"""

from app.domain.result.chart_service import ChartService
from app.domain.result.visualization_recommendation import (
    VisualizationPreferenceContext,
    VisualizationPreferenceSignal,
    VisualizationRecommendationService,
)
from app.models.enums import IntentType
from app.models.schemas import (
    ExecutionDataset,
    ExecutionResult,
    SemanticConfig,
    StructuredQueryRequest,
)


def test_chart_explanation_normalizes_nullable_selected_mapping() -> None:
    explanation = ChartService()._build_chart_explanation(
        {
            "selected": None,
            "transformations": None,
            "alternatives": [],
        }
    )

    assert explanation == {
        "selected_chart_type": "",
        "reasons": [],
        "transformations": [],
        "alternatives": [],
    }


def test_chart_service_builds_donut_for_small_two_column_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收分布",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                    {"门店": "通州店", "营收": 19200.0},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "donut"
    assert charts[0].data_binding["name"] == "门店"
    assert charts[0].recommendation["selected"]["chart_type"] == "donut"
    assert charts[0].explanation["selected_chart_type"] == "donut"
    assert charts[0].explanation["reasons"] == charts[0].recommendation["selected"]["reasons"]
    assert charts[0].explanation["score"] == charts[0].recommendation["selected"]["score"]
    assert charts[0].explanation["transformations"] == charts[0].recommendation["transformations"]


def test_chart_service_builds_grouped_bar_for_multi_metric_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店经营指标对比",
                columns=["门店", "营收", "毛利"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0},
                ],
                row_count=2,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "grouped_bar"
    assert charts[0].data_binding["series"] == ["营收", "毛利"]
    assert charts[0].option["xAxis"]["data"] == ["海淀店", "朝阳店"]


def test_chart_service_builds_combo_bar_line_for_cross_metric_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店经营联动指标",
                columns=["门店", "营收", "毛利", "毛利率"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "毛利率": 0.2633},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "毛利率": 0.2491},
                ],
                row_count=2,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收", "毛利"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "combo_bar_line"
    assert charts[0].data_binding == {"x": "门店", "bars": ["营收", "毛利"], "lines": ["毛利率"]}
    assert "sort_desc_by:营收" in charts[0].recommendation["transformations"]


def test_chart_service_adds_summary_plus_main_template_for_complex_multi_metric_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店经营联动指标",
                columns=["门店", "营收", "毛利", "毛利率"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "毛利率": 0.2633},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "毛利率": 0.2491},
                    {"门店": "通州店", "营收": 19200.0, "毛利": 4200.0, "毛利率": 0.2187},
                    {"门店": "丰台店", "营收": 17100.0, "毛利": 3500.0, "毛利率": 0.2047},
                ],
                row_count=4,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收", "毛利"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "combo_bar_line"
    assert charts[0].layout["span"] == 16
    assert charts[0].layout["role"] == "main"
    assert charts[1].chart_type == "bar"
    assert charts[1].title == "门店经营联动指标 · 重点排序"
    assert charts[1].layout["span"] == 8
    assert charts[1].layout["role"] == "summary"
    assert charts[1].option["xAxis"]["data"] == ["海淀店", "朝阳店", "通州店", "丰台店"]
    assert charts[1].recommendation["template"] == "summary_plus_main"


def test_chart_service_builds_stacked_bar_for_wide_multi_metric_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="渠道构成分析",
                columns=["门店", "营收", "毛利", "订单数"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "订单数": 112},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "订单数": 105},
                ],
                row_count=2,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "stacked_bar"
    assert charts[0].data_binding["series"] == ["营收", "毛利", "订单数"]


def test_chart_service_builds_comparison_and_waterfall_charts() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="当前结果",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                ],
                row_count=2,
            ),
            ExecutionDataset(
                step_id="comparison",
                title="对比基线",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 28000.0},
                    {"门店": "朝阳店", "营收": 30100.0},
                ],
                row_count=2,
            ),
        ],
        derived_metrics={"main_metric_total": 61200.0, "comparison_delta": 3100.0},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        metrics=["营收"],
        dimensions=["门店"],
        comparison_basis="period_over_period",
    )

    charts = service.build(result, request)
    chart_types = [chart.chart_type for chart in charts]

    assert "grouped_bar" in chart_types
    assert "waterfall" in chart_types
    comparison_chart = next(chart for chart in charts if chart.title == "当前结果 vs 对比基线")
    assert comparison_chart.data_binding["series"] == ["当前值", "对比基线"]
    waterfall_chart = next(chart for chart in charts if chart.chart_type == "waterfall")
    assert waterfall_chart.data_binding["values"] == [58100.0, 3100.0, 61200.0]


def test_chart_service_builds_comparison_storyboard_for_rollup_result() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="当前结果",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0},
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "通州店", "营收": 19200.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="comparison",
                title="对比基线",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "朝阳店", "营收": 8200.0},
                    {"门店": "海淀店", "营收": 15400.0},
                    {"门店": "通州店", "营收": 14900.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="comparison_rollup_1",
                title="门店环比变化拆解",
                columns=["门店", "营收", "对比基线", "变化值", "变化率", "变化贡献"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0, "对比基线": 8200.0, "变化值": 21100.0, "变化率": 2.5732, "变化贡献": 0.4941},
                    {"门店": "海淀店", "营收": 31900.0, "对比基线": 15400.0, "变化值": 16500.0, "变化率": 1.0714, "变化贡献": 0.3864},
                    {"门店": "通州店", "营收": 19200.0, "对比基线": 14900.0, "变化值": 4300.0, "变化率": 0.2886, "变化贡献": 0.1007},
                ],
                row_count=3,
            ),
        ],
        derived_metrics={
            "main_metric_total": 80400.0,
            "comparison_delta": 41900.0,
            "structural_signal_summary": {"增收不增利": 2, "订单涨但客单价跌": 1},
        },
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        metrics=["营收"],
        dimensions=["门店"],
        comparison_basis="period_over_period",
    )

    charts = service.build(result, request)

    assert charts[0].chart_type == "variance_bar"
    assert charts[0].layout == {"span": 14, "template": "comparison_storyboard", "role": "change_rank"}
    assert charts[1].chart_type == "waterfall"
    assert charts[1].layout == {"span": 10, "template": "comparison_storyboard", "role": "total_change"}
    assert charts[2].title == "当前结果 vs 对比基线"
    assert charts[2].layout == {"span": 24, "template": "comparison_storyboard", "role": "baseline_compare"}
    assert charts[3].chart_type == "signal_bar"
    assert charts[3].layout == {"span": 24, "template": "comparison_storyboard", "role": "signal_summary"}
    assert charts[0].recommendation["template_reason"].startswith("对比类结果优先按变化排序")


def test_chart_service_builds_variance_bar_for_comparison_rollup_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="comparison_rollup_1",
                title="门店环比变化拆解",
                columns=["门店", "营收", "对比基线", "变化值", "变化率", "变化贡献"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0, "对比基线": 20800.0, "变化值": 8500.0, "变化率": 0.4087, "变化贡献": 0.425},
                    {"门店": "海淀店", "营收": 31900.0, "对比基线": 24100.0, "变化值": 7800.0, "变化率": 0.3237, "变化贡献": 0.39},
                    {"门店": "通州店", "营收": 19200.0, "对比基线": 15500.0, "变化值": 3700.0, "变化率": 0.2387, "变化贡献": 0.185},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        metrics=["营收"],
        dimensions=["门店"],
        comparison_basis="period_over_period",
    )

    charts = service.build(result, request)

    assert charts[0].chart_type == "variance_bar"
    assert charts[0].data_binding == {"x": "门店", "y": "变化值"}


def test_chart_service_builds_drilldown_storyboard_for_multistep_result() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收概览",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                    {"门店": "通州店", "营收": 19200.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="drilldown_1",
                title="重点门店品类拆解",
                columns=["品类", "营收"],
                rows=[
                    {"品类": "服装", "营收": 15400.0},
                    {"品类": "食品", "营收": 8600.0},
                    {"品类": "日化", "营收": 7900.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="drilldown_2",
                title="重点品类渠道拆解",
                columns=["渠道", "营收"],
                rows=[
                    {"渠道": "小程序", "营收": 23300.0},
                    {"渠道": "门店", "营收": 8600.0},
                ],
                row_count=2,
            ),
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].dataset_step_id == "main"
    assert charts[0].layout == {"span": 10, "template": "drilldown_storyboard", "role": "focus_overview"}
    assert charts[1].dataset_step_id == "drilldown_1"
    assert charts[1].layout == {"span": 14, "template": "drilldown_storyboard", "role": "drilldown_primary"}
    assert charts[2].dataset_step_id == "drilldown_2"
    assert charts[2].layout == {"span": 24, "template": "drilldown_storyboard", "role": "drilldown_secondary"}


def test_chart_service_builds_contribution_storyboard_for_aggregate_result() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收概览",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                    {"门店": "通州店", "营收": 19200.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="drilldown_1",
                title="重点门店品类拆解",
                columns=["品类", "营收"],
                rows=[
                    {"品类": "服装", "营收": 20500.0},
                    {"品类": "食品", "营收": 8600.0},
                    {"品类": "日化", "营收": 7900.0},
                ],
                row_count=3,
            ),
            ExecutionDataset(
                step_id="aggregate_1",
                title="品类贡献占比",
                columns=["品类", "营收", "贡献占比"],
                rows=[
                    {"品类": "服装", "营收": 20500.0, "贡献占比": 0.5541},
                    {"品类": "食品", "营收": 8600.0, "贡献占比": 0.2324},
                    {"品类": "日化", "营收": 7900.0, "贡献占比": 0.2135},
                ],
                row_count=3,
            ),
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].dataset_step_id == "aggregate_1"
    assert charts[0].layout == {"span": 10, "template": "contribution_storyboard", "role": "contribution_share"}
    assert charts[1].dataset_step_id == "drilldown_1"
    assert charts[1].layout == {"span": 14, "template": "contribution_storyboard", "role": "contribution_detail"}
    assert charts[2].dataset_step_id == "main"
    assert charts[2].layout == {"span": 24, "template": "contribution_storyboard", "role": "context_overview"}


def test_chart_service_builds_signal_summary_bar_for_structural_signals() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="当前门店经营概览",
                columns=["门店", "营收", "毛利", "订单数", "毛利率", "客单价"],
                rows=[
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "订单数": 4, "毛利率": 0.2491, "客单价": 7325.0},
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "订单数": 3, "毛利率": 0.2633, "客单价": 10633.3333},
                ],
                row_count=2,
            )
        ],
        derived_metrics={"structural_signal_summary": {"增收不增利": 2, "订单涨但客单价跌": 1}},
    )
    request = StructuredQueryRequest(
        intent_type=IntentType.COMPARISON,
        metrics=["营收", "毛利", "订单数"],
        dimensions=["门店"],
        comparison_basis="period_over_period",
    )

    charts = service.build(result, request)

    signal_chart = next(chart for chart in charts if chart.chart_type == "signal_bar")
    assert signal_chart.title == "结构性信号概览"
    assert signal_chart.data_binding == {"x": "signal_type", "y": "count"}
    assert signal_chart.option["xAxis"]["data"] == ["增收不增利", "订单涨但客单价跌"]


def test_chart_service_sorts_non_temporal_bar_by_primary_metric_desc() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收排序",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "通州店", "营收": 19200.0},
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "donut"
    donut_series = charts[0].option["series"][0]["data"]
    assert [item["name"] for item in donut_series] == ["海淀店", "朝阳店", "通州店"]
    assert "sort_desc_by:营收" in charts[0].recommendation["transformations"]


def test_chart_service_sorts_temporal_line_by_time_asc() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="月度营收趋势",
                columns=["日期", "营收"],
                rows=[
                    {"日期": "2026-03-01", "营收": 110.0},
                    {"日期": "2026-01-01", "营收": 90.0},
                    {"日期": "2026-02-01", "营收": 100.0},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.TREND, metrics=["营收"], dimensions=["日期"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "line"
    assert charts[0].option["xAxis"]["data"] == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert charts[0].recommendation["selected"]["chart_type"] == "line"
    assert charts[0].recommendation["transformations"] == ["sort_time_ascending"]


def test_chart_service_builds_trend_storyboard_for_temporal_series() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="月度营收趋势",
                columns=["日期", "营收"],
                rows=[
                    {"日期": "2026-01-01", "营收": 90.0},
                    {"日期": "2026-02-01", "营收": 100.0},
                    {"日期": "2026-03-01", "营收": 110.0},
                    {"日期": "2026-04-01", "营收": 95.0},
                    {"日期": "2026-05-01", "营收": 120.0},
                ],
                row_count=5,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.TREND, metrics=["营收"], dimensions=["日期"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "line"
    assert charts[0].layout == {"span": 16, "template": "trend_storyboard", "role": "trend_main"}
    assert charts[1].chart_type == "variance_bar"
    assert charts[1].title == "月度营收趋势 · 阶段变化"
    assert charts[1].layout == {"span": 8, "template": "trend_storyboard", "role": "change_summary"}
    assert charts[1].explanation["template"] == "trend_storyboard"
    assert charts[1].explanation["template_role"] == "change_summary"
    assert charts[1].explanation["template_reason"].startswith("趋势结果优先")
    assert charts[1].explanation["reasons"][0].startswith("趋势结果优先补一张阶段变化图")
    assert charts[1].option["xAxis"]["data"] == ["2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01"]
    assert [item["value"] for item in charts[1].option["series"][0]["data"]] == [10.0, 10.0, -15.0, 25.0]


def test_chart_service_builds_heatmap_for_two_categorical_dimensions_and_one_metric() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="区域品类热力",
                columns=["区域", "品类", "营收"],
                rows=[
                    {"区域": "华东", "品类": "美妆", "营收": 120.0},
                    {"区域": "华东", "品类": "食品", "营收": 95.0},
                    {"区域": "华北", "品类": "美妆", "营收": 88.0},
                    {"区域": "华北", "品类": "食品", "营收": 140.0},
                ],
                row_count=4,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["区域", "品类"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "heatmap"
    assert charts[0].data_binding == {"x": "区域", "y": "品类", "value": "营收"}
    assert charts[0].recommendation["selected"]["chart_type"] == "heatmap"
    assert charts[0].recommendation["transformations"] == ["preserve_matrix_coordinates"]


def test_chart_service_exposes_option_candidates_for_manual_switch() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收分布",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                    {"门店": "通州店", "营收": 19200.0},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert "donut" in charts[0].option_candidates
    assert "bar" in charts[0].option_candidates


def test_chart_service_builds_treemap_for_large_composition_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="品类销售构成",
                columns=["品类", "营收"],
                rows=[
                    {"品类": "美妆", "营收": 120.0},
                    {"品类": "食品", "营收": 95.0},
                    {"品类": "服饰", "营收": 88.0},
                    {"品类": "家清", "营收": 80.0},
                    {"品类": "母婴", "营收": 74.0},
                    {"品类": "数码", "营收": 66.0},
                    {"品类": "酒水", "营收": 58.0},
                    {"品类": "宠物", "营收": 49.0},
                ],
                row_count=8,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["品类"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "treemap"
    assert charts[0].data_binding == {"name": "品类", "value": "营收"}
    assert charts[1].chart_type == "bar"
    assert charts[1].title == "品类销售构成 · 重点排序"
    assert charts[1].option["xAxis"]["data"][:3] == ["美妆", "食品", "服饰"]


def test_chart_service_reranks_candidates_by_visualization_preference_signals() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="SKU 销售排行",
                columns=["SKU", "营收"],
                rows=[
                    {"SKU": "A001", "营收": 120.0},
                    {"SKU": "A002", "营收": 95.0},
                    {"SKU": "A003", "营收": 88.0},
                    {"SKU": "A004", "营收": 80.0},
                    {"SKU": "A005", "营收": 74.0},
                    {"SKU": "A006", "营收": 66.0},
                    {"SKU": "A007", "营收": 58.0},
                    {"SKU": "A008", "营收": 49.0},
                ],
                row_count=8,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["SKU"])
    recommendation_service = VisualizationRecommendationService()
    profile = recommendation_service.profile_dataset(result.datasets[0], request)
    preference_context = VisualizationPreferenceContext(
        signals=[
            VisualizationPreferenceSignal(
                preferred_chart_type="pareto",
                original_chart_type="treemap",
                profile_features=recommendation_service.build_profile_features(profile),
                scope="user",
                weight=1.0,
                session_id="history-1",
            )
        ],
        same_user_signal_count=1,
        datasource_signal_count=0,
        feedback_entry_count=1,
    )

    charts = service.build(result, request, preference_context=preference_context)

    assert charts[0].chart_type == "pareto"
    assert charts[0].recommendation["selected"]["chart_type"] == "pareto"
    assert charts[0].recommendation["preference_summary"]["matched_signal_count"] == 1
    assert charts[0].recommendation["preference_summary"]["boosted_chart_types"][0]["chart_type"] == "pareto"
    assert any("本人曾 1 次改用 pareto" in reason for reason in charts[0].recommendation["selected"]["reasons"])


def test_chart_service_builds_funnel_for_stage_conversion_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="活动转化漏斗",
                columns=["阶段", "人数"],
                rows=[
                    {"阶段": "曝光", "人数": 10000},
                    {"阶段": "点击", "人数": 3500},
                    {"阶段": "加购", "人数": 1200},
                    {"阶段": "支付", "人数": 420},
                ],
                row_count=4,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["人数"], dimensions=["阶段"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "funnel"
    assert charts[0].data_binding == {"name": "阶段", "value": "人数"}


def test_chart_service_builds_bullet_for_actual_vs_target_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店预算达成",
                columns=["门店", "营收", "预算目标"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "预算目标": 36000.0},
                    {"门店": "朝阳店", "营收": 29300.0, "预算目标": 30000.0},
                    {"门店": "通州店", "营收": 19200.0, "预算目标": 21000.0},
                ],
                row_count=3,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["门店"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "bullet"
    assert charts[0].data_binding == {"category": "门店", "actual": "营收", "target": "预算目标"}
    assert charts[0].recommendation["selected"]["chart_type"] == "bullet"


def test_chart_service_builds_pareto_for_ranked_contribution_dataset() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="SKU 销售排行",
                columns=["SKU", "营收"],
                rows=[
                    {"SKU": "A001", "营收": 120.0},
                    {"SKU": "A002", "营收": 95.0},
                    {"SKU": "A003", "营收": 80.0},
                    {"SKU": "A004", "营收": 62.0},
                    {"SKU": "A005", "营收": 48.0},
                    {"SKU": "A006", "营收": 35.0},
                ],
                row_count=6,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.OVERVIEW, metrics=["营收"], dimensions=["SKU"])

    charts = service.build(result, request)

    assert charts[0].chart_type == "pareto"
    assert charts[0].layout == {"span": 16, "template": "ranking_storyboard", "role": "ranking_main"}
    assert charts[0].data_binding == {"x": "SKU", "value": "营收", "line": "累计占比"}
    assert charts[0].recommendation["selected"]["chart_type"] == "pareto"
    assert "compute_cumulative_share" in charts[0].recommendation["transformations"]
    assert charts[1].chart_type == "donut"
    assert charts[1].title == "SKU 销售排行 · 头部集中度"
    assert charts[1].layout == {"span": 8, "template": "ranking_storyboard", "role": "head_share"}
    donut_data = charts[1].option["series"][0]["data"]
    assert [item["name"] for item in donut_data] == ["TOP3", "其他"]
    assert round(sum(float(item["value"]) for item in donut_data), 4) == 1.0


def test_chart_service_binds_drilldown_metadata_from_semantic_rule() -> None:
    service = ChartService()
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收分布",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                ],
                row_count=2,
            )
        ],
    )
    request = StructuredQueryRequest(intent_type=IntentType.REASON, metrics=["营收"], dimensions=["门店"])
    semantic = SemanticConfig(
        metrics=[
            {
                "name": "营收",
                "expression": "SUM(order_amount)",
                "source_table": "sales_orders",
                "default_time_column": "order_date",
            }
        ],
        dimensions=[
            {"name": "门店", "source_table": "sales_orders", "column": "store_name", "drilldown_to": ["品类"]},
            {"name": "品类", "source_table": "sales_orders", "column": "category_name", "drilldown_to": ["渠道"]},
            {"name": "渠道", "source_table": "sales_orders", "column": "channel_name", "drilldown_to": []},
        ],
        drilldown_rules=[{"metric_name": "营收", "dimensions": ["门店", "品类", "渠道"]}],
    )

    charts = service.build(result, request, semantic=semantic)

    assert charts[0].interaction["drilldown"] is True
    assert charts[0].interaction["current_dimension"] == "门店"
    assert charts[0].interaction["suggested_next_dimension"] == "品类"
    assert charts[0].interaction["suggested_question"] == "继续按品类展开"
