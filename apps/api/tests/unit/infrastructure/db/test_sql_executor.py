"""SQLExecutor 结果读取测试。

覆盖绑定参数执行、结果列提取、最大行数截断和空结果列保留。
不覆盖真实数据库连接、SQL 安全策略或跨数据库方言行为。
"""

from __future__ import annotations

from typing import Any

from app.infrastructure.db.sql_executor import SQLExecutor


class FakeRow:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._mapping = payload


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
        self._rows = [FakeRow(row) for row in rows]
        self._columns = columns or (list(rows[0].keys()) if rows else [])
        self._cursor = 0

    def keys(self) -> list[str]:
        return self._columns

    def fetchmany(self, size: int) -> list[FakeRow]:
        start = self._cursor
        end = min(start + size, len(self._rows))
        self._cursor = end
        return self._rows[start:end]


class FakeConnection:
    def __init__(self, result: FakeResult) -> None:
        self.result = result
        self.executed: list[tuple[str, dict[str, Any]]] = []

    def execute(self, statement: Any, params: dict[str, Any]) -> FakeResult:
        sql = getattr(statement, "text", str(statement))
        self.executed.append((sql, params))
        return self.result


def test_sql_executor_executes_with_bind_params_and_truncates_rows() -> None:
    connection = FakeConnection(
        FakeResult(
            [
                {"门店": "A店", "营收": 100},
                {"门店": "B店", "营收": 90},
                {"门店": "C店", "营收": 80},
            ]
        )
    )

    result = SQLExecutor().execute(
        connection,
        "SELECT * FROM sales WHERE region = :region",
        {"region": "华北"},
        max_rows=2,
    )

    assert connection.executed == [
        ("SELECT * FROM sales WHERE region = :region", {"region": "华北"})
    ]
    assert result.columns == ["门店", "营收"]
    assert result.rows == [{"门店": "A店", "营收": 100}, {"门店": "B店", "营收": 90}]
    assert result.truncated is True


def test_sql_executor_preserves_columns_for_empty_result() -> None:
    connection = FakeConnection(FakeResult([], columns=["门店", "营收"]))

    result = SQLExecutor().execute(connection, "SELECT * FROM sales", {}, max_rows=100)

    assert result.columns == ["门店", "营收"]
    assert result.rows == []
    assert result.truncated is False
