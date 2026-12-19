from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.datasource.service import DatasourceService
    from app.application.execution.service import ExecutionService
    from app.application.insight.service import InsightService
    from app.application.planning.service import PlanningService
    from app.application.query.analysis_orchestrator import QueryAnalysisOrchestrator
    from app.application.query.execution_orchestrator import QueryExecutionOrchestrator
    from app.application.query.feedback_impact import FeedbackImpactService
    from app.application.query.feedback_service import QueryFeedbackService
    from app.application.query.query_session_service import QuerySessionService
    from app.application.query.runtime_recovery_service import QueryRuntimeRecoveryService
    from app.application.query.session_briefing import SessionBriefingService
    from app.application.query.session_commands import QuerySessionCommandService
    from app.application.query.session_diagnostics import SessionDiagnosticsService
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.query.session_projection import SessionProjectionService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.query.session_state_history import SessionStateHistoryService
    from app.application.result.session_result_dataset import SessionResultDatasetService
    from app.application.result.visualization_preference import VisualizationPreferenceService
    from app.application.semantic.service import SemanticService
    from app.application.sql.correction_repository import CorrectionRepositoryService
    from app.application.sql.generator_service import SQLGeneratorService
    from app.application.sql.repair_service import SQLRepairService
    from app.application.understanding.feedback_adapter import UnderstandingFeedbackAdapter
    from app.application.understanding.service import UnderstandingService
    from app.core.config import Settings
    from app.domain.query.role_scope_policy import RoleScopePolicy
    from app.domain.result.chart_service import ChartService
    from app.domain.result.result_quality import ResultQualityService
    from app.domain.result.result_service import ResultService


@dataclass(frozen=True)
class QueryServiceSupportBundle:
    settings: Settings
    audit_service: AuditService
    datasource_service: DatasourceService
    semantic_service: SemanticService
    repair_service: SQLRepairService
    correction_repository_service: CorrectionRepositoryService
    understanding_service: UnderstandingService
    role_scope_policy: RoleScopePolicy
    planning_service: PlanningService
    sql_generator_service: SQLGeneratorService
    execution_service: ExecutionService
    diagnostics_service: SessionDiagnosticsService
    result_service: ResultService
    result_quality_service: ResultQualityService
    chart_service: ChartService
    insight_service: InsightService
    session_result_dataset_service: SessionResultDatasetService
    visualization_preference_service: VisualizationPreferenceService
    understanding_feedback_adapter: UnderstandingFeedbackAdapter
    feedback_impact_service: FeedbackImpactService
    state_history_service: SessionStateHistoryService
    repair_attempt_service: SessionRepairAttemptService
    lifecycle_service: SessionLifecycleService
    projection_service: SessionProjectionService
    briefing_service: SessionBriefingService


@dataclass(frozen=True)
class QueryServiceComponents:
    support: QueryServiceSupportBundle
    command_service: QuerySessionCommandService
    execution_orchestrator: QueryExecutionOrchestrator
    analysis_orchestrator: QueryAnalysisOrchestrator
    feedback_service: QueryFeedbackService
    session_service: QuerySessionService
    runtime_recovery_service: QueryRuntimeRecoveryService
