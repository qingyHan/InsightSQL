from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.application.query import (
    QueryCommandUseCases,
    QueryExportUseCases,
    QueryFeedbackUseCases,
    QueryReadUseCases,
    QuerySuggestionUseCases,
)
from app.application.query.feedback_service import QueryFeedbackService
from app.application.query.query_session_service import QuerySessionService
from app.application.query.report_export import ReportExportService
from app.application.query.runtime_recovery_service import QueryRuntimeRecoveryService
from app.application.query.service import QueryService
from app.application.query.session_diagnostics import SessionDiagnosticsService
from app.application.query.session_projection import SessionProjectionService
from app.application.query.session_repair_attempts import SessionRepairAttemptService
from app.application.query.session_state_history import SessionStateHistoryService
from app.application.query.suggestion_service import QuerySuggestionService
from app.application.sql.correction_repository import CorrectionRepositoryService


@dataclass(frozen=True)
class QueryServiceRegistry:
    query_commands: QueryCommandUseCases
    query_sessions: QueryReadUseCases
    query_feedback: QueryFeedbackUseCases
    query_suggestions: QuerySuggestionUseCases
    query_exports: QueryExportUseCases
    query_service: QueryService
    query_session_service: QuerySessionService
    query_feedback_service: QueryFeedbackService
    query_runtime_recovery_service: QueryRuntimeRecoveryService
    correction_repository_service: CorrectionRepositoryService
    session_projection_service: SessionProjectionService
    session_diagnostics_service: SessionDiagnosticsService
    session_repair_attempt_service: SessionRepairAttemptService
    session_state_history_service: SessionStateHistoryService
    llm_runtime_settings_holders: tuple[Any, ...]


def build_query_service_registry() -> QueryServiceRegistry:
    query_service = QueryService()
    query_sessions = QueryReadUseCases(query_service.session_service)
    query_feedback = QueryFeedbackUseCases(query_service.feedback_service)
    return QueryServiceRegistry(
        query_commands=QueryCommandUseCases(query_service.command_service),
        query_sessions=query_sessions,
        query_feedback=query_feedback,
        query_suggestions=QuerySuggestionUseCases(
            QuerySuggestionService(query_service.semantic_service)
        ),
        query_exports=QueryExportUseCases(query_sessions, ReportExportService()),
        query_service=query_service,
        query_session_service=query_service.session_service,
        query_feedback_service=query_service.feedback_service,
        query_runtime_recovery_service=query_service.runtime_recovery_service,
        correction_repository_service=query_service.correction_repository_service,
        session_projection_service=query_service.projection_service,
        session_diagnostics_service=query_service.diagnostics_service,
        session_repair_attempt_service=query_service.repair_attempt_service,
        session_state_history_service=query_service.state_history_service,
        llm_runtime_settings_holders=(
            query_service.settings,
            query_service.understanding_service.llm_service.settings,
            query_service.understanding_service.llm_service.model_router.settings,
            query_service.understanding_service.llm_service.provider_service.settings,
            query_service.insight_service.llm_service.settings,
            query_service.insight_service.llm_service.model_router.settings,
            query_service.insight_service.llm_service.provider_service.settings,
        ),
    )


query_service_registry = build_query_service_registry()
