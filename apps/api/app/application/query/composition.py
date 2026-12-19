from __future__ import annotations

from app.application.audit.service import AuditService
from app.application.datasource.service import DatasourceService
from app.application.execution.service import ExecutionService
from app.application.insight.service import InsightService
from app.application.planning.service import PlanningService
from app.application.query.analysis_orchestrator import QueryAnalysisOrchestrator
from app.application.query.components import QueryServiceComponents, QueryServiceSupportBundle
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
from app.core.config import get_settings
from app.domain.query.role_scope_policy import RoleScopePolicy
from app.domain.result.chart_service import ChartService
from app.domain.result.result_quality import ResultQualityService
from app.domain.result.result_service import ResultService


def build_query_service_components() -> QueryServiceComponents:
    settings = get_settings()
    audit_service = AuditService()
    datasource_service = DatasourceService()
    semantic_service = SemanticService()
    repair_service = SQLRepairService()
    correction_repository_service = CorrectionRepositoryService()
    repair_service.attach_correction_repository_service(correction_repository_service)
    understanding_service = UnderstandingService()
    role_scope_policy = RoleScopePolicy()
    planning_service = PlanningService()
    sql_generator_service = SQLGeneratorService()
    execution_service = ExecutionService()
    diagnostics_service = SessionDiagnosticsService()
    result_service = ResultService()
    result_quality_service = ResultQualityService()
    chart_service = ChartService()
    insight_service = InsightService()
    session_result_dataset_service = SessionResultDatasetService(settings)
    visualization_preference_service = VisualizationPreferenceService(
        session_result_dataset_service
    )
    understanding_feedback_adapter = UnderstandingFeedbackAdapter()
    feedback_impact_service = FeedbackImpactService()
    state_history_service = SessionStateHistoryService(settings)
    repair_attempt_service = SessionRepairAttemptService(settings)
    lifecycle_service = SessionLifecycleService(audit_service, state_history_service)
    projection_service = SessionProjectionService(
        result_service,
        chart_service,
        session_result_dataset_service,
        state_history_service,
        repair_attempt_service,
        audit_service,
    )
    briefing_service = SessionBriefingService(diagnostics_service)
    support = QueryServiceSupportBundle(
        settings=settings,
        audit_service=audit_service,
        datasource_service=datasource_service,
        semantic_service=semantic_service,
        repair_service=repair_service,
        correction_repository_service=correction_repository_service,
        understanding_service=understanding_service,
        role_scope_policy=role_scope_policy,
        planning_service=planning_service,
        sql_generator_service=sql_generator_service,
        execution_service=execution_service,
        diagnostics_service=diagnostics_service,
        result_service=result_service,
        result_quality_service=result_quality_service,
        chart_service=chart_service,
        insight_service=insight_service,
        session_result_dataset_service=session_result_dataset_service,
        visualization_preference_service=visualization_preference_service,
        understanding_feedback_adapter=understanding_feedback_adapter,
        feedback_impact_service=feedback_impact_service,
        state_history_service=state_history_service,
        repair_attempt_service=repair_attempt_service,
        lifecycle_service=lifecycle_service,
        projection_service=projection_service,
        briefing_service=briefing_service,
    )
    execution_orchestrator = QueryExecutionOrchestrator(
        settings=settings,
        audit_service=audit_service,
        datasource_service=datasource_service,
        semantic_service=semantic_service,
        planning_service=planning_service,
        execution_service=execution_service,
        repair_service=repair_service,
        correction_repository_service=correction_repository_service,
        result_service=result_service,
        result_quality_service=result_quality_service,
        chart_service=chart_service,
        insight_service=insight_service,
        visualization_preference_service=visualization_preference_service,
        lifecycle_service=lifecycle_service,
        projection_service=projection_service,
        repair_attempt_service=repair_attempt_service,
        session_result_dataset_service=session_result_dataset_service,
    )
    analysis_orchestrator = QueryAnalysisOrchestrator(
        settings=settings,
        audit_service=audit_service,
        correction_repository_service=correction_repository_service,
        understanding_service=understanding_service,
        role_scope_policy=role_scope_policy,
        planning_service=planning_service,
        sql_generator_service=sql_generator_service,
        repair_service=repair_service,
        lifecycle_service=lifecycle_service,
        repair_attempt_service=repair_attempt_service,
        understanding_feedback_adapter=understanding_feedback_adapter,
        feedback_impact_service=feedback_impact_service,
    )
    command_service = QuerySessionCommandService(
        datasource_service=datasource_service,
        semantic_service=semantic_service,
        lifecycle_service=lifecycle_service,
        projection_service=projection_service,
        audit_service=audit_service,
        analysis_orchestrator=analysis_orchestrator,
        execution_orchestrator=execution_orchestrator,
        session_result_dataset_service=session_result_dataset_service,
    )
    feedback_service = QueryFeedbackService(
        settings=settings,
        audit_service=audit_service,
        lifecycle_service=lifecycle_service,
        projection_service=projection_service,
        semantic_service=semantic_service,
        feedback_impact_service=feedback_impact_service,
        session_result_dataset_service=session_result_dataset_service,
        repair_attempt_service=repair_attempt_service,
    )
    session_service = QuerySessionService(
        semantic_service=semantic_service,
        lifecycle_service=lifecycle_service,
        projection_service=projection_service,
        briefing_service=briefing_service,
        feedback_service=feedback_service,
        audit_service=audit_service,
    )
    runtime_recovery_service = QueryRuntimeRecoveryService(
        audit_service=audit_service,
        lifecycle_service=lifecycle_service,
        session_result_dataset_service=session_result_dataset_service,
    )
    return QueryServiceComponents(
        support=support,
        command_service=command_service,
        execution_orchestrator=execution_orchestrator,
        analysis_orchestrator=analysis_orchestrator,
        feedback_service=feedback_service,
        session_service=session_service,
        runtime_recovery_service=runtime_recovery_service,
    )
