"""结果质量领域服务测试。

覆盖可视化覆盖率、binding 漂移、option 契约和洞察证据引用质量诊断。"""

from app.domain.result.result_quality import ResultQualityService
from app.models.enums import EvidenceLevel
from app.models.schemas import (
    ChartSpec,
    ExecutionDataset,
    ExecutionResult,
    InsightItem,
    InsightReport,
)


def test_build_visualization_summary_reports_chart_coverage() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="门店营收",
            dataset_step_id="main",
            option={
                "xAxis": {"type": "category", "data": ["A"]},
                "yAxis": {"type": "value"},
                "series": [{"type": "bar", "data": [100]}],
            },
            option_candidates={"line": {"option": {}}},
            data_binding={"x": "store", "y": "revenue"},
            interaction={"drilldown": True},
            highlight_rules=[{"field": "revenue"}],
            layout={"template": "ranking_storyboard"},
            explanation={
                "selected_chart_type": "bar",
                "score": 0.9,
                "reasons": ["门店营收适合分类排序比较"],
                "transformations": ["sort_desc_by:revenue"],
            },
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=True,
    )

    assert summary["coverage_status"] == "covered"
    assert summary["chart_type_counts"] == {"bar": 1}
    assert summary["template_counts"] == {"ranking_storyboard": 1}
    assert summary["candidate_chart_count"] == 1
    assert summary["interactive_chart_count"] == 1
    assert summary["highlighted_chart_count"] == 1
    assert summary["explained_chart_count"] == 1
    assert summary["chart_explanation_coverage"] == 1.0
    assert summary["chart_explanation_reason_count"] == 1
    assert summary["chart_explanation_transformation_count"] == 1
    assert summary["chart_result_consistency_checked_count"] == 1
    assert summary["chart_result_consistency_coverage"] == 1.0
    assert summary["chart_result_mismatch_count"] == 0
    assert summary["preference_context_available"] is True
    assert summary["warning_codes"] == []


def test_build_visualization_summary_flags_missing_chart_explanation() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="门店营收",
            dataset_step_id="main",
            option={
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value"},
                "series": [{"type": "bar", "data": [100]}],
            },
            data_binding={"x": "store", "y": "revenue"},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["explained_chart_count"] == 0
    assert summary["chart_explanation_coverage"] == 0.0
    assert "chart_without_explanation" in summary["warning_codes"]


def test_build_visualization_summary_flags_uncovered_dataset() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_visualization_summary(
        result,
        [],
        preference_context_available=False,
    )

    assert summary["coverage_status"] == "needs_review"
    assert summary["uncovered_dataset_ids"] == ["main"]
    assert "no_chart_generated" in summary["warning_codes"]
    assert "dataset_without_chart" in summary["warning_codes"]


def test_build_visualization_summary_flags_unknown_chart_dataset_ref() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="幽灵数据集图表",
            dataset_step_id="missing",
            option={
                "xAxis": {"type": "category", "data": ["A"]},
                "yAxis": {"type": "value"},
                "series": [{"name": "revenue", "type": "bar", "data": [100]}],
            },
            data_binding={},
            explanation={"reasons": ["分类对比"]},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["coverage_status"] == "needs_review"
    assert summary["chart_dataset_ref_drift_count"] == 1
    assert summary["chart_dataset_ref_drift_samples"][0]["dataset_step_id"] == "missing"
    assert "chart_dataset_ref_drift" in summary["warning_codes"]


def test_build_visualization_summary_flags_binding_field_drift() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="门店营收",
            dataset_step_id="main",
            option={"series": [{"name": "revenue"}]},
            data_binding={"x": "store", "y": "old_revenue"},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["binding_field_drift_count"] == 1
    assert summary["binding_field_drift_samples"][0]["field"] == "old_revenue"
    assert "chart_binding_field_drift" in summary["warning_codes"]


def test_build_visualization_summary_accepts_option_explained_derived_binding() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="趋势",
                columns=["date", "revenue"],
                rows=[{"date": "2026-06-01", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="variance_bar",
            title="趋势 · 阶段变化",
            dataset_step_id="main",
            option={"series": [{"name": "变化值"}]},
            data_binding={"x": "date", "y": "变化值"},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["binding_field_drift_count"] == 0
    assert summary["chart_result_consistency_checked_count"] == 0
    assert summary["chart_result_mismatch_count"] == 0
    assert "chart_binding_field_drift" not in summary["warning_codes"]


def test_build_visualization_summary_flags_chart_result_mismatch() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[
                    {"store": "A", "revenue": 100},
                    {"store": "B", "revenue": 90},
                ],
                row_count=2,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="门店营收",
            dataset_step_id="main",
            option={
                "xAxis": {"type": "category", "data": ["A", "B"]},
                "yAxis": {"type": "value"},
                "series": [{"name": "revenue", "type": "bar", "data": [100, 999]}],
            },
            data_binding={"x": "store", "y": "revenue"},
            explanation={"reasons": ["分类对比"], "transformations": ["preserve_input_order"]},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["chart_result_consistency_checked_count"] == 1
    assert summary["chart_result_mismatch_count"] == 1
    assert summary["chart_result_mismatch_samples"][0]["reason"] == "series_data_mismatch"
    assert summary["chart_result_mismatch_samples"][0]["field"] == "revenue"
    assert "chart_result_mismatch" in summary["warning_codes"]


def test_build_visualization_summary_flags_option_contract_violation() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店营收",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="bar",
            title="门店营收",
            dataset_step_id="main",
            option={"series": [{"type": "bar", "data": []}], "xAxis": {"type": "category"}},
            data_binding={"x": "store", "y": "revenue"},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=False,
    )

    assert summary["option_contract_violation_count"] == 1
    assert summary["option_contract_violation_samples"][0]["reason"] == "missing_series_data"
    assert "chart_option_contract_violation" in summary["warning_codes"]


def test_build_visualization_summary_accepts_combo_chart_with_axis_list() -> None:
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="门店经营指标对比",
                columns=["门店", "营收", "毛利", "毛利率"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0, "毛利": 8400.0, "毛利率": 0.2633},
                    {"门店": "朝阳店", "营收": 29300.0, "毛利": 7300.0, "毛利率": 0.2491},
                ],
                row_count=2,
            )
        ],
    )
    charts = [
        ChartSpec(
            chart_type="combo_bar_line",
            title="门店经营指标对比",
            dataset_step_id="main",
            option={
                "xAxis": {"type": "category", "data": ["海淀店", "朝阳店"]},
                "yAxis": [
                    {"type": "value", "name": "主指标"},
                    {"type": "value", "name": "关联指标"},
                ],
                "series": [
                    {"name": "营收", "type": "bar", "data": [31900.0, 29300.0]},
                    {"name": "毛利", "type": "bar", "data": [8400.0, 7300.0]},
                    {"name": "毛利率", "type": "line", "data": [0.2633, 0.2491]},
                ],
            },
            data_binding={"x": "门店", "bars": ["营收", "毛利"], "lines": ["毛利率"]},
            explanation={"reasons": ["双轴组合展示规模与率类指标"]},
        )
    ]

    summary = ResultQualityService().build_visualization_summary(
        result,
        charts,
        preference_context_available=True,
    )

    assert summary["option_contract_violation_count"] == 0
    assert "chart_option_contract_violation" not in summary["warning_codes"]


def test_build_insight_summary_reports_supported_statements() -> None:
    report = InsightReport(
        summary="ok",
        current_state=[
            InsightItem(
                level=EvidenceLevel.A,
                statement="主查询返回 1 行",
                evidence_refs=["dataset:main"],
                confidence=0.9,
            )
        ],
        suggestions=[
            InsightItem(
                level=EvidenceLevel.B,
                statement="建议关注 A 门店",
                evidence_refs=["dataset:main"],
                confidence=0.8,
                actionability=True,
            )
        ],
    )

    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(
        report,
        {"used_fallback": False},
        result,
    )

    assert summary["coverage_status"] == "supported"
    assert summary["statement_count"] == 2
    assert summary["section_counts"]["current_state"] == 1
    assert summary["suggestion_count"] == 1
    assert summary["actionable_count"] == 1
    assert summary["actionable_suggestion_count"] == 1
    assert summary["non_actionable_suggestion_count"] == 0
    assert summary["suggestion_actionability_coverage"] == 1.0
    assert summary["evidence_ref_count"] == 2
    assert summary["unsupported_statement_count"] == 0
    assert summary["evidence_ref_drift_count"] == 0
    assert summary["evidence_field_ref_drift_count"] == 0
    assert summary["average_confidence"] == 0.85
    assert summary["warning_codes"] == []


def test_build_insight_summary_flags_fallback_and_unsupported_statements() -> None:
    report = InsightReport(
        summary="fallback",
        current_state=[
            InsightItem(
                level=EvidenceLevel.C,
                statement="结果较少",
                evidence_refs=[],
                confidence=0.0,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(report, {"used_fallback": True})

    assert summary["coverage_status"] == "needs_review"
    assert summary["unsupported_statement_count"] == 1
    assert "unsupported_insight_statement" in summary["warning_codes"]
    assert "insight_fallback_used" in summary["warning_codes"]


def test_build_insight_summary_flags_non_actionable_suggestions() -> None:
    report = InsightReport(
        summary="suggestion without action",
        current_state=[
            InsightItem(
                level=EvidenceLevel.A,
                statement="主查询返回 1 行",
                evidence_refs=["dataset:main"],
                confidence=0.9,
            )
        ],
        suggestions=[
            InsightItem(
                level=EvidenceLevel.B,
                statement="可以继续观察趋势。",
                evidence_refs=["dataset:main"],
                confidence=0.8,
                actionability=False,
            )
        ],
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(
        report,
        {"used_fallback": False},
        result,
    )

    assert summary["coverage_status"] == "needs_review"
    assert summary["actionable_suggestion_count"] == 0
    assert summary["non_actionable_suggestion_count"] == 1
    assert summary["suggestion_actionability_coverage"] == 0.0
    assert "insight_suggestion_without_action" in summary["warning_codes"]


def test_build_insight_summary_flags_unknown_dataset_evidence_ref() -> None:
    report = InsightReport(
        summary="bad ref",
        current_state=[
            InsightItem(
                level=EvidenceLevel.B,
                statement="引用了不存在的数据集",
                evidence_refs=["dataset:missing"],
                confidence=0.8,
            )
        ],
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(
        report,
        {"used_fallback": False},
        result,
    )

    assert summary["coverage_status"] == "needs_review"
    assert summary["evidence_ref_drift_count"] == 1
    assert summary["evidence_ref_drift_samples"][0]["reference"] == "dataset:missing"
    assert "insight_evidence_ref_drift" in summary["warning_codes"]


def test_build_insight_summary_accepts_dataset_row_evidence_ref() -> None:
    report = InsightReport(
        summary="row ref",
        current_state=[
            InsightItem(
                level=EvidenceLevel.A,
                statement="第一行可追溯",
                evidence_refs=["dataset:main:row:0"],
                confidence=0.9,
            )
        ],
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(
        report,
        {"used_fallback": False},
        result,
    )

    assert summary["coverage_status"] == "supported"
    assert summary["evidence_ref_drift_count"] == 0
    assert summary["evidence_field_ref_drift_count"] == 0


def test_build_insight_summary_flags_unknown_dataset_field_evidence_ref() -> None:
    report = InsightReport(
        summary="field ref",
        current_state=[
            InsightItem(
                level=EvidenceLevel.B,
                statement="引用了不存在的字段",
                evidence_refs=["dataset:main.old_revenue"],
                confidence=0.8,
            )
        ],
    )
    result = ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["store", "revenue"],
                rows=[{"store": "A", "revenue": 100}],
                row_count=1,
            )
        ],
    )

    summary = ResultQualityService().build_insight_summary(
        report,
        {"used_fallback": False},
        result,
    )

    assert summary["coverage_status"] == "needs_review"
    assert summary["evidence_ref_drift_count"] == 0
    assert summary["evidence_field_ref_drift_count"] == 1
    assert summary["evidence_field_ref_drift_samples"][0]["field"] == "old_revenue"
    assert "insight_evidence_field_ref_drift" in summary["warning_codes"]
