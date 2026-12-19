from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy


class SQLAverageThresholdPolicy:
    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    @staticmethod
    def is_average_threshold_value(value: Any) -> bool:
        normalized = str(value or "").strip().lower()
        return normalized in {"average", "avg", "mean", "平均", "平均值", "均值"}

    def filter_specs(self, items: list[Any], primary_metric_name: str) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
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
            if (
                metric_name != primary_metric_name
                or operator not in {">", "<", ">=", "<="}
                or not self.is_average_threshold_value(value)
            ):
                continue
            signature = (metric_name, operator)
            if signature in seen:
                continue
            seen.add(signature)
            specs.append({"operator": operator})
        return specs

    def build_sql(
        self,
        *,
        base_sql: str,
        metric_identifier: str,
        selected_fields: list[str],
        average_filter_clauses: list[str],
        order_by_parts: list[str],
        limit_value: int,
    ) -> str:
        outer_select_fields = ", ".join(
            f"b.{self.identifier_policy.safe_identifier(field_name)}"
            for field_name in selected_fields
        )
        sql_parts = [
            "WITH __metric_groups AS (",
            "\n".join(f"  {line}" for line in base_sql.splitlines()),
            "),",
            "__metric_average AS (",
            f"  SELECT AVG({metric_identifier}) AS __avg_metric FROM __metric_groups",
            ")",
            f"SELECT {outer_select_fields}",
            "FROM __metric_groups b",
            "CROSS JOIN __metric_average a",
            f"WHERE {' AND '.join(average_filter_clauses)}",
        ]
        if order_by_parts:
            sql_parts.append(f"ORDER BY {', '.join(order_by_parts)}")
        sql_parts.append(f"LIMIT {limit_value}")
        return "\n".join(sql_parts)
