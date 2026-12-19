"""Identifier and expression normalization for SQL compiler outputs."""

from __future__ import annotations

import re


class SQLCompilerIdentifierPolicy:
    _SAFE_IDENTIFIER_RE = re.compile(r"^[\w\u4e00-\u9fff]+$")

    @classmethod
    def safe_identifier(cls, name: str) -> str:
        if cls._SAFE_IDENTIFIER_RE.match(name):
            return name
        sanitized = re.sub(r"[^\w\u4e00-\u9fff]", "", name)
        return sanitized or "_col"

    @classmethod
    def quote_identifier(cls, name: str, dialect: str = "mysql") -> str:
        safe_name = cls.safe_identifier(name)
        if dialect == "mysql":
            return f"`{safe_name}`"
        if dialect in {"postgresql", "postgres"}:
            return f'"{safe_name}"'
        return safe_name

    @staticmethod
    def qualify_expression(
        expression: str,
        table_alias: str,
        available_columns: set[str],
    ) -> str:
        qualified_expression = expression
        for column in sorted((column for column in available_columns if column), key=len, reverse=True):
            qualified_expression = re.sub(
                rf"(?<![\w.]){re.escape(column)}(?!\w)",
                f"{table_alias}.{column}",
                qualified_expression,
            )
        return qualified_expression
