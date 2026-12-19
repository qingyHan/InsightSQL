from __future__ import annotations

from typing import Any

from app.domain.sql.generation_provenance import SQLGenerationProvenanceService
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    SqlDraftStep,
)


class SQLGenerationFallbackPolicy:
    _BAND_ORDER = {"L1": 1, "L2": 2, "L3": 3}

    @classmethod
    def band_eligible(cls, settings: Any, band: str) -> bool:
        minimum = getattr(settings, "sql_llm_min_band", "L2")
        return cls._BAND_ORDER.get(band, 1) >= cls._BAND_ORDER.get(str(minimum), 2)

    @staticmethod
    def should_attempt_llm_fallback(plan: QueryPlan, baseline_draft: SqlDraft) -> bool:
        logical_plan = plan.logical_plan
        if logical_plan is None or logical_plan.compiler_supported is not False:
            return False
        if not baseline_draft.steps:
            return True
        baseline_sources = {
            str(step.derived_spec.get("source") or "").strip()
            for step in baseline_draft.steps
            if isinstance(step.derived_spec, dict)
        }
        return "logical_plan_compiler" not in baseline_sources

    @staticmethod
    def annotate_llm_fallback_draft(
        draft: SqlDraft,
        plan: QueryPlan,
        *,
        dialect: str | None = None,
    ) -> SqlDraft:
        logical_plan = plan.logical_plan
        compiler_fallback_reason = (
            str(logical_plan.fallback_reason or "").strip() if logical_plan is not None else ""
        )
        annotated_steps: list[SqlDraftStep] = []
        for step in draft.steps:
            derived_spec = dict(step.derived_spec or {})
            derived_spec["source"] = "llm_sql_generation_fallback"
            if compiler_fallback_reason:
                derived_spec["compiler_fallback_reason"] = compiler_fallback_reason
            risk_summary = list(step.risk_summary or [])
            if compiler_fallback_reason:
                risk_summary.insert(
                    0,
                    f"当前 SQL 作为 compiler 失败后的受控补救生成，原因：{compiler_fallback_reason}。",
                )
            else:
                risk_summary.insert(0, "当前 SQL 作为 compiler 失败后的受控补救生成。")
            annotated_steps.append(
                step.model_copy(
                    update={
                        "derived_spec": derived_spec,
                        "risk_summary": risk_summary,
                    }
                )
            )
        annotated_draft = draft.model_copy(update={"steps": annotated_steps})
        return SQLGenerationProvenanceService().annotate_draft(
            annotated_draft,
            plan=plan,
            default_source="llm_sql_generation_fallback",
            dialect=dialect,
        )
