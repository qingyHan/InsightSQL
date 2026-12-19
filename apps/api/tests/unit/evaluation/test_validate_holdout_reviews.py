"""Holdout review 校验测试。

覆盖真实/demo review 必填字段、invalid approved 和 placeholder resolution gap 诊断。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.validate_holdout_reviews import HoldoutReviewValidator


def test_validate_real_holdout_reviews_detects_invalid_approved(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "real_reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_001",
                        "review_status": "pending",
                        "metadata": {"provider": "local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": False,
                            "evidence_checked": True,
                            "reviewer": "",
                            "reviewed_at": "",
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

    output_path = tmp_path / "real_validation.json"
    report = HoldoutReviewValidator().validate(reviewed_path, output_path=output_path)

    assert not Path(report["reviewed_path"]).is_absolute()
    assert "\\" not in report["reviewed_path"]
    assert report["summary"]["review_type"] == "real"
    assert report["summary"]["invalid_approved_count"] == 1
    assert report["valid"] is False
    assert report["evaluation_ready"] is False
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 留出集审核校验" in markdown
    assert "- 审核类型: `真实留出集`" in markdown
    assert "- 候选数: `1`" in markdown
    assert "- 待审核: `0`" in markdown
    assert "- 已批准: `1`" in markdown
    assert "- 异常批准: `1`" in markdown
    assert "- 校验通过: `否`" in markdown
    assert "- 评测就绪: `否`" in markdown
    assert "## 问题明细" in markdown
    assert "# Holdout Review Validation" not in markdown
    assert "Review type" not in markdown
    assert "Candidate count" not in markdown
    assert "Invalid approved" not in markdown
    assert "Evaluation ready" not in markdown
    assert "## Issues" not in markdown


def test_validate_demo_holdout_reviews_uses_demo_required_fields(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "demo_reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "demo_001",
                        "review_status": "pending",
                        "metadata": {"category": "enterprise_demo"},
                        "review_template": {
                            "approved": True,
                            "question_ok": True,
                            "expected_ir_ok": False,
                            "sql_needed": False,
                            "reviewer": "",
                            "reviewed_at": "",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = HoldoutReviewValidator().validate(reviewed_path)

    assert report["summary"]["review_type"] == "demo_enterprise"
    assert report["summary"]["invalid_approved_count"] == 1
    assert report["issues"][0]["missing_fields"] == ["expected_ir_ok", "reviewed_at", "reviewer"]


def test_validate_real_holdout_reviews_tracks_placeholder_resolution_gap(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "real_resolution.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_002",
                        "review_status": "approved",
                        "question": "最近30天服装品类营收趋势怎么样？",
                        "question_redacted": "最近<NUM>天<ENTITY>营收趋势怎么样？",
                        "metadata": {"provider": "local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-09T00:00:00+00:00",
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

    report = HoldoutReviewValidator().validate(reviewed_path)

    assert report["summary"]["placeholder_input_count"] == 1
    assert report["summary"]["placeholder_resolution_pending_count"] == 1
    assert report["evaluation_ready"] is False
    assert report["issues"][0]["type"] == "placeholder_resolution_missing"
