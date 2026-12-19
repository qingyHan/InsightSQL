"""LLM output contract for the planning application stage."""

from __future__ import annotations

from typing import Any

from app.application.llm.stage_runner import LLMStageRunner
from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingDecision
from app.infrastructure.llm.runtime import LLMService
from app.models.query_contracts import (
    QueryPlan,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.llm_json import extract_json_payload
from app.utils.time_parser import resolve_local_today


class PlanningLLMCandidateParser:
    def __init__(self, normalizer: PlanningLLMCandidateNormalizer) -> None:
        self.normalizer = normalizer

    def parse_stage_response(
        self,
        system_prompt: str,
        user_prompt: str,
        decision: ModelRoutingDecision,
        attempt_no: int,
        provider_response: LLMProviderResponse | None,
    ) -> dict[str, Any]:
        candidate: dict[str, Any] = {}
        if provider_response is not None:
            candidate = extract_json_payload(provider_response.content or "") or {}
            if candidate:
                candidate = self.normalizer.normalize_candidate(candidate)
        return {
            "candidate": candidate,
            "attempt_no": attempt_no,
            "provider": decision.provider,
            "model": decision.model,
            "system_prompt_preview": system_prompt[:160],
            "user_prompt_preview": user_prompt[:200],
            "provider_response_preview": (
                provider_response.content[:240] if provider_response else ""
            ),
        }


class PlanningLLMCandidateRunner:
    """Build planning LLM candidate payloads and fallback traces."""

    def __init__(self, parser: PlanningLLMCandidateParser) -> None:
        self.parser = parser

    async def build(
        self,
        question: str,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        baseline_plan: QueryPlan,
        *,
        llm_service: LLMService,
        timeout_seconds: float,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        route_score = max(
            int(baseline_plan.route_score or 0), int(baseline_plan.decomposition_score or 0), 1
        )
        variables = {
            "question": question,
            "current_date": resolve_local_today().isoformat(),
            "structured_request": request.model_dump(mode="json"),
            "grounded_context": {
                "required_tables": grounded_context.get("required_tables", []),
                "required_fields": grounded_context.get("required_fields", {}),
                "join_path_candidates": grounded_context.get("join_path_candidates", []),
                "grounding_candidates": grounded_context.get("grounding_candidates", [])[:8],
                "understanding_low_confidence_slots": grounded_context.get(
                    "understanding_low_confidence_slots", []
                ),
            },
            "baseline_plan": baseline_plan.model_dump(mode="json"),
            "semantic_summary": {
                "metrics": [
                    {
                        "name": metric.name,
                        "display_name": metric.display_name,
                        "source_table": metric.source_table,
                    }
                    for metric in semantic.metrics
                ],
                "dimensions": [
                    {
                        "name": dimension.name,
                        "display_name": dimension.display_name,
                        "source_table": dimension.source_table,
                        "column": dimension.column,
                    }
                    for dimension in semantic.dimensions
                ],
                "default_entity_table": semantic.default_entity_table,
            },
        }
        timeout_seconds = max(float(timeout_seconds or 0.0), 0.0)
        try:
            stage_runner = LLMStageRunner(llm_service)
            payload, trace, timed_out = await stage_runner.run(
                "planning",
                route_score=route_score,
                variables=variables,
                executor=self.parser.parse_stage_response,
                timeout_seconds=timeout_seconds,
            )
            if timed_out or payload is None:
                trace["model"] = "rule-based"
                trace["route_score"] = route_score
                trace["reason"] = f"planning LLM 耗时超过 {timeout_seconds:g}s 已降级 rule-based"
                return {}, trace
        except Exception as exc:  # pragma: no cover
            return {}, {
                "stage": "planning",
                "provider": "fallback",
                "model": "rule-based",
                "route_score": route_score,
                "used_fallback": True,
                "reason": str(exc),
            }
        candidate = payload.get("candidate", {}) if isinstance(payload, dict) else {}
        trace["route_score"] = route_score
        return candidate if isinstance(candidate, dict) else {}, trace
