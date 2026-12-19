"""查询运行时 kernel 编排测试。

覆盖 step 执行上下文、成功输出聚合、失败异常封装和 stage event 生成。
不覆盖具体 understanding/planning/sql 业务步骤实现或外部事件推送。
"""

from __future__ import annotations

import asyncio

import pytest

from app.query_runtime import (
    PipelineStage,
    PipelineStageStatus,
    PipelineStepContext,
    PipelineStepResult,
    QueryRuntimeKernel,
    QueryRuntimeStepError,
)


class DemoStep:
    stage = PipelineStage.UNDERSTANDING
    module = "understanding"

    async def run(self, context: PipelineStepContext) -> PipelineStepResult:
        return PipelineStepResult(
            status=PipelineStageStatus.SUCCEEDED,
            output={"request": context.values.get("request")},
            message="理解完成",
            summary={"metric_count": 1},
            metrics={"candidate_count": 2},
            warnings=["low confidence"],
            guard_flags=[{"code": "demo_guard"}],
            repair_hints=[{"strategy": "none"}],
        )


class FailingStep:
    stage = PipelineStage.SQL_GENERATION
    module = "sql_generator"

    async def run(self, context: PipelineStepContext) -> PipelineStepResult:
        _ = context
        raise ValueError("bad sql draft")


def test_query_runtime_kernel_publishes_started_and_success_events() -> None:
    events: list[dict] = []
    context = PipelineStepContext(
        session_id="session-1",
        actor_user_id="user-1",
        actor_role="analyst",
        tenant_id="tenant-1",
        values={"request": "营收"},
    )
    kernel = QueryRuntimeKernel(publisher=lambda *args, **kwargs: events.append(kwargs))

    result = asyncio.run(kernel.run_step(DemoStep(), context))

    assert result.status == PipelineStageStatus.SUCCEEDED
    assert result.output == {"request": "营收"}
    assert len(events) == 2
    assert events[0]["stage"] == PipelineStage.UNDERSTANDING
    assert events[0]["status"] == PipelineStageStatus.STARTED
    assert events[0]["summary"]["step_class"] == "DemoStep"
    assert events[1]["status"] == PipelineStageStatus.SUCCEEDED
    assert events[1]["message"] == "理解完成"
    assert events[1]["summary"] == {"step_class": "DemoStep", "metric_count": 1}
    assert events[1]["metrics"]["candidate_count"] == 2
    assert "elapsed_ms" in events[1]["metrics"]
    assert events[1]["warnings"] == ["low confidence"]
    assert events[1]["guard_flags"] == [{"code": "demo_guard"}]
    assert events[1]["repair_hints"] == [{"strategy": "none"}]


def test_query_runtime_kernel_converts_exception_to_failed_result() -> None:
    events: list[dict] = []
    context = PipelineStepContext(
        session_id="session-2",
        actor_user_id="user-1",
        actor_role="analyst",
        tenant_id="tenant-1",
    )
    kernel = QueryRuntimeKernel(publisher=lambda *args, **kwargs: events.append(kwargs))

    result = asyncio.run(kernel.run_step(FailingStep(), context))

    assert result.status == PipelineStageStatus.FAILED
    assert result.summary["error_type"] == "ValueError"
    assert result.summary["error_message"] == "bad sql draft"
    assert len(events) == 2
    assert events[1]["stage"] == PipelineStage.SQL_GENERATION
    assert events[1]["status"] == PipelineStageStatus.FAILED
    assert events[1]["summary"]["step_class"] == "FailingStep"
    assert events[1]["summary"]["error_type"] == "ValueError"
    assert events[1]["warnings"] == ["bad sql draft"]


def test_query_runtime_kernel_can_raise_wrapped_step_error() -> None:
    events: list[dict] = []
    context = PipelineStepContext(
        session_id="session-3",
        actor_user_id="user-1",
        actor_role="analyst",
        tenant_id="tenant-1",
    )
    kernel = QueryRuntimeKernel(publisher=lambda *args, **kwargs: events.append(kwargs))

    with pytest.raises(QueryRuntimeStepError) as exc_info:
        asyncio.run(kernel.run_step(FailingStep(), context, raise_on_error=True))

    assert exc_info.value.result.status == PipelineStageStatus.FAILED
    assert isinstance(exc_info.value.original_error, ValueError)
    assert len(events) == 2
    assert events[1]["status"] == PipelineStageStatus.FAILED
