from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from evaluation.metrics.provider_classification import is_model_backed_provider


TASK_TYPE_DISPLAY_LABELS = {
    "existing_session": "已有会话",
    "new_session": "新增模型驱动查询会话",
}
PRIORITY_DISPLAY_LABELS = {
    "high": "高优先级",
    "medium": "中优先级",
    "low": "低优先级",
}
COLLECTION_GOAL_DISPLAY_LABELS = {
    "feedback": "反馈记录",
    "preference": "偏好反馈",
    "revision": "修订反馈",
}


class RuntimeFeedbackCollectionWorkbookExporter:
    def export(self, *, queue_path: Path, output_dir: Path) -> dict[str, Any]:
        queue_rows = self._read_csv_rows(queue_path)
        collection_plan = self._read_collection_plan(queue_path)
        output_dir.mkdir(parents=True, exist_ok=True)
        csv_path = output_dir / "runtime_feedback_collection_workbook.csv"
        manifest_path = output_dir / "runtime_feedback_collection_workbook_manifest.json"
        existing_rows = self._read_csv_rows(csv_path)
        existing_by_session_id = {
            str(row.get("session_id", "")).strip(): row
            for row in existing_rows
            if str(row.get("session_id", "")).strip()
        }

        remaining_record_count = self._safe_int(
            collection_plan.get("remaining_record_count")
        )
        remaining_preference_count = self._safe_int(
            collection_plan.get("remaining_preference_count")
        )
        remaining_revision_count = self._safe_int(
            collection_plan.get("remaining_revision_count")
        )
        remaining_model_backed_record_count = self._safe_int(
            collection_plan.get("remaining_model_backed_record_count")
        )
        workbook_rows: list[dict[str, str]] = []
        planned_feedback_record_count = 0
        planned_model_backed_feedback_record_count = 0
        for index, row in enumerate(queue_rows, start=1):
            row_is_model_backed = is_model_backed_provider(row.get("provider", ""))
            planned_feedback_record = planned_feedback_record_count < remaining_record_count
            if (
                row_is_model_backed
                and planned_model_backed_feedback_record_count
                < remaining_model_backed_record_count
            ):
                planned_feedback_record = True
            if planned_feedback_record:
                planned_feedback_record_count += 1
                if row_is_model_backed:
                    planned_model_backed_feedback_record_count += 1
            workbook_rows.append(
                self._to_workbook_row(
                    row,
                    collection_rank=index,
                    planned_feedback_record=planned_feedback_record,
                    planned_preference_label=index <= remaining_preference_count,
                    planned_revision_label=index <= remaining_revision_count,
                    existing_row=existing_by_session_id.get(
                        str(row.get("session_id", "")).strip()
                    ),
                )
            )
        new_session_feedback_record_count = max(
            0,
            remaining_record_count - planned_feedback_record_count,
            remaining_model_backed_record_count
            - planned_model_backed_feedback_record_count,
        )
        model_backed_new_session_task_count = max(
            0,
            remaining_model_backed_record_count
            - planned_model_backed_feedback_record_count,
        )
        workbook_rows.extend(
            self._new_session_workbook_rows(
                start_rank=len(workbook_rows) + 1,
                task_count=max(
                    self._safe_int(collection_plan.get("minimum_new_session_count")),
                    new_session_feedback_record_count,
                ),
                planned_feedback_record_count=new_session_feedback_record_count,
                remaining_preference_count=remaining_preference_count,
                remaining_revision_count=remaining_revision_count,
            )
        )
        fieldnames = self._workbook_fieldnames(workbook_rows)
        with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(workbook_rows)

        manifest = {
            "candidate_count": len(workbook_rows),
            "high_priority_count": sum(
                1 for row in workbook_rows if row.get("priority_label") == "high"
            ),
            "model_backed_candidate_count": sum(
                1
                for row in workbook_rows
                if is_model_backed_provider(row.get("provider", ""))
            ),
            "pending_count": sum(
                1
                for row in workbook_rows
                if str(row.get("collection_status", "")).strip().lower() in {"", "pending"}
            ),
            "completed_count": sum(
                1
                for row in workbook_rows
                if str(row.get("collection_status", "")).strip().lower() == "completed"
            ),
            "planned_feedback_record_count": sum(
                1 for row in workbook_rows if row.get("planned_feedback_record") == "yes"
            ),
            "planned_preference_label_count": sum(
                1 for row in workbook_rows if row.get("planned_preference_label") == "yes"
            ),
            "planned_revision_label_count": sum(
                1 for row in workbook_rows if row.get("planned_revision_label") == "yes"
            ),
            "new_session_task_count": sum(
                1 for row in workbook_rows if row.get("collection_task_type") == "new_session"
            ),
            "model_backed_new_session_task_count": model_backed_new_session_task_count,
            "output_csv_path": str(csv_path),
            "source_queue_path": str(queue_path),
        }
        if collection_plan:
            manifest["collection_plan"] = collection_plan
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _read_collection_plan(self, queue_path: Path) -> dict[str, Any]:
        gap_report_path = self._gap_report_path(queue_path)
        if not gap_report_path.exists():
            return {}
        payload = json.loads(gap_report_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return {}
        collection_plan = payload.get("collection_plan", {})
        return collection_plan if isinstance(collection_plan, dict) else {}

    def _gap_report_path(self, queue_path: Path) -> Path:
        if queue_path.name.endswith(".queue.csv"):
            return queue_path.with_name(f"{queue_path.name.removesuffix('.queue.csv')}.json")
        return queue_path.with_suffix(".json")

    def _read_csv_rows(self, path: Path) -> list[dict[str, str]]:
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]

    def _safe_int(self, value: Any) -> int:
        try:
            return max(int(value or 0), 0)
        except (TypeError, ValueError):
            return 0

    def _to_workbook_row(
        self,
        row: dict[str, str],
        *,
        collection_rank: int,
        planned_feedback_record: bool,
        planned_preference_label: bool,
        planned_revision_label: bool,
        existing_row: dict[str, str] | None = None,
    ) -> dict[str, str]:
        collection_goal = ",".join(
            label
            for label, planned in [
                ("feedback", planned_feedback_record),
                ("preference", planned_preference_label),
                ("revision", planned_revision_label),
            ]
            if planned
        )
        workbook_row = {
            "collection_rank": str(collection_rank),
            "collection_task_type": "existing_session",
            "planned_feedback_record": "yes" if planned_feedback_record else "",
            "planned_preference_label": "yes" if planned_preference_label else "",
            "planned_revision_label": "yes" if planned_revision_label else "",
            "collection_goal": collection_goal,
            "session_id": str(row.get("session_id", "")),
            "priority_label": str(row.get("priority_label", "")),
            "provider": str(row.get("provider", "")),
            "model": str(row.get("model", "")),
            "datasource_id": str(row.get("datasource_id", "")),
            "created_at": str(row.get("created_at", "")),
            "intent_type": str(row.get("intent_type", "")),
            "metric_count": str(row.get("metric_count", "")),
            "dimension_count": str(row.get("dimension_count", "")),
            "duplicate_question_count": str(row.get("duplicate_question_count", "")),
            "question": str(row.get("question", "")),
            "collection_status": "pending",
            "helpful_vote": "",
            "accepted_vote": "",
            "preference_label": "",
            "revision_needed": "",
            "issue_tags": "",
            "feedback_text": "",
            "collector": "",
            "collected_at": "",
            "collection_notes": "",
        }
        if existing_row:
            preserved_fields = {
                key: value
                for key, value in existing_row.items()
                if key not in workbook_row
                or key
                in {
                    "collection_status",
                    "helpful_vote",
                    "accepted_vote",
                    "preference_label",
                    "revision_needed",
                    "issue_tags",
                    "feedback_text",
                    "collector",
                    "collected_at",
                    "collection_notes",
                }
            }
            workbook_row.update(
                {key: value for key, value in preserved_fields.items() if value is not None}
            )
        return self._with_human_display_fields(workbook_row)

    def _new_session_workbook_rows(
        self,
        *,
        start_rank: int,
        task_count: int,
        planned_feedback_record_count: int,
        remaining_preference_count: int,
        remaining_revision_count: int,
    ) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for offset in range(task_count):
            collection_rank = start_rank + offset
            planned_feedback_record = offset < planned_feedback_record_count
            planned_preference_label = collection_rank <= remaining_preference_count
            planned_revision_label = collection_rank <= remaining_revision_count
            collection_goal = ",".join(
                label
                for label, planned in [
                    ("feedback", planned_feedback_record),
                    ("preference", planned_preference_label),
                    ("revision", planned_revision_label),
                ]
                if planned
            )
            rows.append(
                self._with_human_display_fields(
                    {
                        "collection_rank": str(collection_rank),
                        "collection_task_type": "new_session",
                        "planned_feedback_record": "yes" if planned_feedback_record else "",
                        "planned_preference_label": "yes"
                        if planned_preference_label
                        else "",
                        "planned_revision_label": "yes" if planned_revision_label else "",
                        "collection_goal": collection_goal,
                        "session_id": "",
                        "priority_label": "high",
                        "provider": "",
                        "model": "",
                        "datasource_id": "",
                        "created_at": "",
                        "intent_type": "",
                        "metric_count": "",
                        "dimension_count": "",
                        "duplicate_question_count": "",
                        "question": "",
                        "collection_status": "pending",
                        "helpful_vote": "",
                        "accepted_vote": "",
                        "preference_label": "",
                        "revision_needed": "",
                        "issue_tags": "",
                        "feedback_text": "",
                        "collector": "",
                        "collected_at": "",
                        "collection_notes": (
                            "新增模型驱动查询会话；完成真实查询后填写 session_id、"
                            "question、provider、model 并提交对应反馈。"
                        ),
                    }
                )
            )
        return rows

    def _with_human_display_fields(self, row: dict[str, str]) -> dict[str, str]:
        human_fields = {
            "采集序号": str(row.get("collection_rank", "")),
            "任务类型": self._task_type_display(row.get("collection_task_type", "")),
            "优先级": self._priority_display(row.get("priority_label", "")),
            "采集目标": self._collection_goal_display(row.get("collection_goal", "")),
            "供应商类型": self._provider_display(row.get("provider", "")),
            "采集说明": self._collection_instruction(row),
        }
        return {**human_fields, **row}

    def _task_type_display(self, value: str) -> str:
        return TASK_TYPE_DISPLAY_LABELS.get(str(value or "").strip(), "待确认")

    def _priority_display(self, value: str) -> str:
        return PRIORITY_DISPLAY_LABELS.get(str(value or "").strip(), "待定")

    def _collection_goal_display(self, value: str) -> str:
        labels = [
            COLLECTION_GOAL_DISPLAY_LABELS.get(item.strip(), item.strip())
            for item in str(value or "").split(",")
            if item.strip()
        ]
        return "、".join(labels) if labels else "待确认"

    def _provider_display(self, value: str) -> str:
        provider = str(value or "").strip()
        if not provider:
            return "待填写"
        return "模型驱动" if is_model_backed_provider(provider) else "规则/回退链路"

    def _collection_instruction(self, row: dict[str, str]) -> str:
        notes = str(row.get("collection_notes", "")).strip()
        if notes:
            return notes
        if str(row.get("collection_task_type", "")).strip() == "new_session":
            return "新增模型驱动查询会话并提交对应反馈。"
        if str(row.get("collection_goal", "")).strip():
            return "按采集目标补齐该会话记录。"
        return "复核该会话是否仍需补充反馈。"

    def _default_fields(self) -> list[str]:
        return [
            "采集序号",
            "任务类型",
            "优先级",
            "采集目标",
            "供应商类型",
            "采集说明",
            "collection_rank",
            "collection_task_type",
            "planned_feedback_record",
            "planned_preference_label",
            "planned_revision_label",
            "collection_goal",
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
            "collection_status",
            "helpful_vote",
            "accepted_vote",
            "preference_label",
            "revision_needed",
            "issue_tags",
            "feedback_text",
            "collector",
            "collected_at",
            "collection_notes",
        ]

    def _workbook_fieldnames(self, rows: list[dict[str, str]]) -> list[str]:
        fieldnames = self._default_fields()
        known = set(fieldnames)
        extras = sorted({key for row in rows for key in row.keys()} - known)
        return fieldnames + extras


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Export runtime feedback collection workbook from gap queue."
    )
    parser.add_argument(
        "--queue",
        default=str(root / "modeling" / "reports" / "runtime-feedback-gap-report-latest.queue.csv"),
    )
    parser.add_argument(
        "--output-dir",
        default=str(root / "datasets" / "labels" / "runtime_feedback"),
    )
    args = parser.parse_args()

    payload = RuntimeFeedbackCollectionWorkbookExporter().export(
        queue_path=Path(args.queue),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
