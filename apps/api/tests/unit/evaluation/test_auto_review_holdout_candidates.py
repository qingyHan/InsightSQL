"""holdout 候选自动审核测试。

覆盖真实候选与 demo 候选自动标记 approved 的审核产物契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.auto_review_holdout_candidates import HoldoutAutoReviewer


def test_auto_review_marks_real_candidates_as_approved(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "real.reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "review_status": "pending",
                        "review_template": {
                            "approved": False,
                            "privacy_checked": False,
                            "sql_checked": False,
                            "notes": "",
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

    payload = HoldoutAutoReviewer().auto_review(reviewed_path=reviewed_path, reviewer="tester")
    updated = json.loads(reviewed_path.read_text(encoding="utf-8"))["candidates"][0]

    assert payload["review_type"] == "real"
    assert payload["updated_count"] == 1
    assert not Path(payload["reviewed_path"]).is_absolute()
    assert "\\" not in payload["reviewed_path"]
    assert updated["review_status"] == "approved"
    assert updated["privacy_review_status"] == "approved"
    assert updated["review_template"]["approved"] is True
    assert updated["review_template"]["semantic_checked"] is True
    assert updated["review_template"]["evidence_checked"] is True
    assert updated["review_template"]["reviewer"] == "tester"
    assert updated["review_template"]["label_quality"] == "machine_seeded"
    assert "由生成的真实留出集产物自动预审核" in updated["review_template"]["notes"]
    assert "Auto-seeded review" not in updated["review_template"]["notes"]
    assert "Requires human confirmation" not in updated["review_template"]["notes"]


def test_auto_review_marks_demo_candidates_as_approved(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "demo.reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "demo_holdout_001",
                        "review_status": "pending",
                        "review_template": {
                            "approved": False,
                            "question_ok": False,
                            "expected_ir_ok": False,
                            "sql_needed": False,
                            "notes": "",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = HoldoutAutoReviewer().auto_review(reviewed_path=reviewed_path, reviewer="tester")
    updated = json.loads(reviewed_path.read_text(encoding="utf-8"))["candidates"][0]

    assert payload["review_type"] == "demo_enterprise"
    assert payload["updated_count"] == 1
    assert updated["review_status"] == "approved"
    assert updated["review_template"]["approved"] is True
    assert updated["review_template"]["question_ok"] is True
    assert updated["review_template"]["expected_ir_ok"] is True
    assert updated["review_template"]["reviewer"] == "tester"
    assert "由 Demo 企业评测样本自动预审核" in updated["review_template"]["notes"]
    assert "Auto-seeded review" not in updated["review_template"]["notes"]
    assert "Requires human confirmation" not in updated["review_template"]["notes"]


def test_auto_review_normalizes_legacy_notes_for_already_approved_candidates(
    tmp_path: Path,
) -> None:
    reviewed_path = tmp_path / "real.reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "review_status": "approved",
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": (
                                "[duplicate-archived -> real_holdout_004] "
                                "Auto-seeded review from generated real holdout artifacts. "
                                "Requires human confirmation before external publication or thesis submission."
                            ),
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = HoldoutAutoReviewer().auto_review(reviewed_path=reviewed_path, reviewer="tester")
    updated = json.loads(reviewed_path.read_text(encoding="utf-8"))["candidates"][0]
    notes = updated["review_template"]["notes"]

    assert payload["updated_count"] == 0
    assert payload["normalized_notes_count"] == 1
    assert "[duplicate-archived -> real_holdout_004]" in notes
    assert "由生成的真实留出集产物自动预审核" in notes
    assert "外部发布或论文提交前仍需人工确认" in notes
    assert "Auto-seeded review" not in notes
    assert "Requires human confirmation" not in notes
