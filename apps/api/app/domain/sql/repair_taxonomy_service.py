from __future__ import annotations

import hashlib
import re
from typing import Any

from app.models.enums import ExecutionErrorType


class SQLRepairTaxonomyService:
    """Normalizes SQL failure and repair attempt diagnostics for evaluation."""

    def build_attempt_taxonomy(
        self,
        *,
        attempt: dict[str, Any],
        error_type: ExecutionErrorType | str | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        categories = self._read_string_list(attempt.get("categories"))
        trigger = self._read_string(attempt.get("trigger")) or "runtime"
        status = self._read_string(attempt.get("status")) or "unknown"
        layer = self._read_string(attempt.get("repair_layer")) or self._infer_layer(attempt)
        changed_artifacts = self._read_string_list(attempt.get("changed_artifacts"))
        draft_sources = self._read_string_list(attempt.get("draft_generation_sources"))
        failure = self.build_failure_taxonomy(error_type=error_type, message=message)
        if failure.get("family") == "unknown":
            failure_family = self._failure_family_from_categories(categories)
            if failure_family:
                failure = {**failure, "family": failure_family}

        return {
            "version": "0.1",
            "failure": failure,
            "repair": {
                "trigger": trigger,
                "status": status,
                "categories": categories,
                "primary_category": categories[0] if categories else None,
                "layer": layer,
                "changed_artifacts": changed_artifacts,
                "draft_generation_sources": draft_sources,
                "repository_recall_mode": self._read_nested_string(
                    attempt, "repository_recall", "match_mode"
                ),
                "window_reason": self._read_nested_string(
                    attempt, "window_repair_diagnostics", "reason_code"
                ),
                "window_scope": self._read_nested_string(
                    attempt, "window_repair_diagnostics", "scope"
                ),
                "role_scope_alignment_resolved": self._read_nested_bool(
                    attempt, "role_scope_alignment_diagnostics", "resolved"
                ),
            },
            "outcome": {
                "resolved": status == "succeeded",
                "needs_user_input": self._needs_user_input(failure, categories, status),
                "retryable": self._retryable(failure, categories),
            },
        }

    def build_failure_taxonomy(
        self,
        *,
        error_type: ExecutionErrorType | str | None,
        message: str | None,
    ) -> dict[str, Any]:
        normalized_error_type = self._normalize_error_type(error_type)
        family = self._failure_family(normalized_error_type)
        normalized_message = self._normalize_message(message)
        return {
            "error_type": normalized_error_type,
            "family": family,
            "message_signature": self._message_signature(normalized_message),
            "message_preview": normalized_message[:160] if normalized_message else None,
        }

    @staticmethod
    def _failure_family(error_type: str | None) -> str:
        return {
            ExecutionErrorType.SYNTAX_ERROR.value: "sql_syntax",
            ExecutionErrorType.OBJECT_NOT_FOUND.value: "schema_reference",
            ExecutionErrorType.PERMISSION_DENIED.value: "permission",
            ExecutionErrorType.TIMEOUT.value: "timeout",
            ExecutionErrorType.EMPTY_RESULT.value: "empty_result",
            ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT.value: "contract_drift",
            ExecutionErrorType.UNREASONABLE_RESULT.value: "semantic_result",
            ExecutionErrorType.UNKNOWN.value: "unknown",
        }.get(error_type or "", "unknown")

    @staticmethod
    def _failure_family_from_categories(categories: list[str]) -> str | None:
        category_set = set(categories)
        if category_set & {"missing_column", "missing_table", "join_path"}:
            return "schema_reference"
        if category_set & {"runtime_binding", "operator_chain"}:
            return "contract_drift"
        if category_set & {"filter_relaxation", "time_range_expand", "empty_table_pruning"}:
            return "empty_result"
        return None

    @staticmethod
    def _needs_user_input(
        failure: dict[str, Any],
        categories: list[str],
        status: str,
    ) -> bool:
        if status == "succeeded":
            return False
        family = failure.get("family")
        return bool(
            family in {"empty_result", "semantic_result", "schema_reference"}
            or {"filter_relaxation", "missing_column", "join_path"} & set(categories)
        )

    @staticmethod
    def _retryable(failure: dict[str, Any], categories: list[str]) -> bool:
        family = failure.get("family")
        if family in {"permission", "unknown"}:
            return False
        return bool(categories or family in {"sql_syntax", "schema_reference", "contract_drift", "empty_result"})

    @staticmethod
    def _infer_layer(attempt: dict[str, Any]) -> str | None:
        changed_artifacts = {
            item
            for item in attempt.get("changed_artifacts", [])
            if isinstance(item, str) and item
        }
        if "request" in changed_artifacts or "semantic" in changed_artifacts:
            return "semantic_fix"
        if "plan" in changed_artifacts:
            return "plan_fix"
        if "draft" in changed_artifacts or attempt.get("draft") is not None:
            return "sql_fix"
        return None

    @staticmethod
    def _normalize_error_type(error_type: ExecutionErrorType | str | None) -> str | None:
        if isinstance(error_type, ExecutionErrorType):
            return error_type.value
        if isinstance(error_type, str) and error_type:
            return error_type
        return None

    @staticmethod
    def _normalize_message(message: str | None) -> str:
        if not isinstance(message, str):
            return ""
        normalized = re.sub(r"\s+", " ", message).strip()
        normalized = re.sub(r"\b\d+\b", "<num>", normalized)
        normalized = re.sub(r"'[^']{1,80}'", "'<value>'", normalized)
        normalized = re.sub(r'"[^"]{1,80}"', '"<value>"', normalized)
        return normalized

    @staticmethod
    def _message_signature(message: str) -> str | None:
        if not message:
            return None
        return hashlib.sha1(message.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def _read_string(value: Any) -> str | None:
        return value if isinstance(value, str) and value else None

    @staticmethod
    def _read_string_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(item for item in value if isinstance(item, str) and item))

    @staticmethod
    def _read_nested_string(payload: dict[str, Any], key: str, nested_key: str) -> str | None:
        nested = payload.get(key)
        if not isinstance(nested, dict):
            return None
        value = nested.get(nested_key)
        return value if isinstance(value, str) and value else None

    @staticmethod
    def _read_nested_bool(payload: dict[str, Any], key: str, nested_key: str) -> bool | None:
        nested = payload.get(key)
        if not isinstance(nested, dict):
            return None
        value = nested.get(nested_key)
        return value if isinstance(value, bool) else None
