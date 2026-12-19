from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.db import QuerySessionModel, QuerySessionResultDatasetModel
from app.models.result_schemas import (
    ExecutionDataset,
    ExecutionResult,
)


class SessionResultDatasetService:
    """Owns dual-write / dual-read storage for execution result datasets."""

    storage_version = 1

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def store_execution_result(
        self,
        db: Session,
        session: QuerySessionModel,
        result: ExecutionResult,
        *,
        extra_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = result.model_dump(mode="json")
        datasets_payload = self._normalize_dataset_payloads(payload.pop("datasets", []))
        dataset_count = len(datasets_payload)
        payload_hash = self._dataset_payload_hash(datasets_payload)
        refs: list[dict[str, Any]] = []

        if self.settings.session_result_dataset_storage_enabled:
            refs = self._replace_session_datasets(
                db, session, datasets_payload, payload_hash=payload_hash
            )
        else:
            self._delete_session_datasets(db, session.id)

        session_row_payload = self._build_session_row_payload(
            base_payload=payload,
            datasets_payload=datasets_payload,
            refs=refs,
            dataset_count=dataset_count,
            payload_hash=payload_hash,
            extra_payload=extra_payload,
        )
        return session_row_payload

    def load_execution_result_payload(
        self,
        db: Session | None,
        session: QuerySessionModel,
    ) -> dict[str, Any] | None:
        session_row_payload = self._normalize_legacy_execution_summary(
            dict(session.execution_result_json or {})
        )
        if not session_row_payload:
            return None
        if not self.settings.session_result_dataset_storage_enabled or db is None:
            return session_row_payload

        storage_meta = self._storage_meta(session_row_payload)
        dataset_rows = (
            self._load_session_dataset_rows(db, session.id)
            if self.settings.session_result_prefer_storage_read
            else []
        )
        if dataset_rows:
            return self._hydrate_payload_with_storage(session_row_payload, dataset_rows)
        if self._session_row_payload_has_datasets(session_row_payload):
            return session_row_payload
        if self.settings.session_result_allow_session_row_fallback:
            return session_row_payload
        if storage_meta.get("dataset_count", 0):
            hydrated = dict(session_row_payload)
            hydrated["datasets"] = []
            warnings = list(hydrated.get("warnings", []) or [])
            warnings.append("结果集外部存储缺失，当前会话已降级为空结果集。")
            hydrated["warnings"] = list(dict.fromkeys(warnings))
            return hydrated
        return session_row_payload

    def _normalize_legacy_execution_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Adapt summary-only feedback restores to the current result contract."""
        if not payload or payload.get("status"):
            return payload
        if not any(
            key in payload
            for key in ("execution_status", "session_status", "dataset_count", "chart_count")
        ):
            return payload

        normalized = dict(payload)
        execution_status = str(payload.get("execution_status") or "").strip().lower()
        session_status = str(payload.get("session_status") or "").strip().lower()
        normalized["status"] = execution_status or (
            "success" if session_status == "completed" else session_status or "unknown"
        )
        normalized.setdefault("datasets", [])

        restored_summary = {
            key: payload[key]
            for key in (
                "session_status",
                "approval_status",
                "execution_status",
                "dataset_count",
                "chart_count",
            )
            if key in payload
        }
        derived_metrics = dict(payload.get("derived_metrics") or {})
        derived_metrics["restored_execution_summary"] = restored_summary
        normalized["derived_metrics"] = derived_metrics

        if int(payload.get("dataset_count") or 0) > 0 and not normalized["datasets"]:
            warnings = list(payload.get("warnings") or [])
            warnings.append("该历史恢复记录仅保留结果摘要，明细结果集不可用。")
            normalized["warnings"] = list(dict.fromkeys(warnings))
        return normalized

    def load_execution_result(
        self,
        db: Session | None,
        session: QuerySessionModel,
    ) -> ExecutionResult | None:
        payload = self.load_execution_result_payload(db, session)
        if not payload:
            return None
        return ExecutionResult.model_validate(payload)

    def dataset_count_from_payload(self, payload: dict[str, Any] | None) -> int:
        if not isinstance(payload, dict) or not payload:
            return 0
        dataset_count = payload.get("dataset_count")
        if isinstance(dataset_count, int):
            return max(dataset_count, 0)
        datasets = payload.get("datasets")
        if isinstance(datasets, list):
            return len(datasets)
        storage_meta = self._storage_meta(payload)
        if isinstance(storage_meta.get("dataset_count"), int):
            return max(int(storage_meta["dataset_count"]), 0)
        return 0

    def build_storage_report(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        query = db.query(QuerySessionModel).order_by(QuerySessionModel.updated_at.desc())
        if tenant_id:
            query = query.filter(QuerySessionModel.tenant_id == tenant_id)
        sessions = query.limit(max(1, min(limit, 5000))).all()

        summary: dict[str, Any] = {
            "sample_session_count": 0,
            "session_with_execution_result_count": 0,
            "session_with_nonempty_dataset_count": 0,
            "session_with_session_row_dataset_payload_count": 0,
            "session_with_storage_dataset_rows_count": 0,
            "storage_consistent_session_count": 0,
            "storage_inconsistent_session_count": 0,
            "summary_mode_ready_session_count": 0,
            "session_row_execution_result_avg_bytes": 0,
            "dataset_storage_avg_bytes": 0,
            "effective_session_row_payload_mode": self.settings.session_result_session_row_payload_mode,
        }
        heavy_samples: list[dict[str, Any]] = []
        session_row_bytes_total = 0
        storage_bytes_total = 0

        for session in sessions:
            payload = session.execution_result_json or {}
            if not isinstance(payload, dict) or not payload:
                continue
            summary["sample_session_count"] += 1
            summary["session_with_execution_result_count"] += 1
            dataset_count = self.dataset_count_from_payload(payload)
            if dataset_count > 0:
                summary["session_with_nonempty_dataset_count"] += 1
            session_row_bytes = self._json_size(payload)
            session_row_bytes_total += session_row_bytes
            dataset_rows = self._load_session_dataset_rows(db, session.id)
            storage_bytes = sum(self._json_size(row.payload_json or {}) for row in dataset_rows)
            storage_bytes_total += storage_bytes
            if self._session_row_payload_has_datasets(payload):
                summary["session_with_session_row_dataset_payload_count"] += 1
            if dataset_rows:
                summary["session_with_storage_dataset_rows_count"] += 1

            is_consistent = self._is_storage_consistent(payload, dataset_rows)
            if is_consistent:
                summary["storage_consistent_session_count"] += 1
            elif dataset_rows:
                summary["storage_inconsistent_session_count"] += 1
            summary_mode_ready = dataset_count <= 0 or (bool(dataset_rows) and is_consistent)
            if summary_mode_ready:
                summary["summary_mode_ready_session_count"] += 1

            heavy_samples.append(
                {
                    "session_id": session.id,
                    "tenant_id": session.tenant_id,
                    "datasource_id": session.datasource_id,
                    "status": session.status,
                    "session_row_execution_result_bytes": session_row_bytes,
                    "dataset_storage_bytes": storage_bytes,
                    "dataset_count": dataset_count,
                    "storage_dataset_count": len(dataset_rows),
                    "storage_consistent": is_consistent,
                    "summary_mode_ready": summary_mode_ready,
                }
            )

        sample_count = summary["sample_session_count"]
        if sample_count:
            summary["session_row_execution_result_avg_bytes"] = int(
                session_row_bytes_total / sample_count
            )
            summary["dataset_storage_avg_bytes"] = int(storage_bytes_total / sample_count)
        summary["recommended_session_row_payload_mode"] = (
            self._recommended_session_row_payload_mode(summary)
        )

        heavy_samples.sort(
            key=lambda item: (
                item["session_row_execution_result_bytes"],
                item["dataset_storage_bytes"],
                item["dataset_count"],
                item["session_id"],
            ),
            reverse=True,
        )

        return {
            "summary": summary,
            "top_heavy_sessions": heavy_samples[:10],
        }

    def backfill_execution_results(
        self,
        db: Session,
        *,
        tenant_id: str | None = None,
        limit: int | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        query = db.query(QuerySessionModel).order_by(QuerySessionModel.updated_at.desc())
        if tenant_id:
            query = query.filter(QuerySessionModel.tenant_id == tenant_id)
        sessions = query.limit(limit or self.settings.session_result_backfill_batch_size).all()

        scanned = 0
        eligible = 0
        backfilled = 0
        skipped = 0
        items: list[dict[str, Any]] = []

        for session in sessions:
            scanned += 1
            payload = session.execution_result_json or {}
            datasets_payload = payload.get("datasets", []) if isinstance(payload, dict) else []
            if not isinstance(datasets_payload, list) or not datasets_payload:
                skipped += 1
                continue
            existing_rows = self._load_session_dataset_rows(db, session.id)
            eligible += 1
            if existing_rows and self._is_storage_consistent(payload, existing_rows):
                skipped += 1
                items.append({"session_id": session.id, "status": "already_consistent"})
                continue

            result = ExecutionResult.model_validate(payload)
            session.execution_result_json = self.store_execution_result(db, session, result)
            backfilled += 1
            items.append(
                {
                    "session_id": session.id,
                    "status": "backfilled",
                    "dataset_count": len(result.datasets),
                }
            )

        if commit and backfilled:
            db.commit()

        return {
            "summary": {
                "scanned_session_count": scanned,
                "eligible_session_count": eligible,
                "backfilled_session_count": backfilled,
                "skipped_session_count": skipped,
            },
            "items": items,
        }

    def _build_session_row_payload(
        self,
        *,
        base_payload: dict[str, Any],
        datasets_payload: list[dict[str, Any]],
        refs: list[dict[str, Any]],
        dataset_count: int,
        payload_hash: str | None,
        extra_payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        payload = dict(base_payload)
        payload["dataset_count"] = dataset_count
        payload["dataset_storage"] = {
            "enabled": bool(self.settings.session_result_dataset_storage_enabled),
            "storage_version": self.storage_version,
            "dataset_count": dataset_count,
            "refs": refs,
            "payload_hash": payload_hash,
        }
        if (
            self.settings.session_result_session_row_payload_mode == "full"
            or not self.settings.session_result_dataset_storage_enabled
        ):
            payload["datasets"] = datasets_payload
        else:
            payload["datasets"] = []
        if extra_payload:
            payload.update(extra_payload)
        return payload

    def _replace_session_datasets(
        self,
        db: Session,
        session: QuerySessionModel,
        datasets_payload: list[dict[str, Any]],
        *,
        payload_hash: str | None,
    ) -> list[dict[str, Any]]:
        self._delete_session_datasets(db, session.id)
        refs: list[dict[str, Any]] = []
        for dataset_index, dataset_payload in enumerate(datasets_payload):
            row_count = dataset_payload.get("row_count", 0)
            columns = dataset_payload.get("columns", [])
            model = QuerySessionResultDatasetModel(
                tenant_id=session.tenant_id,
                session_id=session.id,
                dataset_index=dataset_index,
                step_id=str(dataset_payload.get("step_id") or ""),
                title=str(dataset_payload.get("title") or ""),
                row_count=int(row_count) if isinstance(row_count, int) else 0,
                column_count=len(columns) if isinstance(columns, list) else 0,
                payload_hash=payload_hash,
                payload_json=dataset_payload,
            )
            db.add(model)
            refs.append(
                {
                    "dataset_index": dataset_index,
                    "step_id": model.step_id,
                    "title": model.title,
                    "row_count": model.row_count,
                    "column_count": model.column_count,
                }
            )
        db.flush()
        return refs

    def _delete_session_datasets(self, db: Session, session_id: str) -> None:
        db.query(QuerySessionResultDatasetModel).filter(
            QuerySessionResultDatasetModel.session_id == session_id
        ).delete(synchronize_session=False)

    def _load_session_dataset_rows(
        self,
        db: Session,
        session_id: str,
    ) -> list[QuerySessionResultDatasetModel]:
        return (
            db.query(QuerySessionResultDatasetModel)
            .filter(QuerySessionResultDatasetModel.session_id == session_id)
            .order_by(QuerySessionResultDatasetModel.dataset_index.asc())
            .all()
        )

    def _hydrate_payload_with_storage(
        self,
        session_row_payload: dict[str, Any],
        dataset_rows: list[QuerySessionResultDatasetModel],
    ) -> dict[str, Any]:
        payload = dict(session_row_payload)
        payload["datasets"] = [row.payload_json or {} for row in dataset_rows]
        payload["dataset_count"] = len(dataset_rows)
        return payload

    def _is_storage_consistent(
        self,
        session_row_payload: dict[str, Any],
        dataset_rows: list[QuerySessionResultDatasetModel],
    ) -> bool:
        if not dataset_rows:
            return False
        storage_hash = self._dataset_payload_hash([row.payload_json or {} for row in dataset_rows])
        storage_meta = self._storage_meta(session_row_payload)
        expected_hash = storage_meta.get("payload_hash")
        if isinstance(expected_hash, str) and expected_hash:
            return expected_hash == storage_hash
        if self._session_row_payload_has_datasets(session_row_payload):
            return (
                self._dataset_payload_hash(session_row_payload.get("datasets", []))
                == storage_hash
            )
        return int(storage_meta.get("dataset_count", 0) or 0) == len(dataset_rows)

    def _session_row_payload_has_datasets(self, payload: dict[str, Any]) -> bool:
        datasets = payload.get("datasets")
        return isinstance(datasets, list) and bool(datasets)

    def _storage_meta(self, payload: dict[str, Any]) -> dict[str, Any]:
        storage_meta = payload.get("dataset_storage")
        return storage_meta if isinstance(storage_meta, dict) else {}

    def _normalize_dataset_payloads(self, payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for payload in payloads:
            dataset = ExecutionDataset.model_validate(payload)
            normalized.append(dataset.model_dump(mode="json"))
        return normalized

    def _recommended_session_row_payload_mode(self, summary: dict[str, Any]) -> str:
        nonempty_count = int(summary.get("session_with_nonempty_dataset_count", 0) or 0)
        ready_count = int(summary.get("summary_mode_ready_session_count", 0) or 0)
        inconsistent_count = int(summary.get("storage_inconsistent_session_count", 0) or 0)
        if nonempty_count > 0 and ready_count >= nonempty_count and inconsistent_count == 0:
            return "summary"
        return "full"

    def _dataset_payload_hash(self, payloads: list[dict[str, Any]]) -> str | None:
        if not payloads:
            return None
        encoded = json.dumps(
            payloads, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _json_size(self, payload: Any) -> int:
        return len(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8"))
