"""llm application stage runner 测试。

覆盖 LLM stage 调用成功时的 payload/trace 返回和 timeout trace fallback。
不覆盖具体 provider 的网络错误映射。
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.application.llm.stage_runner import LLMStageRunner


class _FastLLMService:
    async def run_stage(self, stage: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        del kwargs
        return {"candidate": {"ok": True}}, {"stage": stage, "provider": "local"}


class _SlowLLMService:
    async def run_stage(self, stage: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        del stage, kwargs
        await asyncio.sleep(0.05)
        return {"candidate": {"ok": True}}, {"provider": "local"}


def test_llm_stage_runner_returns_payload_and_trace() -> None:
    runner = LLMStageRunner(_FastLLMService())  # type: ignore[arg-type]

    payload, trace, timed_out = asyncio.run(
        runner.run(
            "understanding",
            route_score=1,
            variables={},
            executor=lambda *_args: {},
        )
    )

    assert payload == {"candidate": {"ok": True}}
    assert trace == {"stage": "understanding", "provider": "local"}
    assert timed_out is False


def test_llm_stage_runner_returns_timeout_trace() -> None:
    runner = LLMStageRunner(_SlowLLMService())  # type: ignore[arg-type]

    payload, trace, timed_out = asyncio.run(
        runner.run(
            "planning",
            route_score=1,
            variables={},
            executor=lambda *_args: {},
            timeout_seconds=0.01,
        )
    )

    assert payload is None
    assert timed_out is True
    assert trace["stage"] == "planning"
    assert trace["provider"] == "fallback"
    assert trace["timeout"] is True
