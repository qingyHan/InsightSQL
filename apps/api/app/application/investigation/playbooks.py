"""诊断 playbook 库：把经营根因调查的领域知识编码为结构化剧本。

一个 playbook = 趋势定位步骤（可选）+ 逐层分段归因步骤 + 结论模板 + 必需证据清单。
所有阈值显式声明，观测判定由 domain ObservationPolicy 执行，保证调查可复现。
当前内置零售域三个剧本：毛利异动归因、退款激增归因、库存积压归因。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricField:
    """一个聚合指标字段：别名 + SQL 聚合表达式。"""

    alias: str
    expression: str


@dataclass(frozen=True)
class TrendStep:
    """趋势定位步骤：按月观测指标，定位异常窗口。"""

    step_id: str
    goal: str
    evidence_id: str
    source_table: str
    time_column: str
    numerator: MetricField
    denominator: MetricField | None
    direction: str
    rel_threshold: float
    min_abs_delta: float
    metric_label: str


@dataclass(frozen=True)
class DecomposeStep:
    """分段归因步骤：对比异常窗口与基线窗口的分段指标位移。"""

    step_id: str
    goal: str
    evidence_id: str
    source_table: str
    time_column: str
    segment_columns: tuple[str, ...]
    numerator: MetricField
    denominator: MetricField | None
    direction: str
    rel_threshold: float
    min_abs_delta: float
    metric_label: str
    stable_evidence_id: str | None = None
    inherit_outlier_filters: bool = False


@dataclass(frozen=True)
class Playbook:
    """一个诊断剧本：触发词、调查步骤序列与结论契约。"""

    playbook_id: str
    display_name: str
    trigger_keywords: tuple[str, ...]
    decompose: tuple[DecomposeStep, ...]
    conclusion_template: str
    required_evidence: tuple[str, ...]
    trend: TrendStep | None = None
    recent_months: int = 2


def _margin_anomaly_playbook() -> Playbook:
    return Playbook(
        playbook_id="margin_anomaly_attribution",
        display_name="毛利异动归因",
        trigger_keywords=("毛利", "利润"),
        trend=TrendStep(
            step_id="margin_trend",
            goal="按月观测毛利率，定位异常下降窗口",
            evidence_id="margin_drop_trend",
            source_table="vw_sales_order_item_enriched",
            time_column="order_date",
            numerator=MetricField("gross_profit", "SUM(gross_profit_amount)"),
            denominator=MetricField("net_sales", "SUM(item_net_sales_amount)"),
            direction="drop",
            rel_threshold=0.03,
            min_abs_delta=0.0,
            metric_label="毛利率",
        ),
        decompose=(
            DecomposeStep(
                step_id="cost_by_category",
                goal="异常窗口内按品类对比单位采购成本位移",
                evidence_id="cost_rise_category",
                source_table="vw_sales_order_item_enriched",
                time_column="order_date",
                segment_columns=("category_level_1",),
                numerator=MetricField("purchase_cost", "SUM(purchase_cost_amount)"),
                denominator=MetricField("total_qty", "SUM(qty)"),
                direction="rise",
                rel_threshold=0.08,
                min_abs_delta=0.0,
                metric_label="单位采购成本",
                inherit_outlier_filters=True,
            ),
            DecomposeStep(
                step_id="cost_by_category_region",
                goal="锁定品类后按区域定位成本上升来源",
                evidence_id="cost_rise_segment",
                source_table="vw_sales_order_item_enriched",
                time_column="order_date",
                segment_columns=("category_level_1", "region_name"),
                numerator=MetricField("purchase_cost", "SUM(purchase_cost_amount)"),
                denominator=MetricField("total_qty", "SUM(qty)"),
                direction="rise",
                rel_threshold=0.08,
                min_abs_delta=0.0,
                metric_label="单位采购成本",
                stable_evidence_id="other_segments_stable",
            ),
        ),
        conclusion_template=(
            "{window}毛利率下降主要由{segment}的采购成本上升所致"
            "（{metric_label}环比基线上升约{delta_pct}%）"
        ),
        required_evidence=("margin_drop_trend", "cost_rise_segment"),
    )


def _refund_spike_playbook() -> Playbook:
    return Playbook(
        playbook_id="refund_spike_attribution",
        display_name="退款激增归因",
        trigger_keywords=("退款", "退货"),
        trend=TrendStep(
            step_id="refund_trend",
            goal="按月观测退款金额，定位异常上升窗口",
            evidence_id="refund_spike_trend",
            source_table="vw_refund_enriched",
            time_column="refund_date",
            numerator=MetricField("refund_amount", "SUM(refund_amount)"),
            denominator=None,
            direction="rise",
            rel_threshold=0.5,
            min_abs_delta=500.0,
            metric_label="退款金额",
        ),
        decompose=(
            DecomposeStep(
                step_id="refund_by_channel",
                goal="异常窗口内按渠道对比退款金额位移",
                evidence_id="refund_channel_segment",
                source_table="vw_refund_enriched",
                time_column="refund_date",
                segment_columns=("channel_name",),
                numerator=MetricField("refund_amount", "SUM(refund_amount)"),
                denominator=None,
                direction="rise",
                rel_threshold=0.5,
                min_abs_delta=500.0,
                metric_label="退款金额",
            ),
        ),
        conclusion_template=(
            "{window}退款金额上升主要来自{segment}渠道的集中退款"
            "（{metric_label}较基线上升约{delta_abs}元）"
        ),
        required_evidence=("refund_spike_trend", "refund_channel_segment"),
    )


def _inventory_backlog_playbook() -> Playbook:
    return Playbook(
        playbook_id="inventory_backlog_attribution",
        display_name="库存积压归因",
        trigger_keywords=("库存", "积压", "库龄"),
        trend=None,
        recent_months=2,
        decompose=(
            # 积压诊断以库龄为主指标（积压的业务定义即库存老化），在手量为佐证指标。
            DecomposeStep(
                step_id="stock_age_by_segment",
                goal="近期窗口内按品类×区域对比平均库龄位移",
                evidence_id="stockage_segment",
                source_table="vw_inventory_snapshot_enriched",
                time_column="snapshot_date",
                segment_columns=("category_level_1", "category_level_2", "region_name"),
                numerator=MetricField("stock_age_total", "SUM(stock_age_days)"),
                denominator=MetricField("snapshot_count", "COUNT(snapshot_id)"),
                direction="rise",
                rel_threshold=0.15,
                min_abs_delta=0.0,
                metric_label="平均库龄",
                stable_evidence_id="other_inventory_stable",
            ),
            DecomposeStep(
                step_id="onhand_by_segment",
                goal="近期窗口内按品类×区域对比在手库存位移",
                evidence_id="backlog_segment",
                source_table="vw_inventory_snapshot_enriched",
                time_column="snapshot_date",
                segment_columns=("category_level_1", "category_level_2", "region_name"),
                numerator=MetricField("on_hand_total", "SUM(on_hand_qty)"),
                denominator=None,
                direction="rise",
                rel_threshold=0.2,
                min_abs_delta=30.0,
                metric_label="在手库存",
            ),
        ),
        conclusion_template=(
            "近期{segment}的库龄相对基线上升"
            "（{metric_label}环比基线上升约{delta_pct}%），存在库存积压风险"
        ),
        required_evidence=("stockage_segment",),
    )


def default_playbooks() -> tuple[Playbook, ...]:
    return (
        _margin_anomaly_playbook(),
        _refund_spike_playbook(),
        _inventory_backlog_playbook(),
    )


def select_playbook(question_text: str, playbooks: tuple[Playbook, ...]) -> Playbook | None:
    """按触发词路由 playbook；命中多个时取触发词更早出现者。"""
    best: tuple[int, Playbook] | None = None
    for playbook in playbooks:
        positions = [
            question_text.find(keyword)
            for keyword in playbook.trigger_keywords
            if keyword in question_text
        ]
        if not positions:
            continue
        first_position = min(positions)
        if best is None or first_position < best[0]:
            best = (first_position, playbook)
    return best[1] if best is not None else None
