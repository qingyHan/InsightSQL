"""真实 holdout review pool 重建测试。

覆盖 current candidates 输出和 historical review archive 保留。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.rebuild_real_holdout_review_pool import RealHoldoutReviewPoolRebuilder


def test_rebuild_real_holdout_review_pool_outputs_current_candidates_and_history(tmp_path: Path) -> None:
    sync_preview_path = tmp_path / "sync_preview.json"
    output_path = tmp_path / "rebased_preview.json"
    sync_preview_path.write_text(
        json.dumps(
            {
                "source_candidates_path": "candidates.json",
                "source_reviewed_path": "reviewed.json",
                "sync_summary": {
                    "carried_review_count": 0,
                    "conflict_overlap_count": 2,
                    "new_candidate_count": 3,
                },
                "orphaned_review_candidates": [{"candidate_id": "archived_001"}],
                "candidates": [
                    {"candidate_id": "real_holdout_010", "review_status": "pending"},
                    {
                        "candidate_id": "real_holdout_011",
                        "review_status": "pending",
                        "standalone_context_resolution": {"status": "excluded"},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = RealHoldoutReviewPoolRebuilder().rebuild(
        sync_preview_path=sync_preview_path,
        output_path=output_path,
    )

    assert summary["current_candidate_count"] == 1
    assert summary["excluded_candidate_count"] == 1
    assert summary["orphaned_review_count"] == 1
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["historical_review_archive"][0]["candidate_id"] == "archived_001"
    assert payload["candidates"][0]["candidate_id"] == "real_holdout_010"
    assert payload["excluded_candidates"][0]["candidate_id"] == "real_holdout_011"
    assert "review_contract_path" in payload
    for key in ("source_sync_preview_path", "review_contract_path"):
        assert not Path(payload[key]).is_absolute()
        assert "\\" not in payload[key]
