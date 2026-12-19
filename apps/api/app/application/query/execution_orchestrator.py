from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.query.execution_failure import QueryExecutionFailureHandler
from app.application.query.execution_repair import QueryExecutionRepairHandler
from app.application.query.post_execution import QueryResultPostProcessor
from app.application.query.runtime_execution import RuntimeExecutionService
from app.domain.execution import ExecutionPrecheckPolicy, RuntimeClarificationService
from app.query_runtime import PipelineStage, PipelineStageStatus, publish_pipeline_stage_event

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.datasource.service import DatasourceService
    from app.application.execution.service import ExecutionService
    from app.application.insight.service import InsightService
    from app.application.planning.service import PlanningService
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.query.session_projection import SessionProjectionService
    from app.application.query.session_repair_attempts import SessionRepairAttemptService
    from app.application.result.session_result_dataset import SessionResultDatasetService
    from app.application.result.visualization_preference import VisualizationPreferenceService
    from app.application.semantic.service import SemanticService
    from app.application.sql.correction_repository import CorrectionRepositoryService
    from app.application.sql.repair_service import SQLRepairService
    from app.core.request_context import RequestContext
    from app.domain.result.chart_service import ChartService
    from app.domain.result.result_quality import ResultQualityService
    from app.domain.result.result_service import ResultService
    from app.models.db import QuerySessionModel
from app.models.query_contracts import (
    ClarificationQuestion,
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


class QueryExecutionOrchestrator:
    """Coordinates prepared-session execution, repair and post-processing."""

    def __init__(
        self,
        *,
        settings,
        audit_service: AuditService,
        datasource_service: DatasourceService,
        semantic_service: SemanticService,
        planning_service: PlanningService,
        execution_service: ExecutionService,
        repair_service: SQLRepairService,
        correction_repository_service: CorrectionRepositoryService,
        result_service: ResultService,
        result_quality_service: ResultQualityService,
        chart_service: ChartService,
        insight_service: InsightService,
        visualization_preference_service: VisualizationPreferenceService,
        lifecycle_service: SessionLifecycleService,
        projection_service: SessionProjectionService,
        repair_attempt_service: SessionRepairAttemptService,
        session_result_dataset_service: SessionResultDatasetService,
    ) -> None:
        self.settings = settings
        self.audit_service = audit_service
        self.datasource_service = datasource_service
        self.semantic_service = semantic_service
        self.planning_service = planning_service
        self.execution_service = execution_service
        self.repair_service = repair_service
        self.correction_repository_service = correction_repository_service
        self.result_service = result_service
        self.result_quality_service = result_quality_service
        self.chart_service = chart_service
        self.insight_service = insight_service
        self.visualization_preference_service = visualization_preference_service
        self.lifecycle_service = lifecycle_service
        self.projection_service = projection_service
        self.repair_attempt_service = repair_attempt_service
        self.session_result_dataset_service = session_result_dataset_service
        self.runtime_clarification_service = RuntimeClarificationService()
        self.runtime_execution_service = RuntimeExecutionService()
        self.execution_precheck_policy = ExecutionPrecheckPolicy()
        self.execution_failure_handler = QueryExecutionFailureHandler(
            runtime_clarification_service=self.runtime_clarification_service,
            audit_service=audit_service,
            lifecycle_service=lifecycle_service,
            repair_attempt_service=repair_attempt_service,
        )
        self.execution_repair_handler = QueryExecutionRepairHandler(
            settings=settings,
            repair_service=repair_service,
            correction_repository_service=correction_repository_service,
            planning_service=planning_service,
            repair_attempt_service=repair_attempt_service,
            audit_service=audit_service,
        )
        self.result_post_processor = QueryResultPostProcessor(
            result_service=result_service,
            result_quality_service=result_quality_service,
            chart_service=chart_service,
            insight_service=insight_service,
            visualization_preference_service=visualization_preference_service,
            lifecycle_service=lifecycle_service,
            session_result_dataset_service=session_result_dataset_service,
            audit_service=audit_service,
        )

    async def execute_prepared_session(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
    ) -> None:
        """查询执行主调度器：准备 → 执行 → 失败处理 | 后处理 → 洞察。"""
        datasource, semantic, request, plan, draft = self._prepare_execution_context(
            db, session, actor
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.EXECUTION_PREPARE,
            status=PipelineStageStatus.SUCCEEDED,
            module="execution",
            message="执行上下文已对齐",
            summary={
                "datasource_id": session.datasource_id,
                "sql_step_count": len(draft.steps),
                "plan_step_count": len(plan.steps),
            },
        )
        execution_result = self._execute_with_repair(
            db, session, actor, datasource, semantic, request, plan, draft
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.EXECUTION,
            status=(
                PipelineStageStatus.SUCCEEDED
                if execution_result.status == "success"
                else PipelineStageStatus.FAILED
            ),
            module="execution",
            message="SQL 执行完成" if execution_result.status == "success" else "SQL 执行失败",
            summary={
                "status": execution_result.status,
                "dataset_count": len(execution_result.datasets),
                "error_type": execution_result.error_type,
                "failed_step_id": execution_result.failed_step_id,
            },
            warnings=execution_result.warnings,
        )

        if execution_result.status != "success":
            session.execution_result_json = (
                self.session_result_dataset_service.store_execution_result(
                    db,
                    session,
                    execution_result,
                )
            )
            self._handle_execution_failure(db, session, actor, request, semantic, execution_result)
            return

        session.execution_result_json = self.session_result_dataset_service.store_execution_result(
            db,
            session,
            execution_result,
        )
        enriched_result, charts = self.result_post_processor.post_process_results(
            db,
            session,
            actor,
            execution_result,
            plan,
            request,
            semantic,
        )
        await self.result_post_processor.generate_insight(
            db, session, actor, enriched_result, request, charts
        )

    def _prepare_execution_context(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
    ) -> tuple[Any, SemanticConfig, StructuredQueryRequest, QueryPlan, SqlDraft]:
        """阶段 1：加载数据源、语义层、结构化请求，对齐执行基线。"""
        datasource = self.datasource_service.get(db, session.datasource_id, actor=actor)
        semantic = self.semantic_service.get_config(db, session.datasource_id, actor=actor)
        request = self.projection_service.coerce_request(session.structured_request_json or {})
        plan = self.projection_service.coerce_query_plan(session.query_plan_json or {})
        draft = self.projection_service.coerce_sql_draft(session.sql_draft_json or {})
        grounded_context = dict(session.grounded_context_json or {})
        request, plan, semantic, draft = self.repair_service.align_execution_baseline(
            request,
            semantic,
            plan,
            grounded_context,
            draft,
            row_limit=self.settings.max_rows,
        )
        self.planning_service.refresh_logical_plan_analysis(
            request,
            grounded_context,
            plan,
            semantic,
            draft,
        )
        grounded_context["planning_risk_flags"] = self.planning_service.build_planning_risk_flags(
            request,
            grounded_context,
            plan,
        )
        session.structured_request_json = request.model_dump(mode="json")
        session.grounded_context_json = grounded_context
        session.query_plan_json = plan.model_dump(mode="json")
        session.sql_draft_json = draft.model_dump(mode="json")
        return datasource, semantic, request, plan, draft

    def _handle_execution_failure(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        execution_result: ExecutionResult,
    ) -> None:
        """阶段 2（失败路径）：生成运行时澄清或标记失败。"""
        self.execution_failure_handler.handle_execution_failure(
            db,
            session,
            actor,
            request,
            semantic,
            execution_result,
        )

    def _execute_with_repair(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        datasource: Any,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        draft: SqlDraft,
    ) -> ExecutionResult:
        def execute_draft_callback(
            datasource_arg: Any,
            semantic_arg: SemanticConfig,
            draft_arg: SqlDraft,
        ) -> ExecutionResult:
            return self._execute_draft(
                datasource_arg,
                semantic_arg,
                draft_arg,
                grounded_context=session.grounded_context_json or {},
            )

        def attempt_repair_callback(
            datasource_arg: Any,
            semantic_arg: SemanticConfig,
            request_arg: StructuredQueryRequest,
            plan_arg: QueryPlan,
            draft_arg: SqlDraft,
            failure_arg: ExecutionResult,
            trigger_arg: str,
        ) -> ExecutionResult | None:
            return self._attempt_and_apply_repair(
                db,
                session,
                actor,
                datasource_arg,
                semantic_arg,
                request_arg,
                plan_arg,
                draft_arg,
                failure_arg,
                trigger=trigger_arg,
            )

        return self.runtime_execution_service.execute_with_repair(
            session_id=session.id,
            datasource=datasource,
            semantic=semantic,
            request=request,
            plan=plan,
            draft=draft,
            execute_draft=execute_draft_callback,
            attempt_repair=attempt_repair_callback,
            build_precheck_failure=self.execution_precheck_policy.build_drift_failure,
            coerce_execution_result=self.projection_service.coerce_execution_result,
        )

    def _execute_draft(
        self,
        datasource: Any,
        semantic: SemanticConfig,
        draft: SqlDraft,
        *,
        grounded_context: dict[str, Any],
    ) -> ExecutionResult:
        return self.execution_service.execute(
            datasource,
            semantic,
            draft,
            grounded_context=grounded_context,
        )

    def _attempt_and_apply_repair(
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
        return self.execution_repair_handler.attempt_and_apply_repair(
            db,
            session,
            actor,
            datasource,
            semantic,
            request,
            plan,
            draft,
            failure,
            trigger=trigger,
        )

    def _append_repair_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self.repair_attempt_service.append_attempts(db, session, attempts)

    def _build_runtime_clarification_questions(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        failure: ExecutionResult,
        repair_attempts: list[dict[str, Any]],
    ) -> list[ClarificationQuestion]:
        return self.runtime_clarification_service.build_questions(
            request,
            semantic,
            grounded_context,
            failure,
            repair_attempts,
        )

    def _build_runtime_business_object_options(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
    ) -> list[str]:
        return self.runtime_clarification_service.build_business_object_options(
            request,
            semantic,
            grounded_context,
        )

    def _build_runtime_dimension_options(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
    ) -> list[str]:
        return self.runtime_clarification_service.build_dimension_options(
            request,
            semantic,
            grounded_context,
        )
