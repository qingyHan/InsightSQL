"""HAVING clause policy for SQL compilation."""

from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy


class SQLHavingPolicy:
    """Build safe HAVING clauses from logical metric filters."""

    allowed_operators = {"=", "!=", ">", "<", ">=", "<="}

    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    def build_clauses(
        self,
        having_spec: list[dict[str, Any]],
        metric_map: dict[str, Any],
        target_alias: str,
        target_table_columns: set[str],
        step_id: str,
    ) -> tuple[list[str], dict[str, Any], list[str]]:
        clauses: list[str] = []
        bind_params: dict[str, Any] = {}
        unresolved_metrics: list[str] = []
        for index, spec in enumerate(having_spec or []):
            if not isinstance(spec, dict):
                unresolved_metrics.append(f"having_{index}")
                continue
            metric_name = str(spec.get("metric_name") or spec.get("field") or "").strip()
            metric = metric_map.get(metric_name)
            if metric is None:
                unresolved_metrics.append(metric_name or f"having_{index}")
                continue
            operator = str(spec.get("operator") or "=").strip().upper()
            if operator not in self.allowed_operators:
                unresolved_metrics.append(metric_name)
                continue
            if spec.get("value") is None:
                unresolved_metrics.append(metric_name)
                continue
            qualified_expression = self.identifier_policy.qualify_expression(
                metric.expression,
                target_alias,
                target_table_columns,
            )
            param_name = f"h_{step_id}_{index}"
            clauses.append(f"{qualified_expression} {operator} :{param_name}")
            bind_params[param_name] = spec.get("value")
        return clauses, bind_params, unresolved_metrics
