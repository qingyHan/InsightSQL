"""调查编排器与查询工具测试。

覆盖 playbook 驱动的调查闭环契约：趋势定位 → 分段归因 → 证据门控结论；
验证查询工具的预算强制中止边界与「无显著异常时拒绝给出根因论断」行为。
"""

from __future__ import annotations

from typing import Any

import pytest

from app.application.investigation.investigation_runner import InvestigationRunner
from app.application.investigation.playbooks import (
    DecomposeStep,
    MetricField,
    Playbook,
    TrendStep,
    default_playbooks,
    select_playbook,
)
from app.application.investigation.query_tool import (
    InvestigationBudgetExceeded,
    InvestigationQueryTool,
)
from app.domain.investigation.contracts import InvestigationBudget, InvestigationQuestion
from app.models.semantic_schemas import (
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
)


class FakeExecutor:
    """按调用顺序弹出预置行的假执行器，同时记录收到的 SQL。"""

    def __init__(self, responses: list[list[dict[str, Any]]]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[str, dict[str, Any]]] = []

    def execute(self, sql: str, bind_params: dict[str, Any]) -> list[dict[str, Any]]:
        self.executed.append((sql, bind_params))
        return self._responses.pop(0) if self._responses else []


def _semantic() -> SemanticConfig:
    return SemanticConfig(
        dimensions=[
            SemanticDimensionDefinition(
                name="order_date", source_table="vw_sales", column="order_date"
            ),
            SemanticDimensionDefinition(name="cat", source_table="vw_sales", column="cat"),
        ],
        metrics=[
            SemanticMetricDefinition(
                name="gp", expression="SUM(gp_amount)", source_table="vw_sales"
            ),
            SemanticMetricDefinition(
                name="ns", expression="SUM(ns_amount)", source_table="vw_sales"
            ),
            SemanticMetricDefinition(
                name="pc", expression="SUM(pc_amount)", source_table="vw_sales"
            ),
            SemanticMetricDefinition(
                name="qty", expression="SUM(qty)", source_table="vw_sales"
            ),
        ],
    )


def _playbook() -> Playbook:
    return Playbook(
        playbook_id="test_margin",
        display_name="测试毛利归因",
        trigger_keywords=("毛利",),
        trend=TrendStep(
            step_id="margin_trend",
            goal="按月观测毛利率",
            evidence_id="margin_drop_trend",
            source_table="vw_sales",
            time_column="order_date",
            numerator=MetricField("gp", "SUM(gp_amount)"),
            denominator=MetricField("ns", "SUM(ns_amount)"),
            direction="drop",
            rel_threshold=0.1,
            min_abs_delta=0.0,
            metric_label="毛利率",
        ),
        decompose=(
            DecomposeStep(
                step_id="cost_by_cat",
                goal="按品类对比单位成本位移",
                evidence_id="cost_rise_segment",
                source_table="vw_sales",
                time_column="order_date",
                segment_columns=("cat",),
                numerator=MetricField("pc", "SUM(pc_amount)"),
                denominator=MetricField("qty", "SUM(qty)"),
                direction="rise",
                rel_threshold=0.1,
                min_abs_delta=0.0,
                metric_label="单位成本",
                stable_evidence_id="other_segments_stable",
            ),
        ),
        conclusion_template=(
            "{window}毛利率下降主要由{segment}的成本上升所致"
            "（{metric_label}上升约{delta_pct}%）"
        ),
        required_evidence=("margin_drop_trend", "cost_rise_segment"),
    )


def _question() -> InvestigationQuestion:
    return InvestigationQuestion(
        text="毛利率为什么下降", analysis_start="2025-01-01", analysis_end="2025-05-01"
    )


def _trend_rows() -> list[dict[str, Any]]:
    return [
        {"bucket": "2025-01", "gp": 40.0, "ns": 100.0},
        {"bucket": "2025-02", "gp": 41.0, "ns": 100.0},
        {"bucket": "2025-03", "gp": 39.0, "ns": 100.0},
        {"bucket": "2025-04", "gp": 20.0, "ns": 100.0},
    ]


def test_runner_produces_gated_claim_with_full_evidence_chain() -> None:
    executor = FakeExecutor(
        [
            _trend_rows(),
            [{"cat": "服饰", "pc": 100.0, "qty": 10.0}, {"cat": "美妆", "pc": 200.0, "qty": 20.0}],
            [{"cat": "服饰", "pc": 150.0, "qty": 10.0}, {"cat": "美妆", "pc": 205.0, "qty": 20.0}],
        ]
    )
    tool = InvestigationQueryTool(executor=executor, semantic=_semantic())
    report = InvestigationRunner(query_tool=tool).run(_question(), _playbook())

    assert len(report.claims) == 1
    claim = report.claims[0]
    assert "服饰" in claim.statement and "上升" in claim.statement
    assert report.gate_violations == ()
    evidence_ids = {record.evidence_id for record in report.evidence}
    assert evidence_ids == {"margin_drop_trend", "cost_rise_segment", "other_segments_stable"}
    assert report.query_count == 3
    assert all(record.sql.startswith("SELECT") for record in report.evidence)


def test_runner_refuses_claim_when_no_anomaly_detected() -> None:
    flat_rows = [
        {"bucket": "2025-01", "gp": 40.0, "ns": 100.0},
        {"bucket": "2025-02", "gp": 40.5, "ns": 100.0},
        {"bucket": "2025-03", "gp": 39.5, "ns": 100.0},
        {"bucket": "2025-04", "gp": 40.2, "ns": 100.0},
    ]
    executor = FakeExecutor([flat_rows])
    tool = InvestigationQueryTool(executor=executor, semantic=_semantic())
    report = InvestigationRunner(query_tool=tool).run(_question(), _playbook())

    assert report.claims == ()
    assert "未检测到" in report.narrative
    assert report.query_count == 1


def test_query_tool_enforces_query_budget() -> None:
    executor = FakeExecutor([_trend_rows(), [], []])
    tool = InvestigationQueryTool(
        executor=executor,
        semantic=_semantic(),
        budget=InvestigationBudget(max_queries=1, max_rows_per_query=100),
    )
    with pytest.raises(InvestigationBudgetExceeded):
        InvestigationRunner(query_tool=tool).run(_question(), _playbook())


def test_cross_metric_corroboration_overrides_single_metric_spike() -> None:
    decompose_common = dict(
        source_table="vw_sales",
        time_column="order_date",
        segment_columns=("cat",),
        numerator=MetricField("pc", "SUM(pc_amount)"),
        denominator=MetricField("qty", "SUM(qty)"),
        direction="rise",
        rel_threshold=0.1,
        min_abs_delta=0.0,
    )
    playbook = Playbook(
        playbook_id="test_corroboration",
        display_name="测试交叉验证",
        trigger_keywords=("毛利",),
        trend=_playbook().trend,
        decompose=(
            DecomposeStep(
                step_id="metric_a",
                goal="指标A分段",
                evidence_id="cost_rise_segment",
                metric_label="指标A",
                **decompose_common,
            ),
            DecomposeStep(
                step_id="metric_b",
                goal="指标B分段",
                evidence_id="metric_b_segment",
                metric_label="指标B",
                **decompose_common,
            ),
        ),
        conclusion_template="{window}异常主要来自{segment}（{metric_label}上升约{delta_pct}%）",
        required_evidence=("margin_drop_trend", "cost_rise_segment"),
    )
    executor = FakeExecutor(
        [
            _trend_rows(),
            # 指标A：噪声段A尖刺60%最高，真实段B上升30%
            [{"cat": "A", "pc": 100.0, "qty": 10.0}, {"cat": "B", "pc": 200.0, "qty": 20.0}],
            [{"cat": "A", "pc": 160.0, "qty": 10.0}, {"cat": "B", "pc": 260.0, "qty": 20.0}],
            # 指标B：只有真实段B越界
            [{"cat": "A", "pc": 100.0, "qty": 10.0}, {"cat": "B", "pc": 200.0, "qty": 20.0}],
            [{"cat": "A", "pc": 101.0, "qty": 10.0}, {"cat": "B", "pc": 250.0, "qty": 20.0}],
        ]
    )
    tool = InvestigationQueryTool(executor=executor, semantic=_semantic())
    report = InvestigationRunner(query_tool=tool).run(_question(), playbook)

    assert len(report.claims) == 1
    assert "B" in report.claims[0].statement and "A（" not in report.claims[0].statement
    assert "跨指标交叉验证" in report.narrative
    rewritten = next(r for r in report.evidence if r.evidence_id == "cost_rise_segment")
    assert "经跨指标交叉验证确认" in rewritten.finding


def test_dominance_guard_blocks_weak_corroboration_override() -> None:
    playbook = _playbook()
    executor = FakeExecutor(
        [
            _trend_rows(),
            # 主指标：真实段A显著领先60%，候选段B弱越界20%
            [{"cat": "A", "pc": 100.0, "qty": 10.0}, {"cat": "B", "pc": 200.0, "qty": 20.0}],
            [{"cat": "A", "pc": 160.0, "qty": 10.0}, {"cat": "B", "pc": 240.0, "qty": 20.0}],
        ]
    )
    tool = InvestigationQueryTool(executor=executor, semantic=_semantic())
    report = InvestigationRunner(query_tool=tool).run(_question(), playbook)

    assert len(report.claims) == 1
    assert "A" in report.claims[0].statement
    assert "跨指标交叉验证" not in report.narrative


def test_select_playbook_routes_by_trigger_keyword() -> None:
    playbooks = default_playbooks()
    assert select_playbook("2026年1月退款为什么变多", playbooks) is not None
    selected = select_playbook("最近库存有没有积压风险", playbooks)
    assert selected is not None and selected.playbook_id == "inventory_backlog_attribution"
    assert select_playbook("今天天气怎么样", playbooks) is None
