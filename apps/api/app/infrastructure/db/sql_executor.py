from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from app.utils.serializers import to_jsonable


@dataclass(frozen=True)
class SQLExecutionRows:
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool


class SQLExecutor:
    """Execute a read query against an existing SQLAlchemy connection."""

    def execute(
        self,
        connection: Any,
        sql: str,
        bind_params: dict[str, Any],
        *,
        max_rows: int,
    ) -> SQLExecutionRows:
        result = connection.execute(text(sql), bind_params)
        columns_snapshot = list(result.keys())
        rows, truncated = self.fetch_rows(result, max_rows=max_rows)
        columns = list(rows[0].keys()) if rows else columns_snapshot
        return SQLExecutionRows(columns=columns, rows=rows, truncated=truncated)

    def fetch_rows(self, result: Any, *, max_rows: int) -> tuple[list[dict[str, Any]], bool]:
        row_limit = max(int(max_rows), 1)
        raw_rows: list[Any] = []
        batch_size = min(row_limit + 1, 200)
        if hasattr(result, "fetchmany"):
            while len(raw_rows) < row_limit + 1:
                remaining = row_limit + 1 - len(raw_rows)
                batch = result.fetchmany(min(batch_size, remaining))
                if not batch:
                    break
                raw_rows.extend(batch)
        else:
            raw_rows = list(result.fetchall())
        truncated = len(raw_rows) > row_limit
        selected_rows = raw_rows[:row_limit]
        return [to_jsonable(dict(row._mapping)) for row in selected_rows], truncated
