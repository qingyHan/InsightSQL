from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import format_boolean_label


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


class HoldoutReviewDashboardBuilder:
    def build(
        self,
        *,
        real_validation_path: Path,
        demo_validation_path: Path,
        real_workbook_manifest_path: Path,
        demo_workbook_manifest_path: Path,
        real_current_workbook_manifest_path: Path | None = None,
        real_rebased_validation_path: Path | None = None,
        real_cleanup_queue_manifest_path: Path | None = None,
        real_cleanup_suggestion_manifest_path: Path | None = None,
        real_sync_report_path: Path | None = None,
        real_rebased_preview_path: Path | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        real_validation = _read_json(real_validation_path)
        demo_validation = _read_json(demo_validation_path)
        real_workbook = _read_json(real_workbook_manifest_path)
        demo_workbook = _read_json(demo_workbook_manifest_path)
        real_current_workbook = (
            _read_json(real_current_workbook_manifest_path)
            if real_current_workbook_manifest_path
            else {}
        )
        real_rebased_validation = (
            _read_json(real_rebased_validation_path) if real_rebased_validation_path else {}
        )
        real_cleanup_queue = (
            _read_json(real_cleanup_queue_manifest_path) if real_cleanup_queue_manifest_path else {}
        )
        real_cleanup_suggestions = (
            _read_json(real_cleanup_suggestion_manifest_path)
            if real_cleanup_suggestion_manifest_path
            else {}
        )
        real_sync_report = _read_json(real_sync_report_path) if real_sync_report_path else {}
        real_rebased_preview = (
            _read_json(real_rebased_preview_path) if real_rebased_preview_path else {}
        )
        real_sync_summary = (
            real_sync_report.get("summary", {})
            if isinstance(real_sync_report.get("summary"), dict)
            else {}
        )
        real_rebase_summary = (
            real_rebased_preview.get("rebase_summary", {})
            if isinstance(real_rebased_preview.get("rebase_summary"), dict)
            else {}
        )
        real_sync_orphaned_review_count = int(
            real_sync_summary.get("orphaned_review_count", 0) or 0
        )
        real_rebased_orphaned_review_count = int(
            real_rebase_summary.get("orphaned_review_count", 0) or 0
        )
        real_unarchived_orphaned_review_count = max(
            0,
            real_sync_orphaned_review_count - real_rebased_orphaned_review_count,
        )
        real_current_review_pool_candidate_count = int(
            real_rebased_validation.get("summary", {}).get("candidate_count", 0) or 0
        )
        real_current_review_pool_evaluation_ready = (
            real_current_review_pool_candidate_count > 0
            and bool(real_rebased_validation.get("evaluation_ready"))
        )

        payload = {
            "summary": {
                "real_candidate_count": real_validation.get("summary", {}).get(
                    "candidate_count", 0
                ),
                "real_invalid_approved_count": real_validation.get("summary", {}).get(
                    "invalid_approved_count", 0
                ),
                "real_pending_count": real_validation.get("summary", {}).get("pending_count", 0),
                "real_placeholder_input_count": real_validation.get("summary", {}).get(
                    "placeholder_input_count", 0
                ),
                "real_placeholder_resolution_pending_count": real_validation.get("summary", {}).get(
                    "placeholder_resolution_pending_count",
                    0,
                ),
                "real_evaluation_ready": bool(real_validation.get("evaluation_ready")),
                "real_current_review_pool_candidate_count": real_current_review_pool_candidate_count,
                "real_current_review_pool_pending_count": int(
                    real_rebased_validation.get("summary", {}).get("pending_count", 0) or 0
                ),
                "real_current_review_pool_invalid_approved_count": int(
                    real_rebased_validation.get("summary", {}).get("invalid_approved_count", 0) or 0
                ),
                "real_current_review_pool_evaluation_ready": real_current_review_pool_evaluation_ready,
                "real_cleanup_queue_count": int(real_cleanup_queue.get("candidate_count", 0) or 0),
                "real_cleanup_queue_unique_question_count": int(
                    real_cleanup_queue.get("unique_question_count", 0) or 0
                ),
                "real_cleanup_queue_pending_count": int(
                    real_cleanup_queue.get("pending_count", 0) or 0
                ),
                "real_cleanup_queue_resolved_count": int(
                    real_cleanup_queue.get("resolved_count", 0) or 0
                ),
                "real_cleanup_queue_excluded_count": int(
                    real_cleanup_queue.get("excluded_count", 0) or 0
                ),
                "real_cleanup_suggested_resolved_count": int(
                    real_cleanup_suggestions.get("suggested_resolved_count", 0) or 0
                ),
                "real_cleanup_suggested_excluded_count": int(
                    real_cleanup_suggestions.get("suggested_excluded_count", 0) or 0
                ),
                "real_cleanup_manual_review_count": int(
                    real_cleanup_suggestions.get("manual_review_count", 0) or 0
                ),
                "real_sync_conflict_overlap_count": int(
                    real_sync_summary.get("conflict_overlap_count", 0) or 0
                ),
                "real_sync_orphaned_review_count": real_sync_orphaned_review_count,
                "real_sync_new_candidate_count": int(
                    real_sync_summary.get("new_candidate_count", 0) or 0
                ),
                "real_rebased_candidate_count": int(
                    real_rebase_summary.get("current_candidate_count", 0) or 0
                ),
                "real_rebased_excluded_candidate_count": int(
                    real_rebase_summary.get("excluded_candidate_count", 0) or 0
                ),
                "real_rebased_orphaned_review_count": real_rebased_orphaned_review_count,
                "real_unarchived_orphaned_review_count": real_unarchived_orphaned_review_count,
                "real_orphaned_review_archive_clear": real_unarchived_orphaned_review_count == 0,
                "demo_candidate_count": demo_validation.get("summary", {}).get(
                    "candidate_count", 0
                ),
                "demo_invalid_approved_count": demo_validation.get("summary", {}).get(
                    "invalid_approved_count", 0
                ),
                "demo_pending_count": demo_validation.get("summary", {}).get("pending_count", 0),
                "demo_evaluation_ready": bool(demo_validation.get("evaluation_ready")),
            },
            "real": {
                "validation": real_validation,
                "rebased_validation": real_rebased_validation,
                "workbook_manifest": real_workbook,
                "current_workbook_manifest": real_current_workbook,
                "cleanup_queue_manifest": real_cleanup_queue,
                "cleanup_suggestion_manifest": real_cleanup_suggestions,
                "sync_report": real_sync_report,
                "rebased_preview": real_rebased_preview,
            },
            "demo_enterprise": {
                "validation": demo_validation,
                "workbook_manifest": demo_workbook,
            },
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self._render_markdown(payload), encoding="utf-8"
            )
        return payload

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        real_workbook = payload["real"]["workbook_manifest"]
        real_current_workbook = payload["real"]["current_workbook_manifest"]
        demo_workbook = payload["demo_enterprise"]["workbook_manifest"]
        return "\n".join(
            [
                "# 留出集审核看板",
                "",
                "## 摘要",
                "",
                f"- 真实历史审核候选: `{summary['real_candidate_count']}`",
                f"- 真实历史待审核: `{summary['real_pending_count']}`",
                f"- 真实历史异常批准: `{summary['real_invalid_approved_count']}`",
                f"- 真实当前审核池候选: `{summary['real_current_review_pool_candidate_count']}`",
                f"- 真实当前审核池待审核: `{summary['real_current_review_pool_pending_count']}`",
                f"- 真实当前审核池异常批准: `{summary['real_current_review_pool_invalid_approved_count']}`",
                f"- 真实占位输入: `{summary['real_placeholder_input_count']}`",
                f"- 真实占位解析待补: `{summary['real_placeholder_resolution_pending_count']}`",
                f"- 真实清理队列: `总计 {summary['real_cleanup_queue_count']}` / `待确认 {summary['real_cleanup_queue_pending_count']}` / `已解决 {summary['real_cleanup_queue_resolved_count']}` / `已排除 {summary['real_cleanup_queue_excluded_count']}` / 唯一问题 `{summary['real_cleanup_queue_unique_question_count']}`",
                f"- 真实清理建议: `改写 {summary['real_cleanup_suggested_resolved_count']}` / `排除 {summary['real_cleanup_suggested_excluded_count']}` / `人工复核 {summary['real_cleanup_manual_review_count']}`",
                f"- 真实同步冲突: `{summary['real_sync_conflict_overlap_count']}` / 孤立历史审核 `{summary['real_sync_orphaned_review_count']}`",
                f"- 真实重建预览候选: `{summary['real_rebased_candidate_count']}` / 未进入当前池 `{summary['real_rebased_excluded_candidate_count']}` / 已归档历史审核 `{summary['real_rebased_orphaned_review_count']}`",
                f"- 真实历史评测就绪: `{format_boolean_label(summary['real_evaluation_ready'])}`",
                f"- 真实当前审核池评测就绪: `{format_boolean_label(summary['real_current_review_pool_evaluation_ready'])}`",
                f"- Demo 候选: `{summary['demo_candidate_count']}`",
                f"- Demo 待审核: `{summary['demo_pending_count']}`",
                f"- Demo 异常批准: `{summary['demo_invalid_approved_count']}`",
                f"- Demo 评测就绪: `{format_boolean_label(summary['demo_evaluation_ready'])}`",
                "",
                "## 工作簿导出",
                "",
                f"- 真实审核工作簿: `{real_workbook.get('output_csv_path', '-')}`",
                f"- 真实当前审核池工作簿: `{real_current_workbook.get('output_csv_path', '-')}`",
                f"- 真实清理队列: `{payload['real']['cleanup_queue_manifest'].get('output_csv_path', '-')}`",
                f"- 真实清理建议: `{payload['real']['cleanup_suggestion_manifest'].get('output_csv_path', '-')}`",
                f"- Demo 工作簿: `{demo_workbook.get('output_csv_path', '-')}`",
                "",
            ]
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a reviewer-facing dashboard summary for holdout review progress."
    )
    parser.add_argument("--real-validation", required=True)
    parser.add_argument("--demo-validation", required=True)
    parser.add_argument("--real-workbook-manifest", required=True)
    parser.add_argument("--demo-workbook-manifest", required=True)
    parser.add_argument("--real-current-workbook-manifest", default=None)
    parser.add_argument("--real-rebased-validation", default=None)
    parser.add_argument("--real-cleanup-queue-manifest", default=None)
    parser.add_argument("--real-cleanup-suggestion-manifest", default=None)
    parser.add_argument("--real-sync-report", default=None)
    parser.add_argument("--real-rebased-preview", default=None)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    payload = HoldoutReviewDashboardBuilder().build(
        real_validation_path=Path(args.real_validation),
        demo_validation_path=Path(args.demo_validation),
        real_workbook_manifest_path=Path(args.real_workbook_manifest),
        demo_workbook_manifest_path=Path(args.demo_workbook_manifest),
        real_current_workbook_manifest_path=(
            Path(args.real_current_workbook_manifest)
            if args.real_current_workbook_manifest
            else None
        ),
        real_rebased_validation_path=Path(args.real_rebased_validation)
        if args.real_rebased_validation
        else None,
        real_cleanup_queue_manifest_path=(
            Path(args.real_cleanup_queue_manifest) if args.real_cleanup_queue_manifest else None
        ),
        real_cleanup_suggestion_manifest_path=(
            Path(args.real_cleanup_suggestion_manifest)
            if args.real_cleanup_suggestion_manifest
            else None
        ),
        real_sync_report_path=Path(args.real_sync_report) if args.real_sync_report else None,
        real_rebased_preview_path=Path(args.real_rebased_preview)
        if args.real_rebased_preview
        else None,
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
