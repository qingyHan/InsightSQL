from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy.orm import Session, undefer_group

from app.application.query.session_diagnostics import SessionDiagnosticsService
from app.application.query.session_projection import SessionProjectionService
from app.application.query_service_registry import query_service_registry
from app.core.config import get_settings
from app.core.ttl_cache import TTLCache
from app.models.db import QuerySessionModel
from app.models.enums import QuerySessionStatus
from app.models.query_session_schemas import (
    QuerySessionRead,
)

METRIC_INTENT_KEYWORDS = (
    "营收",
    "销售额",
    "销售总额",
    "收入",
    "gmv",
    "GMV",
    "毛利",
)


class ApprovalQueueReviewService:
    def __init__(
        self,
        projection_service: SessionProjectionService | None = None,
        diagnostics_service: SessionDiagnosticsService | None = None,
    ) -> None:
        self.projection_service = (
            projection_service or query_service_registry.session_projection_service
        )
        self.diagnostics_service = (
            diagnostics_service or query_service_registry.session_diagnostics_service
        )
        settings = get_settings()
        self._cache = TTLCache(
            0 if settings.app_env == "test" else settings.approval_queue_review_cache_ttl_seconds,
            settings.control_plane_cache_max_entries,
        )

    def _cache_key(self, *, tenant_id: str | None, user_id: str | None, stale_hours: int) -> str:
        tenant_part = tenant_id or "all"
        user_part = user_id or "all"
        return f"{tenant_part}:{user_part}:{stale_hours}"

    def _review_cache_key(
        self, *, tenant_id: str | None, user_id: str | None, stale_hours: int
    ) -> str:
        return f"review:{self._cache_key(tenant_id=tenant_id, user_id=user_id, stale_hours=stale_hours)}"

    def _summary_cache_key(
        self, *, tenant_id: str | None, user_id: str | None, stale_hours: int
    ) -> str:
        return f"summary:{self._cache_key(tenant_id=tenant_id, user_id=user_id, stale_hours=stale_hours)}"

    def _build_scoped_query(
        self,
        db: Session,
        *,
        tenant_id: str | None,
        user_id: str | None,
    ):
        query = db.query(QuerySessionModel).filter(
            QuerySessionModel.status.in_(
                [
                    QuerySessionStatus.APPROVAL_PENDING.value,
                    QuerySessionStatus.CLARIFY_PENDING.value,
                ]
            )
        )
        if tenant_id:
            query = query.filter(QuerySessionModel.tenant_id == tenant_id)
        if user_id:
            query = query.filter(QuerySessionModel.user_id == user_id)
        return query

    def _build_summary_rows(
        self,
        db: Session,
        *,
        tenant_id: str | None,
        user_id: str | None,
    ) -> list[dict[str, Any]]:
        rows = (
            self._build_scoped_query(db, tenant_id=tenant_id, user_id=user_id)
            .with_entities(
                QuerySessionModel.id,
                QuerySessionModel.tenant_id,
                QuerySessionModel.datasource_id,
                QuerySessionModel.status,
                QuerySessionModel.raw_question,
                QuerySessionModel.updated_at,
                QuerySessionModel.structured_request_json,
                QuerySessionModel.sql_draft_json,
                QuerySessionModel.clarification_questions,
            )
            .order_by(QuerySessionModel.updated_at.asc())
            .all()
        )
        return [
            {
                "session_id": row.id,
                "tenant_id": row.tenant_id,
                "datasource_id": row.datasource_id,
                "queue_type": row.status,
                "question": row.raw_question or "",
                "question_normalized": self._normalize_question(row.raw_question),
                "updated_at": row.updated_at,
                "structured_request": row.structured_request_json or {},
                "sql_draft": row.sql_draft_json or {},
                "clarification_questions": row.clarification_questions or [],
            }
            for row in rows
        ]

    def _build_summary_rows_from_sessions(
        self, sessions: list[QuerySessionModel]
    ) -> list[dict[str, Any]]:
        return [
            {
                "session_id": session.id,
                "tenant_id": session.tenant_id,
                "datasource_id": session.datasource_id,
                "queue_type": session.status,
                "question": session.raw_question or "",
                "question_normalized": self._normalize_question(session.raw_question),
                "updated_at": session.updated_at,
                "structured_request": session.structured_request_json or {},
                "sql_draft": session.sql_draft_json or {},
                "clarification_questions": session.clarification_questions or [],
            }
            for session in sessions
        ]

    def build_summary(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        user_id: str | None = None,
        stale_hours: int = 24,
    ) -> dict[str, Any]:
        cache_key = self._summary_cache_key(
            tenant_id=tenant_id, user_id=user_id, stale_hours=stale_hours
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cast(dict[str, Any], cached)
        now = datetime.now(UTC)
        summary_rows = self._build_summary_rows(db, tenant_id=tenant_id, user_id=user_id)
        summary = self._build_summary_payload(summary_rows, now=now, stale_hours=stale_hours)
        self._cache.set(cache_key, summary)
        return summary

    def build_review(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        user_id: str | None = None,
        stale_hours: int = 24,
    ) -> dict[str, Any]:
        cache_key = self._review_cache_key(
            tenant_id=tenant_id, user_id=user_id, stale_hours=stale_hours
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cast(dict[str, Any], cached)
        summary_cache_key = self._summary_cache_key(
            tenant_id=tenant_id, user_id=user_id, stale_hours=stale_hours
        )
        session_models = (
            self._build_scoped_query(db, tenant_id=tenant_id, user_id=user_id)
            .options(undefer_group("heavy"))
            .order_by(QuerySessionModel.updated_at.asc())
            .all()
        )
        session_ids = [session.id for session in session_models]
        repair_attempt_map = self.projection_service.repair_attempt_service.load_attempt_map(
            db, session_ids
        )
        state_history_map = self.projection_service.session_state_history_service.load_timeline_map(
            db, session_ids
        )
        audit_event_map = self.projection_service.audit_service.load_session_event_map(
            db, session_ids
        )
        now = datetime.now(UTC)
        items = [
            self._build_item(
                db,
                session,
                now=now,
                stale_hours=stale_hours,
                repair_attempts=repair_attempt_map.get(
                    session.id, session.repair_attempts_json or []
                ),
                state_history=state_history_map.get(session.id, session.state_history_json or []),
                audit_events=audit_event_map.get(session.id, session.audit_log_json or []),
            )
            for session in session_models
        ]
        self._annotate_duplicate_clusters(items)
        summary_rows = self._build_summary_rows_from_sessions(session_models)
        summary = self._build_summary_payload(summary_rows, now=now, stale_hours=stale_hours)
        self._cache.set(summary_cache_key, summary)
        payload = {"summary": summary, "items": items}
        self._cache.set(cache_key, payload)
        return payload

    def _build_summary_payload(
        self,
        summary_rows: list[dict[str, Any]],
        *,
        now: datetime,
        stale_hours: int,
    ) -> dict[str, Any]:
        action_counts: Counter[str] = Counter()
        risk_counts: Counter[str] = Counter()
        approval_ages: list[float] = []
        clarify_ages: list[float] = []
        duplicate_clusters: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for row in summary_rows:
            if row["queue_type"] != QuerySessionStatus.APPROVAL_PENDING.value:
                continue
            cluster_key = (row["tenant_id"], row["datasource_id"], row["question_normalized"])
            duplicate_clusters.setdefault(cluster_key, []).append(row)

        duplicate_cluster_sizes: dict[tuple[str, str, str], int] = {}
        canonical_session_ids: set[str] = set()
        for cluster_key, cluster_rows in duplicate_clusters.items():
            duplicate_cluster_sizes[cluster_key] = len(cluster_rows)
            if len(cluster_rows) <= 1:
                continue
            cluster_rows.sort(
                key=lambda row: (
                    row["updated_at"].isoformat()
                    if hasattr(row["updated_at"], "isoformat")
                    else "",
                    row["session_id"],
                ),
                reverse=True,
            )
            canonical_session_ids.add(cluster_rows[0]["session_id"])

        pending_session_count = len(summary_rows)
        approval_pending_session_count = 0
        clarify_pending_session_count = 0
        approval_duplicate_session_count = 0
        approval_duplicate_question_cluster_count = 0
        approval_metric_intent_session_count = 0
        approval_default_metric_fallback_session_count = 0
        approval_semantic_misaligned_session_count = 0
        approval_raw_business_object_session_count = 0
        approval_recommended_reject_session_count = 0
        approval_recommended_dedupe_session_count = 0
        clarify_stale_session_count = 0
        clarify_requires_time_range_session_count = 0

        for cluster_size in duplicate_cluster_sizes.values():
            if cluster_size > 1:
                approval_duplicate_question_cluster_count += 1
                approval_duplicate_session_count += cluster_size

        for row in summary_rows:
            question = row["question"]
            metric_intent_detected = self._contains_metric_intent(question)
            default_metric_fallback = self._is_default_metric_fallback_payload(
                row["structured_request"],
                row["sql_draft"],
            )
            raw_business_object = self._is_raw_business_object(row["structured_request"])
            semantic_misaligned = metric_intent_detected and default_metric_fallback
            requires_time_range = self._requires_time_range_payload(row["clarification_questions"])
            age_hours = self._age_hours(row["updated_at"], now)
            is_duplicate = (
                row["queue_type"] == QuerySessionStatus.APPROVAL_PENDING.value
                and duplicate_cluster_sizes.get(
                    (row["tenant_id"], row["datasource_id"], row["question_normalized"]), 0
                )
                > 1
            )
            is_canonical_duplicate = is_duplicate and row["session_id"] in canonical_session_ids
            if row["queue_type"] == QuerySessionStatus.APPROVAL_PENDING.value:
                approval_pending_session_count += 1
                approval_ages.append(age_hours)
                if metric_intent_detected:
                    approval_metric_intent_session_count += 1
                    risk_counts["metric_intent_detected"] += 1
                if default_metric_fallback:
                    approval_default_metric_fallback_session_count += 1
                    risk_counts["default_metric_fallback"] += 1
                if semantic_misaligned:
                    approval_semantic_misaligned_session_count += 1
                    approval_recommended_reject_session_count += 1
                    action_counts["reject_and_regenerate"] += 1
                    risk_counts["semantic_misaligned"] += 1
                if raw_business_object:
                    approval_raw_business_object_session_count += 1
                    risk_counts["raw_business_object"] += 1
                if is_duplicate:
                    risk_counts["duplicate_pending"] += 1
                if semantic_misaligned:
                    pass
                elif is_duplicate and not is_canonical_duplicate:
                    action_counts["reject_duplicate"] += 1
                    approval_recommended_dedupe_session_count += 1
                elif is_duplicate:
                    action_counts["review_canonical_duplicate"] += 1
                else:
                    action_counts["review_before_approval"] += 1
            elif row["queue_type"] == QuerySessionStatus.CLARIFY_PENDING.value:
                clarify_pending_session_count += 1
                clarify_ages.append(age_hours)
                action_counts["resolve_required_clarification"] += 1
                if age_hours >= stale_hours:
                    clarify_stale_session_count += 1
                    risk_counts["clarify_stale"] += 1
                if requires_time_range:
                    clarify_requires_time_range_session_count += 1
                    risk_counts["clarify_missing_time_range"] += 1

        return {
            "pending_session_count": pending_session_count,
            "approval_pending_session_count": approval_pending_session_count,
            "clarify_pending_session_count": clarify_pending_session_count,
            "approval_duplicate_question_cluster_count": approval_duplicate_question_cluster_count,
            "approval_duplicate_session_count": approval_duplicate_session_count,
            "approval_metric_intent_session_count": approval_metric_intent_session_count,
            "approval_default_metric_fallback_session_count": approval_default_metric_fallback_session_count,
            "approval_semantic_misaligned_session_count": approval_semantic_misaligned_session_count,
            "approval_raw_business_object_session_count": approval_raw_business_object_session_count,
            "approval_recommended_reject_session_count": approval_recommended_reject_session_count,
            "approval_recommended_dedupe_session_count": approval_recommended_dedupe_session_count,
            "clarify_stale_session_count": clarify_stale_session_count,
            "clarify_requires_time_range_session_count": clarify_requires_time_range_session_count,
            "oldest_pending_approval_age_hours": max(approval_ages) if approval_ages else None,
            "oldest_pending_clarify_age_hours": max(clarify_ages) if clarify_ages else None,
            "action_counts": dict(action_counts),
            "risk_counts": dict(risk_counts),
        }

    def _build_item(
        self,
        db: Session,
        session: QuerySessionModel,
        *,
        now: datetime,
        stale_hours: int,
        repair_attempts: list[dict[str, Any]],
        state_history: list[dict[str, Any]],
        audit_events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        serialized = self.projection_service.serialize(
            session,
            db=db,
            repair_attempts=repair_attempts,
            state_history=state_history,
            audit_events=audit_events,
        )
        timing_summary = self.diagnostics_service.build_timing_summary(serialized)
        diagnostics = self.diagnostics_service.build_session_diagnostics(serialized, timing_summary)
        structured_request = serialized.structured_request
        sql_draft = serialized.sql_draft
        normalized_question = self._normalize_question(serialized.raw_question)
        age_hours = self._age_hours(session.updated_at, now)
        question = serialized.raw_question or ""
        metric_intent_detected = self._contains_metric_intent(question)
        default_metric_fallback = self._is_default_metric_fallback(serialized)
        business_object = structured_request.business_object if structured_request else None
        raw_business_object = bool(
            isinstance(business_object, str)
            and business_object
            and business_object.startswith("raw_")
        )
        semantic_misaligned = metric_intent_detected and default_metric_fallback
        clarification_questions = [
            question for question in serialized.clarification_questions if question.required
        ]
        requires_time_range = any(
            question.key == "time_range" for question in clarification_questions
        )
        clarify_stale = (
            session.status == QuerySessionStatus.CLARIFY_PENDING.value and age_hours >= stale_hours
        )
        reasons: list[str] = []
        if semantic_misaligned:
            reasons.append("业务指标问题被默认降级成 record_count")
        if raw_business_object and metric_intent_detected:
            reasons.append("业务指标问题当前落在 raw_* 原始表对象上")
        if session.status == QuerySessionStatus.CLARIFY_PENDING.value and requires_time_range:
            reasons.append("仍缺少时间范围澄清")
        if clarify_stale:
            reasons.append(f"澄清已停留超过 {stale_hours} 小时")

        recommended_action = "review_before_approval"
        suggested_comment = None
        if session.status == QuerySessionStatus.CLARIFY_PENDING.value:
            recommended_action = "resolve_required_clarification"
            suggested_comment = "补充时间范围后再继续理解与生成。"
        elif semantic_misaligned:
            recommended_action = "reject_and_regenerate"
            suggested_comment = (
                f"驳回：当前将“{question}”降级为 record_count，且落在 "
                f"{structured_request.business_object if structured_request else '未知对象'}，"
                "建议回到理解/语义层重新生成。"
            )

        return {
            "session_id": session.id,
            "tenant_id": session.tenant_id,
            "queue_type": session.status,
            "datasource_id": session.datasource_id,
            "question": question,
            "question_normalized": normalized_question,
            "age_hours": age_hours,
            "updated_at": session.updated_at.isoformat() if session.updated_at else None,
            "created_at": session.created_at.isoformat() if session.created_at else None,
            "approval_attention_level": diagnostics.get("approval_attention_level"),
            "approval_attention_level_label": diagnostics.get("approval_attention_level_label"),
            "approval_review_required": bool(diagnostics.get("approval_review_required", False)),
            "business_object": structured_request.business_object if structured_request else None,
            "metrics": list(structured_request.metrics or []) if structured_request else [],
            "dimensions": list(structured_request.dimensions or []) if structured_request else [],
            "time_range": structured_request.time_range if structured_request else None,
            "clarification_questions": [
                {
                    "key": question.key,
                    "question": question.question,
                    "required": question.required,
                    "options": list(question.options or []),
                }
                for question in serialized.clarification_questions
            ],
            "metric_intent_detected": metric_intent_detected,
            "default_metric_fallback": default_metric_fallback,
            "raw_business_object": raw_business_object,
            "semantic_misaligned": semantic_misaligned,
            "requires_time_range": requires_time_range,
            "clarify_stale": clarify_stale,
            "duplicate_cluster_key": None,
            "duplicate_cluster_size": 1,
            "duplicate_role": "unique",
            "sql_preview": [
                {
                    "step_id": step.step_id,
                    "target_tables": list(step.target_tables or []),
                    "target_fields": list(step.target_fields or []),
                    "risk_level": step.risk_level,
                    "estimated_scan_level": step.estimated_scan_level,
                    "sql": step.sql,
                }
                for step in (sql_draft.steps if sql_draft else [])
            ],
            "reasons": reasons,
            "recommended_action": recommended_action,
            "suggested_comment": suggested_comment,
        }

    def _annotate_duplicate_clusters(self, items: list[dict[str, Any]]) -> None:
        approval_items = [
            item
            for item in items
            if item["queue_type"] == QuerySessionStatus.APPROVAL_PENDING.value
        ]
        clusters: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for item in approval_items:
            key = (item["tenant_id"], item["datasource_id"], item["question_normalized"])
            clusters.setdefault(key, []).append(item)

        for (_, _, normalized_question), cluster_items in clusters.items():
            if len(cluster_items) <= 1:
                continue
            cluster_items.sort(
                key=lambda item: (item["updated_at"] or "", item["session_id"]), reverse=True
            )
            canonical_session_id = cluster_items[0]["session_id"]
            cluster_key = f"dup::{normalized_question}"
            for index, item in enumerate(cluster_items):
                item["duplicate_cluster_key"] = cluster_key
                item["duplicate_cluster_size"] = len(cluster_items)
                if index == 0:
                    item["duplicate_role"] = "canonical"
                    if item["recommended_action"] == "review_before_approval":
                        item["recommended_action"] = "review_canonical_duplicate"
                        item["reasons"].append(
                            "当前问题在待审批队列中存在重复题，需先确定保留哪一条"
                        )
                else:
                    item["duplicate_role"] = "duplicate"
                    item["reasons"].append(f"与会话 {canonical_session_id} 构成重复待审批问题")
                    if item["recommended_action"] == "review_before_approval":
                        item["recommended_action"] = "reject_duplicate"
                        item["suggested_comment"] = (
                            f"驳回：与会话 {canonical_session_id} 为重复待审批问题，保留一条即可。"
                        )

    def _contains_metric_intent(self, question: str) -> bool:
        normalized = question.casefold()
        return any(keyword.casefold() in normalized for keyword in METRIC_INTENT_KEYWORDS)

    def _is_default_metric_fallback(self, session: QuerySessionRead) -> bool:
        structured_request = session.structured_request
        sql_draft = session.sql_draft
        return self._is_default_metric_fallback_payload(structured_request, sql_draft)

    def _is_default_metric_fallback_payload(
        self,
        structured_request: Any,
        sql_draft: Any,
    ) -> bool:
        if isinstance(structured_request, dict):
            assumptions_source = structured_request.get("assumptions", [])
            metrics_source = structured_request.get("metrics", [])
        else:
            assumptions_source = structured_request.assumptions if structured_request else []
            metrics_source = structured_request.metrics if structured_request else []
        assumptions = [item for item in assumptions_source if isinstance(item, str)]
        if any("默认指标" in item or "记录数" in item for item in assumptions):
            return True
        if metrics_source:
            return False
        if sql_draft is None:
            return False
        if isinstance(sql_draft, dict):
            steps = sql_draft.get("steps", [])
        else:
            steps = sql_draft.steps
        for step in steps:
            target_fields = (
                step.get("target_fields", []) if isinstance(step, dict) else step.target_fields
            )
            sql_text = step.get("sql", "") if isinstance(step, dict) else step.sql
            if any(str(field).lower() == "record_count" for field in target_fields):
                return True
            if isinstance(sql_text, str) and "count(*)" in sql_text.lower():
                return True
        return False

    def _requires_time_range_payload(self, clarification_questions: Any) -> bool:
        if not isinstance(clarification_questions, list):
            return False
        return any(
            isinstance(item, dict)
            and item.get("key") == "time_range"
            and bool(item.get("required"))
            for item in clarification_questions
        )

    def _is_raw_business_object(self, structured_request: Any) -> bool:
        if isinstance(structured_request, dict):
            business_object = structured_request.get("business_object")
        else:
            business_object = getattr(structured_request, "business_object", None)
        return isinstance(business_object, str) and business_object.startswith("raw_")

    def _normalize_question(self, value: str | None) -> str:
        if not value:
            return ""
        return re.sub(r"[\W_]+", "", value.casefold())

    def _age_hours(self, value: datetime | None, now: datetime) -> float:
        if value is None:
            return 0.0
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return round(max((now - value).total_seconds(), 0.0) / 3600, 1)

    def _max_age_hours(self, items: list[dict[str, Any]]) -> float | None:
        if not items:
            return None
        return max(float(item["age_hours"]) for item in items)


approval_queue_review_service = ApprovalQueueReviewService()
