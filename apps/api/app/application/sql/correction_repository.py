from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.correction_schemas import (
    CorrectionRepositoryEntryRead,
    CorrectionRepositoryListRead,
)
from app.models.db import CorrectionRepositoryModel, QuerySessionModel
from app.models.result_schemas import (
    ExecutionResult,
)


class CorrectionRepositoryService:
    _whitespace_pattern = re.compile(r"\s+")
    _missing_identifier_patterns = [
        re.compile(r"no such column: ([A-Za-z0-9_\.]+)", flags=re.IGNORECASE),
        re.compile(r"unknown column '([^']+)'", flags=re.IGNORECASE),
        re.compile(r'column "?([A-Za-z0-9_\.]+)"? does not exist', flags=re.IGNORECASE),
    ]

    def __init__(self, repair_artifact_service: SQLRepairArtifactService | None = None) -> None:
        self.repair_artifact_service = repair_artifact_service or SQLRepairArtifactService()

    def record_successful_attempts(
        self,
        db: Session,
        session: QuerySessionModel,
        attempts: list[dict[str, Any]],
        *,
        failure: ExecutionResult | None = None,
    ) -> int:
        recorded_count = 0
        for attempt in attempts:
            if attempt.get("status") != "succeeded":
                continue
            categories = self._coerce_categories(attempt)
            if not categories:
                continue
            trigger = str(attempt.get("trigger") or "runtime")
            fallback_error_type = (
                str(failure.error_type)
                if failure is not None and failure.error_type is not None
                else None
            )
            error_type = str(attempt.get("error_type") or fallback_error_type or "PREFLIGHT")
            normalized_strategy = self._normalize_text(attempt.get("strategy"))
            issue_snapshot = self._build_issue_snapshot(
                request_payload=session.structured_request_json or {},
                failure=failure,
                trigger=trigger,
                error_type=error_type,
                primary_category=categories[0],
                categories=categories,
            )
            fix_snapshot = self._build_fix_snapshot(categories, normalized_strategy)
            issue_signature = self._hash_payload(self._issue_signature_payload(issue_snapshot))
            fix_signature = self._hash_payload(fix_snapshot)
            existing = (
                db.query(CorrectionRepositoryModel)
                .filter(CorrectionRepositoryModel.tenant_id == session.tenant_id)
                .filter(CorrectionRepositoryModel.datasource_id == session.datasource_id)
                .filter(CorrectionRepositoryModel.trigger == trigger)
                .filter(CorrectionRepositoryModel.issue_signature == issue_signature)
                .filter(CorrectionRepositoryModel.fix_signature == fix_signature)
                .first()
            )
            now = datetime.now(UTC)
            sample_payload = {
                "session_id": session.id,
                "attempt_no": attempt.get("attempt_no"),
                "message": attempt.get("message"),
                "categories": categories,
                "strategy": attempt.get("strategy"),
            }
            if existing is None:
                record = CorrectionRepositoryModel(
                    tenant_id=session.tenant_id,
                    datasource_id=session.datasource_id,
                    trigger=trigger,
                    error_type=error_type,
                    primary_category=categories[0] if categories else None,
                    categories_json=categories,
                    issue_signature=issue_signature,
                    fix_signature=fix_signature,
                    strategy_text=str(attempt.get("strategy") or ""),
                    usage_count=1,
                    success_count=1,
                    latest_session_id=session.id,
                    issue_snapshot_json=issue_snapshot,
                    fix_snapshot_json=fix_snapshot,
                    sample_payload_json=sample_payload,
                    last_applied_at=now,
                )
                db.add(record)
            else:
                existing.primary_category = (
                    categories[0] if categories else existing.primary_category
                )
                existing.categories_json = categories
                existing.error_type = str(
                    attempt.get("error_type")
                    or fallback_error_type
                    or existing.error_type
                    or "PREFLIGHT"
                )
                existing.strategy_text = str(
                    attempt.get("strategy") or existing.strategy_text or ""
                )
                existing.usage_count = int(existing.usage_count or 0) + 1
                existing.success_count = int(existing.success_count or 0) + 1
                existing.latest_session_id = session.id
                existing.issue_snapshot_json = issue_snapshot
                existing.fix_snapshot_json = fix_snapshot
                existing.sample_payload_json = sample_payload
                existing.last_applied_at = now
            recorded_count += 1
        if recorded_count:
            db.flush()
        return recorded_count

    def recall_strategy_categories(
        self,
        db: Session,
        *,
        tenant_id: str,
        datasource_id: str,
        trigger: str,
        request_payload: Any,
        failure: ExecutionResult,
        limit: int = 3,
    ) -> dict[str, Any]:
        category_hints = self._candidate_categories_for_failure(failure, request_payload)
        if not category_hints:
            return self._empty_recall_trace()

        base_query = (
            db.query(CorrectionRepositoryModel)
            .filter(CorrectionRepositoryModel.tenant_id == tenant_id)
            .filter(CorrectionRepositoryModel.datasource_id == datasource_id)
            .filter(CorrectionRepositoryModel.trigger == trigger)
        )
        if failure.error_type is not None:
            base_query = base_query.filter(
                CorrectionRepositoryModel.error_type == str(failure.error_type)
            )

        current_snapshots = [
            self._build_issue_snapshot(
                request_payload=request_payload,
                failure=failure,
                trigger=trigger,
                error_type=str(failure.error_type or "UNKNOWN"),
                primary_category=category,
                categories=category_hints,
            )
            for category in category_hints
        ]
        exact_matches: list[CorrectionRepositoryModel] = []
        safety_filtered_count = 0
        for snapshot in current_snapshots:
            signature = self._hash_payload(self._issue_signature_payload(snapshot))
            rows = (
                base_query.filter(
                    CorrectionRepositoryModel.primary_category == snapshot.get("primary_category")
                )
                .filter(CorrectionRepositoryModel.issue_signature == signature)
                .order_by(
                    CorrectionRepositoryModel.success_count.desc(),
                    CorrectionRepositoryModel.usage_count.desc(),
                    CorrectionRepositoryModel.last_applied_at.desc(),
                    CorrectionRepositoryModel.created_at.desc(),
                )
                .all()
            )
            for row in rows:
                if not self._passes_candidate_safety_checks(row, snapshot):
                    safety_filtered_count += 1
                    continue
                if row.id not in {item.id for item in exact_matches}:
                    exact_matches.append(row)
        if exact_matches:
            ranked_exact_matches = sorted(
                exact_matches,
                key=lambda row: self._candidate_sort_key(row, specificity_bonus=100),
                reverse=True,
            )[:limit]
            return self._build_recall_trace(
                match_mode="exact",
                rows=ranked_exact_matches,
                candidate_count=len(ranked_exact_matches),
                safety_filtered_count=safety_filtered_count,
            )

        fallback_candidates: list[tuple[int, CorrectionRepositoryModel]] = []
        pool = (
            base_query.order_by(
                CorrectionRepositoryModel.usage_count.desc(),
                CorrectionRepositoryModel.last_applied_at.desc(),
                CorrectionRepositoryModel.created_at.desc(),
            )
            .limit(50)
            .all()
        )
        preferred_categories = set(category_hints)
        current_snapshot = current_snapshots[0]
        for row in pool:
            row_primary_category = str(row.primary_category or "")
            row_categories = {
                str(item) for item in (row.categories_json or []) if isinstance(item, str) and item
            }
            if preferred_categories and not ({row_primary_category} | row_categories).intersection(
                preferred_categories
            ):
                continue
            if not self._passes_candidate_safety_checks(row, current_snapshot):
                safety_filtered_count += 1
                continue
            score = self._fallback_candidate_score(row.issue_snapshot_json or {}, current_snapshot)
            if score <= 0:
                continue
            fallback_candidates.append((score, row))
        if not fallback_candidates:
            return self._empty_recall_trace(safety_filtered_count=safety_filtered_count)

        ranked_fallback_matches = [
            row
            for _, row in sorted(
                fallback_candidates,
                key=lambda item: (item[0], *self._candidate_sort_key(item[1])),
                reverse=True,
            )[:limit]
        ]
        return self._build_recall_trace(
            match_mode="fallback",
            rows=ranked_fallback_matches,
            candidate_count=len(ranked_fallback_matches),
            safety_filtered_count=safety_filtered_count,
        )

    def list_entries(
        self,
        db: Session,
        *,
        datasource_id: str | None = None,
        actor: RequestContext | None = None,
        limit: int = 50,
    ) -> CorrectionRepositoryListRead:
        query = db.query(CorrectionRepositoryModel)
        if actor is not None:
            query = query.filter(CorrectionRepositoryModel.tenant_id == actor.tenant_id)
        if datasource_id:
            query = query.filter(CorrectionRepositoryModel.datasource_id == datasource_id)
        rows = (
            query.order_by(
                CorrectionRepositoryModel.usage_count.desc(),
                CorrectionRepositoryModel.last_applied_at.desc(),
                CorrectionRepositoryModel.created_at.desc(),
            )
            .limit(limit)
            .all()
        )
        top_category = self._top_category(rows)
        total_count = query.count()
        return CorrectionRepositoryListRead(
            total_count=total_count,
            top_category=top_category,
            entries=[self.serialize_entry(item) for item in rows],
        )

    def serialize_entry(self, item: CorrectionRepositoryModel) -> CorrectionRepositoryEntryRead:
        return CorrectionRepositoryEntryRead(
            id=item.id,
            tenant_id=item.tenant_id,
            datasource_id=item.datasource_id,
            trigger=item.trigger,
            error_type=item.error_type,
            primary_category=item.primary_category,
            categories=item.categories_json or [],
            strategy_text=item.strategy_text or "",
            usage_count=item.usage_count or 0,
            success_count=item.success_count or 0,
            latest_session_id=item.latest_session_id,
            issue_snapshot=item.issue_snapshot_json or {},
            fix_snapshot=item.fix_snapshot_json or {},
            sample_payload=item.sample_payload_json or {},
            last_applied_at=item.last_applied_at,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    def _coerce_categories(self, attempt: dict[str, Any]) -> list[str]:
        raw_categories = attempt.get("categories")
        if isinstance(raw_categories, list) and raw_categories:
            return list(dict.fromkeys(str(item) for item in raw_categories if item))
        return self.repair_artifact_service.classify_attempt_categories(attempt)

    def _normalize_text(self, value: Any) -> str:
        if not isinstance(value, str):
            return ""
        normalized = self._whitespace_pattern.sub(" ", value.strip())
        return normalized

    def _hash_payload(self, payload: dict[str, Any]) -> str:
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha1(serialized.encode("utf-8")).hexdigest()

    def _top_category(self, rows: list[CorrectionRepositoryModel]) -> str | None:
        counts: dict[str, int] = {}
        for row in rows:
            category = row.primary_category
            if not category:
                continue
            counts[category] = counts.get(category, 0) + int(row.usage_count or 0)
        if not counts:
            return None
        return max(counts.items(), key=lambda item: (item[1], item[0]))[0]

    def _build_issue_snapshot(
        self,
        *,
        request_payload: Any,
        failure: ExecutionResult | None,
        trigger: str,
        error_type: str,
        primary_category: str,
        categories: list[str],
    ) -> dict[str, Any]:
        request_fields = self._extract_request_fields(request_payload)
        normalized_issue_message = self._normalize_issue_message(
            failure.message if failure is not None else None
        )
        return {
            "schema_version": 2,
            "trigger": trigger,
            "error_type": error_type,
            "primary_category": primary_category,
            "categories": list(dict.fromkeys(categories)),
            "business_object": request_fields["business_object"],
            "metrics": request_fields["metrics"],
            "dimensions": request_fields["dimensions"],
            "filter_dimensions": request_fields["filter_dimensions"],
            "has_filters": request_fields["has_filters"],
            "time_range_present": request_fields["time_range_present"],
            "missing_identifier": self._extract_missing_identifier(
                failure.message if failure is not None else None
            ),
            "normalized_issue_message": normalized_issue_message,
            "failed_step_id": str(failure.failed_step_id or "") if failure is not None else "",
        }

    def _build_fix_snapshot(
        self, categories: list[str], normalized_strategy: str
    ) -> dict[str, Any]:
        return {
            "primary_category": categories[0] if categories else "",
            "categories": list(dict.fromkeys(categories)),
            "strategy": normalized_strategy,
        }

    def _issue_signature_payload(self, issue_snapshot: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema_version": int(issue_snapshot.get("schema_version") or 1),
            "trigger": str(issue_snapshot.get("trigger") or ""),
            "error_type": str(issue_snapshot.get("error_type") or ""),
            "primary_category": str(issue_snapshot.get("primary_category") or ""),
            "business_object": str(issue_snapshot.get("business_object") or ""),
            "metrics": list(issue_snapshot.get("metrics") or []),
            "dimensions": list(issue_snapshot.get("dimensions") or []),
            "filter_dimensions": list(issue_snapshot.get("filter_dimensions") or []),
            "has_filters": bool(issue_snapshot.get("has_filters")),
            "time_range_present": bool(issue_snapshot.get("time_range_present")),
            "missing_identifier": str(issue_snapshot.get("missing_identifier") or ""),
            "normalized_issue_message": str(issue_snapshot.get("normalized_issue_message") or ""),
            "failed_step_id": str(issue_snapshot.get("failed_step_id") or ""),
        }

    def _extract_request_fields(self, request_payload: Any) -> dict[str, Any]:
        payload: dict[str, Any] = request_payload if isinstance(request_payload, dict) else {}
        filters_payload = payload.get("filters")
        raw_filters: list[Any] = filters_payload if isinstance(filters_payload, list) else []
        filter_dimensions: list[str] = []
        for item in raw_filters:
            if not isinstance(item, dict):
                continue
            dimension_name = str(item.get("dimension_name") or "").strip()
            if dimension_name and dimension_name not in filter_dimensions:
                filter_dimensions.append(dimension_name)
        metrics_payload = payload.get("metrics")
        metrics = [
            str(item).strip()
            for item in (metrics_payload if isinstance(metrics_payload, list) else [])
            if isinstance(item, str) and item.strip()
        ]
        dimensions_payload = payload.get("dimensions")
        dimensions = [
            str(item).strip()
            for item in (dimensions_payload if isinstance(dimensions_payload, list) else [])
            if isinstance(item, str) and item.strip()
        ]
        return {
            "business_object": str(payload.get("business_object") or "").strip(),
            "metrics": list(dict.fromkeys(metrics)),
            "dimensions": list(dict.fromkeys(dimensions)),
            "filter_dimensions": filter_dimensions,
            "has_filters": bool(filter_dimensions),
            "time_range_present": bool(payload.get("time_range")),
        }

    def _candidate_categories_for_failure(
        self, failure: ExecutionResult, request_payload: Any
    ) -> list[str]:
        categories: list[str] = []
        if failure.error_type == "OBJECT_NOT_FOUND":
            categories.extend(["missing_column", "missing_table"])
        elif failure.error_type == "UNREASONABLE_RESULT":
            categories.append("join_path")
        elif failure.error_type == "DEPENDENCY_CONTRACT_DRIFT":
            message = str(failure.message or "")
            if any(
                keyword in message
                for keyword in (
                    "wrapper operator chain",
                    "后置 operator chain",
                    "后置算子链",
                    "wrapper chain",
                    "step graph",
                    "算子图",
                )
            ):
                categories.extend(["operator_chain", "conservative_regeneration"])
            else:
                categories.extend(["runtime_binding", "conservative_regeneration"])
        elif failure.error_type == "SYNTAX_ERROR":
            request_fields = self._extract_request_fields(request_payload)
            if request_fields["has_filters"]:
                categories.append("filter_relaxation")
            categories.append("conservative_regeneration")
        elif failure.error_type == "EMPTY_RESULT":
            request_fields = self._extract_request_fields(request_payload)
            categories.append("empty_table_pruning")
            if request_fields["has_filters"]:
                categories.append("filter_relaxation")
            if request_fields["time_range_present"]:
                categories.append("time_range_expand")
            categories.append("conservative_regeneration")
        elif failure.error_type == "UNKNOWN":
            request_fields = self._extract_request_fields(request_payload)
            if request_fields["time_range_present"]:
                categories.append("time_range_expand")
            categories.append("conservative_regeneration")
        else:
            categories.append("conservative_regeneration")
        return list(dict.fromkeys(category for category in categories if category))

    def _passes_candidate_safety_checks(
        self,
        row: CorrectionRepositoryModel,
        current_snapshot: dict[str, Any],
    ) -> bool:
        current_error_type = str(current_snapshot.get("error_type") or "")
        if row.error_type and current_error_type and row.error_type != current_error_type:
            return False
        snapshot = row.issue_snapshot_json or {}
        current_missing_identifier = str(current_snapshot.get("missing_identifier") or "")
        row_missing_identifier = str(snapshot.get("missing_identifier") or "")
        if (
            current_missing_identifier
            and row_missing_identifier
            and row_missing_identifier != current_missing_identifier
        ):
            return False
        current_failed_step_id = str(current_snapshot.get("failed_step_id") or "")
        row_failed_step_id = str(snapshot.get("failed_step_id") or "")
        if (
            current_failed_step_id
            and row_failed_step_id
            and row_failed_step_id != current_failed_step_id
        ):
            return False
        return True

    def _fallback_candidate_score(
        self,
        row_snapshot: dict[str, Any],
        current_snapshot: dict[str, Any],
    ) -> int:
        score = 0
        if str(row_snapshot.get("primary_category") or "") == str(
            current_snapshot.get("primary_category") or ""
        ):
            score += 6
        row_categories = {
            str(item)
            for item in (row_snapshot.get("categories") or [])
            if isinstance(item, str) and item
        }
        current_categories = {
            str(item)
            for item in (current_snapshot.get("categories") or [])
            if isinstance(item, str) and item
        }
        score += len(row_categories.intersection(current_categories)) * 2
        if str(row_snapshot.get("business_object") or "") == str(
            current_snapshot.get("business_object") or ""
        ):
            score += 3
        row_metrics = set(self._normalize_name_list(row_snapshot.get("metrics")))
        current_metrics = set(self._normalize_name_list(current_snapshot.get("metrics")))
        score += len(row_metrics.intersection(current_metrics)) * 2
        row_dimensions = set(self._normalize_name_list(row_snapshot.get("dimensions")))
        current_dimensions = set(self._normalize_name_list(current_snapshot.get("dimensions")))
        score += len(row_dimensions.intersection(current_dimensions))
        row_filter_dimensions = set(
            self._normalize_name_list(row_snapshot.get("filter_dimensions"))
        )
        current_filter_dimensions = set(
            self._normalize_name_list(current_snapshot.get("filter_dimensions"))
        )
        score += len(row_filter_dimensions.intersection(current_filter_dimensions))
        if bool(row_snapshot.get("has_filters")) == bool(current_snapshot.get("has_filters")):
            score += 1
        if bool(row_snapshot.get("time_range_present")) == bool(
            current_snapshot.get("time_range_present")
        ):
            score += 1
        row_message = str(row_snapshot.get("normalized_issue_message") or "")
        current_message = str(current_snapshot.get("normalized_issue_message") or "")
        if row_message and current_message:
            if row_message == current_message:
                score += 4
            elif row_message in current_message or current_message in row_message:
                score += 2
        return score

    def _candidate_sort_key(
        self,
        row: CorrectionRepositoryModel,
        *,
        specificity_bonus: int = 0,
    ) -> tuple[float, int, datetime, int]:
        usage_count = int(row.usage_count or 0)
        success_count = int(row.success_count or 0)
        success_rate = success_count / max(usage_count, 1)
        snapshot = row.issue_snapshot_json or {}
        specificity = self._snapshot_specificity(snapshot)
        timestamp = row.last_applied_at or row.created_at or datetime.fromtimestamp(0, tz=UTC)
        return (success_rate, usage_count, timestamp, specificity + specificity_bonus)

    def _snapshot_specificity(self, snapshot: dict[str, Any]) -> int:
        keys = [
            "primary_category",
            "business_object",
            "missing_identifier",
            "normalized_issue_message",
            "failed_step_id",
        ]
        score = sum(1 for key in keys if snapshot.get(key))
        score += len(self._normalize_name_list(snapshot.get("metrics")))
        score += len(self._normalize_name_list(snapshot.get("dimensions")))
        score += len(self._normalize_name_list(snapshot.get("filter_dimensions")))
        return score

    def _normalize_issue_message(self, value: Any) -> str:
        normalized = self._normalize_text(value)
        if not normalized:
            return ""
        return normalized.lower()

    def _extract_missing_identifier(self, error_message: Any) -> str | None:
        if not isinstance(error_message, str) or not error_message.strip():
            return None
        for pattern in self._missing_identifier_patterns:
            match = pattern.search(error_message)
            if match:
                return match.group(1).split(".")[-1]
        return None

    def _normalize_name_list(self, payload: Any) -> list[str]:
        if not isinstance(payload, list):
            return []
        values = []
        for item in payload:
            if not isinstance(item, str):
                continue
            normalized = item.strip()
            if normalized and normalized not in values:
                values.append(normalized)
        return values

    def _empty_recall_trace(self, *, safety_filtered_count: int = 0) -> dict[str, Any]:
        return {
            "match_mode": "none",
            "candidate_count": 0,
            "selected_entry_ids": [],
            "suggested_categories": [],
            "safety_filtered_count": safety_filtered_count,
        }

    def _build_recall_trace(
        self,
        *,
        match_mode: str,
        rows: list[CorrectionRepositoryModel],
        candidate_count: int,
        safety_filtered_count: int,
    ) -> dict[str, Any]:
        suggested_categories: list[str] = []
        for row in rows:
            row_categories = [
                str(item) for item in (row.categories_json or []) if isinstance(item, str) and item
            ]
            for category in (
                [row.primary_category] if row.primary_category else []
            ) + row_categories:
                if category and category not in suggested_categories:
                    suggested_categories.append(category)
        return {
            "match_mode": match_mode,
            "candidate_count": candidate_count,
            "selected_entry_ids": [row.id for row in rows],
            "suggested_categories": suggested_categories,
            "safety_filtered_count": safety_filtered_count,
        }
