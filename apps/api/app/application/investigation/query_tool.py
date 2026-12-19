"""调查可信查询工具：SqlIR 编译 + SQL 安全校验 + 预算约束的内部原子查询入口。

调查智能体的每一步查询都必须经过本工具：
- 由 SqlIRCompiler 编译为参数绑定的只读 SQL（拒绝不安全表达式）；
- 由 SQLSafetyService 做只读、敏感字段与字段级白名单强制校验；
- 由 InvestigationBudget 约束查询次数与返回行数，超出预算立即中止。
不提供任何绕过安全层或预算的路径。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.domain.investigation.contracts import InvestigationBudget
from app.domain.sql.ir import SqlIRQuery
from app.domain.sql.ir_compiler import SqlIRCompiler
from app.models.semantic_schemas import SemanticConfig
from app.security.sql_safety_service import SQLSafetyService


class InvestigationBudgetExceeded(RuntimeError):
    """调查预算耗尽：查询次数达到上限，强制中止调查。"""


class InvestigationSqlExecutor(Protocol):
    """SQL 执行适配协议：由调用方注入具体的数据库执行实现。"""

    def execute(self, sql: str, bind_params: dict[str, Any]) -> list[dict[str, Any]]:
        """执行参数绑定 SQL 并返回行字典列表。"""
        ...


@dataclass(frozen=True)
class InvestigationQueryResult:
    """一次工具查询的结果与可回放凭证。"""

    sql: str
    bind_params: dict[str, Any]
    rows: list[dict[str, Any]] = field(default_factory=list)
    truncated: bool = False

    @property
    def row_count(self) -> int:
        return len(self.rows)


class InvestigationQueryTool:
    """调查智能体的原子查询工具（编译 → 安全校验 → 执行 → 预算记账）。"""

    def __init__(
        self,
        *,
        executor: InvestigationSqlExecutor,
        semantic: SemanticConfig,
        budget: InvestigationBudget | None = None,
    ) -> None:
        self._executor = executor
        self._semantic = semantic
        self._budget = budget or InvestigationBudget()
        self._compiler = SqlIRCompiler()
        self._safety_service = SQLSafetyService()
        self._query_count = 0

    @property
    def query_count(self) -> int:
        return self._query_count

    @property
    def budget(self) -> InvestigationBudget:
        return self._budget

    def run(self, query: SqlIRQuery) -> InvestigationQueryResult:
        if self._query_count >= self._budget.max_queries:
            raise InvestigationBudgetExceeded(
                f"调查查询预算已耗尽（上限 {self._budget.max_queries} 次）"
            )
        compiled = self._compiler.compile_select(query)
        self._safety_service.validate(compiled.sql, self._semantic)
        rows = self._executor.execute(compiled.sql, compiled.bind_params)
        self._query_count += 1
        truncated = len(rows) > self._budget.max_rows_per_query
        if truncated:
            rows = rows[: self._budget.max_rows_per_query]
        return InvestigationQueryResult(
            sql=compiled.sql,
            bind_params=dict(compiled.bind_params),
            rows=rows,
            truncated=truncated,
        )
