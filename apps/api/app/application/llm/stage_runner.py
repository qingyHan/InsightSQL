"""Application-level LLM stage runner.

Business services own stage-specific prompt variables and response parsing.
This runner owns the shared execution concerns: invoking the runtime service,
applying optional stage timeout, and returning a normalized timeout fallback
trace.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, TypeVar

from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingDecision
from app.infrastructure.llm.runtime import LLMService

T = TypeVar("T")


class LLMStageRunner:
    def __init__(self, llm_service: LLMService) -> None:
        self.llm_service = llm_service

    async def run(
        self,
        stage: str,
        *,
        route_score: int,
        variables: dict[str, Any],
        executor: Callable[[str, str, ModelRoutingDecision, int, LLMProviderResponse | None], T],
        timeout_seconds: float = 0.0,
    ) -> tuple[T | None, dict[str, Any], bool]:
        llm_call = self.llm_service.run_stage(
            stage,
            route_score=route_score,
            variables=variables,
            executor=executor,
        )
        try:
            if timeout_seconds > 0:
                payload, trace = await asyncio.wait_for(llm_call, timeout=timeout_seconds)
            else:
                payload, trace = await llm_call
            return payload, trace, False
        except TimeoutError:
            return None, self.timeout_trace(stage, timeout_seconds), True

    @staticmethod
    def timeout_trace(stage: str, timeout_seconds: float) -> dict[str, Any]:
        return {
            "stage": stage,
            "provider": "fallback",
            "model": "heuristic",
            "attempts": 0,
            "used_fallback": True,
            "llm_fusion_applied": False,
            "timeout": True,
            "timeout_seconds": timeout_seconds,
        }
