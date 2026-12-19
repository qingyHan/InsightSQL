"""调查观测策略测试。

覆盖趋势异常检测（下降/上升/零基线绝对阈值）与分段位移分析（越界/平稳/零基线）
的确定性判定契约与边界行为。
"""

from __future__ import annotations

from app.domain.investigation.observation_policy import ObservationPolicy, TrendPoint

policy = ObservationPolicy()


def _points(values: dict[str, float]) -> list[TrendPoint]:
    return [TrendPoint(bucket=bucket, numerator=value) for bucket, value in values.items()]


def test_detect_trend_anomaly_drop_identifies_outlier_month() -> None:
    points = [
        TrendPoint("2025-01", 40.0, 100.0),
        TrendPoint("2025-02", 41.0, 100.0),
        TrendPoint("2025-03", 39.0, 100.0),
        TrendPoint("2025-04", 20.0, 100.0),
    ]
    result = policy.detect_trend_anomaly(points, direction="drop", rel_threshold=0.1)
    assert result.detected
    assert result.anomaly_buckets == ("2025-04",)
    assert "2025-04" not in result.baseline_buckets
    relative_change = result.relative_change
    assert relative_change is not None and relative_change < -0.3


def test_detect_trend_anomaly_rise_with_zero_baseline_uses_abs_threshold() -> None:
    points = _points({"2025-01": 0.0, "2025-02": 0.0, "2025-03": 0.0, "2025-04": 8000.0})
    result = policy.detect_trend_anomaly(
        points, direction="rise", rel_threshold=0.5, min_abs_delta=500.0
    )
    assert result.anomaly_buckets == ("2025-04",)


def test_detect_trend_anomaly_stable_series_reports_nothing() -> None:
    points = _points({"2025-01": 100.0, "2025-02": 102.0, "2025-03": 99.0})
    result = policy.detect_trend_anomaly(points, direction="drop", rel_threshold=0.1)
    assert not result.detected
    assert result.anomaly_buckets == ()


def test_compare_segment_shift_splits_outlier_and_stable() -> None:
    baseline = {("服饰",): 10.0, ("美妆",): 8.0}
    anomaly = {("服饰",): 12.5, ("美妆",): 8.1}
    result = policy.compare_segment_shift(
        baseline, anomaly, direction="rise", rel_threshold=0.1
    )
    assert [shift.segment for shift in result.outliers] == [("服饰",)]
    assert [shift.segment for shift in result.stable] == [("美妆",)]
    top = result.outliers[0]
    assert top.rel_delta is not None and abs(top.rel_delta - 0.25) < 1e-9


def test_compare_segment_shift_ranks_outliers_by_relative_magnitude() -> None:
    baseline = {("北区",): 200.0, ("西区",): 100.0}
    anomaly = {("北区",): 260.0, ("西区",): 145.0}
    result = policy.compare_segment_shift(
        baseline, anomaly, direction="rise", rel_threshold=0.2
    )
    assert [shift.segment for shift in result.outliers] == [("西区",), ("北区",)]


def test_compare_segment_shift_zero_baseline_requires_min_abs_delta() -> None:
    baseline: dict[tuple[str, ...], float] = {}
    anomaly = {("电商平台",): 900.0, ("门店",): 100.0}
    result = policy.compare_segment_shift(
        baseline, anomaly, direction="rise", rel_threshold=0.5, min_abs_delta=500.0
    )
    assert [shift.segment for shift in result.outliers] == [("电商平台",)]
    assert [shift.segment for shift in result.stable] == [("门店",)]
