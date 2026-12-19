from __future__ import annotations

import re
from typing import Any

from app.domain.sql.ir import SqlIRCompilationResult, SqlIRQuery


class SqlIRCompileError(ValueError):
    pass


class SqlIRCompiler:
    """Compile a small, explicit SQL IR into read-only parameterized SQL."""

    _IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

    def compile_select(self, query: SqlIRQuery) -> SqlIRCompilationResult:
        source_table = self._safe_identifier(query.source_table, label="source_table")
        if not query.select:
            raise SqlIRCompileError("SqlIRQuery.select must contain at least one item.")
        select_parts = []
        for item in query.select:
            expression = self._safe_expression(item.expression)
            if item.alias:
                select_parts.append(
                    f"{expression} AS {self._safe_alias(item.alias)}"
                )
            else:
                select_parts.append(expression)

        bind_params: dict[str, Any] = {}
        lines = [
            f"SELECT {', '.join(select_parts)}",
            f"FROM {source_table}",
        ]
        if query.filters:
            filter_parts = []
            for filter_item in query.filters:
                filter_parts.append(self._safe_expression(filter_item.expression))
                for key, value in filter_item.params.items():
                    if key in bind_params and bind_params[key] != value:
                        raise SqlIRCompileError(f"Conflicting bind parameter: {key}")
                    bind_params[key] = value
            lines.append(f"WHERE {' AND '.join(filter_parts)}")
        if query.group_by:
            lines.append(
                "GROUP BY "
                + ", ".join(
                    self._safe_expression(expression) for expression in query.group_by
                )
            )
        if query.order_by:
            lines.append(
                "ORDER BY "
                + ", ".join(
                    f"{self._safe_expression(item.expression)} {item.direction}"
                    for item in query.order_by
                )
            )
        if query.limit is not None:
            if query.limit <= 0:
                raise SqlIRCompileError("SqlIRQuery.limit must be positive.")
            lines.append(f"LIMIT {min(query.limit, 10000)}")
        return SqlIRCompilationResult(sql="\n".join(lines), bind_params=bind_params)

    def _safe_identifier(self, value: str, *, label: str) -> str:
        normalized = str(value or "").strip()
        if not self._IDENTIFIER_PATTERN.match(normalized):
            raise SqlIRCompileError(f"Unsafe {label}: {value!r}")
        return normalized

    def _safe_expression(self, expression: str) -> str:
        normalized = str(expression or "").strip()
        if not normalized:
            raise SqlIRCompileError("SQL expression cannot be empty.")
        forbidden_tokens = {";", "--", "/*", "*/"}
        if any(token in normalized for token in forbidden_tokens):
            raise SqlIRCompileError(f"Unsafe SQL expression: {expression!r}")
        return normalized

    def _safe_alias(self, alias: str) -> str:
        normalized = str(alias or "").strip()
        if not normalized:
            raise SqlIRCompileError("SQL alias cannot be empty.")
        if any(token in normalized for token in ['"', ";", "--", "/*", "*/"]):
            raise SqlIRCompileError(f"Unsafe SQL alias: {alias!r}")
        if self._IDENTIFIER_PATTERN.match(normalized):
            return normalized
        return f'"{normalized}"'
