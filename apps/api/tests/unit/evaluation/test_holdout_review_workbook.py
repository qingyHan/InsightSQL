"""Holdout review workbook 导出测试。

覆盖真实 holdout 与 demo holdout 审核 workbook 的字段与格式契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.holdout.export_holdout_review_workbook import HoldoutReviewWorkbookExporter


def test_export_real_holdout_review_workbook(tmp_path: Path) -> None:
    reviewed = tmp_path / "real.reviewed.json"
    reviewed.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_001",
                        "review_status": "pending",
                        "question": "最近30天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": False,
                            "privacy_checked": False,
                            "sql_checked": False,
                            "semantic_checked": False,
                            "evidence_checked": False,
                            "question_use_redacted": True,
                            "reviewer": "",
                            "reviewed_at": "",
                            "notes": "",
                        },
                        "standalone_context_resolution": {
                            "status": "resolved",
                            "resolved_question": "最近30天朝阳店哪个门店营收最高？",
                            "notes": "使候选与 target_ir 保持一致。",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "workbook"
    summary = HoldoutReviewWorkbookExporter().export(reviewed_path=reviewed, output_dir=output_dir)

    assert summary["review_type"] == "real"
    assert summary["needs_concretization_count"] == 1
    for key in ("output_csv_path", "source_reviewed_path"):
        assert not Path(summary[key]).is_absolute()
        assert "\\" not in summary[key]
    assert (output_dir / "real_holdout_review_workbook.csv").exists()
    assert (output_dir / "real_holdout_review_workbook_manifest.json").exists()
    rows = list(csv.DictReader((output_dir / "real_holdout_review_workbook.csv").open("r", encoding="utf-8-sig")))
    assert rows[0]["needs_concretization"] == "true"
    assert rows[0]["suggested_question_for_eval"] == "最近30天哪个门店营收最高？"
    assert rows[0]["standalone_context_notes"] == "使候选与目标语义结构保持一致。"
    assert "target_ir" not in rows[0]["standalone_context_notes"]


def test_export_demo_holdout_review_workbook(tmp_path: Path) -> None:
    reviewed = tmp_path / "demo.reviewed.json"
    reviewed.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "demo_001",
                        "review_status": "pending",
                        "question": "最近30天各区域营收情况怎么样？",
                        "metadata": {"complexity": "L2", "source_layer": "analytics"},
                        "review_template": {
                            "approved": False,
                            "question_ok": False,
                            "expected_ir_ok": False,
                            "sql_needed": False,
                            "reviewer": "",
                            "reviewed_at": "",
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
    output_dir = tmp_path / "workbook"
    summary = HoldoutReviewWorkbookExporter().export(reviewed_path=reviewed, output_dir=output_dir)

    assert summary["review_type"] == "demo_enterprise"
    assert (output_dir / "demo_enterprise_holdout_review_workbook.csv").exists()
    assert (output_dir / "demo_enterprise_holdout_review_workbook_manifest.json").exists()


def test_export_holdout_review_workbook_uses_lf_line_endings(tmp_path: Path) -> None:
    reviewed = tmp_path / "real.reviewed.json"
    reviewed.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_001",
                        "review_status": "pending",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": False,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "workbook"
    HoldoutReviewWorkbookExporter().export(reviewed_path=reviewed, output_dir=output_dir)

    content = (output_dir / "real_holdout_review_workbook.csv").read_bytes()
    assert b"\r\n" not in content
    assert b"\n" in content
