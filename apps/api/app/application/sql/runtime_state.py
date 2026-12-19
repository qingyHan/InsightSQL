from __future__ import annotations

from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.query_contracts import (
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairRuntimeStateTracker:
    """Track runtime repair state signatures used to skip duplicate retry paths."""

    def __init__(
        self,
        *,
        repair_artifact_service: SQLRepairArtifactService,
        initial_request: StructuredQueryRequest,
        initial_semantic: SemanticConfig,
        initial_draft: SqlDraft,
    ) -> None:
        self.repair_artifact_service = repair_artifact_service
        self._seen_draft_signatures = {
            self.repair_artifact_service.draft_signature(initial_draft)
        }
        self._seen_repair_state_signatures = {
            self.repair_artifact_service.repair_state_signature(
                initial_request, initial_semantic
            )
        }

    def has_seen_repair_state(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> bool:
        return self.repair_artifact_service.repair_state_signature(
            request, semantic
        ) in self._seen_repair_state_signatures

    def remember_repair_state(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> None:
        self._seen_repair_state_signatures.add(
            self.repair_artifact_service.repair_state_signature(request, semantic)
        )

    def has_seen_draft(self, draft: SqlDraft) -> bool:
        return (
            self.repair_artifact_service.draft_signature(draft)
            in self._seen_draft_signatures
        )

    def remember_draft(self, draft: SqlDraft) -> None:
        self._seen_draft_signatures.add(self.repair_artifact_service.draft_signature(draft))
