"""上下文清理队列 exporter 测试。

覆盖既有 cleanup decision 保留和队列导出字段契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.holdout.export_real_holdout_context_cleanup_queue import (
    RealHoldoutContextCleanupQueueExporter,
)


def test_cleanup_queue_exporter_preserves_existing_cleanup_decisions(tmp_path: Path) -> None:
    candidates_path = tmp_path / "real_holdout_candidates.json"
    output_dir = tmp_path / "labels"
    output_dir.mkdir(parents=True, exist_ok=True)
    existing_queue = output_dir / "real_holdout_context_cleanup_queue.csv"
    with existing_queue.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "cleanup_action",
                "cleanup_status",
                "resolved_question",
                "cleanup_notes",
                "suggested_cleanup_status",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "candidate_id": "real_holdout_001",
                "cleanup_action": "rewrite_question_or_exclude",
                "cleanup_status": "resolved",
                "resolved_question": "最近30天朝阳店按客户等级看营收",
                "cleanup_notes": "confirmed",
                "suggested_cleanup_status": "resolved",
            }
        )
    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "source_session_id": "session-1",
                        "question": "最近30天按客户等级看营收",
                        "question_normalized": "最近30天按客户等级看营收",
                        "metadata": {
                            "provider": "local",
                            "model": "demo",
                            "duplicate_group_id": "group-1",
                            "duplicate_group_size": 1,
                            "duplicate_rank": 1,
                            "review_priority": "medium",
                            "literal_focus_values": ["朝阳店"],
                            "implicit_literal_focus_values": ["朝阳店"],
                            "requires_standalone_context_resolution": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    manifest = RealHoldoutContextCleanupQueueExporter().export(
        candidates_path=candidates_path,
        output_dir=output_dir,
    )

    assert manifest["candidate_count"] == 1
    for key in ("output_csv_path", "source_candidates_path"):
        assert not Path(manifest[key]).is_absolute()
        assert "\\" not in manifest[key]
    rows = list(csv.DictReader(existing_queue.open("r", encoding="utf-8-sig", newline="")))
    assert rows[0]["cleanup_status"] == "resolved"
    assert rows[0]["resolved_question"] == "最近30天朝阳店按客户等级看营收"
    assert rows[0]["cleanup_notes"] == "confirmed"
    assert rows[0]["suggested_cleanup_status"] == "resolved"
