"""Holdout review dashboard 测试。

覆盖 sync、cleanup、rebased metrics 和 dashboard summary 生成契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.holdout_review_dashboard import HoldoutReviewDashboardBuilder


def test_holdout_review_dashboard_includes_sync_cleanup_and_rebased_metrics(tmp_path: Path) -> None:
    real_validation = tmp_path / "real_validation.json"
    demo_validation = tmp_path / "demo_validation.json"
    real_workbook = tmp_path / "real_workbook.json"
    real_current_workbook = tmp_path / "real_current_workbook.json"
    demo_workbook = tmp_path / "demo_workbook.json"
    real_rebased_validation = tmp_path / "real_rebased_validation.json"
    real_cleanup_queue = tmp_path / "real_cleanup_queue.json"
    real_cleanup_suggestions = tmp_path / "real_cleanup_suggestions.json"
    real_sync_report = tmp_path / "real_sync_report.json"
    real_rebased_preview = tmp_path / "real_rebased_preview.json"
    output_path = tmp_path / "holdout_review_dashboard.json"

    real_validation.write_text(
        json.dumps({"summary": {"candidate_count": 5, "pending_count": 0, "invalid_approved_count": 0}, "evaluation_ready": True}, ensure_ascii=False),
        encoding="utf-8",
    )
    demo_validation.write_text(
        json.dumps({"summary": {"candidate_count": 9, "pending_count": 0, "invalid_approved_count": 0}, "evaluation_ready": True}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_workbook.write_text(json.dumps({"output_csv_path": "real.csv"}, ensure_ascii=False), encoding="utf-8")
    real_current_workbook.write_text(
        json.dumps({"output_csv_path": "real_current.csv"}, ensure_ascii=False),
        encoding="utf-8",
    )
    demo_workbook.write_text(json.dumps({"output_csv_path": "demo.csv"}, ensure_ascii=False), encoding="utf-8")
    real_rebased_validation.write_text(
        json.dumps({"summary": {"candidate_count": 9, "pending_count": 9, "invalid_approved_count": 0}, "evaluation_ready": False}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_cleanup_queue.write_text(
        json.dumps(
            {
                "candidate_count": 9,
                "unique_question_count": 9,
                "pending_count": 9,
                "resolved_count": 0,
                "excluded_count": 0,
                "output_csv_path": "cleanup.csv",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    real_cleanup_suggestions.write_text(
        json.dumps(
            {
                "suggested_resolved_count": 4,
                "suggested_excluded_count": 5,
                "manual_review_count": 0,
                "output_csv_path": "cleanup_suggestions.csv",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    real_sync_report.write_text(
        json.dumps({"summary": {"conflict_overlap_count": 4, "orphaned_review_count": 5, "new_candidate_count": 5}}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_rebased_preview.write_text(
        json.dumps(
            {"rebase_summary": {"current_candidate_count": 9, "excluded_candidate_count": 5, "orphaned_review_count": 5}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = HoldoutReviewDashboardBuilder().build(
        real_validation_path=real_validation,
        demo_validation_path=demo_validation,
        real_workbook_manifest_path=real_workbook,
        demo_workbook_manifest_path=demo_workbook,
        real_current_workbook_manifest_path=real_current_workbook,
        real_rebased_validation_path=real_rebased_validation,
        real_cleanup_queue_manifest_path=real_cleanup_queue,
        real_cleanup_suggestion_manifest_path=real_cleanup_suggestions,
        real_sync_report_path=real_sync_report,
        real_rebased_preview_path=real_rebased_preview,
        output_path=output_path,
    )

    assert payload["summary"]["real_current_review_pool_candidate_count"] == 9
    assert payload["summary"]["real_cleanup_queue_count"] == 9
    assert payload["summary"]["real_cleanup_queue_pending_count"] == 9
    assert payload["summary"]["real_cleanup_suggested_resolved_count"] == 4
    assert payload["summary"]["real_cleanup_suggested_excluded_count"] == 5
    assert payload["summary"]["real_sync_conflict_overlap_count"] == 4
    assert payload["summary"]["real_sync_orphaned_review_count"] == 5
    assert payload["summary"]["real_rebased_excluded_candidate_count"] == 5
    assert payload["summary"]["real_rebased_orphaned_review_count"] == 5
    assert payload["summary"]["real_unarchived_orphaned_review_count"] == 0
    assert payload["summary"]["real_orphaned_review_archive_clear"] is True
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 留出集审核看板" in markdown
    assert "## 摘要" in markdown
    assert "## 工作簿导出" in markdown
    assert "- 真实历史审核候选: `5`" in markdown
    assert "- 真实当前审核池候选: `9`" in markdown
    assert "- 真实清理队列: `总计 9` / `待确认 9` / `已解决 0` / `已排除 0` / 唯一问题 `9`" in markdown
    assert "- 真实清理建议: `改写 4` / `排除 5` / `人工复核 0`" in markdown
    assert "- 真实同步冲突: `4` / 孤立历史审核 `5`" in markdown
    assert "- 真实历史评测就绪: `是`" in markdown
    assert "- 真实当前审核池评测就绪: `否`" in markdown
    assert "- Demo 候选: `9`" in markdown
    assert "# Holdout Review Dashboard" not in markdown
    assert "## Summary" not in markdown
    assert "## Workbook Exports" not in markdown
    assert "Real historical reviewed candidates" not in markdown
    assert "Real cleanup queue" not in markdown
    assert "orphaned historical reviews" not in markdown
    assert "Demo candidates" not in markdown


def test_holdout_review_dashboard_does_not_mark_empty_current_pool_ready(
    tmp_path: Path,
) -> None:
    real_validation = tmp_path / "real_validation.json"
    demo_validation = tmp_path / "demo_validation.json"
    real_workbook = tmp_path / "real_workbook.json"
    demo_workbook = tmp_path / "demo_workbook.json"
    real_rebased_validation = tmp_path / "real_rebased_validation.json"

    real_validation.write_text(
        json.dumps(
            {
                "summary": {
                    "candidate_count": 0,
                    "pending_count": 0,
                    "invalid_approved_count": 0,
                },
                "evaluation_ready": False,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    demo_validation.write_text(
        json.dumps({"summary": {}, "evaluation_ready": False}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_workbook.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    demo_workbook.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    real_rebased_validation.write_text(
        json.dumps(
            {
                "summary": {
                    "candidate_count": 0,
                    "pending_count": 0,
                    "invalid_approved_count": 0,
                },
                "evaluation_ready": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = HoldoutReviewDashboardBuilder().build(
        real_validation_path=real_validation,
        demo_validation_path=demo_validation,
        real_workbook_manifest_path=real_workbook,
        demo_workbook_manifest_path=demo_workbook,
        real_rebased_validation_path=real_rebased_validation,
    )

    assert payload["summary"]["real_current_review_pool_candidate_count"] == 0
    assert payload["summary"]["real_current_review_pool_evaluation_ready"] is False
