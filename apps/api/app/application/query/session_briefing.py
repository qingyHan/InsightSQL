from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.application.query.session_diagnostics import SessionDiagnosticsService
from app.application.query.trusted_observability import build_trusted_observability_summary
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.enums import QuerySessionStatus
from app.models.query_session_schemas import (
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionFeedbackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
)
from app.models.result_schemas import (
    ExecutionResult,
    InsightReport,
)

RESULT_QUALITY_SUMMARY_KEYS = (
    "result_quality_observed",
    "visualization_quality_observed",
    "visualization_coverage_status",
    "visualization_chart_count",
    "visualization_non_empty_dataset_count",
    "visualization_chart_explanation_coverage",
    "visualization_chart_result_consistency_checked_count",
    "visualization_chart_result_consistency_coverage",
    "visualization_chart_result_mismatch_count",
    "visualization_warning_codes",
    "insight_quality_observed",
    "insight_coverage_status",
    "insight_statement_count",
    "insight_suggestion_count",
    "insight_actionable_suggestion_count",
    "insight_non_actionable_suggestion_count",
    "insight_suggestion_actionability_coverage",
    "insight_warning_codes",
    "result_quality_warning_codes",
    "result_quality_warning_labels",
)


class SessionBriefingService:
    """Builds evidence packs, briefings and handoff payloads from session DTOs."""

    def __init__(self, diagnostics_service: SessionDiagnosticsService) -> None:
        self.diagnostics_service = diagnostics_service

    def export_evidence_pack(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
    ) -> QuerySessionEvidencePackRead:
        timing_summary = self.diagnostics_service.build_timing_summary(session)
        diagnostics = self.diagnostics_service.build_session_diagnostics(session, timing_summary)
        understanding_provider = None
        understanding_trace = (
            session.understanding_trace if isinstance(session.understanding_trace, dict) else {}
        )
        grounded_context = (
            session.grounded_context if isinstance(session.grounded_context, dict) else {}
        )
        logical_plan = None
        query_plan_payload: Any = getattr(session, "query_plan", None)
        if isinstance(query_plan_payload, dict):
            logical_plan = query_plan_payload.get("logical_plan", {})
        elif query_plan_payload is not None:
            logical_plan = getattr(query_plan_payload, "logical_plan", None)
        if isinstance(session.understanding_trace, dict):
            understanding_provider = session.understanding_trace.get("provider")
        insight_provider = None
        if isinstance(session.insight_trace, dict):
            insight_provider = session.insight_trace.get("provider")
        top_chart = session.chart_specs[0].chart_type if session.chart_specs else None
        insight_summary = None
        if isinstance(session.insight_report, InsightReport):
            insight_summary = session.insight_report.summary
        elif isinstance(session.insight_report, dict):
            insight_summary = session.insight_report.get("summary")

        next_actions = self._build_evidence_next_actions(session, feedback_entries, diagnostics)
        timing_metrics = self.diagnostics_service.build_timing_metrics(timing_summary)
        diagnostics_metrics = self.diagnostics_service.build_repair_diagnostics_metrics(
            diagnostics, session
        )
        result_quality_metrics = self._build_result_quality_summary(session.follow_up_context)
        trusted_observability_summary = build_trusted_observability_summary(
            trace_events=session.trace_events,
            semantic_context=session.semantic_context,
            safety_decisions=session.safety_decisions,
            repair_attempts=session.repair_attempts,
            grounded_context=grounded_context,
            sql_draft=session.sql_draft,
        )
        return QuerySessionEvidencePackRead(
            exported_at=datetime.now(UTC),
            session=session,
            feedback_entries=feedback_entries,
            summary={
                "dataset_count": len(session.execution_result.datasets)
                if isinstance(session.execution_result, ExecutionResult)
                else 0,
                "chart_count": len(session.chart_specs),
                "feedback_count": len(feedback_entries),
                "top_chart_type": top_chart,
                "insight_summary": insight_summary,
                "has_sql_draft": bool(getattr(session.sql_draft, "steps", []))
                if not isinstance(session.sql_draft, dict)
                else bool(session.sql_draft.get("steps")),
                "has_follow_up_context": bool(session.follow_up_context),
                **timing_metrics,
                "failure_error_type": diagnostics.get("failure_error_type"),
                "dominant_latency_stage": diagnostics.get("dominant_latency_stage"),
                "dominant_latency_stage_label": diagnostics.get("dominant_latency_stage_label"),
                **result_quality_metrics,
            },
            trace_summary={
                "understanding_provider": understanding_provider,
                "insight_provider": insight_provider,
                "audit_event_count": len(session.audit_log),
                "state_transition_count": len(session.state_history),
                "slot_candidate_count": len(understanding_trace.get("slot_candidates", {})),
                "understanding_low_confidence_slot_count": int(
                    diagnostics.get(
                        "understanding_low_confidence_slot_count",
                        len(grounded_context.get("understanding_low_confidence_slots", [])),
                    )
                    or 0
                ),
                "clarification_reason_count": len(
                    understanding_trace.get("clarification_reasons", [])
                ),
                "grounding_candidate_count": len(grounded_context.get("grounding_candidates", [])),
                "join_path_candidate_count": len(grounded_context.get("join_path_candidates", [])),
                "planning_signal_count": len(grounded_context.get("planning_signal_trace", [])),
                "planning_risk_flag_count": len(grounded_context.get("planning_risk_flags", [])),
                "logical_plan_guard_flag_count": len(logical_plan.get("guard_flags", []))
                if isinstance(logical_plan, dict)
                else len(getattr(logical_plan, "guard_flags", []) or []),
                "logical_plan_downgrade_count": len(logical_plan.get("downgraded_nodes", []))
                if isinstance(logical_plan, dict)
                else len(getattr(logical_plan, "downgraded_nodes", []) or []),
                "logical_plan_fallback_reason": logical_plan.get("fallback_reason")
                if isinstance(logical_plan, dict)
                else getattr(logical_plan, "fallback_reason", None),
                "logical_plan_validation_error_count": len(
                    logical_plan.get("validation_errors", [])
                )
                if isinstance(logical_plan, dict)
                else len(getattr(logical_plan, "validation_errors", []) or []),
                "approval_compiled_wrapper_chain_step_count": diagnostics.get(
                    "approval_compiled_wrapper_chain_step_count", 0
                ),
                "approval_compiled_post_chain_step_count": diagnostics.get(
                    "approval_compiled_post_chain_step_count", 0
                ),
                "approval_compiled_operator_chain_step_count": diagnostics.get(
                    "approval_compiled_operator_chain_step_count", 0
                ),
                "approval_compiled_dependency_chain_step_count": diagnostics.get(
                    "approval_compiled_dependency_chain_step_count", 0
                ),
                "approval_compiled_cross_step_input_step_count": diagnostics.get(
                    "approval_compiled_cross_step_input_step_count", 0
                ),
                "top_compiled_wrapper_chain": diagnostics.get("top_compiled_wrapper_chain"),
                "top_compiled_post_chain": diagnostics.get("top_compiled_post_chain"),
                "top_compiled_dependency_chain": diagnostics.get("top_compiled_dependency_chain"),
                "top_compiled_cross_step_input": diagnostics.get("top_compiled_cross_step_input"),
                **diagnostics_metrics,
                "within_target_sql_draft": timing_summary.get("within_target_sql_draft"),
                "within_target_first_result": timing_summary.get("within_target_first_result"),
                "within_target_completion": timing_summary.get("within_target_completion"),
                "trusted_observability_summary": trusted_observability_summary,
                "trusted_observability_evidence_type_distribution": (
                    trusted_observability_summary["evidence_type_distribution"]
                ),
                "trusted_observability_missing_evidence_distribution": (
                    trusted_observability_summary["missing_evidence_distribution"]
                ),
            },
            next_actions=next_actions,
        )

    def get_session_briefing(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
    ) -> QuerySessionBriefingRead:
        timing_summary = self.diagnostics_service.build_timing_summary(session)
        diagnostics = self.diagnostics_service.build_session_diagnostics(session, timing_summary)
        stage_summary = self._build_stage_summary(session, feedback_entries, timing_summary)
        blockers = self._build_briefing_blockers(
            session, feedback_entries, timing_summary, diagnostics
        )
        next_actions = self._build_evidence_next_actions(session, feedback_entries, diagnostics)
        recommended_follow_ups = self._build_recommended_follow_ups(session)
        memory_summary = self._build_structured_memory(session, feedback_entries, diagnostics)
        dataset_count = (
            len(session.execution_result.datasets)
            if isinstance(session.execution_result, ExecutionResult)
            else 0
        )
        timing_metrics = self.diagnostics_service.build_timing_metrics(timing_summary)
        diagnostics_metrics = self.diagnostics_service.build_repair_diagnostics_metrics(
            diagnostics, session
        )
        result_quality_metrics = self._build_result_quality_summary(session.follow_up_context)
        return QuerySessionBriefingRead(
            exported_at=datetime.now(UTC),
            session_id=session.id,
            current_stage=session.status,
            stage_summary=stage_summary,
            blockers=blockers,
            next_actions=next_actions,
            recommended_follow_ups=recommended_follow_ups,
            memory_summary=memory_summary,
            metrics={
                "dataset_count": dataset_count,
                "chart_count": len(session.chart_specs),
                "feedback_count": len(feedback_entries),
                **diagnostics_metrics,
                "approval_sensitive_step_count": diagnostics.get(
                    "approval_sensitive_step_count", 0
                ),
                "approval_runtime_binding_step_count": diagnostics.get(
                    "approval_runtime_binding_step_count", 0
                ),
                "approval_cross_table_metric_step_count": diagnostics.get(
                    "approval_cross_table_metric_step_count", 0
                ),
                "audit_event_count": len(session.audit_log),
                "failure_message": diagnostics.get("failure_message"),
                "dominant_latency_ms": diagnostics.get("dominant_latency_ms"),
                **timing_metrics,
                **result_quality_metrics,
            },
        )

    def get_session_handoff(
        self,
        evidence_pack: QuerySessionEvidencePackRead,
        briefing: QuerySessionBriefingRead,
    ) -> QuerySessionHandoffRead:
        feedback_highlights = [
            {
                "feedback_type": item.feedback_type,
                "helpful": item.helpful,
                "rating": item.rating,
                "comment": item.comment,
                "created_at": item.created_at.isoformat(),
            }
            for item in evidence_pack.feedback_entries[:3]
        ]
        session_id_short = evidence_pack.session.id[:8]
        return QuerySessionHandoffRead(
            exported_at=datetime.now(UTC),
            session_id=evidence_pack.session.id,
            briefing=briefing,
            evidence_summary={
                "dataset_count": evidence_pack.summary.get("dataset_count", 0),
                "chart_count": evidence_pack.summary.get("chart_count", 0),
                "feedback_count": evidence_pack.summary.get("feedback_count", 0),
                "top_chart_type": evidence_pack.summary.get("top_chart_type"),
                "insight_summary": evidence_pack.summary.get("insight_summary"),
                "understanding_provider": evidence_pack.trace_summary.get("understanding_provider"),
                "insight_provider": evidence_pack.trace_summary.get("insight_provider"),
                "end_to_end_elapsed_ms": briefing.metrics.get("end_to_end_elapsed_ms"),
                "time_to_understanding_ms": briefing.metrics.get("time_to_understanding_ms"),
                "time_to_sql_draft_ms": briefing.metrics.get("time_to_sql_draft_ms"),
                "time_to_first_result_ms": briefing.metrics.get("time_to_first_result_ms"),
                "time_to_completion_ms": briefing.metrics.get("time_to_completion_ms"),
                "approval_wait_ms": briefing.metrics.get("approval_wait_ms"),
                "execution_elapsed_ms": briefing.metrics.get("execution_elapsed_ms"),
                "within_target_sql_draft": briefing.metrics.get("within_target_sql_draft"),
                "within_target_first_result": briefing.metrics.get("within_target_first_result"),
                "within_target_completion": briefing.metrics.get("within_target_completion"),
                "failure_error_type": briefing.metrics.get("failure_error_type"),
                "repair_category_counts": briefing.metrics.get("repair_category_counts"),
                "top_repair_category": briefing.metrics.get("top_repair_category"),
                "top_repair_category_label": briefing.metrics.get("top_repair_category_label"),
                "approval_review_required": briefing.metrics.get("approval_review_required"),
                "approval_attention_level": briefing.metrics.get("approval_attention_level"),
                "approval_attention_level_label": briefing.metrics.get(
                    "approval_attention_level_label"
                ),
                "approval_step_count": briefing.metrics.get("approval_step_count"),
                "approval_target_table_count": briefing.metrics.get("approval_target_table_count"),
                "approval_high_risk_step_count": briefing.metrics.get(
                    "approval_high_risk_step_count"
                ),
                "approval_high_scan_step_count": briefing.metrics.get(
                    "approval_high_scan_step_count"
                ),
                "approval_sensitive_field_count": briefing.metrics.get(
                    "approval_sensitive_field_count"
                ),
                "approval_runtime_binding_count": briefing.metrics.get(
                    "approval_runtime_binding_count"
                ),
                "approval_join_path_risk_step_count": briefing.metrics.get(
                    "approval_join_path_risk_step_count"
                ),
                "dominant_latency_stage": briefing.metrics.get("dominant_latency_stage"),
                "dominant_latency_stage_label": briefing.metrics.get(
                    "dominant_latency_stage_label"
                ),
                "trusted_observability_summary": evidence_pack.trace_summary.get(
                    "trusted_observability_summary", {}
                ),
                "trusted_observability_evidence_type_distribution": (
                    evidence_pack.trace_summary.get(
                        "trusted_observability_evidence_type_distribution", {}
                    )
                ),
                "trusted_observability_missing_evidence_distribution": (
                    evidence_pack.trace_summary.get(
                        "trusted_observability_missing_evidence_distribution", {}
                    )
                ),
                **{
                    key: evidence_pack.summary.get(key)
                    for key in RESULT_QUALITY_SUMMARY_KEYS
                    if key in evidence_pack.summary
                },
            },
            feedback_highlights=feedback_highlights,
            operational_highlights=self.diagnostics_service.build_handoff_operational_highlights(
                briefing,
                evidence_pack,
                feedback_highlights,
            ),
            export_targets=[
                {
                    "key": "share_md",
                    "label": "Markdown 分享摘要",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/share.md",
                    "filename": f"insightsql-share-{session_id_short}.md",
                    "description": "适合作为压缩包入口，用于 IM、邮件或会议同步的单页摘要。",
                    "recommended_for": "business_sync,handoff",
                },
                {
                    "key": "report_html",
                    "label": "HTML 报告",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/html",
                    "filename": f"insightsql-report-{session_id_short}.html",
                    "description": "适合浏览器内快速查看完整问题、结果、图表和洞察。",
                    "recommended_for": "business_sync,review",
                },
                {
                    "key": "report_pdf",
                    "label": "PDF 报告",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/pdf",
                    "filename": f"insightsql-report-{session_id_short}.pdf",
                    "description": "适合正式汇报、转发给业务方或做静态归档。",
                    "recommended_for": "business_sync,archive",
                },
                {
                    "key": "briefing_md",
                    "label": "Markdown 简报",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/briefing.md",
                    "filename": f"insightsql-briefing-{session_id_short}.md",
                    "description": "聚焦阶段摘要、阻塞项、推荐动作和推荐追问，适合快速复盘。",
                    "recommended_for": "operations,training_feedback",
                },
                {
                    "key": "handoff_json",
                    "label": "JSON 交接包",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/handoff",
                    "filename": f"insightsql-handoff-{session_id_short}.json",
                    "description": "结构化交接摘要，便于系统集成或二次加工。",
                    "recommended_for": "ops_integration,archive",
                },
                {
                    "key": "evidence_json",
                    "label": "JSON 证据包",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/evidence",
                    "filename": f"insightsql-evidence-{session_id_short}.json",
                    "description": "包含结果、图表、反馈和轨迹的完整证据集合，适合排障与审计。",
                    "recommended_for": "operations,audit",
                },
                {
                    "key": "handoff_md",
                    "label": "Markdown 交接单",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/handoff.md",
                    "filename": f"insightsql-handoff-{session_id_short}.md",
                    "description": "适合交接给下一位同学继续分析、排查或沉淀反馈。",
                    "recommended_for": "handoff,operations",
                },
                {
                    "key": "archive_manifest",
                    "label": "归档清单 JSON",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/archive-manifest",
                    "filename": f"insightsql-archive-manifest-{session_id_short}.json",
                    "description": "说明归档包里每个文件的用途、推荐阅读顺序和分享落点。",
                    "recommended_for": "handoff,archive",
                },
                {
                    "key": "archive_zip",
                    "label": "完整归档 ZIP",
                    "path": f"/api/query-sessions/{evidence_pack.session.id}/export/archive.zip",
                    "filename": f"insightsql-archive-{session_id_short}.zip",
                    "description": "打包 HTML、PDF、简报、交接单、证据包、分享摘要与清单，适合完整交付。",
                    "recommended_for": "archive,handoff",
                },
            ],
        )

    def _build_result_quality_summary(self, follow_up_context: dict[str, Any]) -> dict[str, Any]:
        result_quality = (
            follow_up_context.get("result_quality", {})
            if isinstance(follow_up_context, dict)
            else {}
        )
        if not isinstance(result_quality, dict):
            result_quality = {}
        visualization = result_quality.get("visualization", {})
        if not isinstance(visualization, dict):
            visualization = {}
        insight = result_quality.get("insight", {})
        if not isinstance(insight, dict):
            insight = {}
        visualization_warning_codes = self._string_list(visualization.get("warning_codes"))
        insight_warning_codes = self._string_list(insight.get("warning_codes"))
        result_quality_warning_codes = sorted(
            set(visualization_warning_codes + insight_warning_codes)
        )
        return {
            "result_quality_observed": bool(visualization or insight),
            "visualization_quality_observed": bool(visualization),
            "visualization_coverage_status": str(
                visualization.get("coverage_status") or "unknown"
            ),
            "visualization_chart_count": self._safe_int(visualization.get("chart_count")),
            "visualization_non_empty_dataset_count": self._safe_int(
                visualization.get("non_empty_dataset_count")
            ),
            "visualization_chart_explanation_coverage": self._safe_float(
                visualization.get("chart_explanation_coverage")
            ),
            "visualization_chart_result_consistency_checked_count": self._safe_int(
                visualization.get("chart_result_consistency_checked_count")
            ),
            "visualization_chart_result_consistency_coverage": self._safe_float(
                visualization.get("chart_result_consistency_coverage")
            ),
            "visualization_chart_result_mismatch_count": self._safe_int(
                visualization.get("chart_result_mismatch_count")
            ),
            "visualization_warning_codes": visualization_warning_codes,
            "insight_quality_observed": bool(insight),
            "insight_coverage_status": str(insight.get("coverage_status") or "unknown"),
            "insight_statement_count": self._safe_int(insight.get("statement_count")),
            "insight_suggestion_count": self._safe_int(insight.get("suggestion_count")),
            "insight_actionable_suggestion_count": self._safe_int(
                insight.get("actionable_suggestion_count")
            ),
            "insight_non_actionable_suggestion_count": self._safe_int(
                insight.get("non_actionable_suggestion_count")
            ),
            "insight_suggestion_actionability_coverage": self._safe_float(
                insight.get("suggestion_actionability_coverage")
            ),
            "insight_warning_codes": insight_warning_codes,
            "result_quality_warning_codes": result_quality_warning_codes,
            "result_quality_warning_labels": [
                RESULT_QUALITY_WARNING_LABELS.get(code, code)
                for code in result_quality_warning_codes
            ],
        }

    def _safe_int(self, value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    def _safe_float(self, value: Any) -> float:
        try:
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def _string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item or "").strip()]

    def _build_stage_summary(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
        timing_summary: dict[str, Any],
    ) -> list[dict[str, str]]:
        has_sql_draft = (
            bool(getattr(session.sql_draft, "steps", []))
            if not isinstance(session.sql_draft, dict)
            else bool(session.sql_draft.get("steps"))
        )
        has_execution_datasets = (
            len(session.execution_result.datasets) > 0
            if isinstance(session.execution_result, ExecutionResult)
            else False
        )
        understanding_timing = self.diagnostics_service.format_elapsed_label(
            timing_summary.get("time_to_sql_draft_ms")
        )
        approval_wait_timing = self.diagnostics_service.format_elapsed_label(
            timing_summary.get("approval_wait_ms")
        )
        execution_timing = self.diagnostics_service.format_elapsed_label(
            timing_summary.get("execution_elapsed_ms")
        )
        first_result_timing = self.diagnostics_service.format_elapsed_label(
            timing_summary.get("time_to_first_result_ms")
        )
        completion_timing = self.diagnostics_service.format_elapsed_label(
            timing_summary.get("time_to_completion_ms")
        )
        return [
            {
                "key": "understanding",
                "label": "理解与澄清",
                "status": "in_progress"
                if session.status == QuerySessionStatus.CLARIFY_PENDING
                else "done"
                if has_sql_draft or has_execution_datasets
                else "pending",
                "detail": (
                    "当前仍需补充关键澄清"
                    if session.status == QuerySessionStatus.CLARIFY_PENDING
                    else f"IR 与 SQL 草案已形成，草案生成耗时 {understanding_timing}"
                    if has_sql_draft and understanding_timing != "待记录"
                    else "IR 与 SQL 草案已形成"
                    if has_sql_draft
                    else "等待理解完成"
                ),
            },
            {
                "key": "execution",
                "label": "审批与执行",
                "status": "in_progress"
                if session.status == QuerySessionStatus.APPROVAL_PENDING
                else "blocked"
                if session.status == QuerySessionStatus.FAILED
                else "done"
                if has_execution_datasets
                else "pending",
                "detail": (
                    f"待审批后才能进入真实执行，当前审批等待 {approval_wait_timing}"
                    if session.status == QuerySessionStatus.APPROVAL_PENDING
                    and approval_wait_timing != "待记录"
                    else "待审批后才能进入真实执行"
                    if session.status == QuerySessionStatus.APPROVAL_PENDING
                    else "执行失败，建议先查看轨迹并恢复"
                    if session.status == QuerySessionStatus.FAILED
                    else f"执行结果已返回，SQL 执行耗时 {execution_timing}"
                    if has_execution_datasets and execution_timing != "待记录"
                    else "执行结果已返回"
                    if has_execution_datasets
                    else "等待执行启动"
                ),
            },
            {
                "key": "visualization",
                "label": "结果与图表",
                "status": "done" if has_execution_datasets else "pending",
                "detail": (
                    f"{len(session.chart_specs)} 张图 / {len(session.execution_result.datasets)} 组数据可继续分析，首次结果 {first_result_timing}，完整完成 {completion_timing}"
                    if has_execution_datasets
                    and isinstance(session.execution_result, ExecutionResult)
                    and first_result_timing != "待记录"
                    else f"{len(session.chart_specs)} 张图 / {len(session.execution_result.datasets)} 组数据可继续分析"
                    if has_execution_datasets
                    and isinstance(session.execution_result, ExecutionResult)
                    else "执行完成后会自动推荐图表并形成结果画布"
                ),
            },
            {
                "key": "feedback",
                "label": "反馈与回流",
                "status": "done"
                if feedback_entries
                else "in_progress"
                if has_execution_datasets
                else "pending",
                "detail": f"{len(feedback_entries)} 条反馈已沉淀，可继续进入运行反馈与训练准备"
                if feedback_entries
                else "建议至少补 1 条接受或修订反馈"
                if has_execution_datasets
                else "等结果出来后再补真实反馈",
            },
        ]

    def _build_briefing_blockers(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
        timing_summary: dict[str, Any],
        diagnostics: dict[str, Any],
    ) -> list[dict[str, str]]:
        blockers: list[dict[str, str]] = []
        if session.status == QuerySessionStatus.CLARIFY_PENDING:
            blockers.append(
                {
                    "key": "clarify",
                    "level": "warning",
                    "title": "关键澄清未完成",
                    "description": "当前仍有关键歧义未补充，后续 SQL 方向和业务口径可能偏离真实意图。",
                }
            )
        if session.status == QuerySessionStatus.APPROVAL_PENDING:
            blockers.append(
                {
                    "key": "approval",
                    "level": "warning",
                    "title": "审批尚未完成",
                    "description": "当前停在待审批阶段，只有完成审批后才会进入真实执行、图表和洞察生成。",
                }
            )
            if diagnostics.get("approval_guard_hard_blocked"):
                guard_codes = diagnostics.get("approval_guard_blocker_codes", [])
                blockers.append(
                    {
                        "key": "approval_guard_blocked",
                        "level": "error",
                        "title": "当前草案存在执行前硬阻断",
                        "description": self._approval_guard_blocker_description(guard_codes),
                    }
                )
            approval_review_fragments = self.diagnostics_service.build_approval_review_fragments(
                diagnostics
            )
            if diagnostics.get("approval_review_required") and approval_review_fragments:
                attention_level_label = diagnostics.get("approval_attention_level_label")
                blockers.append(
                    {
                        "key": "approval_review_required",
                        "level": "warning"
                        if diagnostics.get("approval_attention_level") == "high"
                        else "info",
                        "title": "审批前仍有重点复核项",
                        "description": (
                            f"当前草案的审批关注级别为 {attention_level_label}，"
                            f"{'；'.join(approval_review_fragments[:3])}，建议先核对审批前检查清单。"
                            if isinstance(attention_level_label, str) and attention_level_label
                            else f"当前草案仍需重点复核：{'；'.join(approval_review_fragments[:3])}。"
                        ),
                    }
                )
            understanding_low_confidence_slot_count = int(
                diagnostics.get("understanding_low_confidence_slot_count", 0) or 0
            )
            if understanding_low_confidence_slot_count > 0 and not diagnostics.get(
                "approval_guard_hard_blocked"
            ):
                blockers.append(
                    {
                        "key": "understanding_low_confidence",
                        "level": "warning"
                        if int(
                            diagnostics.get("understanding_critical_low_confidence_slot_count", 0)
                            or 0
                        )
                        > 0
                        else "info",
                        "title": "理解阶段仍有低置信槽位",
                        "description": self._understanding_low_confidence_description(diagnostics),
                    }
                )
        if session.status == QuerySessionStatus.FAILED:
            failure_error_type = diagnostics.get("failure_error_type") or "unknown"
            top_repair_category_label = diagnostics.get("top_repair_category_label")
            if failure_error_type == "DEPENDENCY_CONTRACT_DRIFT":
                failure_description = (
                    "当前失败类型为 DEPENDENCY_CONTRACT_DRIFT，"
                    "说明运行时使用的前置步骤/对比步骤依赖链与最终编译出来的合同不一致，"
                    "建议优先核对 logical_plan、compiled_dependency_contract 和运行时修复轨迹。"
                )
            else:
                failure_description = (
                    f"当前失败类型为 {failure_error_type}，"
                    f"修复热点集中在 {top_repair_category_label}，建议优先查看执行轨迹和修复尝试，再决定是否恢复重试或回退到澄清阶段。"
                    if isinstance(top_repair_category_label, str) and top_repair_category_label
                    else f"当前失败类型为 {failure_error_type}，建议优先查看执行轨迹和修复尝试，再决定是否恢复重试或回退到澄清阶段。"
                )
            blockers.append(
                {
                    "key": "execution_failed",
                    "level": "error",
                    "title": "执行失败需先恢复",
                    "description": failure_description,
                }
            )
        has_execution_datasets = (
            len(session.execution_result.datasets) > 0
            if isinstance(session.execution_result, ExecutionResult)
            else False
        )
        if has_execution_datasets and not feedback_entries:
            blockers.append(
                {
                    "key": "feedback_missing",
                    "level": "info",
                    "title": "缺少真实反馈样本",
                    "description": "结果已经出来后，至少补一条接受、修订或图表偏好反馈，后续训练与治理链才会有真实信号。",
                }
            )
        completion_elapsed = timing_summary.get("time_to_completion_ms")
        if isinstance(completion_elapsed, int) and completion_elapsed > 25_000:
            blockers.append(
                {
                    "key": "performance_attention",
                    "level": "warning",
                    "title": "完整会话耗时仍偏长",
                    "description": f"当前完整会话耗时 {self.diagnostics_service.format_elapsed_label(completion_elapsed)}，已超过 25s 目标，建议继续压缩理解、执行或结果生成阶段延迟。",
                }
            )
        if (
            diagnostics.get("repair_attempt_count", 0) >= 3
            and session.status != QuerySessionStatus.FAILED
        ):
            top_repair_category_label = diagnostics.get("top_repair_category_label")
            blockers.append(
                {
                    "key": "repair_pressure",
                    "level": "warning",
                    "title": "当前修复压力偏高",
                    "description": (
                        f"本轮已经发生 {diagnostics.get('repair_attempt_count', 0)} 次修复尝试，热点集中在 {top_repair_category_label}，"
                        "建议优先回执行轨迹复盘并前移修复。"
                        if isinstance(top_repair_category_label, str) and top_repair_category_label
                        else f"本轮已经发生 {diagnostics.get('repair_attempt_count', 0)} 次修复尝试，建议优先回执行轨迹复盘并前移修复。"
                    ),
                }
            )
        return blockers[:3]

    def _approval_guard_blocker_description(self, guard_codes: Any) -> str:
        if not isinstance(guard_codes, list) or not guard_codes:
            return (
                "logical_plan 守卫已阻止直接执行，建议先补时间范围或调整查询结构，再重新生成草案。"
            )
        guard_code_set = {str(item) for item in guard_codes if item}
        if "user_filter_conflicts_with_role_scope" in guard_code_set:
            recommendation = (
                "建议先调整显式过滤条件，或切换到允许访问该范围的授权身份后再重新生成草案。"
            )
        elif "role_scope_policy_dimension_not_found" in guard_code_set:
            recommendation = (
                "建议先修正 role_policy 中的维度名或补齐对应语义层定义，再重新生成草案。"
            )
        elif "role_scope_join_path_unresolved" in guard_code_set:
            recommendation = "建议先补齐角色范围字段对应的 join 关系或 grounding 线索，确保权限过滤能通过关联路径稳定落进 SQL。"
        elif "role_scope_business_object_unreachable" in guard_code_set:
            recommendation = "建议先把查询业务对象收敛到角色范围可约束的主对象，或补齐让该业务对象可被 scope 锚点约束的 join/语义链路。"
        elif "role_scope_table_coverage_gap" in guard_code_set:
            recommendation = "建议先收窄查询涉及的对象范围，或补齐让角色范围可覆盖这些表的语义/join 关系后再重新生成草案。"
        elif "role_scope_sql_target_table_gap" in guard_code_set:
            recommendation = "建议先回看最终 SQL 草案触达的目标表，收窄到角色范围可稳定约束的对象集合，或补齐相应的语义/join 约束后再重新生成草案。"
        elif "compiled_dependency_contract_drift" in guard_code_set:
            recommendation = "建议先回看 logical_plan 与最终 SQL 的跨步骤依赖链，确认 drilldown/compare/share_of_total 等步骤没有在 compiler 或 repair 后改变绑定语义，再重新生成草案。"
        elif "compiled_cross_step_input_drift" in guard_code_set:
            recommendation = "建议先回看 logical_plan 与最终 SQL 的跨步骤 operator 输入图，确认 comparison/drilldown/rollup 等步骤没有在 compiler 或 repair 后改坏上游节点绑定关系，再重新生成草案。"
        elif "compiled_source_step_graph_drift" in guard_code_set:
            recommendation = "建议先回看 derived step 依赖的上游 step graph（SQL step graph），确认 compiler 或 repair 没有改变这些 source step 的 wrapper/post/dependency 语义，再重新生成草案。"
        elif "compiled_wrapper_chain_drift" in guard_code_set:
            recommendation = "建议先回看 logical_plan 与最终 SQL 的 cte/subquery 包装链，确认 compiler 或 repair 没有改变原本的 wrapper 结构，再重新生成草案。"
        elif "compiled_post_node_chain_drift" in guard_code_set:
            recommendation = "建议先回看 logical_plan 与最终 SQL 的后置算子链，确认 having/sort/limit/window 的组合顺序没有在 compiler 或 repair 后被改写，再重新生成草案。"
        elif "role_scope_primary_target_table_drift" in guard_code_set:
            recommendation = "建议先回看当前查询的主业务对象与指标事实表，确认 compiler/repair 没有把主落点漂移到其他表，再重新生成草案。"
        elif "role_scope_derived_source_step_drift" in guard_code_set:
            recommendation = "建议先回看派生步骤依赖的 source step，确认 compare/share_of_total 这类步骤没有继续消费已经越界漂移的 SQL 结果。"
        elif "role_scope_step_target_table_drift" in guard_code_set:
            recommendation = "建议先回看多步 SQL 中 comparison/drilldown 等步骤的主目标表，确认没有在后续步骤把主对象切到角色范围外的事实表。"
        elif "role_scope_filter_unenforceable" in guard_code_set:
            recommendation = "建议先补齐角色范围字段对应的语义映射或 grounding 线索，确保权限约束能稳定落进 SQL 后再重新生成草案。"
        elif "denied_sensitive_field_access" in guard_code_set:
            recommendation = (
                "建议先移除禁止访问的敏感字段，或改用可授权的业务口径后再重新生成草案。"
            )
        elif "high_scan_without_time_range" in guard_code_set:
            recommendation = "建议先补时间范围或聚焦过滤条件，再重新生成草案。"
        else:
            recommendation = "建议先补时间范围或调整查询结构，再重新生成草案。"
        return f"logical_plan 守卫已阻止直接执行，命中 {'、'.join(guard_codes)}。{recommendation}"

    def _understanding_low_confidence_description(self, diagnostics: dict[str, Any]) -> str:
        slots = diagnostics.get("understanding_low_confidence_slots", [])
        if not isinstance(slots, list) or not slots:
            return "理解阶段仍有低置信槽位，建议先补充澄清或重新收敛业务口径后再审批。"
        descriptors = self.diagnostics_service.build_understanding_low_confidence_fragments(
            diagnostics, limit=3
        )
        if not descriptors:
            return "理解阶段仍有低置信槽位，建议先补充澄清或重新收敛业务口径后再审批。"
        return (
            f"理解阶段仍有 {len(slots)} 个低置信槽位：{'、'.join(descriptors)}。"
            "建议先补充澄清或重新收敛业务口径，再进入审批和执行。"
        )

    def _build_structured_memory(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
        diagnostics: dict[str, Any],
    ) -> dict[str, Any]:
        request = session.structured_request
        filters: list[dict[str, Any]] = []
        if request is not None:
            filters = [
                {
                    "dimension_name": item.dimension_name,
                    "operator": item.operator,
                    "value": item.value,
                }
                for item in request.filters[:5]
            ]

        insight_statements: list[str] = []
        if isinstance(session.insight_report, InsightReport):
            insight_statements = [
                item.statement
                for item in [
                    *session.insight_report.current_state[:1],
                    *session.insight_report.anomalies[:1],
                    *session.insight_report.suggestions[:1],
                ]
                if item.statement
            ]

        latest_repair = (
            self.diagnostics_service.repair_attempt_payload(session.repair_attempts[-1])
            if session.repair_attempts
            else {}
        )
        accepted_feedback_count = sum(1 for item in feedback_entries if item.helpful)
        revision_feedback_count = sum(
            1 for item in feedback_entries if not item.helpful or item.feedback_type == "correction"
        )
        return {
            "tenant_id": session.tenant_id,
            "session_id": session.id,
            "parent_session_id": session.parent_session_id,
            "status": session.status.value if hasattr(session.status, "value") else session.status,
            "question": session.raw_question,
            "summary": session.understanding_summary,
            "intent_type": request.intent_type.value if request is not None else None,
            "business_object": request.business_object if request is not None else None,
            "metrics": list(request.metrics)[:5] if request is not None else [],
            "dimensions": list(request.dimensions)[:5] if request is not None else [],
            "time_range": request.time_range if request is not None else None,
            "filters": filters,
            "follow_up_context": session.follow_up_context,
            "dataset_count": (
                len(session.execution_result.datasets)
                if isinstance(session.execution_result, ExecutionResult)
                else 0
            ),
            "chart_count": len(session.chart_specs),
            "top_insight_statements": insight_statements[:3],
            "repair_memory": {
                "attempt_count": len(session.repair_attempts),
                "latest_status": latest_repair.get("status"),
                "latest_categories": latest_repair.get("categories", []),
                "latest_layer": diagnostics.get("latest_repair_layer"),
                "top_category": diagnostics.get("top_repair_category"),
                "top_layer": diagnostics.get("top_repair_layer"),
            },
            "feedback_memory": {
                "feedback_count": len(feedback_entries),
                "accepted_feedback_count": accepted_feedback_count,
                "revision_feedback_count": revision_feedback_count,
                "latest_tags": feedback_entries[0].tags if feedback_entries else [],
            },
            "next_step_hints": self._build_memory_next_step_hints(
                session, feedback_entries, diagnostics
            ),
        }

    def _build_memory_next_step_hints(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
        diagnostics: dict[str, Any],
    ) -> list[dict[str, str]]:
        if session.status == QuerySessionStatus.CLARIFY_PENDING:
            return [
                {
                    "key": "clarify_slots",
                    "label": "补齐澄清槽位",
                    "reason": "当前上下文仍缺关键条件，建议先回答澄清问题再继续追问。",
                }
            ]
        if session.status == QuerySessionStatus.APPROVAL_PENDING:
            low_confidence_fragments = (
                self.diagnostics_service.build_understanding_low_confidence_fragments(
                    diagnostics,
                    limit=2,
                )
            )
            return [
                {
                    "key": "approve_or_review",
                    "label": "审批前复核 SQL 风险",
                    "reason": (
                        f"本轮理解阶段仍有低置信槽位：{'、'.join(low_confidence_fragments)}，建议先复核审批清单并确认业务口径。"
                        if low_confidence_fragments
                        else "本轮已有草案但未执行，先复核审批清单可降低误执行风险。"
                    ),
                }
            ]
        if session.status == QuerySessionStatus.FAILED:
            return [
                {
                    "key": "repair_context",
                    "label": "基于失败上下文恢复",
                    "reason": f"失败类型为 {diagnostics.get('failure_error_type') or 'unknown'}，优先看修复轨迹。",
                }
            ]
        if not feedback_entries:
            return [
                {
                    "key": "collect_feedback",
                    "label": "补充结果质量反馈",
                    "reason": "结果已产生但缺少偏好或修订信号，无法进入可靠训练闭环。",
                }
            ]
        return [
            {
                "key": "continue_drilldown",
                "label": "围绕当前洞察继续追问",
                "reason": "已有结果和反馈，可优先沿推荐追问或图表筛选继续缩小分析范围。",
            }
        ]

    def _build_recommended_follow_ups(self, session: QuerySessionRead) -> list[str]:
        report = session.insight_report
        if isinstance(report, InsightReport):
            suggestions = [item.statement for item in report.suggestions[:2]]
            anomalies = [
                f"请围绕以下异常继续分析原因：{item.statement}" for item in report.anomalies[:1]
            ]
            currents = [
                f"请基于以下现状继续拆解分析：{item.statement}" for item in report.current_state[:1]
            ]
            return [*suggestions, *anomalies, *currents][:3]
        return []

    def _build_evidence_next_actions(
        self,
        session: QuerySessionRead,
        feedback_entries: list[QuerySessionFeedbackRead],
        diagnostics: dict[str, Any],
    ) -> list[dict[str, str]]:
        actions: list[dict[str, str]] = []
        if session.status == QuerySessionStatus.CLARIFY_PENDING:
            actions.append(
                {
                    "key": "clarify",
                    "label": "先完成关键澄清",
                    "target": "overview",
                    "reason": "当前仍存在关键歧义，先补利润口径、时间范围或分析对象能显著降低后续 SQL 偏差。",
                }
            )
        elif session.status == QuerySessionStatus.APPROVAL_PENDING:
            approval_review_fragments = self.diagnostics_service.build_approval_review_fragments(
                diagnostics
            )
            understanding_fragments = (
                self.diagnostics_service.build_understanding_low_confidence_fragments(
                    diagnostics,
                    limit=2,
                )
            )
            dominant_latency_stage_label = diagnostics.get("dominant_latency_stage_label")
            dominant_latency_ms = diagnostics.get("dominant_latency_ms")
            actions.append(
                {
                    "key": "approval_checklist",
                    "label": "先核对审批前检查清单",
                    "target": "overview",
                    "reason": (
                        f"理解阶段仍有低置信槽位：{'、'.join(understanding_fragments)}，建议先补充澄清或确认业务口径，再核对审批前检查清单。"
                        if understanding_fragments
                        else f"当前草案需重点复核：{'；'.join(approval_review_fragments[:3])}，建议先核对再批准。"
                        if approval_review_fragments
                        else f"当前主要耗时段为 {dominant_latency_stage_label}，耗时 {self.diagnostics_service.format_elapsed_label(dominant_latency_ms)}，建议先核对风险与预估扫描再批准。"
                        if isinstance(dominant_latency_stage_label, str)
                        and dominant_latency_stage_label
                        and isinstance(dominant_latency_ms, int)
                        else "当前停留在待审批阶段，只有批准后才能获得真实结果、图表和洞察。"
                    ),
                }
            )
            actions.append(
                {
                    "key": "review_execution_trace",
                    "label": "去执行轨迹复盘预修复",
                    "target": "operations",
                    "reason": "如果你对表名、字段映射或关联路径仍不放心，建议先看预修复轨迹，再决定是否执行。",
                }
            )
        elif session.status == QuerySessionStatus.FAILED:
            actions.append(
                {
                    "key": "repair",
                    "label": "先看执行轨迹并恢复",
                    "target": "operations",
                    "reason": "当前执行失败，建议先查看修复尝试和失败 SQL，再决定是否恢复重试。",
                }
            )
        elif result_quality_warning_labels := self._result_quality_warning_labels(
            session.follow_up_context
        ):
            actions.append(
                {
                    "key": "result_quality_review",
                    "label": "先复核结果可信证据",
                    "target": "canvas",
                    "reason": (
                        "结果质量检测发现需要复核的信号："
                        f"{' / '.join(result_quality_warning_labels[:3])}，"
                        "建议先核对图表、SQL 结果和洞察证据一致性，再进入反馈或训练准备。"
                    ),
                }
            )
        elif missing_sql_provenance_steps := self._sql_generation_provenance_missing_step_ids(
            session
        ):
            actions.append(
                {
                    "key": "sql_generation_provenance_review",
                    "label": "复核 SQL 生成证据",
                    "target": "operations",
                    "reason": (
                        "SQL 生成证据缺少 source/owner/compiler/dialect："
                        f"{'、'.join(missing_sql_provenance_steps[:3])}，"
                        "建议先到执行轨迹确认草案来源，再补反馈或进入训练准备。"
                    ),
                }
            )
        elif not feedback_entries:
            actions.append(
                {
                    "key": "feedback",
                    "label": "补一条真实反馈",
                    "target": "feedback",
                    "reason": "结果已经出来后，至少补一条接受、修订或图表偏好反馈，后续训练与治理链才会有真实信号。",
                }
            )
        else:
            actions.append(
                {
                    "key": "training_ops",
                    "label": "去训练准备确认是否并入主线",
                    "target": "training-ops",
                    "reason": "当前会话已有反馈，下一步最值得做的是确认它是否已经进入训练合并集、反馈混合包和就绪报告汇总。",
                }
            )

        actions.append(
            {
                "key": "audit",
                "label": "去审计中心复盘动作链",
                "target": "audit",
                "reason": "若结果或洞察存在疑问，建议结合审计日志、状态流转和修复记录做完整复盘。",
            }
        )
        return actions[:3]

    def _sql_generation_provenance_missing_step_ids(
        self, session: QuerySessionRead
    ) -> list[str]:
        sql_draft = session.sql_draft
        steps = (
            sql_draft.get("steps", [])
            if isinstance(sql_draft, dict)
            else getattr(sql_draft, "steps", [])
        )
        missing_step_ids: list[str] = []
        for index, step in enumerate(steps or []):
            step_id = str(
                step.get("step_id", f"step_{index + 1}")
                if isinstance(step, dict)
                else getattr(step, "step_id", f"step_{index + 1}")
            )
            derived_spec = (
                step.get("derived_spec", {})
                if isinstance(step, dict)
                else getattr(step, "derived_spec", {})
            )
            provenance = (
                derived_spec.get("generation_provenance")
                if isinstance(derived_spec, dict)
                else None
            )
            if not isinstance(provenance, dict):
                missing_step_ids.append(step_id)
                continue
            required_fields = ("source", "owner", "compiler_mode", "dialect")
            if any(not str(provenance.get(field) or "").strip() for field in required_fields):
                missing_step_ids.append(step_id)
        return missing_step_ids

    def _result_quality_warning_labels(self, follow_up_context: dict[str, Any]) -> list[str]:
        summary = self._build_result_quality_summary(follow_up_context)
        warning_codes = summary.get("result_quality_warning_codes")
        if not isinstance(warning_codes, list):
            return []
        labels: list[str] = []
        for code in warning_codes:
            if not isinstance(code, str) or not code:
                continue
            label = RESULT_QUALITY_WARNING_LABELS.get(code, code)
            if label not in labels:
                labels.append(label)
        return labels
