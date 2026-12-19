from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.repair_taxonomy_service import SQLRepairTaxonomyService
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    SqlDraft,
)


class SQLRepairAttemptPayloadAssembler:
    """Build outward-facing repair attempt payloads.

    The repair loop decides *whether* and *how* to retry. This assembler owns
    the stable observability envelope consumed by frontend diagnostics and
    evaluation reporting.
    """

    def __init__(
        self,
        *,
        repair_artifact_service: SQLRepairArtifactService | None = None,
        repair_taxonomy_service: SQLRepairTaxonomyService | None = None,
    ) -> None:
        self.repair_artifact_service = repair_artifact_service or SQLRepairArtifactService()
        self.repair_taxonomy_service = repair_taxonomy_service or SQLRepairTaxonomyService()

    def build_attempt_payload(
        self,
        *,
        attempt_no: int,
        strategy: str,
        status: str,
        trigger: str = "runtime",
        reason: str | None = None,
        error_type: ExecutionErrorType | None = None,
        message: str | None = None,
        failed_sql: str | None = None,
        draft: SqlDraft | None = None,
        repository_recall: dict[str, Any] | None = None,
        artifact_summary: dict[str, Any] | None = None,
        window_failure_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "attempt_no": attempt_no,
            "strategy": strategy,
            "categories": self.repair_artifact_service.classify_strategy_categories(strategy),
            "status": status,
            "trigger": trigger,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        if reason:
            payload["reason"] = reason
        if error_type is not None:
            payload["error_type"] = error_type
        if message:
            payload["message"] = message
        if failed_sql:
            payload["before_sql"] = failed_sql
        if draft is not None:
            payload["draft"] = draft.model_dump(mode="json")
            payload["after_sql"] = self._first_step_sql(draft)
        if isinstance(artifact_summary, dict):
            payload.update(artifact_summary)
        if isinstance(window_failure_context, dict):
            payload["window_failure_diagnostics"] = window_failure_context
        if isinstance(repository_recall, dict) and repository_recall.get("match_mode") not in {
            None,
            "none",
        }:
            payload["repository_recall"] = {
                "match_mode": repository_recall.get("match_mode"),
                "candidate_count": int(repository_recall.get("candidate_count") or 0),
                "selected_entry_ids": list(repository_recall.get("selected_entry_ids") or []),
                "suggested_categories": list(repository_recall.get("suggested_categories") or []),
                "safety_filtered_count": int(repository_recall.get("safety_filtered_count") or 0),
            }
        payload = self.attach_repair_taxonomy(
            payload,
            error_type=error_type,
            message=message or reason,
        )
        return self.attach_unified_attempt_contract(payload)

    def attach_repair_taxonomy(
        self,
        payload: dict[str, Any],
        *,
        error_type: ExecutionErrorType | str | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        payload["repair_taxonomy"] = self.repair_taxonomy_service.build_attempt_taxonomy(
            attempt=payload,
            error_type=error_type or payload.get("error_type"),
            message=message or payload.get("message") or payload.get("reason"),
        )
        return payload

    def attach_unified_attempt_contract(self, payload: dict[str, Any]) -> dict[str, Any]:
        success = str(payload.get("status") or "").lower() in {
            "success",
            "succeeded",
            "recovered",
        }
        taxonomy = payload.get("repair_taxonomy") if isinstance(payload.get("repair_taxonomy"), dict) else {}
        failure = taxonomy.get("failure", {}) if isinstance(taxonomy, dict) else {}
        repair = taxonomy.get("repair", {}) if isinstance(taxonomy, dict) else {}
        repair_categories = repair.get("categories") if isinstance(repair, dict) else []
        categories = payload.get("categories") if isinstance(payload.get("categories"), list) else []
        payload.setdefault(
            "category",
            str(repair_categories[0])
            if isinstance(repair_categories, list) and repair_categories
            else str(categories[0])
            if categories
            else str(failure.get("family"))
            if isinstance(failure, dict) and failure.get("family")
            else "unknown",
        )
        payload.setdefault("success", success)
        payload.setdefault("hint", payload.get("strategy") or payload.get("reason") or payload.get("message") or "")
        payload.setdefault("confidence", 0.8 if success else 0.4)
        payload.setdefault(
            "error_source",
            str(failure.get("family"))
            if isinstance(failure, dict) and failure.get("family")
            else str(payload.get("error_type") or payload.get("category") or "unknown"),
        )
        return payload

    def _first_step_sql(self, draft: SqlDraft) -> str | None:
        for step in draft.steps:
            if step.sql:
                return step.sql
        return None
