from __future__ import annotations

from typing import Any, cast

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.application.execution.service import ExecutionService
from app.application.sql.attempt_payload import SQLRepairAttemptPayloadAssembler
from app.application.sql.baseline_preparer import SQLRepairBaselinePreparer
from app.application.sql.generator_service import SQLGeneratorService
from app.application.sql.runtime_attempts import SQLRepairRuntimeAttemptRecorder
from app.application.sql.runtime_drafts import SQLRepairRuntimeDraftBuilder
from app.application.sql.runtime_state import SQLRepairRuntimeStateTracker
from app.application.sql.step_patch_service import SQLDraftStepPatchService
from app.application.sql.strategy_application import SQLRepairStrategyApplicationService
from app.core.errors import DomainError
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.models.db import DatasourceModel
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairRuntimeLoopExecutor:
    """Execute runtime SQL repair retries after an execution failure."""

    MAX_ATTEMPTS_BY_ERROR_TYPE = {
        ExecutionErrorType.SYNTAX_ERROR: 2,
        ExecutionErrorType.OBJECT_NOT_FOUND: 3,
        ExecutionErrorType.EMPTY_RESULT: 4,
        ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT: 2,
        ExecutionErrorType.UNREASONABLE_RESULT: 3,
        ExecutionErrorType.PERMISSION_DENIED: 1,
        ExecutionErrorType.TIMEOUT: 1,
        ExecutionErrorType.UNKNOWN: 2,
    }
    MAX_TOTAL_REPAIR_BUDGET = 8

    def __init__(
        self,
        *,
        baseline_preparer: SQLRepairBaselinePreparer,
        repair_artifact_service: SQLRepairArtifactService,
        strategy_application: SQLRepairStrategyApplicationService,
        step_patch_service: SQLDraftStepPatchService,
        sql_generator: SQLGeneratorService,
        role_scope_repair_policy: SQLRoleScopeRepairPolicy,
        attempt_payload_assembler: SQLRepairAttemptPayloadAssembler,
        execution_service: ExecutionService,
    ) -> None:
        self.baseline_preparer = baseline_preparer
        self.repair_artifact_service = repair_artifact_service
        self.strategy_application = strategy_application
        self.step_patch_service = step_patch_service
        self.sql_generator = sql_generator
        self.role_scope_repair_policy = role_scope_repair_policy
        self.attempt_payload_assembler = attempt_payload_assembler
        self.execution_service = execution_service
        self.attempt_recorder = SQLRepairRuntimeAttemptRecorder(
            repair_artifact_service=self.repair_artifact_service,
            role_scope_repair_policy=self.role_scope_repair_policy,
            attempt_payload_assembler=self.attempt_payload_assembler,
        )
        self.draft_builder = SQLRepairRuntimeDraftBuilder(
            step_patch_service=self.step_patch_service,
            sql_generator=self.sql_generator,
        )
        self.correction_repository_service: Any | None = None

    def attach_correction_repository_service(self, correction_repository_service: Any) -> None:
        self.correction_repository_service = correction_repository_service

    def attempt_repair(
        self,
        datasource: DatasourceModel,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        failure: ExecutionResult,
        *,
        db: Session | None = None,
        tenant_id: str | None = None,
        row_limit: int,
        max_attempts: int | None = None,
        prior_attempt_count: int = 0,
    ) -> tuple[SqlDraft | None, ExecutionResult | None, list[dict[str, Any]]]:
        attempts: list[dict[str, Any]] = []
        current_failure = failure
        (
            current_request,
            prepared_plan,
            current_semantic,
            prepared_draft,
            _prepared_strategies,
            _,
            _,
        ) = self.baseline_preparer.prepare(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )
        current_plan = prepared_plan
        current_draft = prepared_draft
        baseline_request = current_request.model_copy(deep=True)
        state_tracker = SQLRepairRuntimeStateTracker(
            repair_artifact_service=self.repair_artifact_service,
            initial_request=current_request,
            initial_semantic=current_semantic,
            initial_draft=current_draft,
        )

        if max_attempts is None:
            max_attempts = self.MAX_ATTEMPTS_BY_ERROR_TYPE.get(
                failure.error_type or ExecutionErrorType.UNKNOWN, 3
            )

        remaining_budget = max(0, self.MAX_TOTAL_REPAIR_BUDGET - prior_attempt_count)
        effective_max = min(max_attempts, remaining_budget)
        if effective_max <= 0:
            return None, None, []

        for attempt_no in range(1, effective_max + 1):
            window_failure_context = self.repair_artifact_service.detect_window_failure_context(
                current_failure, current_request
            )
            active_understanding_guardrails = (
                self.repair_artifact_service.collect_understanding_guardrails(current_draft)
            )
            strategy_grounded_context = grounded_context
            if active_understanding_guardrails:
                strategy_grounded_context = {
                    **grounded_context,
                    "_active_understanding_guardrails": active_understanding_guardrails,
                }
            repository_recall = self.build_repository_recall(
                db=db,
                tenant_id=tenant_id,
                datasource=datasource,
                request=current_request,
                failure=current_failure,
            )
            repaired_request, repaired_semantic, strategy = self.strategy_application.apply(
                datasource,
                current_request,
                current_semantic,
                strategy_grounded_context,
                current_failure,
                attempt_no,
                repository_recall=repository_recall,
                baseline_request=baseline_request,
            )
            allow_same_state_regeneration = (
                current_failure.error_type == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
            )
            if (
                state_tracker.has_seen_repair_state(repaired_request, repaired_semantic)
                and not allow_same_state_regeneration
            ):
                attempts.append(
                    self.attempt_recorder.build_same_state_skipped(
                        attempt_no=attempt_no,
                        strategy=strategy,
                        current_request=current_request,
                        repaired_request=repaired_request,
                        current_semantic=current_semantic,
                        repaired_semantic=repaired_semantic,
                        current_plan=current_plan,
                        current_draft=current_draft,
                        repository_recall=repository_recall,
                        window_failure_context=window_failure_context,
                    )
                )
                current_request = repaired_request
                current_semantic = repaired_semantic
                continue
            state_tracker.remember_repair_state(repaired_request, repaired_semantic)
            repaired_draft, strategy = self.draft_builder.build(
                repaired_request=repaired_request,
                repaired_semantic=repaired_semantic,
                current_plan=current_plan,
                grounded_context=grounded_context,
                current_draft=current_draft,
                current_failure=current_failure,
                strategy=strategy,
                row_limit=row_limit,
            )
            if state_tracker.has_seen_draft(repaired_draft):
                attempts.append(
                    self.attempt_recorder.build_duplicate_draft_skipped(
                        attempt_no=attempt_no,
                        strategy=strategy,
                        current_request=current_request,
                        repaired_request=repaired_request,
                        current_semantic=current_semantic,
                        repaired_semantic=repaired_semantic,
                        current_plan=current_plan,
                        current_draft=current_draft,
                        repaired_draft=repaired_draft,
                        grounded_context=grounded_context,
                        repository_recall=repository_recall,
                        window_failure_context=window_failure_context,
                    )
                )
                current_request = repaired_request
                current_semantic = repaired_semantic
                continue
            state_tracker.remember_draft(repaired_draft)
            try:
                result = self.execute_repaired_draft(
                    datasource,
                    repaired_semantic,
                    repaired_draft,
                    grounded_context=grounded_context,
                )
                if result.error_type == ExecutionErrorType.EMPTY_RESULT:
                    current_request = repaired_request
                    current_semantic = repaired_semantic
                    current_failure = result
                    attempts.append(
                        self.attempt_recorder.build_empty_result_failed(
                            attempt_no=attempt_no,
                            strategy=strategy,
                            current_request=current_request,
                            repaired_request=repaired_request,
                            current_semantic=current_semantic,
                            repaired_semantic=repaired_semantic,
                            current_plan=current_plan,
                            current_draft=current_draft,
                            repaired_draft=repaired_draft,
                            grounded_context=grounded_context,
                            repository_recall=repository_recall,
                            window_failure_context=window_failure_context,
                            error_type=result.error_type,
                        )
                    )
                    current_draft = repaired_draft
                    continue
                attempts.append(
                    self.attempt_recorder.build_succeeded(
                        attempt_no=attempt_no,
                        strategy=strategy,
                        current_request=current_request,
                        repaired_request=repaired_request,
                        current_semantic=current_semantic,
                        repaired_semantic=repaired_semantic,
                        current_plan=current_plan,
                        current_draft=current_draft,
                        repaired_draft=repaired_draft,
                        grounded_context=grounded_context,
                        repository_recall=repository_recall,
                        window_failure_context=window_failure_context,
                    )
                )
                return repaired_draft, result, attempts
            except (HTTPException, DomainError) as exc:
                detail = exc.detail if isinstance(getattr(exc, "detail", None), dict) else None
                message = getattr(exc, "message", None) or str(getattr(exc, "detail", exc))
                payload = detail if detail is not None else {"status": "failed", "message": message}
                current_request = repaired_request
                current_semantic = repaired_semantic
                current_failure = ExecutionResult.model_validate(payload)
                attempts.append(
                    self.attempt_recorder.build_execution_failed(
                        attempt_no=attempt_no,
                        strategy=strategy,
                        current_request=current_request,
                        repaired_request=repaired_request,
                        current_semantic=current_semantic,
                        repaired_semantic=repaired_semantic,
                        current_plan=current_plan,
                        current_draft=current_draft,
                        repaired_draft=repaired_draft,
                        grounded_context=grounded_context,
                        repository_recall=repository_recall,
                        window_failure_context=window_failure_context,
                        error_type=current_failure.error_type,
                        message=current_failure.message,
                    )
                )
                current_draft = repaired_draft

        return None, None, attempts

    def build_repository_recall(
        self,
        *,
        db: Session | None,
        tenant_id: str | None,
        datasource: Any,
        request: StructuredQueryRequest,
        failure: ExecutionResult,
    ) -> dict[str, Any]:
        if (
            db is None
            or not tenant_id
            or self.correction_repository_service is None
            or failure.error_type is None
        ):
            return {
                "match_mode": "none",
                "candidate_count": 0,
                "selected_entry_ids": [],
                "suggested_categories": [],
            }
        datasource_id = getattr(datasource, "id", None)
        if not datasource_id:
            return {
                "match_mode": "none",
                "candidate_count": 0,
                "selected_entry_ids": [],
                "suggested_categories": [],
            }
        return cast(
            dict[str, Any],
            self.correction_repository_service.recall_strategy_categories(
                db,
                tenant_id=tenant_id,
                datasource_id=str(datasource_id),
                trigger="runtime",
                request_payload=request.model_dump(mode="json"),
                failure=failure,
            ),
        )

    def execute_repaired_draft(
        self,
        datasource: Any,
        semantic: SemanticConfig,
        draft: SqlDraft,
        *,
        grounded_context: dict[str, Any],
    ) -> ExecutionResult:
        try:
            return self.execution_service.execute(
                datasource,
                semantic,
                draft,
                grounded_context=grounded_context,
            )
        except TypeError as exc:
            if "grounded_context" not in str(exc):
                raise
            return self.execution_service.execute(datasource, semantic, draft)
