from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from typing import Any

from evaluation.metrics.result_compare import (
    ComparePolicy,
    build_row_signature,
    compare_datasets,
)


class SQLResultMatchEvaluator:
    """Evaluate an observed SQL execution result against case-level references."""

    def evaluate(
        self,
        *,
        item: dict[str, Any],
        datasource: dict[str, Any],
        execution_result: dict[str, Any],
        semantic_synonym_map: Mapping[str, str] | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        reference_sql = item.get("reference_sql")
        expected_result = (
            item.get("expected_result") if isinstance(item.get("expected_result"), dict) else {}
        )
        expected_result_hash = item.get("reference_result_hash")
        expected_step_id = str(item.get("reference_step_id") or "main")
        sql_required = bool(reference_sql or expected_result or expected_result_hash)
        if not sql_required:
            return False, {"required": False, "evaluated": False, "reason": "no_reference"}

        observed_dataset = self._observed_dataset(execution_result, expected_step_id)
        if not observed_dataset:
            return False, {
                "required": True,
                "evaluated": False,
                "reason": "observed_dataset_missing",
            }

        observed_rows = (
            observed_dataset.get("rows", [])
            if isinstance(observed_dataset.get("rows"), list)
            else []
        )
        observed_columns = (
            observed_dataset.get("columns", [])
            if isinstance(observed_dataset.get("columns"), list)
            else []
        )
        observed_rows, observed_columns = normalize_result_dataset_for_compare(
            observed_rows,
            observed_columns,
            semantic_synonym_map=semantic_synonym_map,
        )

        policy = self._compare_policy(item, reference_sql)
        if expected_result:
            expected_rows = (
                expected_result.get("rows", [])
                if isinstance(expected_result.get("rows"), list)
                else []
            )
            expected_columns = (
                expected_result.get("columns", [])
                if isinstance(expected_result.get("columns"), list)
                else []
            )
            expected_rows, expected_columns = normalize_result_dataset_for_compare(
                expected_rows,
                expected_columns,
                semantic_synonym_map=semantic_synonym_map,
            )
            matched, detail = compare_datasets(
                observed_rows,
                observed_columns,
                expected_rows,
                expected_columns,
                policy=policy,
            )
            return matched, {
                "required": True,
                "evaluated": True,
                "source": "expected_result",
                **detail,
            }

        if reference_sql and datasource.get("db_type") == "sqlite":
            try:
                reference_bind_params = item.get("reference_bind_params", {})
                if not isinstance(reference_bind_params, dict):
                    raise ValueError("invalid_reference_bind_params")
                expected_rows, expected_columns = self._execute_reference_sqlite(
                    database_name=str(datasource.get("database_name") or ""),
                    sql=str(reference_sql),
                    bind_params=reference_bind_params,
                )
                expected_rows, expected_columns = normalize_result_dataset_for_compare(
                    expected_rows,
                    expected_columns,
                    semantic_synonym_map=semantic_synonym_map,
                )
            except Exception as exc:
                return False, {
                    "required": True,
                    "evaluated": False,
                    "source": "reference_sql",
                    "reason": "reference_sql_failed",
                    "error": str(exc),
                }
            if bool(item.get("l2_compare_reference_columns_only")) and expected_columns:
                observed_rows = [
                    {key: row.get(key) for key in expected_columns} for row in observed_rows
                ]
                observed_columns = list(expected_columns)
            matched, detail = compare_datasets(
                observed_rows,
                observed_columns,
                expected_rows,
                expected_columns,
                policy=policy,
            )
            return matched, {
                "required": True,
                "evaluated": True,
                "source": "reference_sql",
                **detail,
            }

        if expected_result_hash:
            observed_hash = build_row_signature(observed_rows, columns=observed_columns)
            return observed_hash == str(expected_result_hash), {
                "required": True,
                "evaluated": True,
                "source": "hash_only",
                "observed_hash": observed_hash,
                "expected_hash": str(expected_result_hash),
                "reason": "matched"
                if observed_hash == str(expected_result_hash)
                else "hash_mismatch",
            }

        return False, {"required": True, "evaluated": False, "reason": "unsupported_reference_mode"}

    def _observed_dataset(
        self,
        execution_result: dict[str, Any],
        expected_step_id: str,
    ) -> dict[str, Any] | None:
        datasets = (
            execution_result.get("datasets", [])
            if isinstance(execution_result.get("datasets"), list)
            else []
        )
        observed_dataset = next(
            (
                dataset
                for dataset in datasets
                if isinstance(dataset, dict)
                and str(dataset.get("step_id") or "") == expected_step_id
            ),
            None,
        ) or (datasets[0] if datasets and isinstance(datasets[0], dict) else None)
        return observed_dataset if isinstance(observed_dataset, dict) else None

    def _compare_policy(self, item: dict[str, Any], reference_sql: Any) -> ComparePolicy:
        expected_dict = item.get("expected") if isinstance(item.get("expected"), dict) else {}
        intent_is_ranking = (
            isinstance(expected_dict, dict)
            and str(expected_dict.get("intent_type", "")).lower() == "ranking"
        )
        ref_sql_str = str(reference_sql or "")
        ref_has_orderby_limit = bool(
            re.search(r"(?is)\bORDER\s+BY\b.*?\bLIMIT\s+([2-9]|\d{2,})\b", ref_sql_str)
        )
        allow_prefix = (
            intent_is_ranking
            and ref_has_orderby_limit
            and not bool(item.get("ignore_observed_prefix"))
        )
        return ComparePolicy(
            numeric_abs_tol=float(item.get("numeric_abs_tol", 1e-6) or 1e-6),
            numeric_rel_tol=float(item.get("numeric_rel_tol", 1e-6) or 1e-6),
            ignore_row_order=bool(item.get("ignore_row_order", True)),
            strict_column_set=bool(item.get("strict_column_set", True)),
            allow_observed_prefix_of_expected=allow_prefix,
        )

    def _execute_reference_sqlite(
        self,
        *,
        database_name: str,
        sql: str,
        bind_params: Mapping[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not database_name:
            raise ValueError("missing_database_name")
        conn = sqlite3.connect(database_name)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.execute(sql, dict(bind_params or {}))
            rows = cursor.fetchall()
            normalized_rows = [dict(row) for row in rows]
            if rows:
                columns = list(rows[0].keys())
            elif cursor.description:
                columns = [col[0] for col in cursor.description if col[0] is not None]
            else:
                columns = []
            return normalized_rows, columns
        finally:
            conn.close()


def normalize_result_dataset_for_compare(
    rows: list[dict[str, Any]],
    columns: list[Any] | None,
    *,
    semantic_synonym_map: Mapping[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Normalize result column labels through semantic synonyms before comparison."""

    synonym_map = semantic_synonym_map or {}
    source_columns = columns or _union_result_columns(rows)
    normalized_columns: list[str] = []
    column_mapping: list[tuple[str, str]] = []
    for column in source_columns:
        source_name = str(column)
        target_name = synonym_map.get(source_name, source_name)
        column_mapping.append((source_name, target_name))
        if target_name not in normalized_columns:
            normalized_columns.append(target_name)

    normalized_rows: list[dict[str, Any]] = []
    for row in rows:
        normalized_row: dict[str, Any] = {}
        for source_name, target_name in column_mapping:
            if target_name in normalized_row:
                continue
            normalized_row[target_name] = row.get(source_name)
        normalized_rows.append(normalized_row)
    return normalized_rows, normalized_columns


def _union_result_columns(rows: list[dict[str, Any]]) -> list[str]:
    columns: set[str] = set()
    for row in rows:
        columns.update(str(key) for key in row.keys())
    return sorted(columns)
