from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, TypeVar

from app.core.config import get_settings
from app.infrastructure.llm.prompts import PromptService
from app.infrastructure.llm.provider import LLMProviderResponse, LLMProviderService
from app.infrastructure.llm.retry import RETRY_STRATEGIES
from app.infrastructure.llm.routing import ModelRoutingDecision, ModelRoutingService

T = TypeVar("T")


@dataclass
class LLMCallTrace:
    stage: str
    backend: str
    provider: str
    model: str
    route_score: int
    attempts: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost: float
    used_fallback: bool
    reason: str
    elapsed_ms: int


class LLMService:
    def __init__(
        self,
        *,
        prompt_service: PromptService | None = None,
        model_router: ModelRoutingService | None = None,
        provider_service: LLMProviderService | None = None,
    ) -> None:
        self.settings = get_settings()
        self.prompt_service = prompt_service or PromptService()
        self.model_router = model_router or ModelRoutingService()
        self.provider_service = provider_service or LLMProviderService()

    async def run_stage(
        self,
        stage: str,
        *,
        route_score: int,
        variables: dict[str, Any],
        executor: Callable[[str, str, ModelRoutingDecision, int, LLMProviderResponse | None], T],
    ) -> tuple[T, dict[str, Any]]:
        system_prompt = self.prompt_service.render(stage, "system", variables)
        user_prompt = self.prompt_service.render(stage, "user", variables)
        max_attempts = max(self.settings.llm_max_retries + 1, 1)
        last_error: Exception | None = None
        stage_start = time.perf_counter()

        # 获取该阶段的重试策略（如果未定义则使用默认配置）
        retry_strategy = RETRY_STRATEGIES.get(stage)

        for attempt_no in range(1, max_attempts + 1):
            decision = self.model_router.choose(stage, route_score, attempt_no=attempt_no - 1)
            try:
                provider_response = None
                if decision.provider != "heuristic":
                    provider_response = await self.provider_service.generate(
                        decision,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                    )
                result = executor(
                    system_prompt, user_prompt, decision, attempt_no, provider_response
                )
                if provider_response is not None:
                    prompt_tokens = provider_response.prompt_tokens
                    completion_tokens = provider_response.completion_tokens
                    total_tokens = provider_response.total_tokens
                else:
                    prompt_tokens = self._estimate_tokens(system_prompt) + self._estimate_tokens(
                        user_prompt
                    )
                    completion_tokens = self._estimate_tokens(result)
                    total_tokens = prompt_tokens + completion_tokens
                trace = LLMCallTrace(
                    stage=stage,
                    backend=decision.backend,
                    provider=decision.provider,
                    model=decision.model,
                    route_score=route_score,
                    attempts=attempt_no,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    estimated_cost=self._estimate_cost(
                        prompt_tokens,
                        completion_tokens,
                        decision.input_cost_per_million_tokens,
                        decision.output_cost_per_million_tokens,
                    ),
                    used_fallback=decision.used_fallback,
                    reason=decision.reason,
                    elapsed_ms=round((time.perf_counter() - stage_start) * 1000),
                )
                return result, asdict(trace)
            except Exception as exc:  # pragma: no cover
                last_error = exc
                # 如果不是最后一次尝试，使用指数退避延迟
                if attempt_no < max_attempts and retry_strategy is not None:
                    delay = retry_strategy.calculate_delay(attempt_no - 1)
                    await asyncio.sleep(delay)

        if last_error is not None:  # pragma: no cover
            raise last_error
        raise RuntimeError("LLM stage execution failed without a concrete error")

    async def call_provider(
        self,
        system_prompt: str,
        user_prompt: str,
        decision: ModelRoutingDecision,
    ) -> LLMProviderResponse:
        return await self.provider_service.generate(
            decision,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )

    def _estimate_tokens(self, payload: Any) -> int:
        from app.utils.token_estimator import estimate_tokens

        return estimate_tokens(payload)

    def _estimate_cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        input_cost_per_million_tokens: float,
        output_cost_per_million_tokens: float,
    ) -> float:
        input_cost = (prompt_tokens / 1_000_000) * input_cost_per_million_tokens
        output_cost = (completion_tokens / 1_000_000) * output_cost_per_million_tokens
        return round(input_cost + output_cost, 8)
