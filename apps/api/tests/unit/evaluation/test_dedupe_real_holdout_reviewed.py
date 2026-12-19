"""真实 holdout 已审核样本去重测试。

覆盖 duplicate approved 归档、优质 archive 重新提升和审核池一致性。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.dedupe_real_holdout_reviewed import RealHoldoutReviewedDeduper


def test_dedupe_real_holdout_reviewed_archives_duplicate_approved_candidates(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "real_holdout_candidates.reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_002",
                        "review_status": "approved",
                        "question": "最近30天服装品类营收趋势怎么样？",
                        "target_ir": {"metrics": ["营收"], "dimensions": ["一级品类"]},
                        "metadata": {"created_at": "2026-03-15T08:10:31"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "history",
                            "reviewed_at": "2026-03-19T10:47:15.063457+00:00",
                            "notes": "historical",
                        },
                    },
                    {
                        "candidate_id": "real_holdout_066",
                        "review_status": "approved",
                        "question": "最近30天服装品类营收趋势怎么样？",
                        "target_ir": {"metrics": ["营收"], "dimensions": ["门店"]},
                        "metadata": {"created_at": "2026-04-09T00:54:36"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "latest",
                            "reviewed_at": "2026-04-10T17:41:40.738125+00:00",
                            "notes": "latest",
                        },
                    },
                    {
                        "candidate_id": "real_holdout_090",
                        "review_status": "approved",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"created_at": "2026-04-10T00:00:00"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "only",
                            "reviewed_at": "2026-04-10T00:00:00+00:00",
                            "notes": "keep",
                        },
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = RealHoldoutReviewedDeduper().dedupe(reviewed_path=reviewed_path)

    payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    candidates = {item["candidate_id"]: item for item in payload["candidates"]}

    assert summary["duplicate_group_count"] == 1
    assert summary["archived_candidate_count"] == 1
    assert summary["approved_candidate_count_after"] == 2
    for key in ("reviewed_path", "output_path"):
        assert not Path(summary[key]).is_absolute()
        assert "\\" not in summary[key]
    assert candidates["real_holdout_002"]["review_template"]["approved"] is True
    assert candidates["real_holdout_066"]["review_template"]["approved"] is False
    assert candidates["real_holdout_066"]["review_status"] == "rejected"
    assert candidates["real_holdout_066"]["duplicate_resolution"]["canonical_candidate_id"] == "real_holdout_002"
    assert payload["duplicate_archive"][0]["candidate_id"] == "real_holdout_066"


def test_dedupe_real_holdout_reviewed_can_repromote_better_archived_duplicate(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "real_holdout_candidates.reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_002",
                        "review_status": "rejected",
                        "question": "最近30天服装品类营收趋势怎么样？",
                        "target_ir": {"metrics": ["营收"], "dimensions": ["一级品类"]},
                        "metadata": {"created_at": "2026-03-15T08:10:31"},
                        "review_template": {
                            "approved": False,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "history",
                            "reviewed_at": "2026-03-19T10:47:15.063457+00:00",
                            "notes": "[duplicate-archived -> real_holdout_066] historical",
                        },
                        "duplicate_resolution": {
                            "status": "archived_duplicate",
                            "canonical_candidate_id": "real_holdout_066",
                        },
                    },
                    {
                        "candidate_id": "real_holdout_066",
                        "review_status": "approved",
                        "question": "最近30天服装品类营收趋势怎么样？",
                        "target_ir": {"metrics": ["营收"], "dimensions": ["门店"]},
                        "metadata": {"created_at": "2026-04-09T00:54:36"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "latest",
                            "reviewed_at": "2026-04-10T17:41:40.738125+00:00",
                            "notes": "latest",
                        },
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = RealHoldoutReviewedDeduper().dedupe(reviewed_path=reviewed_path)

    payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    candidates = {item["candidate_id"]: item for item in payload["candidates"]}

    assert summary["approved_candidate_count_after"] == 1
    assert candidates["real_holdout_002"]["review_template"]["approved"] is True
    assert candidates["real_holdout_002"]["review_status"] == "approved"
    assert "duplicate_resolution" not in candidates["real_holdout_002"]
    assert candidates["real_holdout_002"]["review_template"]["notes"] == "historical"
    assert candidates["real_holdout_066"]["review_status"] == "rejected"
    assert candidates["real_holdout_066"]["duplicate_resolution"]["canonical_candidate_id"] == "real_holdout_002"
