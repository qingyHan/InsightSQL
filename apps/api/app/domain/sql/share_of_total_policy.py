from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy


class SQLShareOfTotalPolicy:
    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    @staticmethod
    def partition_fields(active_dimensions: list[str], question: str | None) -> list[str]:
        question_text = str(question or "")
        if len(active_dimensions) < 2:
            return []
        parent_dimension = active_dimensions[0]
        if any(
            marker in question_text
            for marker in (
                f"各{parent_dimension}",
                f"每个{parent_dimension}",
                f"每{parent_dimension}",
            )
        ):
            return active_dimensions[:-1]
        return []

    @staticmethod
    def filter_specs(items: list[Any], primary_metric_name: str) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        for item in items:
            if hasattr(item, "model_dump"):
                payload = item.model_dump(mode="json")
            elif isinstance(item, dict):
                payload = dict(item)
            else:
                continue
            metric_name = str(payload.get("metric_name") or payload.get("field") or "").strip()
            operator = str(payload.get("operator") or "").strip()
            value = payload.get("value")
            if metric_name != primary_metric_name or operator not in {"=", "!=", ">", "<", ">=", "<="}:
                continue
            signature = (metric_name, operator, str(value))
            if signature in seen:
                continue
            seen.add(signature)
            specs.append({"operator": operator, "value": value})
        return specs

    @staticmethod
    def filter_clauses(
        specs: list[dict[str, Any]],
        *,
        share_expression: str,
        step_id: str,
    ) -> tuple[list[str], dict[str, Any]]:
        clauses: list[str] = []
        bind_params: dict[str, Any] = {}
        for index, spec in enumerate(specs):
            raw_value = spec.get("value")
            try:
                threshold = float(str(raw_value).strip().rstrip("%％"))
            except (TypeError, ValueError):
                continue
            if isinstance(raw_value, str) and raw_value.strip().endswith(("%", "％")):
                threshold = threshold / 100
            param_name = f"share_{step_id}_{index}"
            clauses.append(f"{share_expression} {spec['operator']} :{param_name}")
            bind_params[param_name] = threshold
        return clauses, bind_params

    def build_sql(
        self,
        *,
        base_sql: str,
        metric_identifier: str,
        selected_fields: list[str],
        share_alias: str,
        share_expression: str,
        share_partition_fields: list[str],
        share_filter_clauses: list[str],
        share_order_by_parts: list[str],
        limit_value: int,
    ) -> str:
        outer_select_fields = ", ".join(
            [
                f"b.{self.identifier_policy.safe_identifier(field_name)}"
                for field_name in selected_fields
            ]
            + [f"ROUND({share_expression}, 4) AS {share_alias}"]
        )
        if share_partition_fields:
            partition_select = ", ".join(
                self.identifier_policy.safe_identifier(field_name)
                for field_name in share_partition_fields
            )
            partition_join_predicates = [
                f"b.{self.identifier_policy.safe_identifier(field_name)} = "
                f"t.{self.identifier_policy.safe_identifier(field_name)}"
                for field_name in share_partition_fields
            ]
            share_total_sql = (
                f"  SELECT {partition_select}, SUM({metric_identifier}) AS __total_metric "
                f"FROM __share_base GROUP BY {partition_select}"
            )
            share_join_sql = (
                "LEFT JOIN __share_total t ON " + " AND ".join(partition_join_predicates)
            )
        else:
            share_total_sql = (
                f"  SELECT SUM({metric_identifier}) AS __total_metric FROM __share_base"
            )
            share_join_sql = "CROSS JOIN __share_total t"

        sql_parts = [
            "WITH __share_base AS (",
            "\n".join(f"  {line}" for line in base_sql.splitlines()),
            "),",
            "__share_total AS (",
            share_total_sql,
            ")",
            f"SELECT {outer_select_fields}",
            "FROM __share_base b",
            share_join_sql,
        ]
        if share_filter_clauses:
            sql_parts.append(f"WHERE {' AND '.join(share_filter_clauses)}")
        if share_order_by_parts:
            sql_parts.append(f"ORDER BY {', '.join(share_order_by_parts)}")
        sql_parts.append(f"LIMIT {limit_value}")
        return "\n".join(sql_parts)
