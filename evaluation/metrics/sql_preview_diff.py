from __future__ import annotations

import re
from typing import Any

SQL_PREVIEW_DIFF_CLAUSES = ("select", "from", "where", "group by", "having", "order by", "limit")
_CLAUSE_KEYWORDS = {
    "where",
    "group",
    "order",
    "having",
    "limit",
    "join",
    "left",
    "right",
    "inner",
    "outer",
    "cross",
    "on",
    "union",
}


def build_sql_preview_diff(preview_sql: str, production_sql: str) -> dict[str, Any]:
    preview_clauses = _extract_clauses(preview_sql)
    production_clauses = _extract_clauses(production_sql)
    changed_clauses = [
        clause
        for clause in SQL_PREVIEW_DIFF_CLAUSES
        if preview_clauses.get(clause, "") != production_clauses.get(clause, "")
    ]
    return {
        "normalized_equal": _normalize_sql(preview_sql) == _normalize_sql(production_sql),
        "changed_clauses": changed_clauses,
        "preview_clauses": preview_clauses,
        "production_clauses": production_clauses,
    }


def _extract_clauses(sql: str) -> dict[str, str]:
    normalized = _normalize_sql(sql)
    if not normalized:
        return {}
    pattern = re.compile(r"\b(group by|order by|select|from|where|having|limit)\b", re.I)
    matches = list(pattern.finditer(normalized))
    clauses: dict[str, str] = {}
    for index, match in enumerate(matches):
        clause_name = match.group(1).lower()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(normalized)
        clause_body = normalized[start:end].strip()
        if clause_name not in clauses:
            clauses[clause_name] = clause_body
    return clauses


def _normalize_sql(sql: str) -> str:
    normalized = re.sub(r"\s+", " ", str(sql or "").strip()).lower()
    if not normalized:
        return ""
    normalized = normalized.replace('"', "").replace("`", "")
    normalized = re.sub(r":[a-z_][a-z0-9_]*", ":param", normalized)
    aliases: set[str] = set()

    def _strip_relation_alias(match: re.Match[str]) -> str:
        keyword = match.group(1)
        table_name = match.group(2)
        alias = match.group(3)
        if alias in _CLAUSE_KEYWORDS:
            return match.group(0)
        aliases.add(alias)
        return f"{keyword} {table_name}"

    normalized = re.sub(
        r"\b(from|join)\s+([a-z_][a-z0-9_]*)\s+(?:as\s+)?([a-z_][a-z0-9_]*)",
        _strip_relation_alias,
        normalized,
    )
    for alias in sorted(aliases, key=len, reverse=True):
        normalized = re.sub(rf"\b{re.escape(alias)}\.", "", normalized)
    return re.sub(r"\s+", " ", normalized).strip()
