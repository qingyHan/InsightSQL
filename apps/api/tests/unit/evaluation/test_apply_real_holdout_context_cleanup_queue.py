"""真实 holdout 上下文清理队列应用测试。

覆盖 resolved/excluded 行落盘、隐式值缺失拒绝和清理动作执行契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.holdout.apply_real_holdout_context_cleanup_queue import (
    RealHoldoutContextCleanupApplier,
)


def test_apply_real_holdout_context_cleanup_queue_applies_resolved_and_excluded_rows(tmp_path: Path) -> None:
    candidates_path = tmp_path / "real_holdout_candidates.json"
    queue_path = tmp_path / "cleanup_queue.csv"

    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"implicit_literal_focus_values": ["朝阳店"]},
                    },
                    {
                        "candidate_id": "real_holdout_002",
                        "question": "最近30天各门店营收情况怎么样？",
                        "metadata": {"implicit_literal_focus_values": ["朝阳店"]},
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    with queue_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "cleanup_action",
                "cleanup_status",
                "resolved_question",
                "cleanup_notes",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "candidate_id": "real_holdout_001",
                "cleanup_action": "rewrite_question_or_exclude",
                "cleanup_status": "resolved",
                "resolved_question": "最近30天朝阳店哪个门店营收最高？",
                "cleanup_notes": "补齐门店过滤条件",
            }
        )
        writer.writerow(
            {
                "candidate_id": "real_holdout_002",
                "cleanup_action": "rewrite_question_or_exclude",
                "cleanup_status": "excluded",
                "resolved_question": "",
                "cleanup_notes": "不适合作为独立 holdout",
            }
        )

    payload = RealHoldoutContextCleanupApplier().apply(
        candidates_path=candidates_path,
        queue_path=queue_path,
    )

    assert payload["resolved_count"] == 1
    assert payload["excluded_count"] == 1
    for key in ("candidates_path", "queue_path"):
        assert not Path(payload[key]).is_absolute()
        assert "\\" not in payload[key]
    updated_payload = json.loads(candidates_path.read_text(encoding="utf-8"))
    assert updated_payload["candidates"][0]["standalone_context_resolution"]["status"] == "resolved"
    assert updated_payload["candidates"][1]["standalone_context_resolution"]["status"] == "excluded"


def test_apply_real_holdout_context_cleanup_queue_rejects_missing_implicit_values(tmp_path: Path) -> None:
    candidates_path = tmp_path / "real_holdout_candidates.json"
    queue_path = tmp_path / "cleanup_queue.csv"

    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"implicit_literal_focus_values": ["朝阳店"]},
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    with queue_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "cleanup_action",
                "cleanup_status",
                "resolved_question",
                "cleanup_notes",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "candidate_id": "real_holdout_001",
                "cleanup_action": "rewrite_question_or_exclude",
                "cleanup_status": "resolved",
                "resolved_question": "最近30天哪个门店营收最高？",
                "cleanup_notes": "",
            }
        )

    payload = RealHoldoutContextCleanupApplier().apply(
        candidates_path=candidates_path,
        queue_path=queue_path,
    )

    assert payload["invalid_row_count"] == 1
    updated_payload = json.loads(candidates_path.read_text(encoding="utf-8"))
    assert "standalone_context_resolution" not in updated_payload["candidates"][0]
