"""调查观测策略：确定性的趋势异常检测与分段位移分析。

调查智能体的 Observer 环节不依赖模型：趋势异常用「相对中位数基线的偏移」判定，
分段归因用「异常窗口 vs 基线窗口的分段指标位移」判定。全部规则显式、可复现。
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class TrendPoint:
    """一个趋势桶（如月份）的指标观测：ratio = numerator / denominator。"""

    bucket: str
    numerator: float
    denominator: float | None = None

    @property
    def value(self) -> float:
        if self.denominator is None:
            return self.numerator
        if self.denominator == 0:
            return 0.0
        return self.numerator / self.denominator


@dataclass(frozen=True)
class TrendAnomalyResult:
    """趋势异常检测结果：异常桶、基线桶与量化偏移。"""

    anomaly_buckets: tuple[str, ...]
    baseline_buckets: tuple[str, ...]
    baseline_value: float
    anomaly_value: float

    @property
    def relative_change(self) -> float | None:
        if self.baseline_value == 0:
            return None
        return (self.anomaly_value - self.baseline_value) / self.baseline_value

    @property
    def detected(self) -> bool:
        return bool(self.anomaly_buckets)


@dataclass(frozen=True)
class SegmentShift:
    """一个分段（如品类×区域）在异常窗口相对基线窗口的指标位移。"""

    segment: tuple[str, ...]
    baseline_value: float
    anomaly_value: float

    @property
    def abs_delta(self) -> float:
        return self.anomaly_value - self.baseline_value

    @property
    def rel_delta(self) -> float | None:
        if self.baseline_value == 0:
            return None
        return self.abs_delta / self.baseline_value

    def label(self, separator: str = "·") -> str:
        return separator.join(self.segment)


@dataclass(frozen=True)
class SegmentShiftResult:
    """分段位移分析结果：越界分段（outliers）与平稳分段（stable）。"""

    outliers: tuple[SegmentShift, ...]
    stable: tuple[SegmentShift, ...]


class ObservationPolicy:
    """确定性观测规则。所有阈值由调用方（playbook）显式给定。"""

    def detect_trend_anomaly(
        self,
        points: list[TrendPoint],
        *,
        direction: str,
        rel_threshold: float,
        min_abs_delta: float = 0.0,
    ) -> TrendAnomalyResult:
        """以全体桶值的中位数为基线，找出显著偏移的异常桶。

        direction 为 "drop" 或 "rise"。判定条件：
        偏移量 >= max(min_abs_delta, |baseline| * rel_threshold)。
        """
        if not points:
            return TrendAnomalyResult((), (), 0.0, 0.0)
        values = [point.value for point in points]
        baseline = median(values)
        threshold = max(min_abs_delta, abs(baseline) * rel_threshold)
        anomalies: list[TrendPoint] = []
        for point in points:
            delta = point.value - baseline
            if direction == "drop" and delta <= -threshold:
                anomalies.append(point)
            elif direction == "rise" and delta >= threshold:
                anomalies.append(point)
        anomaly_buckets = tuple(point.bucket for point in anomalies)
        baseline_points = [point for point in points if point.bucket not in anomaly_buckets]
        baseline_buckets = tuple(point.bucket for point in baseline_points)
        anomaly_value = (
            sum(point.value for point in anomalies) / len(anomalies) if anomalies else baseline
        )
        baseline_value = (
            sum(point.value for point in baseline_points) / len(baseline_points)
            if baseline_points
            else baseline
        )
        return TrendAnomalyResult(anomaly_buckets, baseline_buckets, baseline_value, anomaly_value)

    def compare_segment_shift(
        self,
        baseline_segments: dict[tuple[str, ...], float],
        anomaly_segments: dict[tuple[str, ...], float],
        *,
        direction: str,
        rel_threshold: float,
        min_abs_delta: float = 0.0,
    ) -> SegmentShiftResult:
        """比较各分段在两个窗口的指标位移，划分越界分段与平稳分段。

        基线值为 0（如基线窗口无退款）时退化为绝对位移判定。
        """
        outliers: list[SegmentShift] = []
        stable: list[SegmentShift] = []
        all_segments = sorted(set(baseline_segments) | set(anomaly_segments))
        for segment in all_segments:
            shift = SegmentShift(
                segment=segment,
                baseline_value=baseline_segments.get(segment, 0.0),
                anomaly_value=anomaly_segments.get(segment, 0.0),
            )
            if self._is_outlier(
                shift,
                direction=direction,
                rel_threshold=rel_threshold,
                min_abs_delta=min_abs_delta,
            ):
                outliers.append(shift)
            else:
                stable.append(shift)
        # 按相对增幅排序保证跨分段可比：大基数分段的噪声绝对增量不得压过
        # 小基数分段的真实相对信号；零基线（rel 为 None）视为无穷大相对变化。
        outliers.sort(
            key=lambda item: (
                float("inf") if item.rel_delta is None else abs(item.rel_delta),
                abs(item.abs_delta),
            ),
            reverse=True,
        )
        return SegmentShiftResult(tuple(outliers), tuple(stable))

    def _is_outlier(
        self,
        shift: SegmentShift,
        *,
        direction: str,
        rel_threshold: float,
        min_abs_delta: float,
    ) -> bool:
        delta = shift.abs_delta if direction == "rise" else -shift.abs_delta
        if delta <= 0:
            return False
        rel_delta = shift.rel_delta
        if rel_delta is None:
            return delta >= min_abs_delta if min_abs_delta > 0 else False
        magnitude = rel_delta if direction == "rise" else -rel_delta
        if magnitude < rel_threshold:
            return False
        return delta >= min_abs_delta
