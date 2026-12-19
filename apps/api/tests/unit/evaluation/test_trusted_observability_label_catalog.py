"""可信观测标签目录测试。

覆盖 reporting 与 runtime feedback dashboard 共享治理标签目录的同步契约。
"""

from __future__ import annotations

import importlib

from evaluation.feedback import runtime_feedback_dashboard
from evaluation.reporting import display_labels

from app.application import governance_labels


def test_trusted_observability_reporting_labels_are_sourced_from_governance_catalog(
    monkeypatch,
) -> None:
    monkeypatch.setitem(
        governance_labels.TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
        "trace_events",
        "治理 Trace 事件",
    )
    monkeypatch.setitem(
        governance_labels.TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
        "fill_trace_events",
        "治理补齐 Trace 事件",
    )
    monkeypatch.setitem(
        governance_labels.TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS,
        "semantic_matched_metric_count",
        "治理命中指标",
    )

    reloaded_display_labels = importlib.reload(display_labels)
    reloaded_dashboard = importlib.reload(runtime_feedback_dashboard)
    try:
        assert (
            reloaded_display_labels.TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS[
                "trace_events"
            ]
            == "治理 Trace 事件"
        )
        assert (
            reloaded_display_labels.TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS[
                "fill_trace_events"
            ]
            == "治理补齐 Trace 事件"
        )
        assert (
            reloaded_display_labels.TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS[
                "semantic_matched_metric_count"
            ]
            == "治理命中指标"
        )
        assert (
            reloaded_dashboard.TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS[
                "trace_events"
            ]
            == "治理 Trace 事件"
        )
        assert (
            reloaded_dashboard.TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS[
                "fill_trace_events"
            ]
            == "治理补齐 Trace 事件"
        )
        assert (
            reloaded_dashboard.TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS[
                "semantic_matched_metric_count"
            ]
            == "治理命中指标"
        )
    finally:
        monkeypatch.undo()
        importlib.reload(display_labels)
        importlib.reload(runtime_feedback_dashboard)
