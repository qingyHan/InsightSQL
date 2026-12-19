from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from app.infrastructure.events.query_event_broker import publish_trace_event, query_event_broker
from app.models.enums import ApprovalStatus, AuditEntityType, QuerySessionStatus
from app.query_runtime import (
    PipelineStage,
    PipelineStageStatus,
    publish_pipeline_stage_event,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.application.audit.service import AuditService
    from app.application.planning.service import PlanningService
    from app.application.query.feedback_impact import FeedbackImpactService
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.sql.correction_repository import CorrectionRepositoryService
    from app.application.sql.generator_service import SQLGeneratorService
    from app.application.sql.repair_service import SQLRepairService
    from app.application.understanding.feedback_adapter import UnderstandingFeedbackAdapter
    from app.application.understanding.service import UnderstandingService
    from app.core.config import Settings
    from app.core.request_context import RequestContext
    from app.domain.query.role_scope_policy import RoleScopePolicy
    from app.models.db import QuerySessionModel
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class QueryAnalysisOrchestrator:
    """Runs the understanding -> planning -> preflight pipeline for a session."""

    def __init__(
        self,
        *,
        settings: Settings,
        audit_service: AuditService,
        correction_repository_service: CorrectionRepositoryService,
        understanding_service: UnderstandingService,
        role_scope_policy: RoleScopePolicy,
        planning_service: PlanningService,
        sql_generator_service: SQLGeneratorService,
        repair_service: SQLRepairService,
        lifecycle_service: SessionLifecycleService,
        repair_attempt_service: SessionRepairAttemptService,
        understanding_feedback_adapter: UnderstandingFeedbackAdapter,
        feedback_impact_service: FeedbackImpactService,
    ) -> None:
        self.settings = settings
        self.audit_service = audit_service
        self.correction_repository_service = correction_repository_service
        self.understanding_service = understanding_service
        self.role_scope_policy = role_scope_policy
        self.planning_service = planning_service
        self.sql_generator_service = sql_generator_service
        self.repair_service = repair_service
        self.lifecycle_service = lifecycle_service
        self.repair_attempt_service = repair_attempt_service
        self.understanding_feedback_adapter = understanding_feedback_adapter
        self.feedback_impact_service = feedback_impact_service

    async def run_analysis(
        self,
        db: Session,
        session: QuerySessionModel,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        actor: RequestContext,
        overrides: dict[str, str] | None = None,
        parent_request: StructuredQueryRequest | None = None,
        follow_up_context: dict[str, Any] | None = None,
    ) -> None:
        timeout = self.settings.analysis_timeout_seconds
        try:
            await asyncio.wait_for(
                self._run_analysis_pipeline(
                    db,
                    session,
                    semantic,
                    snapshot,
                    actor=actor,
                    overrides=overrides,
                    parent_request=parent_request,
                    follow_up_context=follow_up_context,
                ),
                timeout=timeout,
            )
        except TimeoutError:
            logging.getLogger(__name__).error(
                "Analysis timeout after %ss for session %s",
                timeout,
                session.id,
            )
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.FAILED,
                actor,
                module="orchestrator",
                note=f"分析超时（{timeout}s），请简化查询后重试",
            )
            self.audit_service.append_session_event(
                session,
                actor,
                "analysis_timeout",
                {"timeout_seconds": timeout},
            )
            db.commit()

    async def _run_analysis_pipeline(
        self,
        db: Session,
        session: QuerySessionModel,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        *,
        actor: RequestContext,
        overrides: dict[str, str] | None = None,
        parent_request: StructuredQueryRequest | None = None,
        follow_up_context: dict[str, Any] | None = None,
    ) -> None:
        (
            request,
            summary,
            clarification_questions,
            understanding_trace,
        ) = await self.understanding_service.analyze(
            session.raw_question,
            semantic,
            snapshot,
            overrides=overrides,
            parent_request=parent_request,
            follow_up_context=follow_up_context,
            feedback_signal_builder=lambda request, clarification_questions: (
                self.understanding_feedback_adapter.build_signals(
                    db,
                    session=session,
                    request=request,
                    clarification_questions=clarification_questions,
                    overrides=overrides,
                    parent_request=parent_request,
                )
            ),
        )
        understanding_trace["feedback_impact"] = (
            self.feedback_impact_service.append_understanding_impact(
                session,
                actor,
                self.audit_service,
                understanding_trace.get("feedback_signal_trace"),
            )
        )
        request, applied_role_scopes = self.role_scope_policy.apply_request_scope(
            request,
            semantic,
            actor_role=actor.user_role.value,
            actor_user_id=actor.user_id,
        )
        applied_scope_filters = sum(
            len(applied_filters)
            for entry in applied_role_scopes
            if isinstance(applied_filters := entry.get("applied_filters"), list)
        )
        if applied_scope_filters:
            summary = self.understanding_service.build_summary(request)
        session.understanding_summary = summary
        session.structured_request_json = request.model_dump(mode="json")
        session.clarification_questions = [
            question.model_dump(mode="json") for question in clarification_questions
        ]
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.UNDERSTANDING,
            status=PipelineStageStatus.SUCCEEDED,
            module="understanding",
            message="结构化理解完成",
            summary={
                "intent_type": request.intent_type,
                "metric_count": len(request.metrics),
                "dimension_count": len(request.dimensions),
                "clarification_count": len(clarification_questions),
                "used_fallback": bool(understanding_trace.get("used_fallback")),
            },
            metrics={
                "slot_confidence_count": len(understanding_trace.get("slot_confidence", {}) or {}),
            },
        )
        self.audit_service.append_session_event(
            session, actor, "llm_understanding_used", understanding_trace
        )
        publish_trace_event(session.id, stage="understanding", trace=understanding_trace)
        self.audit_service.record(
            db,
            actor,
            "query_session.llm_understanding",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail=understanding_trace,
        )
        if applied_role_scopes:
            role_scope_detail = {
                "applied_filter_count": applied_scope_filters,
                "policies": applied_role_scopes,
            }
            publish_pipeline_stage_event(
                session.id,
                stage=PipelineStage.ROLE_SCOPE,
                status=PipelineStageStatus.SUCCEEDED,
                module="role_scope",
                message="角色范围已应用",
                summary=role_scope_detail,
            )
            self.audit_service.append_session_event(
                session, actor, "role_scope_applied", role_scope_detail
            )
            self.audit_service.record(
                db,
                actor,
                "query_session.role_scope_applied",
                AuditEntityType.QUERY_SESSION,
                session.id,
                datasource_id=session.datasource_id,
                detail=role_scope_detail,
            )

        if clarification_questions:
            session.approval_status = ApprovalStatus.PENDING.value
            self.lifecycle_service.transition_state(
                session,
                QuerySessionStatus.CLARIFY_PENDING,
                actor,
                module="understanding",
                note="存在关键歧义，等待澄清",
            )
            self.audit_service.append_session_event(
                session, actor, "clarify_pending", {"count": len(clarification_questions)}
            )
            self.audit_service.record(
                db,
                actor,
                "query_session.clarify_pending",
                AuditEntityType.QUERY_SESSION,
                session.id,
                datasource_id=session.datasource_id,
                detail={"question_count": len(clarification_questions)},
            )
            db.commit()
            return

        grounded_context = self.planning_service.ground_schema(
            session.raw_question, request, snapshot, semantic
        )
        grounded_context["role_scope_trace"] = applied_role_scopes
        grounded_context["grounding_evidence"] = self.planning_service.build_grounding_evidence(
            session.raw_question,
            request,
            semantic,
            grounded_context,
            role_scope_trace=applied_role_scopes,
        )
        grounded_context["understanding_slot_confidence"] = understanding_trace.get(
            "slot_confidence", {}
        )
        grounded_context["understanding_low_confidence_slots"] = [
            {
                "slot": slot,
                "score": details.get("score"),
                "reasons": details.get("reasons", []),
            }
            for slot, details in (understanding_trace.get("slot_confidence", {}) or {}).items()
            if isinstance(details, dict) and float(details.get("score", 0.99)) < 0.72
        ]
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.GROUNDING,
            status=PipelineStageStatus.SUCCEEDED,
            module="grounding",
            message="语义 grounding 完成",
            summary={
                "candidate_table_count": len(grounded_context.get("candidate_tables", []) or []),
                "required_table_count": len(grounded_context.get("required_tables", []) or []),
                "join_path_candidate_count": len(
                    grounded_context.get("join_path_candidates", []) or []
                ),
                "evidence_count": (
                    grounded_context.get("grounding_evidence", {})
                    .get("summary", {})
                    .get("total_count", 0)
                ),
            },
            metrics=grounded_context.get("token_stats", {}),
        )
        query_plan = await self.planning_service.build_query_plan_async(
            session.raw_question, request, grounded_context, semantic
        )
        grounded_context["planning_signal_trace"] = query_plan.planning_signal_trace
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.PLANNING,
            status=PipelineStageStatus.SUCCEEDED,
            module="planning",
            message="逻辑计划完成",
            summary={
                "step_count": len(query_plan.steps),
                "has_logical_plan": query_plan.logical_plan is not None,
                "planning_signal_count": len(query_plan.planning_signal_trace or {}),
            },
            guard_flags=(
                query_plan.logical_plan.guard_flags
                if query_plan.logical_plan is not None
                else []
            ),
        )
        sql_draft = await self.sql_generator_service.generate_async(
            request,
            query_plan,
            grounded_context,
            semantic,
            self.settings.max_rows,
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.SQL_GENERATION,
            status=PipelineStageStatus.SUCCEEDED,
            module="sql_generator",
            message="SQL 草案生成完成",
            summary={
                "step_count": len(sql_draft.steps),
                "row_limit": self.settings.max_rows,
            },
        )
        request, query_plan, sql_draft, preflight_attempts = (
            self.repair_service.stabilize_before_approval(
                request,
                semantic,
                query_plan,
                grounded_context,
                sql_draft,
                row_limit=self.settings.max_rows,
            )
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.PREFLIGHT,
            status=PipelineStageStatus.SUCCEEDED,
            module="sql_repair",
            message="执行前稳定性检查完成",
            summary={
                "repair_attempt_count": len(preflight_attempts),
                "final_strategy": preflight_attempts[-1].get("strategy")
                if preflight_attempts
                else None,
            },
            repair_hints=preflight_attempts,
        )
        self.planning_service.refresh_logical_plan_analysis(
            request,
            grounded_context,
            query_plan,
            semantic,
            sql_draft,
        )
        grounded_context["planning_risk_flags"] = self.planning_service.build_planning_risk_flags(
            request,
            grounded_context,
            query_plan,
        )
        if preflight_attempts:
            merged_attempts = self._append_repair_attempts(db, session, preflight_attempts)
            self.correction_repository_service.record_successful_attempts(
                db, session, preflight_attempts
            )
            query_event_broker.publish(
                session.id,
                {
                    "event_type": "repair_attempts_updated",
                    "session_id": session.id,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "payload": {"attempts": merged_attempts},
                },
            )
            self.audit_service.append_session_event(
                session,
                actor,
                "sql_draft_preflight_repaired",
                {
                    "attempts": len(preflight_attempts),
                    "final_strategy": preflight_attempts[-1].get("strategy"),
                },
            )
            self.audit_service.record(
                db,
                actor,
                "query_session.sql_draft_preflight_repaired",
                AuditEntityType.QUERY_SESSION,
                session.id,
                datasource_id=session.datasource_id,
                detail={
                    "attempts": len(preflight_attempts),
                    "final_strategy": preflight_attempts[-1].get("strategy"),
                },
            )
        session.understanding_summary = self.understanding_service.build_summary(request)
        session.structured_request_json = request.model_dump(mode="json")
        session.grounded_context_json = grounded_context
        session.query_plan_json = query_plan.model_dump(mode="json")
        session.sql_draft_json = sql_draft.model_dump(mode="json")
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.PLANNED,
            actor,
            module="planning",
            note="查询计划已完成",
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.SQL_DRAFT_READY,
            actor,
            module="sql_generator",
            note="SQL 草案已生成",
        )
        session.approval_status = ApprovalStatus.PENDING.value
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.APPROVAL,
            status=PipelineStageStatus.PENDING,
            module="approval",
            message="等待用户批准执行",
            summary={"approval_status": session.approval_status},
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.APPROVAL_PENDING,
            actor,
            module="approval",
            note="等待用户批准执行",
        )
        self.audit_service.append_session_event(
            session, actor, "sql_draft_ready", {"steps": len(sql_draft.steps)}
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.sql_draft_ready",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"step_count": len(sql_draft.steps)},
        )
        db.commit()

    def _append_repair_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self.repair_attempt_service.append_attempts(db, session, attempts)

    def append_repair_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self._append_repair_attempts(db, session, attempts)
