from __future__ import annotations

import logging
from typing import Any

from app.application.sql.llm_generation import SQLLLMGenerationParser
from app.core.config import get_settings
from app.domain.sql.generation_fallback import SQLGenerationFallbackPolicy
from app.domain.sql.llm_generation_guard import SQLLLMGenerationGuard
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

logger = logging.getLogger(__name__)


class SQLLLMFallbackGenerator:
    """Optional LLM fallback for async SQL generation."""

    def __init__(self) -> None:
        self._llm_service: Any | None = None
        self._data_policy_service: Any | None = None

    def _llm(self) -> Any:
        if self._llm_service is None:
            from app.infrastructure.llm.runtime import (
                LLMService,  # noqa: E402 - environment setup required before project imports
            )

            self._llm_service = LLMService()
        return self._llm_service

    def _data_policy(self) -> Any:
        if self._data_policy_service is None:
            from app.infrastructure.llm.data_policy import (
                LLMDataPolicyService,  # noqa: E402 - environment setup required before project imports
            )

            self._data_policy_service = LLMDataPolicyService()
        return self._data_policy_service

    async def generate_if_enabled(
        self,
        *,
        baseline_draft: SqlDraft,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft:
        settings = get_settings()
        backend_mode = settings.normalized_llm_backend()
        if not settings.sql_llm_enabled or backend_mode == "heuristic":
            return baseline_draft
        if not SQLGenerationFallbackPolicy.should_attempt_llm_fallback(
            plan, baseline_draft
        ):
            return baseline_draft

        from app.utils.query_complexity import (
            estimate_nl_complexity,  # noqa: E402 - environment setup required before project imports
        )

        comp = estimate_nl_complexity(
            request.source_question or "",
            metric_count=len(request.metrics),
            dimension_count=len(request.dimensions),
            filter_count=len(request.filters),
            intent=request.intent_type.value if request.intent_type else None,
        )
        if not SQLGenerationFallbackPolicy.band_eligible(
            settings, str(comp.get("band", "L1"))
        ):
            return baseline_draft
        try:
            llm_draft = await self.try_build_llm_sql_draft(
                request, plan, grounded_context, semantic, row_limit, comp
            )
            if llm_draft is not None:
                return SQLGenerationFallbackPolicy.annotate_llm_fallback_draft(
                    llm_draft,
                    plan,
                    dialect=self._dialect_from_grounded_context(grounded_context),
                )
        except Exception as exc:
            logger.warning(
                "LLM SQL fallback 生成失败，沿用 compiler/template 草案: %r",
                exc,
                exc_info=True,
            )
        return baseline_draft

    @staticmethod
    def _dialect_from_grounded_context(grounded_context: dict[str, Any]) -> str | None:
        for key in ("sql_dialect", "dialect"):
            value = grounded_context.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().lower()
        return None

    async def try_build_llm_sql_draft(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
        comp: dict[str, Any],
    ) -> SqlDraft | None:
        variables = self.build_sql_generation_variables(
            request, plan, grounded_context, semantic, row_limit, comp
        )
        audit = self._data_policy().evaluate_stage_variables("sql_generation", variables)
        if audit.get("policy_action") == "block":
            return None

        route_score = min(4, int(comp.get("score", 0) or 0))
        llm_guard = SQLLLMGenerationGuard()
        parser = SQLLLMGenerationParser(
            allowed_tables=variables["allowed_tables"],
            policy_audit=audit,
            guard=llm_guard,
        )

        result, _trace = await self._llm().run_stage(
            "sql_generation",
            route_score=route_score,
            variables=variables,
            executor=parser.parse_stage_response,
        )
        sql_text = str(result.get("sql", "")).strip()
        payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
        reasoning = payload.get("reasoning")
        raw_risk_notes = payload.get("risk_notes")
        risk_notes = raw_risk_notes if isinstance(raw_risk_notes, list) else []
        risk_summary = ["LLM 生成 SQL，需审批后执行"]
        if isinstance(reasoning, str) and reasoning.strip():
            risk_summary.append(f"模型推理摘要：{reasoning.strip()[:240]}")
        risk_summary.extend(str(x) for x in risk_notes if isinstance(x, str))
        allowed_tables = variables["allowed_tables"]
        target_tables = llm_guard.tables_referenced_in_sql(sql_text, allowed_tables)
        step = SqlDraftStep(
            step_id="main",
            sql=sql_text,
            rationale="由 sql_generation 阶段生成的单步主查询草案",
            execution_mode="sql",
            risk_summary=risk_summary,
            target_tables=target_tables,
            target_fields=[*request.metrics, *request.dimensions],
            risk_level="high",
            estimated_scan_level="medium",
            sensitive_fields=[],
            runtime_bindings=[],
            derived_spec={"source": "llm_sql_generation"},
            bind_params=self.sql_bind_params_from_request(request),
        )
        return SqlDraft(approval_required=True, steps=[step])

    def build_sql_generation_variables(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
        comp: dict[str, Any],
    ) -> dict[str, Any]:
        candidate_tables = (
            grounded_context.get("candidate_tables", [])
            if isinstance(grounded_context.get("candidate_tables"), list)
            else []
        )
        allowed_tables = [
            str(t.get("name")) for t in candidate_tables if isinstance(t, dict) and t.get("name")
        ]
        schema_summary = [
            {
                "table": t.get("name", ""),
                "columns": [
                    {"name": c.get("name", ""), "type": c.get("type", "")}
                    for c in (t.get("columns") or [])[:14]
                ],
                "foreign_keys": [
                    {
                        "from": fk.get("constrained_columns", []),
                        "to_table": fk.get("referred_table", ""),
                        "to_columns": fk.get("referred_columns", []),
                    }
                    for fk in (t.get("foreign_keys") or [])[:6]
                    if isinstance(fk, dict) and fk.get("referred_table")
                ],
            }
            for t in candidate_tables[:14]
            if isinstance(t, dict) and t.get("name")
        ]
        metric_names = {str(m) for m in request.metrics}
        semantic_metrics = [
            {"name": m.name, "expression": m.expression, "source_table": m.source_table}
            for m in semantic.metrics
            if not metric_names or m.name in metric_names
        ]
        if not semantic_metrics:
            semantic_metrics = [
                {"name": m.name, "expression": m.expression, "source_table": m.source_table}
                for m in semantic.metrics[:24]
            ]
        involved_dim_names = set(request.dimensions)
        involved_dim_names.update(f.dimension_name for f in request.filters if f.dimension_name)
        semantic_dimensions = [
            {"name": d.name, "column": d.column, "source_table": d.source_table}
            for d in semantic.dimensions
            if d.name in involved_dim_names
        ]
        time_column_hint = None
        for m in semantic.metrics:
            if m.name in metric_names and m.default_time_column:
                time_column_hint = {"table": m.source_table, "column": m.default_time_column}
                break
        return {
            "raw_question": request.source_question or "",
            "structured_request": request.model_dump(mode="json"),
            "query_plan": plan.model_dump(mode="json"),
            "semantic_metrics": semantic_metrics,
            "semantic_dimensions": semantic_dimensions,
            "schema_summary": schema_summary,
            "allowed_tables": allowed_tables,
            "row_limit": int(row_limit),
            "complexity": comp,
            "time_column_hint": time_column_hint,
        }

    @staticmethod
    def sql_bind_params_from_request(request: StructuredQueryRequest) -> dict[str, Any]:
        time_range = request.time_range
        if (
            not time_range
            or not isinstance(time_range.get("start"), str)
            or not isinstance(time_range.get("end"), str)
        ):
            return {}
        return {
            "t_range_start_main": time_range["start"],
            "t_range_end_main": time_range["end"],
        }
