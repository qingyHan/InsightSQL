"""LLM output contract for the insight application stage."""

from __future__ import annotations

from typing import Any

from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingDecision
from app.utils.llm_json import extract_json_payload


class InsightLLMCandidateParser:
    def parse_stage_response(
        self,
        system_prompt: str,
        user_prompt: str,
        decision: ModelRoutingDecision,
        attempt_no: int,
        provider_response: LLMProviderResponse | None,
    ) -> dict[str, object]:
        candidate: dict[str, Any] = {}
        if provider_response is not None:
            candidate = extract_json_payload(provider_response.content or "") or {}
            if not candidate:
                raise ValueError("LLM 洞察阶段未返回可解析 JSON")
        return {
            "candidate": candidate,
            "system_prompt_preview": system_prompt[:160],
            "user_prompt_preview": user_prompt[:200],
            "provider_response_preview": (
                provider_response.content[:240] if provider_response else ""
            ),
            "attempt_no": attempt_no,
            "model": decision.model,
            "provider": decision.provider,
            "llm_fusion_applied": bool(candidate),
        }
