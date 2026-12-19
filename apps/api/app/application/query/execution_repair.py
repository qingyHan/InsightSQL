from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from app.infrastructure.events.query_event_broker import query_event_broker
from app.models.enums import AuditEntityType
from app.query_runtime import PipelineStage, PipelineStageStatus, publish_pipeline_stage_event

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.application.audit.service import AuditService
    from app.application.planning.service import PlanningService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.sql.correction_repository import CorrectionRepositoryService
    from app.application.sql.repair_service import SQLRepairService
    from app.core.request_context import RequestContext
    from app.models.db import QuerySessionModel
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


@dataclass
class QueryExecutionRepairHandler:
    settings: Any
    repair_service: SQLRepairService
    correction_repository_service: CorrectionRepositoryService
    planning_service: PlanningService
    repair_attempt_service: SessionRepairAttemptService
    audit_service: AuditService

    def attempt_and_apply_repair(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        datasource: Any,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        draft: SqlDraft,
        failure: ExecutionResult,
        *,
        trigger: str,
    ) -> ExecutionResult | None:
        repaired_draft, repaired_result, attempts = self.repair_service.attempt_repair(
            datasource,
            semantic,
            request,
            plan,
            session.grounded_context_json or {},
            draft,
            failure,
            db=db,
            tenant_id=session.tenant_id,
            row_limit=self.settings.max_rows,
            prior_attempt_count=self.repair_attempt_service.count_attempts(db, session.id),
        )
        if attempts:
            merged_attempts = self.repair_attempt_service.append_attempts(db, session, attempts)
            self._publish_repair_attempts(
                session.id,
                trigger=trigger,
                attempts=attempts,
                merged_attempts=merged_attempts,
                recovered=repaired_draft is not None and repaired_result is not None,
            )
        if repaired_draft is not None and repaired_result is not None:
            self._record_successful_repair(
                db,
                session,
                actor,
                semantic,
                request,
                plan,
                repaired_draft,
                repaired_result,
                attempts,
                failure,
                trigger=trigger,
            )
            return repaired_result
        return None

    def _publish_repair_attempts(
        self,
        session_id: str,
        *,
        trigger: str,
        attempts: list[dict[str, Any]],
        merged_attempts: list[dict[str, Any]],
        recovered: bool,
    ) -> None:
        publish_pipeline_stage_event(
            session_id,
            stage=PipelineStage.REPAIR,
            status=PipelineStageStatus.SUCCEEDED if recovered else PipelineStageStatus.FAILED,
            module="sql_repair",
            message="运行时修复完成" if recovered else "运行时修复未恢复执行",
            summary={
                "trigger": trigger,
                "attempt_count": len(attempts),
                "final_strategy": attempts[-1].get("strategy"),
            },
            repair_hints=attempts,
        )
        query_event_broker.publish(
            session_id,
            {
                "event_type": "repair_attempts_updated",
                "session_id": session_id,
                "timestamp": datetime.now(UTC).isoformat(),
                "payload": {"attempts": merged_attempts},
            },
        )

    def _record_successful_repair(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        repaired_draft: SqlDraft,
        repaired_result: ExecutionResult,
        attempts: list[dict[str, Any]],
        failure: ExecutionResult,
        *,
        trigger: str,
    ) -> None:
        self.correction_repository_service.record_successful_attempts(
            db,
            session,
            attempts,
            failure=failure,
        )
        self.planning_service.collect_execution_feedback(
            session_id=session.id,
            request=request,
            grounded_context=session.grounded_context_json or {},
            original_plan=plan,
            repair_attempts=attempts,
            final_draft=repaired_draft,
            final_result=repaired_result,
        )
        grounded_context = dict(session.grounded_context_json or {})
        self.planning_service.refresh_logical_plan_analysis(
            request,
            grounded_context,
            plan,
            semantic,
            repaired_draft,
        )
        grounded_context["planning_risk_flags"] = self.planning_service.build_planning_risk_flags(
            request,
            grounded_context,
            plan,
        )
        session.grounded_context_json = grounded_context
        session.query_plan_json = plan.model_dump(mode="json")
        session.sql_draft_json = repaired_draft.model_dump(mode="json")
        self.audit_service.append_session_event(
            session,
            actor,
            "execution_repaired",
            {
                "attempts": len(attempts),
                "final_strategy": attempts[-1].get("strategy") if attempts else None,
            },
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.execution_repaired",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"attempts": len(attempts), "trigger": trigger},
        )
