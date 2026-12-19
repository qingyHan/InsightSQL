"""运行时反馈采集 workbook 导出测试。

覆盖既有 annotation 保留和 feedback collection workbook 输出契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.feedback.export_runtime_feedback_collection_workbook import (
    RuntimeFeedbackCollectionWorkbookExporter,
)


def test_runtime_feedback_collection_workbook_preserves_existing_annotations(tmp_path: Path) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "session_id": "session-1",
                "priority_label": "high",
                "provider": "local",
                "model": "demo",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T00:00:00",
                "intent_type": "overview",
                "metric_count": "1",
                "dimension_count": "1",
                "duplicate_question_count": "1",
                "question": "最近30天营收怎么样？",
            }
        )
    output_dir = tmp_path / "labels"
    output_dir.mkdir(parents=True, exist_ok=True)
    existing_workbook = output_dir / "runtime_feedback_collection_workbook.csv"
    with existing_workbook.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["session_id", "collection_status", "feedback_text", "collector"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "session_id": "session-1",
                "collection_status": "completed",
                "feedback_text": "已有反馈",
                "collector": "reviewer-a",
            }
        )

    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    assert manifest["candidate_count"] == 1
    assert manifest["completed_count"] == 1
    rows = list(csv.DictReader(existing_workbook.open("r", encoding="utf-8-sig", newline="")))
    assert rows[0]["collection_status"] == "completed"
    assert rows[0]["feedback_text"] == "已有反馈"
    assert rows[0]["collector"] == "reviewer-a"


def test_runtime_feedback_collection_workbook_treats_heuristic_fast_path_as_non_model_backed(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "session_id": "session-fast-path",
                "priority_label": "low",
                "provider": "heuristic_fast_path",
                "model": "deterministic-share-of-total",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T00:00:00",
                "intent_type": "reason",
                "metric_count": "1",
                "dimension_count": "2",
                "duplicate_question_count": "1",
                "question": "上个月各门店营收差异主要由哪些品类贡献",
            }
        )
        writer.writerow(
            {
                "session_id": "session-local",
                "priority_label": "high",
                "provider": "local",
                "model": "xiyan",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T00:00:00",
                "intent_type": "overview",
                "metric_count": "1",
                "dimension_count": "1",
                "duplicate_question_count": "1",
                "question": "最近30天营收怎么样？",
            }
        )

    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=tmp_path / "labels",
    )

    assert manifest["candidate_count"] == 2
    assert manifest["model_backed_candidate_count"] == 1


def test_runtime_feedback_collection_workbook_uses_lf_line_endings(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "session_id": "session-1",
                "priority_label": "high",
                "provider": "local",
                "model": "demo",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T00:00:00",
                "intent_type": "overview",
                "metric_count": "1",
                "dimension_count": "1",
                "duplicate_question_count": "1",
                "question": "最近30天营收怎么样？",
            }
        )

    output_dir = tmp_path / "labels"
    RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    content = (output_dir / "runtime_feedback_collection_workbook.csv").read_bytes()
    assert b"\r\n" not in content
    assert b"\n" in content


def test_runtime_feedback_collection_workbook_uses_stable_human_first_columns(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "session_id": "session-1",
                "priority_label": "high",
                "provider": "local",
                "model": "demo",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T00:00:00",
                "intent_type": "overview",
                "metric_count": "1",
                "dimension_count": "1",
                "duplicate_question_count": "1",
                "question": "最近30天营收怎么样？",
            }
        )

    gap_report_path = tmp_path / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "collection_plan": {
                    "remaining_record_count": 1,
                    "remaining_preference_count": 0,
                    "remaining_revision_count": 0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "labels"
    RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    with (output_dir / "runtime_feedback_collection_workbook.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames is not None
        assert reader.fieldnames[:6] == [
            "采集序号",
            "任务类型",
            "优先级",
            "采集目标",
            "供应商类型",
            "采集说明",
        ]
        assert reader.fieldnames[6:12] == [
            "collection_rank",
            "collection_task_type",
            "planned_feedback_record",
            "planned_preference_label",
            "planned_revision_label",
            "collection_goal",
        ]
        row = next(reader)
        assert row["采集序号"] == "1"
        assert row["任务类型"] == "已有会话"
        assert row["优先级"] == "高优先级"
        assert row["采集目标"] == "反馈记录"
        assert row["供应商类型"] == "模型驱动"


def test_runtime_feedback_collection_workbook_manifest_includes_gap_collection_plan(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
    gap_report_path = tmp_path / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "collection_plan": {
                    "requires_new_sessions": True,
                    "minimum_new_session_count": 49,
                    "remaining_record_count": 49,
                    "remaining_preference_count": 9,
                    "remaining_revision_count": 9,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "labels"
    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )
    persisted_manifest = json.loads(
        (output_dir / "runtime_feedback_collection_workbook_manifest.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["candidate_count"] == 49
    assert manifest["new_session_task_count"] == 49
    assert manifest["collection_plan"]["requires_new_sessions"] is True
    assert manifest["collection_plan"]["minimum_new_session_count"] == 49
    assert persisted_manifest["collection_plan"] == manifest["collection_plan"]


def test_runtime_feedback_collection_workbook_materializes_new_session_tasks(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
    gap_report_path = tmp_path / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "collection_plan": {
                    "requires_new_sessions": True,
                    "minimum_new_session_count": 49,
                    "remaining_record_count": 49,
                    "remaining_preference_count": 9,
                    "remaining_revision_count": 9,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "labels"
    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    rows = list(
        csv.DictReader(
            (output_dir / "runtime_feedback_collection_workbook.csv").open(
                "r", encoding="utf-8-sig", newline=""
            )
        )
    )
    assert len(rows) == 49
    assert rows[0]["collection_rank"] == "1"
    assert rows[0]["collection_task_type"] == "new_session"
    assert rows[0]["priority_label"] == "high"
    assert rows[0]["planned_feedback_record"] == "yes"
    assert rows[0]["planned_preference_label"] == "yes"
    assert rows[0]["planned_revision_label"] == "yes"
    assert "新增模型驱动查询会话" in rows[0]["collection_notes"]
    assert "model-backed query session" not in rows[0]["collection_notes"]
    assert rows[8]["planned_preference_label"] == "yes"
    assert rows[9]["planned_preference_label"] == ""
    assert rows[8]["planned_revision_label"] == "yes"
    assert rows[9]["planned_revision_label"] == ""
    assert rows[-1]["planned_feedback_record"] == "yes"
    assert manifest["candidate_count"] == 49
    assert manifest["new_session_task_count"] == 49
    assert manifest["planned_feedback_record_count"] == 49
    assert manifest["planned_preference_label_count"] == 9
    assert manifest["planned_revision_label_count"] == 9


def test_runtime_feedback_collection_workbook_marks_model_backed_new_session_tasks(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "session_id",
                "priority_label",
                "provider",
                "model",
                "datasource_id",
                "created_at",
                "intent_type",
                "metric_count",
                "dimension_count",
                "duplicate_question_count",
                "question",
            ],
        )
        writer.writeheader()
    gap_report_path = tmp_path / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "collection_plan": {
                    "requires_new_sessions": True,
                    "minimum_new_session_count": 10,
                    "remaining_record_count": 0,
                    "remaining_preference_count": 0,
                    "remaining_revision_count": 0,
                    "remaining_model_backed_record_count": 10,
                    "minimum_new_model_backed_session_count": 10,
                    "requires_model_backed_sessions": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "labels"
    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    rows = list(
        csv.DictReader(
            (output_dir / "runtime_feedback_collection_workbook.csv").open(
                "r", encoding="utf-8-sig", newline=""
            )
        )
    )
    assert len(rows) == 10
    assert {row["collection_task_type"] for row in rows} == {"new_session"}
    assert {row["planned_feedback_record"] for row in rows} == {"yes"}
    assert {row["collection_goal"] for row in rows} == {"feedback"}
    assert manifest["new_session_task_count"] == 10
    assert manifest["model_backed_new_session_task_count"] == 10
    assert manifest["planned_feedback_record_count"] == 10


def test_runtime_feedback_collection_workbook_marks_rows_needed_for_gap_plan(
    tmp_path: Path,
) -> None:
    queue_path = tmp_path / "runtime-feedback-gap-report-latest.queue.csv"
    fieldnames = [
        "session_id",
        "priority_label",
        "provider",
        "model",
        "datasource_id",
        "created_at",
        "intent_type",
        "metric_count",
        "dimension_count",
        "duplicate_question_count",
        "question",
    ]
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for index in range(1, 6):
            writer.writerow(
                {
                    "session_id": f"session-{index}",
                    "priority_label": "low",
                    "provider": "heuristic",
                    "model": "heuristic-simulator",
                    "datasource_id": "ds-1",
                    "created_at": "2026-04-09T00:00:00",
                    "intent_type": "overview",
                    "metric_count": "1",
                    "dimension_count": "1",
                    "duplicate_question_count": "1",
                    "question": f"问题 {index}",
                }
            )
    gap_report_path = tmp_path / "runtime-feedback-gap-report-latest.json"
    gap_report_path.write_text(
        json.dumps(
            {
                "collection_plan": {
                    "remaining_record_count": 3,
                    "remaining_preference_count": 2,
                    "remaining_revision_count": 1,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "labels"
    manifest = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=queue_path,
        output_dir=output_dir,
    )

    rows = list(
        csv.DictReader(
            (output_dir / "runtime_feedback_collection_workbook.csv").open(
                "r", encoding="utf-8-sig", newline=""
            )
        )
    )
    assert [row["collection_rank"] for row in rows] == ["1", "2", "3", "4", "5"]
    assert [row["planned_feedback_record"] for row in rows] == [
        "yes",
        "yes",
        "yes",
        "",
        "",
    ]
    assert [row["planned_preference_label"] for row in rows] == [
        "yes",
        "yes",
        "",
        "",
        "",
    ]
    assert [row["planned_revision_label"] for row in rows] == [
        "yes",
        "",
        "",
        "",
        "",
    ]
    assert rows[0]["collection_goal"] == "feedback,preference,revision"
    assert rows[2]["collection_goal"] == "feedback"
    assert rows[4]["collection_goal"] == ""
    assert manifest["planned_feedback_record_count"] == 3
    assert manifest["planned_preference_label_count"] == 2
    assert manifest["planned_revision_label_count"] == 1
