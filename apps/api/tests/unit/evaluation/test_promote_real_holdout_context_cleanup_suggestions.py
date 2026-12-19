"""真实 holdout 上下文清理建议提升测试。

覆盖仅 pending 行更新和 cleanup suggestion 推广契约。"""

from __future__ import annotations

import csv
from pathlib import Path

from evaluation.holdout.promote_real_holdout_context_cleanup_suggestions import (
    RealHoldoutContextCleanupSuggestionPromoter,
)


def test_promote_cleanup_suggestions_updates_pending_rows_only(tmp_path: Path) -> None:
    queue_path = tmp_path / "queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["candidate_id", "cleanup_status", "resolved_question", "cleanup_notes"],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "candidate_id": "real_holdout_001",
                    "cleanup_status": "pending",
                    "resolved_question": "",
                    "cleanup_notes": "",
                },
                {
                    "candidate_id": "real_holdout_002",
                    "cleanup_status": "resolved",
                    "resolved_question": "existing",
                    "cleanup_notes": "keep",
                },
            ]
        )

    suggestions_path = tmp_path / "suggestions.csv"
    with suggestions_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "suggested_cleanup_status",
                "suggested_resolved_question",
                "suggestion_reason",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "candidate_id": "real_holdout_001",
                    "suggested_cleanup_status": "resolved",
                    "suggested_resolved_question": "最近30天朝阳店按客户等级看营收",
                    "suggestion_reason": "rewrite",
                },
                {
                    "candidate_id": "real_holdout_002",
                    "suggested_cleanup_status": "excluded",
                    "suggested_resolved_question": "",
                    "suggestion_reason": "exclude",
                },
            ]
        )

    payload = RealHoldoutContextCleanupSuggestionPromoter().promote(
        queue_path=queue_path,
        suggestions_path=suggestions_path,
    )

    assert payload["promoted_resolved_count"] == 1
    assert payload["promoted_excluded_count"] == 0
    for key in ("queue_path", "suggestions_path"):
        assert not Path(payload[key]).is_absolute()
        assert "\\" not in payload[key]
    rows = list(csv.DictReader(queue_path.open("r", encoding="utf-8", newline="")))
    assert rows[0]["cleanup_status"] == "resolved"
    assert rows[0]["resolved_question"] == "最近30天朝阳店按客户等级看营收"
    assert rows[1]["cleanup_status"] == "resolved"
    assert rows[1]["resolved_question"] == "existing"
