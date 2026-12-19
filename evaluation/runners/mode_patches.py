"""Runtime patches used by evaluation ablation modes."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.models.query_contracts import (
    SqlDraft,
    SqlDraftStep,
)

AVAILABLE_MODES = [
    "full",
    "semantic_minimal",
    "no_clarification",
    "no_grounding",
    "no_repair",
    "no_ir_compiler",
]


@contextmanager
def apply_evaluation_mode(service: Any, mode: str) -> Iterator[None]:
    originals: dict[str, Any] = {}
    try:
        if mode == "no_clarification":
            originals["build_clarification_questions"] = (
                service.understanding_service.finalizer.build_clarification_questions
            )

            def _skip_clarification(*args: Any, **kwargs: Any) -> list[Any]:
                return []

            service.understanding_service.finalizer.build_clarification_questions = (
                _skip_clarification
            )
        elif mode == "no_grounding":
            originals["ground_schema"] = service.planning_service.ground_schema

            def _naive_ground_schema(
                question: str,
                request: Any,
                snapshot: dict[str, Any],
                semantic: Any,
                *,
                token_budget: int = 8192,
            ) -> dict[str, Any]:
                del question, request, semantic
                tables = snapshot.get("tables", [])
                candidate_tables = [
                    {
                        "name": table.get("name", ""),
                        "columns": [
                            {"name": column.get("name", ""), "score": 0, "reasons": []}
                            for column in table.get("columns", [])
                        ],
                        "score": 0,
                        "reasons": ["禁用 Grounding 后直接暴露完整 Schema"],
                        "foreign_keys": table.get("foreign_keys", []),
                    }
                    for table in tables
                    if table.get("name")
                ]
                estimated_tokens = service.planning_service._estimate_tokens(candidate_tables)
                return {
                    "candidate_tables": candidate_tables,
                    "candidate_fields": [
                        {
                            "table": table.get("name", ""),
                            "field": column.get("name", ""),
                            "score": 0,
                            "reasons": [],
                        }
                        for table in candidate_tables
                        for column in table.get("columns", [])
                    ][:100],
                    "required_tables": [],
                    "required_fields": {},
                    "token_stats": {
                        "estimated_tokens": estimated_tokens,
                        "budget": token_budget,
                        "trimmed": estimated_tokens > token_budget,
                    },
                }

            service.planning_service.ground_schema = _naive_ground_schema
        elif mode == "no_repair":
            originals["attempt_repair"] = service.repair_service.attempt_repair

            def _disable_repair(*args: Any, **kwargs: Any) -> tuple[None, None, list[dict[str, Any]]]:
                return None, None, []

            service.repair_service.attempt_repair = _disable_repair
        elif mode == "no_ir_compiler":
            originals["generate"] = service.sql_generator_service.generate

            def _naive_generate(
                request: Any,
                plan: Any,
                grounded_context: dict[str, Any],
                semantic: Any,
                row_limit: int,
            ) -> SqlDraft:
                del plan, grounded_context
                target_table = request.business_object or "sales_orders"
                select_parts: list[str] = []
                group_by_parts: list[str] = []
                target_fields: list[str] = []
                dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
                for dimension_name in request.dimensions:
                    dimension = dimension_map.get(dimension_name)
                    if dimension is None or dimension.source_table != target_table:
                        continue
                    select_parts.append(f"{dimension.column} AS {dimension.name}")
                    group_by_parts.append(dimension.column)
                    target_fields.append(dimension.name)
                if request.metrics:
                    select_parts.append("COUNT(*) AS 记录数")
                    target_fields.append("记录数")
                else:
                    select_parts.append("COUNT(*) AS record_count")
                    target_fields.append("record_count")
                sql_lines = [f"SELECT {', '.join(select_parts)}", f"FROM {target_table}"]
                if group_by_parts:
                    sql_lines.append(f"GROUP BY {', '.join(group_by_parts)}")
                sql_lines.append(f"LIMIT {row_limit}")
                return SqlDraft(
                    approval_required=True,
                    steps=[
                        SqlDraftStep(
                            step_id="main",
                            sql="\n".join(sql_lines),
                            rationale="禁用 IR 编译器后的朴素 SQL 生成，仅保留最基础的单表聚合能力。",
                            execution_mode="sql",
                            risk_summary=["该模式禁用了正式 IR 编译器，仅用于系统级消融对照。"],
                            target_tables=[target_table],
                            target_fields=target_fields,
                            risk_level="high",
                            estimated_scan_level="medium",
                        )
                    ],
                )

            service.sql_generator_service.generate = _naive_generate
        yield
    finally:
        for name, original in originals.items():
            if name == "build_clarification_questions":
                service.understanding_service.finalizer.build_clarification_questions = original
            elif name == "ground_schema":
                service.planning_service.ground_schema = original
            elif name == "attempt_repair":
                service.repair_service.attempt_repair = original
            elif name == "generate":
                service.sql_generator_service.generate = original
