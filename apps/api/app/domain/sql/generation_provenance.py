"""SQL generation provenance metadata.

This module owns the compact explanation of which SQL generation path produced
each draft step. It does not build SQL strings and it does not judge SQL
correctness; downstream evaluation/reporting code can consume the metadata to
attribute compiler, template, derived, or LLM fallback behavior.
"""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import QueryPlan, SqlDraft, SqlDraftStep


class SQLGenerationProvenanceService:
    """Annotate SQL draft steps with normalized generation provenance."""

    _FALLBACK_SOURCES = {"template_generation", "llm_sql_generation_fallback"}

    def annotate_draft(
        self,
        draft: SqlDraft,
        *,
        plan: QueryPlan | None = None,
        default_source: str | None = None,
        dialect: str | None = None,
    ) -> SqlDraft:
        annotated_steps = [
            self.annotate_step(
                step,
                plan=plan,
                default_source=default_source,
                dialect=dialect,
            )
            for step in draft.steps
        ]
        return draft.model_copy(update={"steps": annotated_steps})

    def annotate_step(
        self,
        step: SqlDraftStep,
        *,
        plan: QueryPlan | None = None,
        default_source: str | None = None,
        dialect: str | None = None,
    ) -> SqlDraftStep:
        derived_spec = dict(step.derived_spec or {})
        provenance = self.build_step_provenance(
            step,
            derived_spec=derived_spec,
            plan=plan,
            default_source=default_source,
            dialect=dialect,
        )
        derived_spec["generation_provenance"] = provenance
        return step.model_copy(update={"derived_spec": derived_spec})

    def build_step_provenance(
        self,
        step: SqlDraftStep,
        *,
        derived_spec: dict[str, Any],
        plan: QueryPlan | None = None,
        default_source: str | None = None,
        dialect: str | None = None,
    ) -> dict[str, Any]:
        existing = derived_spec.get("generation_provenance")
        existing_provenance = existing if isinstance(existing, dict) else {}
        source = self._source_for_step(
            step,
            derived_spec=derived_spec,
            existing_provenance=existing_provenance,
            default_source=default_source,
        )
        compiler_mode = self._compiler_mode(
            source,
            derived_spec=derived_spec,
            existing_provenance=existing_provenance,
        )
        owner = self._owner_for_source(source, compiler_mode)
        fallback_reason = self._fallback_reason(
            source,
            derived_spec=derived_spec,
            existing_provenance=existing_provenance,
            plan=plan,
        )
        fallback = self._fallback_flag(
            source,
            existing_provenance=existing_provenance,
            fallback_reason=fallback_reason,
        )
        provenance: dict[str, Any] = {
            "source": source,
            "owner": owner,
            "compiler_mode": compiler_mode,
            "execution_mode": step.execution_mode,
            "fallback": fallback,
        }
        node_id = str(
            existing_provenance.get("node_id") or derived_spec.get("node_id") or ""
        ).strip()
        operation = str(
            existing_provenance.get("operation") or derived_spec.get("operation") or ""
        ).strip()
        compiled_node_type = str(
            existing_provenance.get("compiled_node_type")
            or derived_spec.get("compiled_node_type")
            or ""
        ).strip()
        normalized_dialect = str(
            existing_provenance.get("dialect") or derived_spec.get("dialect") or dialect or ""
        ).strip().lower()
        if node_id:
            provenance["node_id"] = node_id
        if operation:
            provenance["operation"] = operation
        if compiled_node_type:
            provenance["compiled_node_type"] = compiled_node_type
        if normalized_dialect:
            provenance["dialect"] = normalized_dialect
        if fallback_reason:
            provenance["fallback_reason"] = fallback_reason
        return provenance

    @staticmethod
    def _source_for_step(
        step: SqlDraftStep,
        *,
        derived_spec: dict[str, Any],
        existing_provenance: dict[str, Any],
        default_source: str | None,
    ) -> str:
        existing_source = str(existing_provenance.get("source") or "").strip()
        if existing_source:
            return existing_source
        spec_source = str(derived_spec.get("source") or "").strip()
        if spec_source:
            return spec_source
        if step.execution_mode == "derived":
            return "derived_step"
        return str(default_source or "").strip() or "unknown_sql_generation"

    @staticmethod
    def _compiler_mode(
        source: str,
        *,
        derived_spec: dict[str, Any],
        existing_provenance: dict[str, Any],
    ) -> str:
        existing_mode = str(existing_provenance.get("compiler_mode") or "").strip()
        if existing_mode:
            return existing_mode
        spec_mode = str(derived_spec.get("compiler_mode") or "").strip()
        if spec_mode:
            return spec_mode
        operation = str(derived_spec.get("operation") or "").strip()
        if operation:
            return operation
        if source == "logical_plan_compiler":
            return "logical_plan"
        if source in {"template_generation", "llm_sql_generation", "llm_sql_generation_fallback"}:
            return source
        if source == "derived_step":
            return "derived"
        return "unknown"

    @staticmethod
    def _owner_for_source(source: str, compiler_mode: str) -> str:
        if source == "logical_plan_compiler" and compiler_mode.startswith("multi_source_"):
            return "MultiSourceSQLCompiler"
        if source == "logical_plan_compiler":
            return "SQLLogicalPlanDraftCompiler"
        if source == "template_generation":
            return "SQLTemplateDraftCompiler"
        if source in {"llm_sql_generation", "llm_sql_generation_fallback"}:
            return "SQLLLMFallbackGenerator"
        if source == "derived_step":
            return "SQLDerivedStepBuilder"
        return "unknown"

    @staticmethod
    def _fallback_reason(
        source: str,
        *,
        derived_spec: dict[str, Any],
        existing_provenance: dict[str, Any],
        plan: QueryPlan | None,
    ) -> str:
        existing_reason = str(existing_provenance.get("fallback_reason") or "").strip()
        if existing_reason:
            return existing_reason
        spec_reason = str(derived_spec.get("compiler_fallback_reason") or "").strip()
        if spec_reason:
            return spec_reason
        if source not in SQLGenerationProvenanceService._FALLBACK_SOURCES:
            return ""
        logical_plan = plan.logical_plan if plan is not None else None
        if logical_plan is None:
            return ""
        return str(logical_plan.fallback_reason or "").strip()

    @classmethod
    def _fallback_flag(
        cls,
        source: str,
        *,
        existing_provenance: dict[str, Any],
        fallback_reason: str,
    ) -> bool:
        existing_flag = existing_provenance.get("fallback")
        if isinstance(existing_flag, bool):
            return existing_flag
        return source in cls._FALLBACK_SOURCES or bool(fallback_reason)
