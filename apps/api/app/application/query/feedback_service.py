from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.query.session_lifecycle import SessionLifecycleService
from app.application.query.session_projection import SessionProjectionService
from app.application.query.session_repair_attempts import SessionRepairAttemptService
from app.application.query.trusted_observability import build_trusted_observability_summary
from app.application.result.session_result_dataset import SessionResultDatasetService
from app.core.config import Settings
from app.core.request_context import RequestContext
from app.infrastructure.events.query_event_broker import query_event_broker
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.db import QuerySessionFeedbackModel, QuerySessionModel
from app.models.enums import AuditEntityType
from app.models.query_session_schemas import (
    QuerySessionFeedbackCreate,
    QuerySessionFeedbackRead,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.query.feedback_impact import FeedbackImpactService
    from app.application.semantic.service import SemanticService


class QueryFeedbackService:
    """Owns session feedback read/write concerns and trace assembly."""

    def __init__(
        self,
        *,
        settings: Settings,
        audit_service: AuditService,
        lifecycle_service: SessionLifecycleService,
        projection_service: SessionProjectionService,
        semantic_service: SemanticService,
        feedback_impact_service: FeedbackImpactService,
        session_result_dataset_service: SessionResultDatasetService,
        repair_attempt_service: SessionRepairAttemptService,
    ) -> None:
        self.settings = settings
        self.audit_service = audit_service
        self.lifecycle_service = lifecycle_service
        self.projection_service = projection_service
        self.semantic_service = semantic_service
        self.feedback_impact_service = feedback_impact_service
        self.session_result_dataset_service = session_result_dataset_service
        self.repair_attempt_service = repair_attempt_service

    def list_feedback(
        self,
        db: Session,
        session_id: str,
        actor: RequestContext,
    ) -> list[QuerySessionFeedbackRead]:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        return self.list_feedback_for_session(db, session)

    def list_feedback_for_session(
        self,
        db: Session,
        session: QuerySessionModel,
    ) -> list[QuerySessionFeedbackRead]:
        feedback_entries = (
            db.query(QuerySessionFeedbackModel)
            .filter(QuerySessionFeedbackModel.session_id == session.id)
            .order_by(QuerySessionFeedbackModel.created_at.desc())
            .all()
        )
        return [self.projection_service.serialize_feedback(item) for item in feedback_entries]

    def submit_feedback(
        self,
        db: Session,
        session_id: str,
        payload: QuerySessionFeedbackCreate,
        actor: RequestContext,
    ) -> QuerySessionFeedbackRead:
        session = self.lifecycle_service.get_session(db, session_id, actor=actor)
        feedback = QuerySessionFeedbackModel(
            tenant_id=session.tenant_id,
            session_id=session.id,
            actor_user_id=actor.user_id,
            actor_role=actor.user_role.value,
            feedback_type=payload.feedback_type,
            helpful=payload.helpful,
            rating=payload.rating,
            comment=payload.comment,
            tags_json=list(payload.tags),
            ui_context_json=dict(payload.ui_context) if payload.ui_context else {},
            trace_json=self._build_feedback_trace(db, session),
        )
        db.add(feedback)
        db.flush()
        self.audit_service.append_session_event(
            session,
            actor,
            "feedback_submitted",
            {
                "feedback_id": feedback.id,
                "feedback_type": payload.feedback_type,
                "helpful": payload.helpful,
                "rating": payload.rating,
            },
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.feedback_submitted",
            AuditEntityType.QUERY_FEEDBACK,
            feedback.id,
            datasource_id=session.datasource_id,
            detail={
                "session_id": session.id,
                "feedback_type": payload.feedback_type,
                "helpful": payload.helpful,
                "rating": payload.rating,
                "tags": list(payload.tags),
            },
        )
        query_event_broker.publish(
            session.id,
            {
                "event_type": "feedback_submitted",
                "session_id": session.id,
                "timestamp": datetime.now(UTC).isoformat(),
                "payload": {
                    "feedback_type": payload.feedback_type,
                    "helpful": payload.helpful,
                    "rating": payload.rating,
                },
            },
        )
        db.commit()
        db.refresh(feedback)
        return self.projection_service.serialize_feedback(feedback)

    def build_feedback_trace(self, db: Session, session: QuerySessionModel) -> dict[str, Any]:
        return self._build_feedback_trace(db, session)

    def _build_feedback_trace(self, db: Session, session: QuerySessionModel) -> dict[str, Any]:
        audit_events = self.audit_service.load_session_events(db, session)
        understanding_trace = self.projection_service.latest_audit_payload(
            audit_events,
            "llm_understanding_used",
        )
        if not isinstance(understanding_trace, dict):
            understanding_trace = {}
        insight_trace = self.projection_service.latest_audit_payload(
            audit_events,
            "llm_insight_used",
        )
        if not isinstance(insight_trace, dict):
            insight_trace = {}
        repair_attempts = self.repair_attempt_service.load_attempts(db, session)
        normalized_repair_attempts = [
            self.projection_service.normalize_repair_attempt(attempt)
            for attempt in repair_attempts
        ]
        latest_repair = normalized_repair_attempts[-1] if normalized_repair_attempts else {}
        trace_events = self.projection_service.build_trace_events(session, audit_events)
        execution_result_payload = (
            self.session_result_dataset_service.load_execution_result_payload(db, session)
        )
        semantic = self.semantic_service.get_config(db, session.datasource_id)
        semantic_context = self.projection_service.build_semantic_context(
            session,
            semantic,
            session.structured_request_json or {},
            session.grounded_context_json or {},
        )
        safety_decisions = self.projection_service.build_safety_decisions(
            audit_events,
            execution_result_payload,
        )
        trusted_observability_summary = self._build_trusted_observability_summary(
            session=session,
            trace_events=trace_events,
            semantic_context=semantic_context,
            safety_decisions=safety_decisions,
            repair_attempts=normalized_repair_attempts,
        )
        feedback_impact_summary = self.feedback_impact_service.build_feedback_trace_summary(
            audit_events,
            understanding_trace=understanding_trace,
        )
        result_quality_summary = self._build_result_quality_trace_summary(
            session.follow_up_context_json or {}
        )
        return {
            "runtime_backend": self.settings.normalized_llm_backend(),
            "understanding_trace": understanding_trace,
            "insight_trace": insight_trace,
            "trace_events": trace_events,
            "semantic_context": semantic_context or {},
            "sql_draft": session.sql_draft_json or {},
            "safety_decisions": safety_decisions,
            "repair_attempts": normalized_repair_attempts,
            "trusted_observability_summary": trusted_observability_summary,
            "feedback_impact_summary": feedback_impact_summary,
            "result_quality_summary": result_quality_summary,
            "provider_summary": {
                "understanding_provider": understanding_trace.get("provider"),
                "understanding_model": understanding_trace.get("model"),
                "understanding_used_fallback": bool(
                    understanding_trace.get("used_fallback", False)
                ),
                "insight_provider": insight_trace.get("provider"),
                "insight_model": insight_trace.get("model"),
                "insight_used_fallback": bool(insight_trace.get("used_fallback", False)),
            },
            "repair_summary": {
                "repair_attempt_count": len(normalized_repair_attempts),
                "latest_repair_status": latest_repair.get("status"),
                "latest_repair_trigger": latest_repair.get("trigger"),
                "latest_repair_categories": latest_repair.get("categories", []),
                "latest_repair_error_type": latest_repair.get("error_type"),
            },
            "execution_summary": {
                "session_status": session.status,
                "approval_status": session.approval_status,
                "execution_status": (session.execution_result_json or {}).get("status"),
                "dataset_count": self.session_result_dataset_service.dataset_count_from_payload(
                    session.execution_result_json or {}
                ),
                "chart_count": len(session.chart_specs_json or []),
            },
            "session_status": session.status,
            "approval_status": session.approval_status,
        }

    def _build_trusted_observability_summary(
        self,
        *,
        session: QuerySessionModel,
        trace_events: list[dict[str, Any]],
        semantic_context: dict[str, Any] | None,
        safety_decisions: list[dict[str, Any]],
        repair_attempts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        grounded_context = session.grounded_context_json or {}
        return build_trusted_observability_summary(
            trace_events=trace_events,
            semantic_context=semantic_context,
            safety_decisions=safety_decisions,
            repair_attempts=repair_attempts,
            grounded_context=grounded_context,
            sql_draft=session.sql_draft_json or {},
        )

    def _build_result_quality_trace_summary(
        self, follow_up_context: dict[str, Any]
    ) -> dict[str, Any]:
        result_quality = self._read_mapping(follow_up_context.get("result_quality"))
        visualization = self._read_mapping(result_quality.get("visualization"))
        insight = self._read_mapping(result_quality.get("insight"))
        warning_codes = sorted(
            set(
                self._read_string_list(visualization.get("warning_codes"))
                + self._read_string_list(insight.get("warning_codes"))
            )
        )
        visualization_status = self._read_string(visualization.get("coverage_status"))
        insight_status = self._read_string(insight.get("coverage_status"))
        warning_labels = [
            RESULT_QUALITY_WARNING_LABELS.get(code, code) for code in warning_codes
        ]
        return {
            "observed": bool(visualization or insight),
            "needs_review": bool(
                warning_codes
                or visualization_status == "needs_review"
                or insight_status == "needs_review"
            ),
            "warning_codes": warning_codes,
            "warning_labels": warning_labels,
            "visualization_coverage_status": visualization_status,
            "insight_coverage_status": insight_status,
        }

    @staticmethod
    def _read_mapping(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _read_string(value: Any) -> str | None:
        return value.strip() if isinstance(value, str) and value.strip() else None

    @staticmethod
    def _read_string_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]
