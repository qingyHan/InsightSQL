from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

SqlIRSortDirection = Literal["ASC", "DESC"]


@dataclass(frozen=True)
class SqlIRSelectItem:
    expression: str
    alias: str | None = None


@dataclass(frozen=True)
class SqlIRFilter:
    expression: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SqlIROrderBy:
    expression: str
    direction: SqlIRSortDirection = "DESC"


@dataclass(frozen=True)
class SqlIRQuery:
    source_table: str
    select: list[SqlIRSelectItem]
    filters: list[SqlIRFilter] = field(default_factory=list)
    group_by: list[str] = field(default_factory=list)
    order_by: list[SqlIROrderBy] = field(default_factory=list)
    limit: int | None = None


@dataclass(frozen=True)
class SqlIRCompilationResult:
    sql: str
    bind_params: dict[str, Any] = field(default_factory=dict)
