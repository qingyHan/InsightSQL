from __future__ import annotations

from typing import Any

from app.domain.planning.logical_plan_sql_ir_builder import (
    LogicalPlanSqlIRBuilder,
    LogicalPlanSqlIRBuildError,
)
from app.domain.sql.ir_compiler import SqlIRCompileError, SqlIRCompiler
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLIRPreviewService:
    """Build non-executed SQL IR previews for observability and evaluation."""

    def __init__(
        self,
        *,
        builder: LogicalPlanSqlIRBuilder | None = None,
        compiler: SqlIRCompiler | None = None,
    ) -> None:
        self.builder = builder or LogicalPlanSqlIRBuilder()
        self.compiler = compiler or SqlIRCompiler()

    def build_preview(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        *,
        row_limit: int,
    ) -> dict[str, Any]:
        try:
            ir_query = self.builder.build_aggregate_query(
                request,
                semantic,
                row_limit=row_limit,
            )
            compiled_preview = self.compiler.compile_select(ir_query)
        except (LogicalPlanSqlIRBuildError, SqlIRCompileError) as exc:
            return {
                "status": "skipped",
                "reason": str(exc),
                "mode": "single_table_aggregate_preview",
            }
        return {
            "status": "available",
            "sql": compiled_preview.sql,
            "bind_params": compiled_preview.bind_params,
            "mode": "single_table_aggregate_preview",
        }
