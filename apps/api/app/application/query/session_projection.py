from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.application.query.session_repair_attempts import SessionRepairAttemptService
from app.application.query.session_state_history import SessionStateHistoryService
from app.application.result.session_result_dataset import SessionResultDatasetService
from app.core.request_context import RequestContext
from app.domain.result.chart_service import ChartService
from app.domain.result.result_service import ResultService
from app.models.db import QuerySessionFeedbackModel, QuerySessionModel
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.query_session_schemas import (
    QuerySessionFeedbackRead,
    QuerySessionRead,
)
from app.models.result_schemas import (
    ExecutionResult,
    InsightReport,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

if TYPE_CHECKING:
    from app.application.audit.service import AuditService


class SessionProjectionService:
    """Builds read DTOs from persisted session models."""

    def __init__(
        self,
        result_service: ResultService,
        chart_service: ChartService,
        session_result_dataset_service: SessionResultDatasetService,
        session_state_history_service: SessionStateHistoryService,
        repair_attempt_service: SessionRepairAttemptService,
        audit_service: AuditService,
    ) -> None:
        self.result_service = result_service
        self.chart_service = chart_service
        self.session_result_dataset_service = session_result_dataset_service
        self.session_state_history_service = session_state_history_service
        self.repair_attempt_service = repair_attempt_service
        self.audit_service = audit_service

    def serialize(
        self,
        session: QuerySessionModel,
        *,
        db: Session | None = None,
        actor: RequestContext | None = None,
        semantic: SemanticConfig | None = None,
        repair_attempts: list[dict[str, Any]] | None = None,
        state_history: list[dict[str, Any]] | None = None,
        audit_events: list[dict[str, Any]] | None = None,
    ) -> QuerySessionRead:
        resolved_audit_events = (
            audit_events
            if audit_events is not None
            else self.audit_service.load_session_events(db, session)
        )
        structured_request_payload = session.structured_request_json or None
        execution_result_payload: dict[str, Any] | None = (
            self.session_result_dataset_service.load_execution_result_payload(
                db,
                session,
            )
        )
        chart_specs_payload: list[dict[str, Any]] = session.chart_specs_json or []
        insight_report_payload: dict[str, Any] | None = session.insight_report_json or None
        grounded_context_payload: dict[str, Any] = session.grounded_context_json or {}
        raw_repair_attempts = (
            repair_attempts
            if repair_attempts is not None
            else self.repair_attempt_service.load_attempts(db, session)
        )

        if (
            actor is not None
            and semantic is not None
            and execution_result_payload
            and structured_request_payload
        ):
            request = self.coerce_request(structured_request_payload)
            raw_result = self.coerce_execution_result(execution_result_payload)
            projected_result, replacements, mask_applied = self.result_service.sanitize_for_viewer(
                raw_result, semantic, actor
            )
            execution_result_payload = projected_result.model_dump(mode="json")
            original_chart_map = {
                f"{item.get('dataset_step_id', '')}::{item.get('title', '')}": item
                for item in chart_specs_payload
                if isinstance(item, dict)
            }
            chart_specs_payload = [
                chart.model_dump(mode="json")
                for chart in self.chart_service.build(projected_result, request, semantic=semantic)
            ]
            for chart_payload in chart_specs_payload:
                chart_key = (
                    f"{chart_payload.get('dataset_step_id', '')}::{chart_payload.get('title', '')}"
                )
                original_chart = original_chart_map.get(chart_key)
                original_recommendation = (
                    original_chart.get("recommendation", {})
                    if isinstance(original_chart, dict)
                    else {}
                )
                original_preference_summary = (
                    original_recommendation.get("preference_summary", {})
                    if isinstance(original_recommendation, dict)
                    else {}
                )
                if (
                    isinstance(original_preference_summary, dict)
                    and original_preference_summary
                    and isinstance(chart_payload.get("recommendation"), dict)
                ):
                    chart_payload["recommendation"] = {
                        **chart_payload["recommendation"],
                        "preference_summary": {**original_preference_summary},
                    }

            if insight_report_payload:
                raw_report = self.coerce_insight_report(insight_report_payload)
                projected_report = self.result_service.sanitize_insight_report(
                    raw_report, replacements, mask_applied
                )
                insight_report_payload = projected_report.model_dump(mode="json")

        return QuerySessionRead.model_validate(
            {
                "id": session.id,
                "parent_session_id": session.parent_session_id,
                "tenant_id": session.tenant_id,
                "user_id": session.user_id,
                "user_role": session.user_role,
                "datasource_id": session.datasource_id,
                "raw_question": session.raw_question,
                "status": session.status,
                "approval_status": session.approval_status,
                "understanding_summary": session.understanding_summary,
                "understanding_trace": self.latest_audit_payload(
                    resolved_audit_events, "llm_understanding_used"
                ),
                "clarification_questions": session.clarification_questions,
                "clarification_answers": session.clarification_answers,
                "structured_request": structured_request_payload,
                "query_plan": session.query_plan_json or None,
                "grounded_context": grounded_context_payload,
                "sql_draft": session.sql_draft_json or None,
                "execution_result": execution_result_payload,
                "chart_specs": chart_specs_payload,
                "insight_report": insight_report_payload,
                "insight_trace": self.latest_audit_payload(resolved_audit_events, "llm_insight_used"),
                "follow_up_context": session.follow_up_context_json or {},
                "trace_events": self.build_trace_events(session, resolved_audit_events),
                "semantic_context": self.build_semantic_context(
                    session,
                    semantic,
                    structured_request_payload,
                    grounded_context_payload,
                ),
                "safety_decisions": self.build_safety_decisions(
                    resolved_audit_events,
                    execution_result_payload,
                ),
                "repair_attempts": [
                    self.normalize_repair_attempt(attempt) for attempt in raw_repair_attempts
                ],
                "state_history": state_history
                if state_history is not None
                else self.session_state_history_service.load_timeline(db, session),
                "audit_log": resolved_audit_events,
                "version": session.version or 1,
                "created_at": session.created_at,
                "updated_at": session.updated_at,
            }
        )

    def serialize_feedback(self, feedback: QuerySessionFeedbackModel) -> QuerySessionFeedbackRead:
        return QuerySessionFeedbackRead.model_validate(
            {
                "id": feedback.id,
                "session_id": feedback.session_id,
                "tenant_id": feedback.tenant_id,
                "actor_user_id": feedback.actor_user_id,
                "actor_role": feedback.actor_role,
                "feedback_type": feedback.feedback_type,
                "helpful": feedback.helpful,
                "rating": feedback.rating,
                "comment": feedback.comment,
                "tags": feedback.tags_json or [],
                "ui_context": feedback.ui_context_json or {},
                "trace": feedback.trace_json or {},
                "created_at": feedback.created_at,
                "updated_at": feedback.updated_at,
            }
        )

    def coerce_request(self, payload: dict[str, Any]) -> StructuredQueryRequest:
        return StructuredQueryRequest.model_validate(payload)

    def coerce_query_plan(self, payload: dict[str, Any]) -> QueryPlan:
        return QueryPlan.model_validate(payload)

    def coerce_sql_draft(self, payload: dict[str, Any]) -> SqlDraft:
        return SqlDraft.model_validate(payload)

    def coerce_execution_result(self, payload: dict[str, Any]) -> ExecutionResult:
        return ExecutionResult.model_validate(payload)

    def coerce_insight_report(self, payload: dict[str, Any]) -> InsightReport:
        return InsightReport.model_validate(payload)

    def latest_audit_payload(
        self,
        audit_log: list[dict[str, Any]],
        action: str,
    ) -> dict[str, Any] | None:
        for event in reversed(audit_log):
            if event.get("action") == action and isinstance(event.get("payload"), dict):
                return dict(event["payload"])
        return None

    def build_trace_events(
        self,
        session: QuerySessionModel,
        audit_log: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        trace_events: list[dict[str, Any]] = []
        for event in audit_log:
            action = str(event.get("action") or "")
            payload = event.get("payload")
            if action in {"trace_event", "pipeline_stage"} and isinstance(payload, dict):
                trace_events.append(
                    {
                        "trace_id": str(
                            payload.get("trace_id")
                            or f"{session.id}:{payload.get('stage') or action}:{len(trace_events) + 1}"
                        ),
                        "session_id": str(payload.get("session_id") or session.id),
                        "stage": str(payload.get("stage") or action),
                        "status": str(payload.get("status") or "succeeded"),
                        "input_summary": self._dict_payload(payload.get("input_summary")),
                        "output_summary": self._dict_payload(payload.get("output_summary")),
                        "evidence_refs": self._dict_list_payload(payload.get("evidence_refs")),
                        "risk_flags": self._dict_list_payload(payload.get("risk_flags")),
                        "duration_ms": payload.get("duration_ms")
                        if isinstance(payload.get("duration_ms"), int)
                        else None,
                        "visible_level": str(payload.get("visible_level") or "technical"),
                        "error": payload.get("error") if isinstance(payload.get("error"), dict) else None,
                        "user_summary": payload.get("user_summary"),
                        "technical_detail": self._dict_payload(payload.get("technical_detail")),
                        "timestamp": event.get("created_at") or payload.get("timestamp"),
                        "module": payload.get("module"),
                        "message": payload.get("message"),
                    }
                )
            elif action == "llm_understanding_used" and isinstance(payload, dict):
                trace_events.append(
                    {
                        "trace_id": f"{session.id}:understanding",
                        "session_id": session.id,
                        "stage": "understanding",
                        "status": "succeeded",
                        "input_summary": {"question": session.raw_question},
                        "output_summary": {
                            "used_fallback": bool(payload.get("used_fallback")),
                            "slot_count": len(payload.get("slot_confidence") or {}),
                        },
                        "evidence_refs": [{"type": "audit", "action": action}],
                        "risk_flags": [],
                        "duration_ms": None,
                        "visible_level": "technical",
                        "error": None,
                        "user_summary": session.understanding_summary,
                        "technical_detail": payload,
                    }
                )
        return trace_events

    def build_semantic_context(
        self,
        session: QuerySessionModel,
        semantic: SemanticConfig | None,
        request_payload: dict[str, Any] | None,
        grounded_context: dict[str, Any],
    ) -> dict[str, Any] | None:
        if semantic is None:
            return None

        request_payload = request_payload or {}
        requested_metrics = {str(item) for item in request_payload.get("metrics") or []}
        requested_dimensions = {str(item) for item in request_payload.get("dimensions") or []}
        matched_metric_definitions = [
            metric
            for metric in semantic.metrics
            if metric.name in requested_metrics or (metric.display_name in requested_metrics)
        ]
        matched_dimensions = [
            dimension.model_dump(mode="json", exclude_none=True)
            for dimension in semantic.dimensions
            if dimension.name in requested_dimensions
            or (dimension.display_name in requested_dimensions)
            or dimension.column in requested_dimensions
        ]
        matched_target_names = {
            *(metric.name for metric in matched_metric_definitions if metric.name),
            *(item.get("name") for item in matched_dimensions if item.get("name")),
        }
        matched_terms = [
            term.model_dump(mode="json", exclude_none=True)
            for term in semantic.business_terms
            if term.target_name in matched_target_names or term.term in session.raw_question
        ]
        time_rules = [
            rule.model_dump(mode="json", exclude_none=True)
            for rule in semantic.time_rules
            if rule.phrase and rule.phrase in session.raw_question
        ]
        candidate_tables = self._candidate_table_names(grounded_context)
        sensitive_fields = [
            field.model_dump(mode="json", exclude_none=True)
            for field in semantic.sensitive_fields
            if not candidate_tables or field.table in candidate_tables
        ]
        role_policies = [
            policy.model_dump(mode="json", exclude_none=True)
            for policy in semantic.role_policies
            if policy.role == session.user_role or session.user_id in policy.user_ids
        ]
        for trace in grounded_context.get("role_scope_trace") or []:
            if isinstance(trace, dict) and not any(
                policy.get("role") == trace.get("role") for policy in role_policies
            ):
                role_policies.append(dict(trace))
        matched_metrics = [
            {
                **metric.model_dump(mode="json", exclude_none=True),
                "permission_constraints": self._metric_permission_constraints(
                    metric_source_table=metric.source_table,
                    semantic=semantic,
                    sensitive_fields=sensitive_fields,
                    role_policies=role_policies,
                ),
            }
            for metric in matched_metric_definitions
        ]

        semantic_version = str(grounded_context.get("semantic_version") or "unversioned")
        schema_warnings = [str(item) for item in grounded_context.get("schema_warnings") or []]
        semantic_revision = self._semantic_revision_context(
            semantic_version,
            fallback_datasource_id=session.datasource_id,
        )

        return {
            "semantic_version": semantic_version,
            "semantic_revision": semantic_revision,
            "governance_signals": self._semantic_governance_signals(
                semantic_revision=semantic_revision,
                schema_warnings=schema_warnings,
            ),
            "matched_metrics": matched_metrics,
            "matched_dimensions": matched_dimensions,
            "matched_terms": matched_terms,
            "time_rules": time_rules,
            "sensitive_fields": sensitive_fields,
            "role_policies": role_policies,
            "example_queries": [],
            "schema_warnings": schema_warnings,
        }

    def _semantic_revision_context(
        self,
        semantic_version: str,
        *,
        fallback_datasource_id: str | None,
    ) -> dict[str, Any]:
        parts = semantic_version.split(":")
        if len(parts) >= 3 and parts[0] == "semantic" and parts[-1].isdigit():
            return {
                "semantic_version": semantic_version,
                "datasource_id": ":".join(parts[1:-1]) or fallback_datasource_id,
                "revision_number": int(parts[-1]),
                "is_versioned": True,
            }
        return {
            "semantic_version": semantic_version,
            "datasource_id": fallback_datasource_id,
            "revision_number": None,
            "is_versioned": False,
        }

    def _semantic_governance_signals(
        self,
        *,
        semantic_revision: dict[str, Any],
        schema_warnings: list[str],
    ) -> list[dict[str, Any]]:
        signals: list[dict[str, Any]] = []
        if not semantic_revision.get("is_versioned"):
            signals.append(
                {
                    "type": "semantic_version_missing",
                    "severity": "medium",
                    "message": "当前查询没有绑定可追踪的语义版本。",
                    "action": "review_semantic_model",
                }
            )
        for warning in schema_warnings:
            signals.append(
                {
                    "type": "schema_warning",
                    "severity": "medium",
                    "message": warning,
                    "action": "review_semantic_model",
                }
            )
        return signals

    def _metric_permission_constraints(
        self,
        *,
        metric_source_table: str,
        semantic: SemanticConfig,
        sensitive_fields: list[dict[str, Any]],
        role_policies: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        return {
            "sensitive_fields": [
                self._compact_sensitive_field(field)
                for field in sensitive_fields
                if field.get("table") == metric_source_table
            ],
            "role_policies": [
                self._compact_role_policy(policy)
                for policy in role_policies
                if self._role_policy_applies_to_table(policy, metric_source_table, semantic)
            ],
        }

    def _role_policy_applies_to_table(
        self,
        policy: dict[str, Any],
        table_name: str,
        semantic: SemanticConfig,
    ) -> bool:
        filters = policy.get("filters")
        if not isinstance(filters, list) or not filters:
            return True
        dimension_tables = {
            name: dimension.source_table
            for dimension in semantic.dimensions
            for name in {dimension.name, dimension.display_name, dimension.column}
            if name
        }
        for item in filters:
            if not isinstance(item, dict):
                continue
            dimension_name = str(item.get("dimension_name") or "")
            dimension_table = dimension_tables.get(dimension_name)
            if dimension_table is None or dimension_table == table_name:
                return True
        return False

    def _compact_sensitive_field(self, field: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "table": field.get("table"),
            "field": field.get("field"),
            "access": field.get("access"),
        }
        if field.get("mask_pattern"):
            payload["mask_pattern"] = field["mask_pattern"]
        return {key: value for key, value in payload.items() if value is not None}

    def _compact_role_policy(self, policy: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {"role": policy.get("role")}
        filters = policy.get("filters")
        if isinstance(filters, list):
            payload["filters"] = [dict(item) for item in filters if isinstance(item, dict)]
        if policy.get("description"):
            payload["description"] = policy["description"]
        return {key: value for key, value in payload.items() if value is not None}

    def build_safety_decisions(
        self,
        audit_log: list[dict[str, Any]],
        execution_result_payload: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        decisions: list[dict[str, Any]] = []
        if isinstance(execution_result_payload, dict):
            for item in execution_result_payload.get("safety_decisions") or []:
                if isinstance(item, dict):
                    decisions.append(dict(item))
        for event in audit_log:
            if event.get("action") not in {"sql_safety_decision", "safety_decision"}:
                continue
            payload = event.get("payload")
            if not isinstance(payload, dict):
                continue
            decision = str(payload.get("decision") or "allow")
            decisions.append(
                {
                    "decision": decision,
                    "reason": str(payload.get("reason") or ""),
                    "policy": str(payload.get("policy") or "unknown"),
                    "visible_to_user": bool(payload.get("visible_to_user", decision == "block")),
                    "risk_level": str(payload.get("risk_level") or "low"),
                    **{
                        str(key): value
                        for key, value in payload.items()
                        if key
                        not in {"decision", "reason", "policy", "visible_to_user", "risk_level"}
                    },
                }
            )
        return decisions

    def normalize_repair_attempt(self, attempt: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(attempt)
        success = str(normalized.get("status") or "").lower() in {
            "success",
            "succeeded",
            "recovered",
        }
        category = self._repair_category(normalized)
        normalized.setdefault("category", category)
        normalized.setdefault("before_sql", self._repair_before_sql(normalized))
        normalized.setdefault("after_sql", self._repair_after_sql(normalized))
        normalized.setdefault("success", success)
        normalized.setdefault(
            "hint",
            normalized.get("strategy")
            or normalized.get("reason")
            or normalized.get("message")
            or "",
        )
        normalized.setdefault("confidence", 0.8 if success else 0.4)
        normalized.setdefault("error_source", self._repair_error_source(normalized, category))
        return normalized

    def _candidate_table_names(self, grounded_context: dict[str, Any]) -> set[str]:
        names: set[str] = set()
        for key in ("candidate_tables", "required_tables"):
            for item in grounded_context.get(key) or []:
                if isinstance(item, str):
                    names.add(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    names.add(item["name"])
        return names

    def _repair_category(self, attempt: dict[str, Any]) -> str:
        category = attempt.get("category")
        if isinstance(category, str) and category:
            return category
        categories = attempt.get("categories")
        if isinstance(categories, list) and categories:
            return str(categories[0])
        taxonomy = self._dict_payload(attempt.get("repair_taxonomy"))
        failure = self._dict_payload(taxonomy.get("failure"))
        repair = self._dict_payload(taxonomy.get("repair"))
        repair_categories = repair.get("categories")
        failure_family = failure.get("family")
        if isinstance(failure_family, str) and failure_family:
            return failure_family
        if isinstance(repair_categories, list) and repair_categories:
            return str(repair_categories[0])
        return "unknown"

    def _repair_error_source(self, attempt: dict[str, Any], fallback: str) -> str:
        error_source = attempt.get("error_source")
        if isinstance(error_source, str) and error_source:
            return error_source
        error_type = attempt.get("error_type")
        if isinstance(error_type, str) and error_type:
            return error_type
        taxonomy = self._dict_payload(attempt.get("repair_taxonomy"))
        failure = self._dict_payload(taxonomy.get("failure"))
        failure_family = failure.get("family")
        if isinstance(failure_family, str) and failure_family:
            return failure_family
        return fallback

    def _repair_before_sql(self, attempt: dict[str, Any]) -> str | None:
        for key in ("before_sql", "failed_sql", "original_sql"):
            sql = attempt.get(key)
            if isinstance(sql, str) and sql:
                return sql
        return None

    def _repair_after_sql(self, attempt: dict[str, Any]) -> str | None:
        for key in ("after_sql", "repaired_sql"):
            sql = attempt.get(key)
            if isinstance(sql, str) and sql:
                return sql
        draft = self._dict_payload(attempt.get("draft"))
        steps = draft.get("steps")
        if isinstance(steps, list):
            for step in steps:
                if not isinstance(step, dict):
                    continue
                sql = step.get("sql")
                if isinstance(sql, str) and sql:
                    return sql
        return None

    @staticmethod
    def _dict_payload(value: Any) -> dict[str, Any]:
        return dict(value) if isinstance(value, dict) else {}

    @staticmethod
    def _dict_list_payload(value: Any) -> list[dict[str, Any]]:
        return [dict(item) for item in value or [] if isinstance(item, dict)]
