"""Current holdout review status derivation for training operations."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def derive_real_holdout_review_status(
    holdout_summary: Mapping[str, Any] | None,
) -> dict[str, Any]:
    summary = holdout_summary if isinstance(holdout_summary, Mapping) else {}
    current_fields = (
        "real_current_review_pool_candidate_count",
        "real_current_review_pool_pending_count",
        "real_current_review_pool_invalid_approved_count",
        "real_current_review_pool_evaluation_ready",
    )
    current_review_pool_available = any(field in summary for field in current_fields)

    historical_candidate_count = int(summary.get("real_candidate_count", 0) or 0)
    historical_pending_count = int(summary.get("real_pending_count", 0) or 0)
    historical_invalid_approved_count = int(summary.get("real_invalid_approved_count", 0) or 0)
    historical_evaluation_ready = bool(summary.get("real_evaluation_ready"))

    current_candidate_count = int(summary.get("real_current_review_pool_candidate_count", 0) or 0)
    current_pending_count = int(summary.get("real_current_review_pool_pending_count", 0) or 0)
    current_invalid_approved_count = int(
        summary.get("real_current_review_pool_invalid_approved_count", 0) or 0
    )
    current_evaluation_ready = bool(summary.get("real_current_review_pool_evaluation_ready"))

    effective_candidate_count = (
        current_candidate_count if current_review_pool_available else historical_candidate_count
    )
    effective_pending_count = (
        current_pending_count if current_review_pool_available else historical_pending_count
    )
    effective_invalid_approved_count = (
        current_invalid_approved_count
        if current_review_pool_available
        else historical_invalid_approved_count
    )
    effective_evaluation_ready = (
        current_evaluation_ready if current_review_pool_available else historical_evaluation_ready
    )

    sync_orphaned_review_count = int(summary.get("real_sync_orphaned_review_count", 0) or 0)
    rebased_orphaned_review_count = int(
        summary.get("real_rebased_orphaned_review_count", 0) or 0
    )
    unarchived_orphaned_review_count = int(
        summary.get(
            "real_unarchived_orphaned_review_count",
            max(0, sync_orphaned_review_count - rebased_orphaned_review_count),
        )
        or 0
    )
    orphaned_review_archive_clear = bool(
        summary.get(
            "real_orphaned_review_archive_clear",
            unarchived_orphaned_review_count == 0,
        )
    )

    return {
        "current_review_pool_available": current_review_pool_available,
        "historical_candidate_count": historical_candidate_count,
        "historical_pending_count": historical_pending_count,
        "historical_invalid_approved_count": historical_invalid_approved_count,
        "historical_evaluation_ready": historical_evaluation_ready,
        "current_candidate_count": current_candidate_count,
        "current_pending_count": current_pending_count,
        "current_invalid_approved_count": current_invalid_approved_count,
        "current_evaluation_ready": current_evaluation_ready,
        "cleanup_queue_count": int(summary.get("real_cleanup_queue_count", 0) or 0),
        "cleanup_queue_unique_question_count": int(
            summary.get("real_cleanup_queue_unique_question_count", 0) or 0
        ),
        "cleanup_queue_pending_count": int(summary.get("real_cleanup_queue_pending_count", 0) or 0),
        "cleanup_queue_resolved_count": int(
            summary.get("real_cleanup_queue_resolved_count", 0) or 0
        ),
        "cleanup_queue_excluded_count": int(
            summary.get("real_cleanup_queue_excluded_count", 0) or 0
        ),
        "cleanup_suggested_resolved_count": int(
            summary.get("real_cleanup_suggested_resolved_count", 0) or 0
        ),
        "cleanup_suggested_excluded_count": int(
            summary.get("real_cleanup_suggested_excluded_count", 0) or 0
        ),
        "cleanup_manual_review_count": int(summary.get("real_cleanup_manual_review_count", 0) or 0),
        "sync_conflict_overlap_count": int(summary.get("real_sync_conflict_overlap_count", 0) or 0),
        "sync_orphaned_review_count": sync_orphaned_review_count,
        "sync_new_candidate_count": int(summary.get("real_sync_new_candidate_count", 0) or 0),
        "rebased_candidate_count": int(summary.get("real_rebased_candidate_count", 0) or 0),
        "rebased_orphaned_review_count": rebased_orphaned_review_count,
        "unarchived_orphaned_review_count": unarchived_orphaned_review_count,
        "orphaned_review_archive_clear": orphaned_review_archive_clear,
        "effective_candidate_count": effective_candidate_count,
        "effective_pending_count": effective_pending_count,
        "effective_invalid_approved_count": effective_invalid_approved_count,
        "effective_evaluation_ready": effective_evaluation_ready,
    }
