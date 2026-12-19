"""真实 holdout 上下文清理队列导出测试。

覆盖仅 context-bound 候选进入 cleanup queue 的筛选契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.holdout.export_real_holdout_context_cleanup_queue import (
    RealHoldoutContextCleanupQueueExporter,
)


def test_real_holdout_context_cleanup_queue_exports_only_context_bound_candidates(tmp_path: Path) -> None:
    candidates_path = tmp_path / "real_holdout_candidates.json"
    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "source_session_id": "s1",
                        "question": "最近30天各品类营收情况怎么样？",
                        "question_normalized": "最近30天各品类营收情况怎么样",
                        "metadata": {
                            "provider": "local",
                            "model": "demo-local",
                            "duplicate_group_id": "最近30天各品类营收情况怎么样",
                            "duplicate_group_size": 2,
                            "duplicate_rank": 1,
                            "review_priority": "medium",
                            "literal_focus_values": ["朝阳店"],
                            "implicit_literal_focus_values": ["朝阳店"],
                            "requires_standalone_context_resolution": True,
                        },
                    },
                    {
                        "candidate_id": "real_holdout_002",
                        "source_session_id": "s2",
                        "question": "最近30天朝阳店营收怎么样？",
                        "question_normalized": "最近30天朝阳店营收怎么样",
                        "metadata": {
                            "provider": "local",
                            "model": "demo-local",
                            "review_priority": "high",
                            "literal_focus_values": ["朝阳店"],
                            "implicit_literal_focus_values": [],
                            "requires_standalone_context_resolution": False,
                        },
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "labels"

    summary = RealHoldoutContextCleanupQueueExporter().export(
        candidates_path=candidates_path,
        output_dir=output_dir,
    )

    csv_path = output_dir / "real_holdout_context_cleanup_queue.csv"
    manifest_path = output_dir / "real_holdout_context_cleanup_queue_manifest.json"
    assert summary["candidate_count"] == 1
    assert summary["unique_question_count"] == 1
    assert csv_path.exists()
    assert manifest_path.exists()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["candidate_id"] == "real_holdout_001"
    assert rows[0]["cleanup_action"] == "rewrite_question_or_exclude"
    assert rows[0]["implicit_literal_focus_values_json"] == json.dumps(["朝阳店"], ensure_ascii=False)
