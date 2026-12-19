"""真实 holdout review 同步测试。

覆盖语义一致时继承 review、filter 变更冲突标记和同步输出契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.sync_real_holdout_review import RealHoldoutReviewSynchronizer


def test_sync_real_holdout_review_carries_aligned_review(tmp_path: Path) -> None:
    candidates_path = tmp_path / "candidates.json"
    reviewed_path = tmp_path / "reviewed.json"
    report_output = tmp_path / "sync_report.json"
    output_reviewed = tmp_path / "synced_reviewed.json"

    candidate = {
        "candidate_id": "real_holdout_010",
        "question": "最近30天哪个门店营收最高？",
        "question_normalized": "最近30天哪个门店营收最高",
        "target_ir": {
            "intent_type": "ranking",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "filters": [],
            "requires_clarification": False,
        },
        "metadata": {"requires_standalone_context_resolution": False},
        "review_template": {"approved": False},
    }
    reviewed = {
        "candidate_id": "real_holdout_001",
        "question": "最近30天哪个门店营收最高？",
        "target_ir": {
            "intent_type": "ranking",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "filters": [],
            "requires_clarification": False,
        },
        "review_status": "approved",
        "review_template": {
            "approved": True,
            "privacy_checked": True,
            "sql_checked": True,
            "semantic_checked": True,
            "evidence_checked": True,
            "reviewed_at": "2026-04-09T00:00:00Z",
        },
        "metadata": {"requires_standalone_context_resolution": False},
    }
    candidates_path.write_text(
        json.dumps({"candidates": [candidate]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [reviewed],
                "review_guidance": {},
                "review_contract_path": "contract.json",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = RealHoldoutReviewSynchronizer().analyze(
        candidates_path=candidates_path,
        reviewed_path=reviewed_path,
        report_output_path=report_output,
        output_reviewed_path=output_reviewed,
    )

    assert payload["summary"]["carried_review_count"] == 1
    for key in ("candidates_path", "reviewed_path"):
        assert not Path(payload["report_sources"][key]).is_absolute()
        assert "\\" not in payload["report_sources"][key]
    synced = json.loads(output_reviewed.read_text(encoding="utf-8"))
    for key in ("source_candidates_path", "source_reviewed_path"):
        assert not Path(synced[key]).is_absolute()
        assert "\\" not in synced[key]
    assert synced["candidates"][0]["review_sync"]["status"] == "carried_review"
    assert synced["candidates"][0]["review_template"]["approved"] is True


def test_sync_real_holdout_review_flags_conflict_when_filters_change(tmp_path: Path) -> None:
    candidates_path = tmp_path / "candidates.json"
    reviewed_path = tmp_path / "reviewed.json"

    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_067",
                        "question": "最近30天哪个门店营收最高？",
                        "question_normalized": "最近30天哪个门店营收最高",
                        "target_ir": {
                            "intent_type": "ranking",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "filters": [
                                {
                                    "dimension_name": "门店",
                                    "operator": "=",
                                    "value": "朝阳店",
                                }
                            ],
                            "requires_clarification": False,
                        },
                        "metadata": {"requires_standalone_context_resolution": True},
                        "review_template": {"approved": False},
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "target_ir": {
                            "intent_type": "ranking",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "filters": [],
                            "requires_clarification": False,
                        },
                        "review_status": "approved",
                        "review_template": {
                            "approved": True,
                            "reviewed_at": "2026-04-09T00:00:00Z",
                        },
                        "metadata": {"requires_standalone_context_resolution": False},
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = RealHoldoutReviewSynchronizer().analyze(
        candidates_path=candidates_path,
        reviewed_path=reviewed_path,
    )

    assert payload["summary"]["carried_review_count"] == 0
    assert payload["summary"]["conflict_overlap_count"] == 1
    assert any("filters 已变化" in reason for reason in payload["conflicts"][0]["reasons"])


def test_sync_real_holdout_review_markdown_uses_human_review_labels() -> None:
    payload = {
        "summary": {
            "current_candidate_count": 0,
            "existing_reviewed_count": 2,
            "question_overlap_count": 0,
            "carried_review_count": 0,
            "conflict_overlap_count": 0,
            "new_candidate_count": 0,
            "orphaned_review_count": 2,
        },
        "conflicts": [],
        "orphaned_review_candidates": [
            {
                "candidate_id": "real_holdout_001",
                "question": "最近30天哪个门店营收最高？",
                "review_status": "approved",
                "approved": True,
            },
            {
                "candidate_id": "real_holdout_005",
                "question": "最近30天各门店营收情况怎么样？",
                "review_status": "rejected",
                "approved": False,
            },
        ],
    }

    markdown = RealHoldoutReviewSynchronizer().render_markdown(payload)

    assert "# 真实留出集审核同步报告" in markdown
    assert "## 摘要" in markdown
    assert "## 冲突项" in markdown
    assert "## 孤立历史审核记录" in markdown
    assert "- 当前候选: `0`" in markdown
    assert "- 历史审核记录: `2`" in markdown
    assert "- 可安全继承审核: `0`" in markdown
    assert "- 孤立历史审核记录: `2`" in markdown
    assert "审核状态 `已批准` / 是否批准 `是`" in markdown
    assert "审核状态 `已拒绝` / 是否批准 `否`" in markdown
    assert "# Real Holdout Review Sync Report" not in markdown
    assert "## Summary" not in markdown
    assert "## Conflicts" not in markdown
    assert "## Orphaned Reviewed Records" not in markdown
    assert "Current candidates" not in markdown
    assert "Existing reviewed records" not in markdown
    assert "Safe carried reviews" not in markdown
    assert "Orphaned reviewed records" not in markdown
    assert "status `approved`" not in markdown
    assert "status `rejected`" not in markdown
    assert "approved `True`" not in markdown
    assert "approved `False`" not in markdown
