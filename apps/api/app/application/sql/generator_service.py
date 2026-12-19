from __future__ import annotations

from typing import Any

from app.application.sql.llm_fallback import SQLLLMFallbackGenerator
from app.domain.sql.generation_provenance import SQLGenerationProvenanceService
from app.domain.sql.ir_preview_service import SQLIRPreviewService
from app.domain.sql.logical_plan_draft_compiler import SQLLogicalPlanDraftCompiler
from app.domain.sql.multi_source_sql_compiler import MultiSourceSQLCompiler
from app.domain.sql.template_draft_compiler import SQLTemplateDraftCompiler
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLGeneratorService:
    def __init__(self) -> None:
        self.llm_fallback_generator = SQLLLMFallbackGenerator()
        self.generation_provenance_service = SQLGenerationProvenanceService()
        self.sql_ir_preview_service = SQLIRPreviewService()
        self.logical_plan_draft_compiler = SQLLogicalPlanDraftCompiler()
        self.multi_source_sql_compiler = MultiSourceSQLCompiler()
        self.template_draft_compiler = SQLTemplateDraftCompiler()

    def _annotate_sql_generation_metadata(
        self,
        draft: SqlDraft,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        row_limit: int,
        *,
        default_source: str | None = None,
    ) -> SqlDraft:
        dialect = self._dialect_from_grounded_context(grounded_context)
        draft = self.generation_provenance_service.annotate_draft(
            draft,
            plan=plan,
            default_source=default_source,
            dialect=dialect,
        )
        preview_payload = self.sql_ir_preview_service.build_preview(
            request,
            semantic,
            row_limit=row_limit,
        )
        annotated_steps: list[SqlDraftStep] = []
        for step in draft.steps:
            derived_spec = dict(step.derived_spec or {})
            derived_spec.setdefault(
                "sql_ir_preview",
                self._sql_ir_preview_for_step(step, preview_payload),
            )
            annotated_steps.append(step.model_copy(update={"derived_spec": derived_spec}))
        return draft.model_copy(update={"steps": annotated_steps})

    @staticmethod
    def _sql_ir_preview_for_step(
        step: SqlDraftStep,
        preview_payload: dict[str, Any],
    ) -> dict[str, Any]:
        if preview_payload.get("status") != "available":
            return preview_payload
        if step.runtime_bindings:
            return {
                "status": "skipped",
                "reason": "dependent_step_preview_not_supported",
                "mode": preview_payload.get("mode") or "single_table_aggregate_preview",
            }
        return preview_payload

    @staticmethod
    def _dialect_from_grounded_context(grounded_context: dict[str, Any]) -> str | None:
        for key in ("sql_dialect", "dialect"):
            value = grounded_context.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().lower()
        return None

    async def generate_async(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft:
        baseline_draft = self.generate(request, plan, grounded_context, semantic, row_limit)
        return await self.llm_fallback_generator.generate_if_enabled(
            baseline_draft=baseline_draft,
            request=request,
            plan=plan,
            grounded_context=grounded_context,
            semantic=semantic,
            row_limit=row_limit,
        )

    def generate(
        self,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        row_limit: int,
    ) -> SqlDraft:
        compiled_draft = self.logical_plan_draft_compiler.compile_draft(
            request,
            plan,
            grounded_context,
            semantic,
            row_limit,
        )
        if compiled_draft is not None:
            return self._annotate_sql_generation_metadata(
                compiled_draft,
                plan,
                grounded_context,
                request,
                semantic,
                row_limit,
            )

        multi_source_draft = self.multi_source_sql_compiler.compile_draft(
            request,
            plan,
            grounded_context,
            semantic,
            row_limit,
        )
        if multi_source_draft is not None:
            self.logical_plan_draft_compiler.mark_compiler_status(plan, supported=True)
            return self._annotate_sql_generation_metadata(
                multi_source_draft,
                plan,
                grounded_context,
                request,
                semantic,
                row_limit,
            )

        if plan.logical_plan is not None and plan.logical_plan.compiler_supported is None:
            self.logical_plan_draft_compiler.mark_compiler_status(
                plan,
                supported=False,
                fallback_reason="logical_plan_unavailable",
            )

        template_draft = self.template_draft_compiler.compile_draft(
            request,
            plan,
            grounded_context,
            semantic,
            row_limit,
        )
        return self._annotate_sql_generation_metadata(
            template_draft,
            plan,
            grounded_context,
            request,
            semantic,
            row_limit,
        )
