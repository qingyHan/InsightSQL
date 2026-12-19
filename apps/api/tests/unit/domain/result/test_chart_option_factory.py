"""图表候选 option 工厂测试。

覆盖 bar、heatmap、pareto、bullet、comparison 等 option payload 和 binding 契约。"""

from types import SimpleNamespace

from app.domain.result.chart_option_factory import ChartOptionFactory
from app.models.schemas import ExecutionDataset


def _dataset(
    *,
    columns: list[str],
    rows: list[dict[str, object]],
    step_id: str = "main",
    title: str = "测试数据集",
) -> ExecutionDataset:
    return ExecutionDataset(
        step_id=step_id,
        title=title,
        columns=columns,
        rows=rows,
        row_count=len(rows),
    )


def test_chart_option_factory_builds_bar_payload_and_binding() -> None:
    factory = ChartOptionFactory()
    dataset = _dataset(
        columns=["门店", "营收"],
        rows=[{"门店": "海淀店", "营收": 120.0}, {"门店": "朝阳店", "营收": 95.0}],
    )
    profile = SimpleNamespace(
        x_field="门店",
        numeric_fields=["营收"],
        first_numeric="营收",
    )

    option, binding = factory.build_payload("bar", dataset, profile)

    assert binding == {"x": "门店", "y": "营收"}
    assert option["xAxis"]["data"] == ["海淀店", "朝阳店"]
    assert option["series"][0]["type"] == "bar"
    assert option["series"][0]["data"] == [120.0, 95.0]


def test_chart_option_factory_builds_heatmap_categories_and_values() -> None:
    factory = ChartOptionFactory()
    dataset = _dataset(
        columns=["区域", "品类", "营收"],
        rows=[
            {"区域": "华东", "品类": "美妆", "营收": 120.0},
            {"区域": "华东", "品类": "食品", "营收": 95.0},
            {"区域": "华北", "品类": "美妆", "营收": 88.0},
        ],
    )

    option = factory.build_heatmap_option(dataset, "区域", "品类", "营收")

    assert option["xAxis"]["data"] == ["华东", "华北"]
    assert option["yAxis"]["data"] == ["美妆", "食品"]
    assert option["visualMap"]["max"] == 120.0
    assert option["series"][0]["data"] == [
        ["华东", "美妆", 120.0],
        ["华东", "食品", 95.0],
        ["华北", "美妆", 88.0],
    ]


def test_chart_option_factory_builds_pareto_cumulative_share_line() -> None:
    factory = ChartOptionFactory()
    dataset = _dataset(
        columns=["SKU", "营收"],
        rows=[
            {"SKU": "A001", "营收": 50.0},
            {"SKU": "A002", "营收": 30.0},
            {"SKU": "A003", "营收": 20.0},
        ],
    )

    option = factory.build_pareto_option(dataset, "SKU", "营收")

    assert option["legend"]["data"] == ["营收", "累计占比"]
    assert option["series"][0]["data"] == [50.0, 30.0, 20.0]
    assert option["series"][1]["type"] == "line"
    assert option["series"][1]["data"] == [50.0, 80.0, 100.0]


def test_chart_option_factory_builds_bullet_actual_and_target_series() -> None:
    factory = ChartOptionFactory()
    dataset = _dataset(
        columns=["门店", "营收", "预算目标"],
        rows=[
            {"门店": "海淀店", "营收": 120.0, "预算目标": 150.0},
            {"门店": "朝阳店", "营收": 95.0, "预算目标": 90.0},
        ],
    )

    option = factory.build_bullet_option(dataset, "门店", "营收", "预算目标")

    assert option["yAxis"]["data"] == ["海淀店", "朝阳店"]
    assert [series["name"] for series in option["series"]] == ["预算目标", "营收"]
    assert option["series"][0]["data"] == [150.0, 90.0]
    assert option["series"][1]["data"] == [120.0, 95.0]


def test_chart_option_factory_skips_invalid_candidate_payloads() -> None:
    factory = ChartOptionFactory()
    dataset = _dataset(
        columns=["门店", "营收"],
        rows=[{"门店": "海淀店", "营收": 120.0}],
    )
    profile = SimpleNamespace(
        x_field="门店",
        numeric_fields=["营收"],
        first_numeric="营收",
    )
    recommendation = {
        "selected": {"chart_type": "heatmap"},
        "alternatives": [{"chart_type": "bar"}, {"chart_type": 123}],
    }

    candidates = factory.build_option_candidates(recommendation, dataset, profile)

    assert list(candidates) == ["bar"]
    assert candidates["bar"]["series"][0]["data"] == [120.0]


def test_chart_option_factory_merges_comparison_categories_in_stable_order() -> None:
    factory = ChartOptionFactory()
    current = _dataset(
        columns=["门店", "营收"],
        rows=[{"门店": "海淀店", "营收": 120.0}, {"门店": "朝阳店", "营收": 95.0}],
    )
    baseline = _dataset(
        columns=["门店", "营收"],
        rows=[{"门店": "朝阳店", "营收": 90.0}, {"门店": "通州店", "营收": 70.0}],
        step_id="comparison",
    )

    option, categories = factory.build_comparison_option(
        current, baseline, "门店", "营收", "营收"
    )

    assert categories == ["海淀店", "朝阳店", "通州店"]
    assert option["series"][0]["data"] == [120.0, 95.0, 0]
    assert option["series"][1]["data"] == [0, 90.0, 70.0]
