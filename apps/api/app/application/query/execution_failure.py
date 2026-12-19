from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.models.db import QuerySessionModel
from app.models.enums import ApprovalStatus, AuditEntityType, QuerySessionStatus
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.domain.execution import RuntimeClarificationService


@dataclass
class QueryExecutionFailureHandler:
    runtime_clarification_service: RuntimeClarificationService
    audit_service: AuditService
    lifecycle_service: SessionLifecycleService
    repair_attempt_service: SessionRepairAttemptService

    def handle_execution_failure(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        execution_result: ExecutionResult,
    ) -> None:
        clarification_questions = self.runtime_clarification_service.build_questions(
            request,
            semantic,
            session.grounded_context_json or {},
            execution_result,
            self.repair_attempt_service.load_attempts(db, session),
        )
        audit_events = self.audit_service.load_session_events(db, session)
        prior_repair_clarify_count = sum(
            1
            for event in audit_events
            if isinstance(event, dict) and event.get("action") == "repair_clarify_pending"
        )
        if clarification_questions and prior_repair_clarify_count < 2:
            self._enter_runtime_clarification(
                db,
                session,
                actor,
                execution_result,
                question_count=len(clarification_questions),
                round_number=prior_repair_clarify_count + 1,
            )
            session.clarification_questions = [
                question.model_dump(mode="json") for question in clarification_questions
            ]
            db.commit()
            return

        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.FAILED,
            actor,
            module="execution",
            note="执行失败且自动修复未成功",
        )
        self.audit_service.append_session_event(
            session,
            actor,
            "execution_failed",
            {"error_type": execution_result.error_type, "message": execution_result.message},
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.execution_failed",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={
                "error_type": execution_result.error_type,
                "message": execution_result.message or "",
                "repair_attempts": self.repair_attempt_service.count_attempts(db, session.id),
            },
        )
        db.commit()

    def _enter_runtime_clarification(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        execution_result: ExecutionResult,
        *,
        question_count: int,
        round_number: int,
    ) -> None:
        round_label = (
            "自动修复未成功，回退到结构化澄清"
            if round_number == 1
            else f"第 {round_number} 轮运行时澄清"
        )
        session.approval_status = ApprovalStatus.PENDING.value
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.CLARIFY_PENDING,
            actor,
            module="repair",
            note=round_label,
        )
        detail = {
            "error_type": execution_result.error_type,
            "question_count": question_count,
            "repair_attempts": self.repair_attempt_service.count_attempts(db, session.id),
            "round": round_number,
        }
        self.audit_service.append_session_event(
            session,
            actor,
            "repair_clarify_pending",
            detail,
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.repair_clarify_pending",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail=detail,
        )
