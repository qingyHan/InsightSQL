"""真实 holdout 问题解析回填测试。

覆盖 source question 复用、已解析候选跳过和 unresolved 候选保护。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.backfill_real_holdout_question_resolution import (
    RealHoldoutQuestionResolutionBackfiller,
)


def test_backfill_real_holdout_question_resolution_uses_existing_source_question(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "review_template": {
                            "approved": True,
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = RealHoldoutQuestionResolutionBackfiller().backfill(reviewed_path=reviewed_path)
    payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    resolution = payload["candidates"][0]["question_resolution"]

    assert summary["updated_count"] == 1
    assert summary["unresolved_count"] == 0
    for key in ("reviewed_path", "output_path"):
        assert not Path(summary[key]).is_absolute()
        assert "\\" not in summary[key]
    assert resolution["resolution_status"] == "resolved"
    assert resolution["resolved_question"] == "最近30天哪个门店营收最高？"
    assert resolution["clarification_answers"] == {}
    assert resolution["notes"] == "已复用 reviewed candidate 中存量源问题，作为内部真实留出集评测输入。"
    assert "Resolved from existing source question" not in resolution["notes"]


def test_backfill_real_holdout_question_resolution_skips_existing_or_unresolved_candidates(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "resolved",
                        "question": "最近30天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "question_resolution": {
                            "resolution_status": "resolved",
                            "resolved_question": "最近30天哪个门店营收最高？",
                            "notes": "Resolved from existing source question already stored in reviewed candidate for internal holdout evaluation.",
                        },
                        "review_template": {
                            "approved": True,
                            "question_use_redacted": True,
                        },
                    },
                    {
                        "candidate_id": "unresolved",
                        "question": "最近<NUM>天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "review_template": {
                            "approved": True,
                            "question_use_redacted": True,
                        },
                    },
                    {
                        "candidate_id": "rejected_with_legacy_resolution_note",
                        "question": "最近30天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "review_status": "rejected",
                        "question_resolution": {
                            "resolution_status": "resolved",
                            "resolved_question": "最近30天哪个门店营收最高？",
                            "notes": "Resolved from existing source question already stored in reviewed candidate for internal holdout evaluation.",
                        },
                        "review_template": {
                            "approved": False,
                            "question_use_redacted": True,
                        },
                    },
                    {
                        "candidate_id": "manual_standalone_context_note",
                        "question": "利润为什么下降了？",
                        "question_resolution": {
                            "resolution_status": "resolved",
                            "resolved_question": "2026-02-01到2026-03-01朝阳店利润为什么下降了？",
                            "notes": "Resolved from standalone context by explicitly writing both store and time range back into the evaluation question.",
                        },
                        "review_template": {
                            "approved": False,
                        },
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = RealHoldoutQuestionResolutionBackfiller().backfill(reviewed_path=reviewed_path)
    payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    resolved_notes = payload["candidates"][0]["question_resolution"]["notes"]
    rejected_notes = payload["candidates"][2]["question_resolution"]["notes"]
    standalone_notes = payload["candidates"][3]["question_resolution"]["notes"]

    assert summary["updated_count"] == 0
    assert summary["skipped_existing_count"] == 1
    assert summary["unresolved_count"] == 1
    assert summary["normalized_notes_count"] == 3
    assert resolved_notes == "已复用 reviewed candidate 中存量源问题，作为内部真实留出集评测输入。"
    assert rejected_notes == "已复用 reviewed candidate 中存量源问题，作为内部真实留出集评测输入。"
    assert standalone_notes == "已根据独立上下文修复结果，将门店和时间范围显式写回评测问题。"
    assert "Resolved from existing source question" not in resolved_notes
    assert "Resolved from existing source question" not in rejected_notes
    assert "Resolved from standalone context" not in standalone_notes
