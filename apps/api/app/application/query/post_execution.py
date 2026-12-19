from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.infrastructure.events.query_event_broker import publish_trace_event
from app.models.db import QuerySessionModel
from app.models.enums import AuditEntityType, QuerySessionStatus
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.query_runtime import PipelineStage, PipelineStageStatus, publish_pipeline_stage_event

if TYPE_CHECKING:
    from app.application.audit.service import AuditService
    from app.application.insight.service import InsightService
    from app.application.query.session_lifecycle import SessionLifecycleService
    from app.application.result.session_result_dataset import SessionResultDatasetService
    from app.application.result.visualization_preference import VisualizationPreferenceService
    from app.domain.result.chart_service import ChartService
    from app.domain.result.result_quality import ResultQualityService
    from app.domain.result.result_service import ResultService

logger = logging.getLogger(__name__)


@dataclass
class QueryResultPostProcessor:
    result_service: ResultService
    result_quality_service: ResultQualityService
    chart_service: ChartService
    insight_service: InsightService
    visualization_preference_service: VisualizationPreferenceService
    lifecycle_service: SessionLifecycleService
    session_result_dataset_service: SessionResultDatasetService
    audit_service: AuditService

    def post_process_results(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        execution_result: ExecutionResult,
        plan: QueryPlan,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> tuple[ExecutionResult, list[Any]]:
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.POST_PROCESSING,
            actor,
            module="result",
            note="执行成功，开始结果后处理",
        )
        db.commit()

        enriched_result = self.result_service.enrich(
            execution_result, plan, request, semantic, actor
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.POST_PROCESSING,
            status=PipelineStageStatus.SUCCEEDED,
            module="result",
            message="结果后处理完成",
            summary={
                "dataset_count": len(enriched_result.datasets),
                "warning_count": len(enriched_result.warnings),
            },
            warnings=enriched_result.warnings,
        )
        session.execution_result_json = self.session_result_dataset_service.store_execution_result(
            db,
            session,
            enriched_result,
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.VISUALIZING,
            actor,
            module="chart",
            note="开始生成图表",
        )
        db.commit()

        preference_context = None
        try:
            preference_context = self.visualization_preference_service.build_context(
                db, session.datasource_id, actor
            )
        except Exception:  # noqa: BLE001
            logger.warning("可视化偏好上下文构建失败，将跳过偏好推荐", exc_info=True)

        charts = self.chart_service.build(
            enriched_result,
            request,
            semantic=semantic,
            preference_context=preference_context,
        )
        visualization_quality = self.result_quality_service.build_visualization_summary(
            enriched_result,
            charts,
            preference_context_available=preference_context is not None,
        )
        self._merge_result_quality_context(
            session,
            "visualization",
            visualization_quality,
        )
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.VISUALIZATION,
            status=PipelineStageStatus.SUCCEEDED,
            module="chart",
            message="图表规格生成完成",
            summary={
                "chart_count": len(charts),
                "chart_types": [chart.chart_type for chart in charts],
                "coverage_status": visualization_quality.get("coverage_status"),
                "warning_codes": visualization_quality.get("warning_codes", []),
            },
            warnings=[str(code) for code in visualization_quality.get("warning_codes", [])],
        )
        session.chart_specs_json = [chart.model_dump(mode="json") for chart in charts]
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.INSIGHT_GENERATING,
            actor,
            module="insight",
            note="开始生成洞察报告",
        )
        db.commit()
        return enriched_result, charts

    async def generate_insight(
        self,
        db: Session,
        session: QuerySessionModel,
        actor: RequestContext,
        enriched_result: ExecutionResult,
        request: StructuredQueryRequest,
        charts: list[Any],
    ) -> None:
        report, insight_trace = await self.insight_service.build(enriched_result, request)
        session.insight_report_json = report.model_dump(mode="json")
        insight_quality = self.result_quality_service.build_insight_summary(
            report,
            insight_trace,
            enriched_result,
        )
        self._merge_result_quality_context(session, "insight", insight_quality)
        publish_pipeline_stage_event(
            session.id,
            stage=PipelineStage.INSIGHT,
            status=PipelineStageStatus.SUCCEEDED,
            module="insight",
            message="洞察报告生成完成",
            summary={
                "statement_count": insight_quality.get("statement_count", 0),
                "suggestion_count": insight_quality.get("suggestion_count", 0),
                "used_fallback": insight_quality.get("used_fallback", False),
                "coverage_status": insight_quality.get("coverage_status"),
                "warning_codes": insight_quality.get("warning_codes", []),
            },
            warnings=[str(code) for code in insight_quality.get("warning_codes", [])],
        )
        self.audit_service.append_session_event(session, actor, "llm_insight_used", insight_trace)
        publish_trace_event(session.id, stage="insight", trace=insight_trace)
        self.audit_service.record(
            db,
            actor,
            "query_session.llm_insight",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail=insight_trace,
        )
        self.lifecycle_service.transition_state(
            session,
            QuerySessionStatus.COMPLETED,
            actor,
            module="orchestrator",
            note="查询链路完成",
        )
        self.audit_service.append_session_event(
            session,
            actor,
            "completed",
            {"datasets": len(enriched_result.datasets), "charts": len(charts)},
        )
        self.audit_service.record(
            db,
            actor,
            "query_session.completed",
            AuditEntityType.QUERY_SESSION,
            session.id,
            datasource_id=session.datasource_id,
            detail={"datasets": len(enriched_result.datasets), "charts": len(charts)},
        )
        db.commit()

    def _merge_result_quality_context(
        self,
        session: QuerySessionModel,
        key: str,
        summary: dict[str, Any],
    ) -> None:
        follow_up_context = dict(session.follow_up_context_json or {})
        result_quality = dict(follow_up_context.get("result_quality") or {})
        result_quality[key] = summary
        follow_up_context["result_quality"] = result_quality
        session.follow_up_context_json = follow_up_context
