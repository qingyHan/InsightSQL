"""真实 holdout 当前审核提升测试。

覆盖 reviewed candidates upsert 和 semantic collision 时的 candidate id 重命名。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.promote_real_holdout_current_reviews import RealHoldoutCurrentReviewPromoter


def test_promote_real_holdout_current_reviews_upserts_reviewed_candidates(tmp_path: Path) -> None:
    historical_path = tmp_path / "real_holdout_candidates.reviewed.json"
    current_path = tmp_path / "real_holdout_candidates.reviewed.current.json"

    historical_payload = {
        "source_candidates_path": "..\\configs\\evaluation\\real_holdout_candidates.json",
        "review_guidance": "historical",
        "candidates": [
            {
                "candidate_id": "real_holdout_001",
                "review_status": "approved",
                "review_template": {"approved": True, "reviewer": "history", "reviewed_at": "2026-04-01T00:00:00Z"},
                "question": "历史问题",
            }
        ],
    }
    current_payload = {
        "candidates": [
            {
                "candidate_id": "real_holdout_010",
                "review_status": "approved",
                "review_template": {
                    "approved": True,
                    "reviewer": "current",
                    "reviewed_at": "2026-04-11T00:00:00Z",
                },
                "question": "新批准问题",
            },
            {
                "candidate_id": "real_holdout_011",
                "review_status": "pending",
                "review_template": {
                    "approved": False,
                    "reviewer": "",
                    "reviewed_at": "",
                },
                "question": "待审核问题",
            },
        ]
    }
    historical_path.write_text(json.dumps(historical_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    current_path.write_text(json.dumps(current_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = RealHoldoutCurrentReviewPromoter().promote(
        historical_reviewed_path=historical_path,
        current_reviewed_path=current_path,
    )

    merged_payload = json.loads(historical_path.read_text(encoding="utf-8"))
    assert summary["promoted_count"] == 1
    assert summary["approved_promoted_count"] == 1
    assert summary["skipped_pending_count"] == 1
    assert summary["historical_candidate_count_after"] == 2
    for key in ("historical_reviewed_path", "current_reviewed_path", "output_path"):
        assert not Path(summary[key]).is_absolute()
        assert "\\" not in summary[key]
    assert merged_payload["source_candidates_path"] == "configs/evaluation/real_holdout_candidates.json"
    assert not Path(merged_payload["source_current_reviewed_path"]).is_absolute()
    assert "\\" not in merged_payload["source_current_reviewed_path"]
    assert {item["candidate_id"] for item in merged_payload["candidates"]} == {
        "real_holdout_001",
        "real_holdout_010",
    }


def test_promote_real_holdout_current_reviews_renames_candidate_id_on_semantic_collision(tmp_path: Path) -> None:
    historical_path = tmp_path / "real_holdout_candidates.reviewed.json"
    current_path = tmp_path / "real_holdout_candidates.reviewed.current.json"

    historical_payload = {
        "candidates": [
            {
                "candidate_id": "real_holdout_072",
                "review_status": "approved",
                "question": "最近30天各品类营收情况怎么样？",
                "target_ir": {
                    "intent_type": "overview",
                    "metrics": ["营收"],
                    "dimensions": ["门店"],
                    "filters": [{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
                },
                "review_template": {"approved": True, "reviewer": "history", "reviewed_at": "2026-04-01T00:00:00Z"},
            }
        ]
    }
    current_payload = {
        "candidates": [
            {
                "candidate_id": "real_holdout_072",
                "review_status": "approved",
                "question": "最近30天服装品类营收趋势怎么样？",
                "target_ir": {
                    "intent_type": "trend",
                    "metrics": ["营收"],
                    "dimensions": ["一级品类"],
                    "filters": [],
                },
                "review_template": {
                    "approved": True,
                    "reviewer": "current",
                    "reviewed_at": "2026-04-11T00:00:00Z",
                },
            }
        ]
    }
    historical_path.write_text(json.dumps(historical_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    current_path.write_text(json.dumps(current_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = RealHoldoutCurrentReviewPromoter().promote(
        historical_reviewed_path=historical_path,
        current_reviewed_path=current_path,
    )

    merged_payload = json.loads(historical_path.read_text(encoding="utf-8"))
    candidate_ids = {item["candidate_id"] for item in merged_payload["candidates"]}
    assert summary["collision_renamed_count"] == 1
    assert summary["historical_candidate_count_after"] == 2
    assert "real_holdout_072" in candidate_ids
    assert "real_holdout_072__p1" in candidate_ids
    promoted = next(item for item in merged_payload["candidates"] if item["candidate_id"] == "real_holdout_072__p1")
    assert promoted["promotion_metadata"]["source_current_candidate_id"] == "real_holdout_072"
