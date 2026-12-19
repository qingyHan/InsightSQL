"""运行反馈导出测试。

职责边界：覆盖运行反馈导出前的历史结果质量标签归一化。
不覆盖：真实数据库查询、训练包构建和前端展示。
"""

from __future__ import annotations

from evaluation.feedback.export_runtime_feedback import (
    _normalize_result_quality_warning_labels,
)


def test_runtime_feedback_export_normalizes_legacy_insight_fallback_label() -> None:
    payload = {
        "ui_context": {
            "result_quality_warning_labels": ["洞察 fallback"],
        },
        "trace": {
            "result_quality_summary": {
                "warning_codes": ["insight_fallback_used"],
                "warning_labels": ["洞察 fallback"],
            }
        },
    }

    normalized = _normalize_result_quality_warning_labels(payload)

    assert normalized["ui_context"]["result_quality_warning_labels"] == ["洞察回退"]
    assert normalized["trace"]["result_quality_summary"]["warning_labels"] == [
        "洞察回退"
    ]
    assert payload["ui_context"]["result_quality_warning_labels"] == ["洞察 fallback"]
