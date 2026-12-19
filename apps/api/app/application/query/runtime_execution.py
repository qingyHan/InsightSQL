from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from app.core.errors import DomainError
from app.infrastructure.events.query_event_broker import query_event_broker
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

ExecuteDraftCallback = Callable[
    [Any, SemanticConfig, SqlDraft],
    ExecutionResult,
]
RepairCallback = Callable[
    [
        Any,
        SemanticConfig,
        StructuredQueryRequest,
        QueryPlan,
        SqlDraft,
        ExecutionResult,
        str,
    ],
    ExecutionResult | None,
]
PrecheckCallback = Callable[[QueryPlan, SqlDraft], ExecutionResult | None]
CoerceExecutionResultCallback = Callable[[Any], ExecutionResult]


class RuntimeExecutionService:
    """Runs SQL drafts and coordinates runtime repair attempts."""

    def execute_with_repair(
        self,
        *,
        session_id: str,
        datasource: Any,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        draft: SqlDraft,
        execute_draft: ExecuteDraftCallback,
        attempt_repair: RepairCallback,
        build_precheck_failure: PrecheckCallback,
        coerce_execution_result: CoerceExecutionResultCallback,
    ) -> ExecutionResult:
        precheck_failure = build_precheck_failure(plan, draft)
        if precheck_failure is not None:
            self._publish_execution_event(
                session_id,
                "execution_precheck_failed",
                precheck_failure,
            )
            repaired_result = attempt_repair(
                datasource,
                semantic,
                request,
                plan,
                draft,
                precheck_failure,
                "execution_precheck",
            )
            if repaired_result is not None:
                return repaired_result
            return precheck_failure
        try:
            result = execute_draft(datasource, semantic, draft)
            if result.error_type == ExecutionErrorType.EMPTY_RESULT:
                self._publish_execution_event(session_id, "execution_empty_result", result)
                repaired_result = attempt_repair(
                    datasource,
                    semantic,
                    request,
                    plan,
                    draft,
                    result,
                    "empty_result",
                )
                if repaired_result is not None:
                    return repaired_result
            return result
        except HTTPException as exc:
            failure = coerce_execution_result(
                exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
            )
            self._publish_execution_event(session_id, "execution_failed", failure)
            repaired_result = attempt_repair(
                datasource,
                semantic,
                request,
                plan,
                draft,
                failure,
                "error",
            )
            if repaired_result is not None:
                return repaired_result
            return failure
        except DomainError as exc:
            failure = coerce_execution_result(
                exc.detail if isinstance(exc.detail, dict) else {"message": exc.message}
            )
            self._publish_execution_event(session_id, "execution_failed", failure)
            repaired_result = attempt_repair(
                datasource,
                semantic,
                request,
                plan,
                draft,
                failure,
                "error",
            )
            if repaired_result is not None:
                return repaired_result
            return failure

    @staticmethod
    def _publish_execution_event(
        session_id: str,
        event_type: str,
        result: ExecutionResult,
    ) -> None:
        query_event_broker.publish(
            session_id,
            {
                "event_type": event_type,
                "session_id": session_id,
                "timestamp": datetime.now(UTC).isoformat(),
                "payload": result.model_dump(mode="json"),
            },
        )
